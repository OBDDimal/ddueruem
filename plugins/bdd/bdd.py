"""meta and template class for BDD wrappers"""

from contextlib import nullcontext
from tempfile import NamedTemporaryFile

from formats import CNF
from rich.progress import BarColumn, Progress, TextColumn, TimeElapsedColumn
from svo import svo

from util.cli import cli, formatting

from .api import BDD_API
from .read_bdd import ReadBDD


class _GroupProgress:
    """Context manager wrapping a transient rich progress bar, entering to a
    callable that advances it by one"""

    def __init__(self, description, total):
        self.description = description
        self.total = total
        self.progress = Progress(
            TextColumn("{task.description}"),
            BarColumn(),
            TextColumn("{task.percentage:>3.0f}%"),
            TimeElapsedColumn(),
            transient=True,
        )

    def __enter__(self):
        self.progress.__enter__()
        task = self.progress.add_task(self.description, total=self.total)

        return lambda: self.progress.advance(task)

    def __exit__(self, *exc):
        return self.progress.__exit__(*exc)


class BDD(BDD_API):
    """Meta Class and Template Class to interface with BDD
    libraries wrapped by ddueruem.
    """

    # -------------------------------------------------------------------------------------------- #

    def __init__(self, dvo_limit=1 << 17, dvo_min_factor=1):

        self.dvo_selected = None
        self.dvo = None
        self.initial_dvo_limit = dvo_limit
        self.dvo_min_factor = dvo_min_factor
        self.dvo_limit = None
        self.dvo_limit_min = None

        self.cached_size = 0
        self.sifted_once = False

        self.last_meta = None

    def __new__(cls, *args, from_file=None, lib=None, **kwargs):
        """
        Constructor that triages :lib:

        :type lib: None or str or BDD
        """

        # forward, if just called via super().__new__(cls)
        if cls != BDD:
            return super().__new__(cls)

        if from_file:
            return cls.from_file(from_file)

        if lib is None:
            lib = cls.get_default()

            if lib is None:
                raise ValueError("No BDD library specified and no default library set.")

        if isinstance(lib, str):
            lib = cls.get_plugin(lib)

            if lib is None:
                raise ValueError(f"BDD library {lib} not available.")

        if not issubclass(lib, BDD):
            raise TypeError(f"{lib} must inherit from BDD")

        return lib(*args, **kwargs)

    @classmethod
    def from_file(cls, filename):
        """Parse a stored BDD"""
        return ReadBDD(from_file=filename)

    def get_last_meta(self):
        """Returns the meta information of the most recently compiled BDD"""
        return self.last_meta

    # -----------------------------------------------------------------------------
    # Compile Strategies

    def compile_file(self, file_in, *args, **kwargs):
        return self.compile_cnf(CNF(from_file=file_in), *args, **kwargs)

    def compile_cnf(self, cnf, *args, **kwargs):
        """Compiles a BDD from CNF, exploiting its known alternative groups and
        xors (see compile_structured)"""
        return self.compile_structured(cnf, *args, **kwargs)

    def compile_file_balanced(self, file_in, *args, **kwargs):
        return self.compile_balanced(CNF(from_file=file_in), *args, **kwargs)

    def compile_balanced(self, cnf, *args, **kwargs):
        """Compiles a BDD from CNF, combining clauses in a balanced \
        (divide-and-conquer) bracketing scheme instead of compile_clauses' \
        left-deep folding, i.e. as a balanced tree ((C0 ^ C1) ^ (C2 ^ C3)) \
        rather than (((C0 ^ C1) ^ C2) ^ C3)"""
        return self.compile_structured(cnf, *args, balanced=True, **kwargs)

    def compile_structured(
        self,
        cnf,
        dco=False,
        dvo_control=False,
        balanced=False,
        progress=False,
        **kwargs,
    ):
        """compiles a BDD from a CNF in the chain alternative groups -> xors \
        -> remaining clauses, each step building on the BDD of the previous.

        Alternative groups and xors are always folded in the same (left-deep)
        way; only the *remaining* plain clauses are handed to either
        compile_clauses or, if balanced, compile_clauses_balanced -
        dvo_control/dco only apply to the former, since the latter manages
        neither (see compile_clauses_balanced)."""

        bdd = self.compile_alt_groups(cnf.alternative_groups, progress=progress)
        bdd = self.compile_xors(cnf.xors, bdd=bdd, progress=progress)

        if balanced:
            return self.compile_clauses_balanced(
                cnf.clauses, bdd=bdd, progress=progress, **kwargs
            )

        return self.compile_clauses(
            cnf.clauses,
            dco=dco,
            dvo_control=dvo_control,
            bdd=bdd,
            progress=progress,
            **kwargs,
        )

    def compile_clauses_balanced(
        self,
        clauses,
        bdd=None,
        progress=False,
        soft_timeout=0,
        sort_clauses=True,
    ):
        """compiles a BDD from a list of clauses, conjoining them as a \
        balanced binary tree rather than compile_clauses' left-deep fold.

        Splitting clauses into similarly-sized halves and conjoining the
        halves' BDDs keeps intermediate BDDs from all growing off a single
        accumulator, which can reduce peak BDD size compared to left-deep
        construction (see Dubslaff et al., JSS'26) - but only if adjacent
        clauses in the split sequence actually share variables, i.e. are
        close under the current variable order. Splitting the raw input
        order in half would pair up clauses with no relation to each other,
        forcing early merges of large, unrelated BDDs - the exact blow-up
        the scheme is meant to avoid. So, unlike compile_clauses (which sorts
        by ascending span under dco/dvo_control - appropriate there, since
        it only affects the order clauses are folded into one accumulator),
        this sorts by each clause's *position* (its variables' average index
        under the manager's current order): splitting a position-sorted
        sequence in half gives two halves that each cover a contiguous,
        largely non-overlapping range of the variable space, roughly
        balancing what each half's BDD has to represent. Sorting by span
        instead would front-load small-span ("easy") clauses and back-load
        large-span ("hard", wide-reaching) ones - splitting *that* in half
        dumps nearly all the hard clauses into a single branch, producing
        wildly lopsided branch sizes instead of a balanced tree.

        Unlike compile_clauses' dvo_control/dco, there is no reordering of
        not-yet-built clauses here - leaf clauses are trivially fast to
        compile individually and the tree's shape (which clauses ultimately
        get merged with which) is already fixed by the initial sort, so
        re-sorting the remaining ones wouldn't change what actually gets
        merged. The library's own automatic DVO (as set on the manager) is
        simply left in charge over the live nodes for the whole compile."""

        if sort_clauses:
            order = self.get_order()
            var2index = {var: i for i, var in enumerate(order)}

            def _avg_pos(clause):
                idxs = [var2index[abs(lit)] for lit in clause]
                return sum(idxs) / len(idxs)

            clauses = [
                sorted(clause, key=lambda lit: -var2index[abs(lit)])
                for clause in sorted(clauses, key=_avg_pos)
            ]

        if soft_timeout > 0:
            self.set_timeout(soft_timeout * 1000)

        n = len(clauses)

        # position-sorting alone only makes bad cuts *less likely*, not
        # impossible: two ranges that look separable by position can still
        # share enough variables that conjoining them blows up (verified:
        # 21k- and 5k-node BDDs merging into 4.2M+ nodes on a real feature
        # model). Instead of always splitting a range at its exact midpoint,
        # search a window around it for the split point that minimizes the
        # number of variables shared between the two halves (a cheap,
        # range-local approximation of the paper's ecs-balanced hypergraph
        # mincut, computed by a single sweep with a running variable-
        # frequency count rather than a full hypergraph partitioner). The
        # window is deliberately narrow (here: the closer half of the range
        # around the midpoint) - letting the search roam further chases the
        # global minimum cut, which is usually a near-empty sliver (cutting
        # off one or two nearly-isolated clauses) and degenerates into
        # left-deep's own worst case, an unbounded chain, instead of a tree.
        _splits = {}

        def _best_split(lo, hi):
            key = (lo, hi)
            cached = _splits.get(key)
            if cached is not None:
                return cached

            width = hi - lo
            mid = (lo + hi) // 2
            half_window = max(1, width // 6)
            lo_bound = max(lo + 1, mid - half_window)
            hi_bound = min(hi - 1, mid + half_window)

            if lo_bound >= hi_bound:
                _splits[key] = mid
                return mid

            right_count = {}
            for p in range(lo, hi):
                for lit in clauses[p]:
                    v = abs(lit)
                    right_count[v] = right_count.get(v, 0) + 1

            left_count = {}
            shared = 0
            best_split = mid
            best_cut = None

            for p in range(lo, hi - 1):
                for lit in clauses[p]:
                    v = abs(lit)
                    r = right_count[v]
                    l = left_count.get(v, 0)
                    was_shared = l > 0 and r > 0
                    right_count[v] = r - 1
                    left_count[v] = l + 1
                    now_shared = (r - 1) > 0
                    if now_shared and not was_shared:
                        shared += 1
                    elif was_shared and not now_shared:
                        shared -= 1

                split = p + 1
                if lo_bound <= split <= hi_bound and (
                    best_cut is None
                    or shared < best_cut
                    or (shared == best_cut and abs(split - mid) < abs(best_split - mid))
                ):
                    best_cut = shared
                    best_split = split

            _splits[key] = best_split
            return best_split

        with (
            Progress(
                TextColumn("{task.description}"),
                BarColumn(),
                TextColumn("{task.percentage:>3.0f}%"),
                TimeElapsedColumn(),
                transient=True,
            )
            if progress
            else nullcontext()
        ) as _prog:

            # every call to compile_range - leaf or merge - is one node of
            # the recursion tree; precompute, per depth (0 = root), how many
            # such nodes exist there and how much progress-bar credit they
            # carry, so the live report below can say "level x/y" and "node
            # a/b at this level" instead of a single flat counter. Credit is
            # weighted by range size (hi - lo) for merges, 1 for leaves:
            # apply cost grows with operand size, so the handful of merges
            # near the root dominate runtime while being a tiny fraction of
            # the *count* of nodes - crediting them by range size keeps the
            # bar from parking at ~100% while the priciest merges are still
            # running
            level_totals = {}
            total_credit = 0

            def _plan(lo, hi, depth):
                nonlocal total_credit
                level_totals[depth] = level_totals.get(depth, 0) + 1
                if hi - lo == 1:
                    total_credit += 1
                    return
                mid = _best_split(lo, hi)
                _plan(lo, mid, depth + 1)
                _plan(mid, hi, depth + 1)
                total_credit += hi - lo

            if progress and n > 0:
                _plan(0, n, 0)
                max_depth = max(level_totals)
                _task = _prog.add_task("Compiling Clauses (balanced)", total=total_credit)
            elif progress:
                max_depth = 0
                _task = _prog.add_task("Compiling Clauses (balanced)", total=0)

            interrupted = False
            remaining_clauses = []
            level_done = {}
            level_min = {}
            level_max = {}
            peak_size = 0

            def report(depth, sz):
                nonlocal peak_size
                peak_size = max(peak_size, sz)
                level_done[depth] = level_done.get(depth, 0) + 1
                level_min[depth] = min(level_min.get(depth, sz), sz)
                level_max[depth] = max(level_max.get(depth, sz), sz)
                _prog.update(
                    _task,
                    description=(
                        f"Compiling Clauses (balanced): level {depth} / {max_depth} "
                        f"| node {level_done[depth]} / {level_totals[depth]} "
                        f"| size min: {level_min[depth]} max: {level_max[depth]} "
                        f"| peak: {peak_size} | dvo: {self.dvo}"
                    ),
                )

            def compile_clause(clause, depth):
                nonlocal interrupted

                agg = None
                for lit in clause:
                    lit_id = self.to_index(lit)
                    tmp = self.ithvar(lit_id) if lit > 0 else self.nithvar(lit_id)

                    if self.timed_out_(tmp):
                        interrupted = True
                        return None

                    agg = self.or_(agg, tmp) if agg is not None else tmp

                    if self.timed_out_(agg):
                        interrupted = True
                        return None

                if progress:
                    report(depth, self.size(agg))
                    _prog.advance(_task)

                return agg

            def compile_range(lo, hi, depth=0):
                """compiles clauses[lo:hi] into a single BDD, splitting the \
                range in half and recursing rather than folding left-to-right"""

                nonlocal interrupted

                if interrupted:
                    remaining_clauses.extend(clauses[lo:hi])
                    return None

                if hi - lo == 1:
                    sub = compile_clause(clauses[lo], depth)
                    if sub is None:
                        remaining_clauses.append(clauses[lo])
                    return sub

                mid = _best_split(lo, hi)
                left = compile_range(lo, mid, depth + 1)
                right = compile_range(mid, hi, depth + 1)

                # a timed-out half is dropped rather than propagated, so the
                # surviving half is still returned as a (relaxed) partial
                # result, mirroring compile_clauses keeping its last
                # successfully conjoined accumulator on timeout
                if left is None:
                    return right
                if right is None:
                    return left

                out = self.and_(left, right)

                if self.timed_out_(out):
                    interrupted = True
                    remaining_clauses.extend(clauses[lo:hi])
                    return None

                if progress:
                    report(depth, self.size(out))
                    _prog.advance(_task, advance=hi - lo)

                return out

            result = compile_range(0, n) if n > 0 else None

            if bdd is not None:
                result = self.and_(bdd, result) if result is not None else bdd

            if interrupted:
                self.unset_timeout()

            if progress:
                cli.say(formatting.check(), "compiled clauses (balanced)")

            self.last_meta = dict(
                interrupted=interrupted,
                clauses=n - len(remaining_clauses),
                of_clauses=n,
            )

            if interrupted:
                self.last_meta["remaining_clauses"] = remaining_clauses

            return result

    def dvo_is_off(self):
        """Whether DVO was explicitly set to off, e.g. by --dvo=off"""
        return self.dvo is not None and self.dvo == self.DVO.get("off")

    def compile_clauses(
        self,
        clauses,
        dco=False,
        dvo_control=False,
        bdd=None,
        progress=False,
        roots=None,
        intermediate_exports=0,
        intermediate_export_kwargs=None,
        soft_timeout=0,
    ):
        """compiles a BDD from a list of clauses"""

        if soft_timeout > 0:
            self.set_timeout(soft_timeout * 1000)

        if intermediate_export_kwargs is None:
            intermediate_export_kwargs = {}

        with (
            Progress(
                TextColumn("{task.description}"),
                BarColumn(),
                TextColumn("{task.percentage:>3.0f}%"),
                TimeElapsedColumn(),
                transient=True,
            )
            if progress
            else nullcontext()
        ) as _prog:

            # DVO is off (e.g. --dvo=off): nothing to control or to follow,
            # the clauses are only ordered once, by span
            dvo_off = self.dvo_is_off()

            if dvo_off:
                dco = dvo_control = False

            if dco or dvo_control or dvo_off:
                order = self.get_order()
                clauses = self.reorder_clauses(
                    order, clauses, i=None, sort_clauses=True
                )

            if dvo_control:
                self.dvo_selected = self.dvo
                self.dvo = self.DVO.get("off")
                self.disable_dvo()
                self.dvo_limit = self.initial_dvo_limit
                self.dvo_limit_min = self.initial_dvo_limit // self.dvo_min_factor

            dvo_time_last = 0

            n = len(clauses)

            if progress:
                _task = _prog.add_task("Compiling Clauses", total=n)

            interrupted = False
            last_bdd = None
            for i in range(n):
                clause = clauses[i]
                agg = None

                for lit in clause:
                    lit_id = self.to_index(lit)

                    if lit > 0:
                        tmp = self.ithvar(lit_id)
                    else:
                        tmp = self.nithvar(lit_id)

                    if self.timed_out_(tmp):
                        interrupted = True
                        break

                    if agg is not None:
                        agg = self.or_(agg, tmp)
                    else:
                        agg = tmp

                    if self.timed_out_(agg):
                        interrupted = True
                        break

                if interrupted:
                    break

                if bdd is not None:
                    bdd = self.and_(bdd, agg)
                else:
                    bdd = agg

                if self.timed_out_(bdd):
                    interrupted = True
                    break
                else:
                    last_bdd = bdd

                if progress:
                    if not dvo_control:
                        _prog.update(
                            _task,
                            description=f"Compiling Clauses: {f'{i}'.rjust(len(str(n)))} / {n}",
                        )
                    _prog.advance(_task)

                if intermediate_exports > 0 and i % intermediate_exports == 0:

                    file_out = intermediate_export_kwargs.get("file_out_template")
                    file_out = (
                        file_out.format(i)
                        if file_out
                        else NamedTemporaryFile(suffix=f"-{i}.dddmp").name
                    )

                    if progress:
                        _prog.console.print("Exported intermediate BDD:", file_out)

                    self.export_(
                        bdd,
                        file_out,
                        complement_edges=intermediate_export_kwargs.get(
                            "complement_edges", False
                        ),
                        varnames=intermediate_export_kwargs.get("varnames"),
                    )

                if i == n - 1:
                    continue

                if dvo_control:
                    clauses, dvo_control = self.controlled_dvo(
                        bdd,
                        clauses,
                        i,
                        roots,
                        progress=(_prog, _task) if progress else None,
                    )
                    # controlled_dvo already re-enabled the library's own
                    # automatic DVO before giving up (see its "too big"
                    # branch) - nothing left to do here but stop intervening
                elif dco:
                    t = self.dvo_time()
                    if t is not None:
                        if t > dvo_time_last:
                            dvo_time_last = t
                            clauses = self.reorder_clauses(self.get_order(), clauses, i)

            meta = dict(interrupted=interrupted, clauses=i if interrupted else n, of_clauses=n)

            if interrupted:
                meta["remaining_clauses"] = clauses[i:]

            if interrupted and last_bdd is not None:
                self.unset_timeout()
                bdd = last_bdd

            if progress:
                cli.say(formatting.check(), "compiled clauses")

            self.last_meta = meta

            return bdd

    def _var2index(self):
        """Position of each variable in the manager's order (a variable's own
        id if the manager was created without one)"""
        var2index = {var: i for i, var in enumerate(self.get_order())}

        return lambda var: var2index.get(abs(var), abs(var))

    @staticmethod
    def _progress_bar(progress, description, total):
        """Progress bar as in compile_clauses, yielding a callable that
        advances it by one (a no-op if progress is off)"""

        if not progress or total == 0:
            return nullcontext(lambda: None)

        return _GroupProgress(description, total)

    def compile_alt_groups(self, alternative_groups, bdd=None, progress=False):
        """compiles (and conjoins onto bdd, if given) the BDD of alternative \
        groups, i.e. for each group that at most one of its variables is true.

        Returns bdd unchanged if there are no groups."""

        var2index = self._var2index()

        with self._progress_bar(
            progress, "Compiling Alternative Groups", len(alternative_groups)
        ) as advance:
            for group in sorted(alternative_groups, key=len):
                bdd = self._fold_alt_group(group, var2index, bdd)
                advance()

        if progress and alternative_groups:
            cli.say(formatting.check(), "compiled alternative groups")

        return bdd

    def _fold_alt_group(self, group, var2index, bdd):
        """conjoins onto bdd that at most one variable of group is true"""

        group = sorted(group, key=lambda x: -var2index(x))
        sel = None
        unsel = None

        for u in group:
            v = self.to_index(u)
            if sel is None or unsel is None:
                sel = self.nithvar(v)
                unsel = self.ithvar(v)
                continue

            sel_old = sel
            unsel_old = unsel
            sel = self.ite(self.ithvar(v), self.zero(), sel_old, False)
            unsel = self.ite(self.ithvar(v), sel_old, unsel_old)

        agg = self.or_(sel, unsel)

        if bdd is None:
            return agg

        return self.and_(bdd, agg)

    def compile_xors(self, xors, bdd=None, progress=False):
        """compiles (and conjoins onto bdd, if given) the BDD of xors, i.e. \
        for each xor that the XOR of its literals is true.

        Returns bdd unchanged if there are no xors."""

        var2index = self._var2index()

        with self._progress_bar(progress, "Compiling XORs", len(xors)) as advance:
            for xor in sorted(xors, key=len):

                # fold bottom-up, so every xor_ only ever adds a level on top
                lits = sorted(xor, key=lambda x: -var2index(x))

                agg = None
                for lit in lits:
                    v = self.to_index(abs(lit))
                    node = self.ithvar(v) if lit > 0 else self.nithvar(v)

                    agg = node if agg is None else self.xor_(agg, node)

                if bdd is None:
                    bdd = agg
                else:
                    bdd = self.and_(bdd, agg)

                advance()

        if progress and xors:
            cli.say(formatting.check(), "compiled XORs")

        return bdd

    def timed_out_(self, result):
        """Whether an operation was cut off by the soft timeout, which leaves
        no result behind. Libraries without one override this."""
        return not bool(result)

    def controlled_dvo(self, bdd, clauses, i, roots, progress=None):
        """Overrides the DVO trigger mechanic of the library"""

        dvo_control = True
        limit = self.dvo_limit

        old_size = int(self.size(bdd))

        if old_size > limit:

            if self.dvo_selected == self.dvo.OFF:
                # the user asked for no DVO at all (self.dvo_selected is the
                # heuristic captured before compile_clauses forced self.dvo
                # to OFF to take manual control - see its dvo_control setup);
                # there is no heuristic to reorder with or hand control back
                # to, so stop managing this rather than calling reorder()/
                # enable_dvo() with OFF, which is not a real reorder method
                # and previously segfaulted CUDD's Cudd_ReduceHeap
                return clauses, False

            if progress:
                _prog, _task = progress
                _prog.update(
                    _task,
                    description=f'{f"{i + 1}".rjust(len(str(len(clauses))))} / {len(clauses)} | {old_size} | {limit} | {self.dvo}',
                )

            if self.dvo == self.dvo.OFF:
                self.dvo = self.dvo.get(self.dvo_selected)

            if limit <= 1 << 20:  # ~1M
                self.reorder(minsize=limit // 4, dvo=self.dvo)
            elif limit <= 1 << 21:  # ~2M
                self.reorder(minsize=limit, dvo=self.dvo)
            else:
                # too big for us to keep managing by hand - hand control
                # back to the library's own automatic reordering, using the
                # DVO heuristic that was selected for this compile, and stop
                # intervening (see compile_clauses's dvo_control handling)
                dvo_control = False
                self.enable_dvo(self.dvo_selected)
                return clauses, dvo_control

            new_size = int(self.size(bdd))

            if new_size < limit // 4:
                limit = max(limit // 2, self.dvo_limit_min)
            elif new_size < limit:
                pass
            else:
                limit *= 2

            self.dvo_limit = limit

            new_order = self.get_order()

            if new_size < old_size:
                clauses = self.reorder_clauses(
                    new_order, clauses, i, sort_clauses=False
                )

        elif progress:
            _prog, _task = progress
            _prog.update(
                _task,
                description=f'{f"{i + 1}".rjust(len(str(len(clauses))))} / {len(clauses)} | {old_size} | {limit} | {self.dvo}\n',
            )

        return clauses, dvo_control

    def reorder_clauses(self, order, clauses, i=None, sort_clauses=False):
        """reorders the list of clauses to suit the current variable order"""

        if i is None:
            nclauses = svo.span_order_clauses(clauses, order, sort_clauses)
            i = -1
        else:
            nclauses = svo.span_order_clauses(clauses[i + 1 :], order, sort_clauses)

        for j, _ in enumerate(nclauses):
            clauses[i + 1 + j] = nclauses[j]

        return clauses
