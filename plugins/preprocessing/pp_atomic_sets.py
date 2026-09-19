from copy import copy

from formats import CNF
from pysat.solvers import Solver

# merged variables are named by joining their names, unless this gets too long
MAX_NAME_LENGTH = 64


def compute_atomic_sets(cnf, yield_core_dead=False, crossover=False):
    cnf = cnf.expanded()

    cores = set()
    deads = set()
    decided = set()

    atomic_sets = []

    # NOT optional: previous_cands[y] holds the candidate set of an earlier
    # variable that y was a candidate of. Every variable equivalent to y must
    # also be in that set, so intersecting shrinks the candidates (and thereby
    # the number of SAT calls) for later variables. Without it this does not
    # finish on real feature models (e.g. automotive01).
    previous_cands = {}

    with Solver(bootstrap_with=cnf.clauses) as solver:

        for x in range(1, cnf.nv + 1):
            if x in decided:
                continue

            aset = set([x])

            if solver.solve(assumptions=[x]):
                config1 = solver.get_model()

                if solver.solve(assumptions=[-x]):
                    config2 = {-y for y in solver.get_model() if y < 0}

                    if x in previous_cands:
                        cands = (
                            previous_cands[x]
                            .intersection(config2)
                            .intersection(config1)
                            .difference(decided)
                        )
                    else:
                        cands = config2.intersection(config1).difference(decided)
                else:
                    cores.add(x)
                    decided.add(x)
                    continue
            else:
                deads.add(x)
                decided.add(x)
                continue

            cands_keep = copy(cands)
            cands = {y for y in cands if y > x}

            while cands:
                y = cands.pop()

                if not solver.solve([x, -y]):
                    if not solver.solve([-x, y]):
                        aset.add(y)
                    else:
                        cands = cands.difference(solver.get_model())
                else:
                    cands = cands.difference(
                        {abs(u) for u in solver.get_model() if u < 0}
                    )

            decided.update({abs(y) for y in aset})

            cands_keep = cands_keep.difference(decided)

            for y in cands_keep:
                if y in previous_cands:
                    previous_cands[y] = cands_keep.intersection(previous_cands[y])
                else:
                    previous_cands[y] = cands_keep

            if len(aset) > 1:
                atomic_sets.append(aset)

        if len(cores) > 1:
            atomic_sets.append(cores)

        if len(deads) > 1:
            atomic_sets.append(deads)

    if yield_core_dead:
        return atomic_sets, cores, deads
    else:
        return atomic_sets


def compute_atomic_literal_sets(cnf, yield_core_dead=False):
    """Computes atomic literal sets: a, b (signed literals) end up in the
    same set if they are logically equivalent, i.e. a <-> b.

    This subsumes atomic sets (which only ever relate same-signed literals,
    i.e. x <-> y) and additionally captures anti-correlation: x and y are
    also merged (as x and -y) if y is always false whenever x is true and
    vice versa, i.e. x <-> -y.
    """

    cnf = cnf.expanded()

    cores = set()
    deads = set()
    decided = set()

    atomic_literal_sets = []

    with Solver(bootstrap_with=cnf.clauses) as solver:

        for x in range(1, cnf.nv + 1):
            if x in decided:
                continue

            aset = {x}

            if solver.solve(assumptions=[x]):
                config1 = set(solver.get_model())

                if solver.solve(assumptions=[-x]):
                    config2 = set(solver.get_model())
                else:
                    cores.add(x)
                    decided.add(x)
                    continue
            else:
                deads.add(x)
                decided.add(x)
                continue

            # candidate literals: true alongside x, false alongside -x in
            # these two witnessing models (whichever polarity that takes)
            cands = {
                l
                for l in config1
                if abs(l) != x and abs(l) not in decided and -l in config2
            }

            # only test each unordered pair once: the reverse direction is
            # covered when the smaller-indexed variable was itself x
            cands = {l for l in cands if abs(l) > x}

            while cands:
                l = cands.pop()

                if not solver.solve([x, -l]):
                    if not solver.solve([-x, l]):
                        aset.add(l)
                    else:
                        model = set(solver.get_model())
                        cands = {c for c in cands if c not in model}
                else:
                    model = set(solver.get_model())
                    cands = {c for c in cands if c in model}

            decided.update({abs(l) for l in aset})

            if len(aset) > 1:
                atomic_literal_sets.append(aset)

        if len(cores) > 1:
            atomic_literal_sets.append(cores)

        if len(deads) > 1:
            atomic_literal_sets.append(deads)

    if yield_core_dead:
        return atomic_literal_sets, cores, deads
    else:
        return atomic_literal_sets


def simplify_atomic_sets(cnf, yield_core_dead=False, yield_old2new = False, crossover=True, literal_sets=False):
    # semantic rewrite: works on (and yields) the plain, expanded formula
    cnf = cnf.expanded()

    compute = compute_atomic_literal_sets if literal_sets else compute_atomic_sets

    if literal_sets:
        atomic_sets, cores, deads = compute(cnf, yield_core_dead=True)
    else:
        atomic_sets, cores, deads = compute(
            cnf, yield_core_dead=True, crossover=crossover
        )

    atomic_sets = sorted(atomic_sets, key=len)

    # mapping of old variable ids to new variable ids
    old2new = dict()

    # running variable id
    current = 1

    core_var = 0
    dead_var = 0

    for aset in atomic_sets:
        for x in aset:
            if x < 0:
                old2new[abs(x)] = -current
            else:
                old2new[abs(x)] = current

        current += 1

    # if len(cores) == 1 it is not considered an atomic set
    if len(cores) == 1:
        for x in cores:
            old2new[abs(x)] = current

        current += 1

    # if len(deads) == 1 it is not considered an atomic set
    if len(deads) == 1:
        for x in deads:
            old2new[abs(x)] = current

        current += 1

    # identify the varid representing all prev. core variables
    if len(cores) > 0:
        core_var = old2new[list(cores)[0]]
        cores = set([core_var])

    # identify the varid representing all prev. dead variables
    if len(deads) > 0:
        dead_var = old2new[list(deads)[0]]
        deads = set([dead_var])

    # map variables outside of atomic sets / c / d to new ids
    for x in range(1, cnf.nv + 1):
        if x in old2new:
            continue

        old2new[x] = current
        current += 1

    cache = set()

    clauses_new = []

    if core_var > 0:
        clauses_new.append([core_var])

    if dead_var > 0:
        clauses_new.append([-dead_var])

    cache.update([tuple(sorted(clause, key=abs)) for clause in clauses_new])

    for clause in cnf.clauses:

        clause = set([old2new[abs(x)] if x > 0 else -old2new[abs(x)] for x in clause])

        satisfied = False
        nclause = []

        for x in clause:
            if x > 0 and x == core_var:
                satisfied = True
                break
            elif x > 0 and x == dead_var:
                continue
            elif x < 0 and abs(x) == core_var:
                continue
            elif x < 0 and abs(x) == dead_var:
                satisfied = True
                break

            nclause.append(x)

        if len(set(nclause)) > len({abs(x) for x in nclause}):
            satisfied = True

        nclause = sorted(nclause, key=abs)

        if not satisfied and nclause and (key := tuple(nclause)) not in cache:
            clauses_new.append(nclause)
            cache.add(key)

    comments = []
    if cnf.var2names:
        new2old = {}

        for k, v in old2new.items():
            new2old.setdefault(abs(v), []).append(k)

        for i in range(1, current):
            names = [cnf.var2names[k] for k in sorted(new2old[i])]
            name = "_&_".join(names)

            if len(name) > MAX_NAME_LENGTH:
                # fall back to the original variable ids
                name = "vars_" + "_".join(str(k) for k in sorted(new2old[i]))

            comments.append(f"c {i} {name}")

    cnf2 = CNF(from_clauses=clauses_new, nv=current - 1, comments=comments)

    returner = (cnf2,)

    if yield_core_dead:
        returner += (cores, deads)

    if yield_old2new:
        returner += (old2new, )

    if len(returner) == 1:
        return returner[0]

    return returner
