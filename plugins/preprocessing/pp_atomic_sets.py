import random

from formats import CNF
from pysat.solvers import Solver

from .pp_backbone import compute_core_deads


def _split(group, model):
    """Splits a group of literals into those true and false in model"""

    true = [x for x in group if x in model]
    false = [x for x in group if x not in model]

    return [g for g in (true, false) if len(g) > 1]


def compute_atomic_sets(cnf, yield_core_dead=False, literal_sets=False):
    """Atomic sets by refining groups of variables with solutions.

    A group holds literals that have the same value in all solutions seen so
    far. Initially these are the variables true and the variables false in one
    solution, every further solution splits the groups whose members it tells
    apart. A group is final once no solution tells its members apart, which is
    two checks (first literal true and one of the others false, and vice
    versa) that are both unsatisfiable. Each check that is satisfiable yields a
    solution and thereby splits groups, so there are about as many SAT calls
    as it takes to split the groups, plus two per atomic set.

    Phases (the value the solver tries first for a variable) are set at random
    after every solution, so that it differs from the previous ones in about half
    of the variables and groups split quickly. Phases that aim at splitting
    (first literal of every group true, the others false) were up to 30x slower.

    With literal_sets, a variable enters as the literal that is true in the
    first solution, so that x <-> -y is found as well.
    """

    rng = random.Random(0)
    cores, deads = compute_core_deads(cnf)
    # an unsatisfiable cnf makes everything both, count it as dead only
    cores = cores.difference(deads)
    decided = cores.union(deads)
    open_variables = [x for x in range(1, cnf.nv + 1) if x not in decided]
    atomic_sets = []

    with Solver(bootstrap_with=cnf.plain_clauses()) as solver:
        for x in cores:
            solver.add_clause([x])
        for x in deads:
            solver.add_clause([-x])

        if open_variables:
            solver.solve()
            model = set(solver.get_model())

            # variables that occur in no clause are free and have no model value
            free = {x for x in open_variables if x > solver.nof_vars()}
            literals = [
                (x if x in model or not literal_sets else -x)
                for x in open_variables
                if x not in free
            ]

            pending = _split(literals, literals if literal_sets else model)
            final = []
            selector = max(solver.nof_vars(), cnf.nv)

            def randomize(groups):
                solver.set_phases(
                    [x if rng.random() < 0.5 else -x for g in groups for x in g]
                )

            randomize(pending)

            while pending:
                group = pending.pop()
                first, others = group[0], group[1:]

                # first and other differ: (first and one other false) or (not first and one other true)
                for first_value in (first, -first):
                    selector += 1
                    solver.add_clause(
                        [(-x if first_value == first else x) for x in others] + [-selector]
                    )
                    if solver.solve(assumptions=[selector, first_value]):
                        model = set(solver.get_model())
                        solver.add_clause([-selector])

                        pending = [h for g in pending for h in _split(g, model)]
                        pending += _split(group, model)
                        randomize(pending)
                        break

                    solver.add_clause([-selector])
                else:
                    # proven: all equivalent, tell the solver
                    for x in others:
                        solver.add_clause([-first, x])
                        solver.add_clause([first, -x])

                    final.append(group)

            for group in final:
                # smallest variable positive, the others as equivalent to it
                sign = 1 if min(group, key=abs) > 0 else -1
                group = {sign * x for x in group}

                atomic_sets.append(group)

        if len(cores) > 1:
            atomic_sets.append(cores)

        if len(deads) > 1:
            atomic_sets.append(deads)

    if yield_core_dead:
        return atomic_sets, cores, deads

    return atomic_sets


def compute_atomic_literal_sets(cnf, yield_core_dead=False):
    """Atomic literal sets: signed literals end up in the same set if they are
    equivalent, so this finds x <-> -y as well as x <-> y."""

    return compute_atomic_sets(cnf, yield_core_dead, literal_sets=True)


def simplify_atomic_sets(cnf, yield_core_dead=False, yield_old2new = False, literal_sets=False):
    # semantic rewrite: works on (and yields) the plain, expanded formula.
    atomic_sets, cores, deads = compute_atomic_sets(
        cnf, yield_core_dead=True, literal_sets=literal_sets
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

    for clause in cnf.plain_clauses():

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

    # name merged variables after the old ones, e.g. "v3_v7_-v12": -v12 is
    # the negation of variable 12, which is equivalent to the new variable
    new2old = {}

    for k, v in old2new.items():
        new2old.setdefault(abs(v), []).append((k, v < 0))

    comments = [
        f"c {i} {'_'.join(('-' if negated else '') + f'v{k}' for k, negated in sorted(new2old[i]))}"
        for i in range(1, current)
    ]

    cnf2 = CNF(from_clauses=clauses_new, nv=current - 1, comments=comments)

    returner = (cnf2,)

    if yield_core_dead:
        returner += (cores, deads)

    if yield_old2new:
        returner += (old2new, )

    if len(returner) == 1:
        return returner[0]

    return returner
