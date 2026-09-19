from formats import CNF, ensure_File2CNF
from pysat.solvers import Solver


def compute_core_deads(cnf):
    cnf = cnf.expanded()

    poss = set()
    negs = set()

    cores = set()
    deads = set()

    with Solver(bootstrap_with=cnf.clauses) as solver:
        solver.solve()

        config = solver.get_model()

        poss = {x for x in config if x > 0}
        negs = {abs(x) for x in config if x < 0}

        while poss:
            x = poss.pop()

            if solver.solve(assumptions=[-x]):
                config = solver.get_model()
                poss = poss.difference({abs(x) for x in config if x < 0})
                negs = negs.difference(config)
            else:
                cores.add(x)

        while negs:
            x = negs.pop()

            if solver.solve(assumptions=[x]):
                config = solver.get_model()
                negs = negs.difference(config)
            else:
                deads.add(x)

    return cores, deads


@ensure_File2CNF
def simplify_backbone(cnf):
    cnf, _, _ = simplify_yield_backbone(cnf)

    return cnf


@ensure_File2CNF
def simplify_yield_backbone(cnf):
    # semantic rewrite: works on (and yields) the plain, expanded formula
    cnf = cnf.expanded()

    truths, falses = compute_core_deads(cnf)

    if truths is None and falses is None:
        return

    truths = truths if truths else set()
    falses = falses if falses else set()

    clauses = []

    for x in truths:
        clauses.append([x])

    for x in falses:
        clauses.append([-x])

    cache = set()

    clauses_good = []
    for clause in clauses:
        if (key := tuple(clause)) not in cache:
            clauses_good.append(clause)
            cache.add(key)

    clauses = clauses_good

    for clause in cnf.clauses:

        satisfied = False
        nclause = []

        for x in clause:
            if x > 0 and x in truths:
                # x and (x or ...)
                satisfied = True
                break
            elif x > 0 and x in falses:
                continue
            elif x < 0 and abs(x) in truths:
                continue
            elif x < 0 and abs(x) in falses:
                satisfied = True
                break

            nclause.append(x)

        if len(set(nclause)) > len({abs(x) for x in nclause}):
            satisfied = True

        nclause = sorted(nclause, key=abs)

        if not satisfied and nclause:
            if (key := tuple(nclause)) not in cache:
                clauses.append(nclause)
                cache.add(key)

    cnf2 = CNF(from_clauses=clauses, nv=cnf.nv, comments=cnf.comments)

    return cnf2, truths, falses
