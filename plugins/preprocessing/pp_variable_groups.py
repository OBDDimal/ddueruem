import itertools

from formats import CNF


def identify_alt_groups(cnf, min_size=2):
    """Detects alternative groups in cnf.clauses and moves them to
    cnf.alternative_groups: the positive literals of a clause (l1 | .. | ln)
    that are pairwise exclusive, i.e. (-li | -lj) is a clause for each pair.
    For `parent -> exactly one child` these are the children, the parent
    stays in the clauses: (-parent | children..) and (-child | parent).

    Only the pairwise clauses of the group are dropped. Returns the resulting
    CNF (a copy, cnf itself is untouched). Groups are never merged."""

    clauses = [sorted(clause, key=abs) for clause in cnf.clauses]

    binary = {tuple(clause) for clause in clauses if len(clause) == 2}

    groups = []
    consumed = set()

    for clause in sorted(clauses, key=len):
        cands = sorted(x for x in clause if x > 0)

        if len(cands) <= min_size:
            continue

        pairs = [(-x, -y) for x, y in itertools.combinations(cands, 2)]

        if all(pair in binary for pair in pairs):
            if cands not in groups:
                groups.append(cands)

            consumed.update(pairs)

    # clauses was freshly built above (a copy of cnf.clauses); no need for
    # cnf.copy()'s own separate copy of the original just to discard it
    return CNF._bare(
        clauses=[clause for clause in clauses if tuple(clause) not in consumed],
        nv=cnf.nv,
        comments=list(cnf.comments),
        xors=list(cnf.xors),
        alternative_groups=list(cnf.alternative_groups)
        + sorted(groups, key=len, reverse=True),
    )


def merge_alt_groups(groups):
    """Merges overlapping groups (alternative groups, xor variables) into
    disjoint ones, also yielding the set of all variables covered by any
    group."""

    # union-find over variables
    parent = {}

    def find(x):
        parent.setdefault(x, x)

        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]

        return x

    for group in groups:
        group = list(group)

        for x in group:
            find(x)

        for x in group[1:]:
            parent[find(x)] = find(group[0])

    merged = dict()
    for x in parent:
        merged.setdefault(find(x), set()).add(x)

    return set(parent), sorted(merged.values(), key=lambda g: (-len(g), min(g)))
