from formats import CNF, ensure_File2CNF
from pysat.solvers import Solver


def compute_core_deads(cnf, solver_name="m22"):
    """Core and dead variables of cnf, as (cores, deads).

    Candidates are the literals true in every solution found so far, the
    core/dead literals are a subset. Each round asks for a solution that
    falsifies at least one candidate and drops the candidates it falsifies.
    If there is none, the remaining candidates are the result.

    "Falsify one candidate" is the clause (-c1 or ... or -ck). A solver cannot
    delete clauses, and this one changes every round, so it gets a fresh
    selector variable s: (-c1 or ... or -ck or -s). It only constrains the
    solver while s is assumed, afterwards the unit clause (-s) satisfies it.

    Phases are the value a solver tries first when it branches on a variable,
    by default the one from the last solution. Setting them to the negation of
    the candidates makes it try to falsify all at once, so each solution drops
    many candidates instead of repeating the last one.
    """

    with Solver(name=solver_name, bootstrap_with=cnf.plain_clauses()) as solver:
        if not solver.solve():
            everything = set(range(1, cnf.nv + 1))
            return everything, set(everything)

        candidates = {x for x in solver.get_model() if abs(x) <= cnf.nv}
        selector = max(solver.nof_vars(), cnf.nv)

        while candidates:
            selector += 1

            solver.add_clause([-x for x in candidates] + [-selector])
            solver.set_phases([-x for x in candidates])

            if solver.solve(assumptions=[selector]):
                # read the model first, adding clauses invalidates it in some solvers
                candidates.intersection_update(solver.get_model())
                solver.add_clause([-selector])
            else:
                break

    return {x for x in candidates if x > 0}, {-x for x in candidates if x < 0}


@ensure_File2CNF
def simplify_backbone(cnf):
    cnf, _, _ = simplify_yield_backbone(cnf)

    return cnf


@ensure_File2CNF
def simplify_yield_backbone(cnf):
    truths, falses = compute_core_deads(cnf)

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

    for clause in cnf.plain_clauses():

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
