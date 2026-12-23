"""Pre-CL-Size and Pre-CL-MinSpan heuristics.

Implements the two variable-ordering heuristics from:

  M. Mendonca, A. Wasowski, K. Czarnecki, D. Cowan.
  "Efficient Compilation Techniques for Large Scale Feature Models." GPCE 2008.

Both heuristics pre-order a feature model's feature tree, clustering
sibling features that are related through extra (cross-tree) constraints
so that dependent variables end up close together in the resulting order.
The feature hierarchy is recovered from the input CNF via uvllang's
DIMACS-to-UVL recovery (any2uvl), using its generated "F<var>" feature
names to map back onto the original variable ids.
"""

import contextlib
import os
import re
from tempfile import NamedTemporaryFile

from uvllang import UVL

from svo import SVO, svo
from .force import Force

FEATURE_RE = re.compile(r"F(\d+)")


def _feature_var(name):
    m = re.fullmatch(r"F(\d+)", name)
    return int(m[1])


@contextlib.contextmanager
def _silence_native_stderr():
    """any2uvl's optimize=True pass writes its "N moves applied" diagnostics
    straight to the process's stderr fd from native code, bypassing
    sys.stderr, so redirect_stderr can't catch it. Redirect the fd itself."""

    stderr_fd = 2
    with os.fdopen(os.dup(stderr_fd), "wb") as saved:
        devnull_fd = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull_fd, stderr_fd)
        os.close(devnull_fd)
        try:
            yield
        finally:
            os.dup2(saved.fileno(), stderr_fd)


def _recover_hierarchy(clauses, nv, optimize=True):
    with NamedTemporaryFile(suffix=".dimacs", mode="w") as f:
        f.write(f"p cnf {nv} {len(clauses)}\n")
        for i in range(1, nv + 1):
            f.write(f"c {i} F{i}\n")
        for clause in clauses:
            f.write(" ".join(str(x) for x in clause) + " 0\n")
        f.flush()

        # optimize=True runs any2uvl's CTC-reduction pass, which groups
        # features sharing implied parents into the hierarchy, reducing the
        # number of cross-tree constraints left for clustering to handle.
        with _silence_native_stderr():
            model = UVL(from_file=f.name, optimize=optimize)

    tree = model.feature_tree
    root = _feature_var(tree["name"])

    # feature_tree is a proper recursive tree (built top-down from the
    # model's or/xor/mandatory/optional groups, each feature visited
    # exactly once), so a plain stack walk gives a parent/children mapping
    # without the risk of a feature aliasing into two parents. Iterative,
    # not recursive, since large models can nest deeper than Python's
    # default recursion limit.
    parent = {}
    children = {}

    stack = [(tree, None)]
    while stack:
        node, parent_var = stack.pop()
        var = _feature_var(node["name"])
        children.setdefault(var, [])

        if parent_var is not None:
            parent[var] = parent_var
            children[parent_var].append(var)

        kids = node["mandatory"] + node["optional"]
        for group in node["groups"]:
            kids = kids + group["members"]

        stack.extend((child, var) for child in kids)

    constraints = []
    for text in model.boolean_constraints:
        var_set = {int(x) for x in FEATURE_RE.findall(text)}
        if len(var_set) >= 2:
            constraints.append(var_set)

    return root, parent, children, constraints


def _subtree_sizes(root, children):
    sizes = {}

    def visit(node):
        sizes[node] = 1 + sum(visit(c) for c in children.get(node, []))
        return sizes[node]

    visit(root)

    return sizes


def _make_path_of(parent):
    cache = {}

    def path_of(node):
        if node not in cache:
            chain = [node]
            cur = node
            while cur in parent:
                cur = parent[cur]
                chain.append(cur)
            chain.reverse()
            cache[node] = chain

        return cache[node]

    return path_of


def _lca(var_set, path_of):
    chains = [path_of(v) for v in var_set]

    lca = None
    for nodes_at_depth in zip(*chains):
        if len(set(nodes_at_depth)) != 1:
            break
        lca = nodes_at_depth[0]

    return lca


def _roots(var_set, lca_node, parent):
    roots = set()

    for v in var_set:
        if v == lca_node:
            continue

        cur = v
        while parent.get(cur) != lca_node:
            cur = parent[cur]

        roots.add(cur)

    return roots


def _dsu_find(dsu, x):
    root = x
    while dsu[root] != root:
        root = dsu[root]
    while dsu[x] != root:
        dsu[x], x = root, dsu[x]
    return root


def _dsu_union(dsu, x, y):
    rx, ry = _dsu_find(dsu, x), _dsu_find(dsu, y)
    if rx != ry:
        dsu[rx] = ry


def _build_clusters(parent, children, constraints, path_of):
    # node -> union-find over node's children, merging clustered ones
    dsu_by_node = {}
    # node -> list of raw root-sets that contributed to dsu_by_node[node]
    raw_clauses = {}
    # node -> set(children[node]), cached once instead of rebuilt per constraint
    node_children_sets = {}

    for var_set in constraints:
        lca_node = _lca(var_set, path_of)
        roots = _roots(var_set, lca_node, parent)

        if len(roots) < 2:
            continue

        node_children = node_children_sets.get(lca_node)
        if node_children is None:
            node_children = set(children.get(lca_node, []))
            node_children_sets[lca_node] = node_children

        if not roots.issubset(node_children):
            continue

        if lca_node not in dsu_by_node:
            dsu_by_node[lca_node] = {c: c for c in children[lca_node]}
            raw_clauses[lca_node] = []

        raw_clauses[lca_node].append(roots)

        dsu = dsu_by_node[lca_node]
        roots_it = iter(roots)
        first = next(roots_it)
        for other in roots_it:
            _dsu_union(dsu, first, other)

    clusters = {}
    for node, dsu in dsu_by_node.items():
        groups = {}
        for c in dsu:
            groups.setdefault(_dsu_find(dsu, c), set()).add(c)
        clusters[node] = list(groups.values())

    return clusters, raw_clauses


def _sort_by_size(items, sizes):
    return sorted(items, key=lambda x: sizes[x])


def _hyperedge_size(edge, sizes):
    return sum(sizes[e] for e in edge)


def _minspan_order(edge, raw_clauses, sizes):
    elements = _sort_by_size(edge, sizes)

    if len(elements) <= 1:
        return elements

    idx = {v: i + 1 for i, v in enumerate(elements)}

    pseudo_clauses = []
    for roots in raw_clauses:
        if roots <= edge:
            local = sorted({idx[v] for v in roots})
            if len(local) >= 2:
                pseudo_clauses.append(local)

    if not pseudo_clauses:
        return elements

    order = Force.run(pseudo_clauses, len(elements))

    return [elements[i - 1] for i in order]


def _precl_rec(node, children, clusters, raw_clauses, sizes, strategy, order):
    order.append(node)

    edges = clusters.get(node)

    if edges is None:
        next_nodes = _sort_by_size(children.get(node, []), sizes)
    else:
        edges = sorted(edges, key=lambda e: _hyperedge_size(e, sizes))
        next_nodes = []

        for edge in edges:
            if strategy == "minspan":
                next_nodes.extend(_minspan_order(edge, raw_clauses.get(node, []), sizes))
            else:
                next_nodes.extend(_sort_by_size(edge, sizes))

    for child in next_nodes:
        _precl_rec(child, children, clusters, raw_clauses, sizes, strategy, order)

    return order


def _order_from_hierarchy(hierarchy, strategy, nv):
    root, parent, children, constraints = hierarchy

    sizes = _subtree_sizes(root, children)
    path_of = _make_path_of(parent)

    clusters, raw_clauses = _build_clusters(parent, children, constraints, path_of)

    order = _precl_rec(root, children, clusters, raw_clauses, sizes, strategy, [])

    seen = set(order)
    order.extend(v for v in range(1, nv + 1) if v not in seen)

    return order


def _run_precl(cnf_args, strategy, optimize=True):
    _, clauses, nv = svo.args_triage(*cnf_args)

    hierarchy = _recover_hierarchy(clauses, nv, optimize=optimize)

    return _order_from_hierarchy(hierarchy, strategy, nv)


class PreCLSize(SVO):
    @classmethod
    def run(cls, *args, optimize=True, **kwargs):
        return _run_precl(args, "size", optimize=optimize)


class PreCLMinSpan(SVO):
    @classmethod
    def run(cls, *args, optimize=True, **kwargs):
        return _run_precl(args, "minspan", optimize=optimize)


class PreCLBest(SVO):
    """Runs both Pre-CL-Size and Pre-CL-MinSpan on the same recovered
    hierarchy and keeps whichever produces the smaller formula span --
    both are cheap enough (milliseconds) that trying both is worthwhile."""

    @classmethod
    def run(cls, *args, optimize=True, **kwargs):
        _, clauses, nv = svo.args_triage(*args)

        hierarchy = _recover_hierarchy(clauses, nv, optimize=optimize)

        best_order, best_span = None, None
        for strategy in ("size", "minspan"):
            order = _order_from_hierarchy(hierarchy, strategy, nv)
            span = svo.compute_span(clauses, order)

            if best_span is None or span < best_span:
                best_order, best_span = order, span

        return best_order


SVO.register_plugin(PreCLSize, "precl-size")
SVO.register_plugin(PreCLMinSpan, "precl-minspan")
SVO.register_plugin(PreCLBest, "precl-best")
