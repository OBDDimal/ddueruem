import re
import shutil
from ctypes import CDLL, POINTER, c_char_p, c_double, c_int, c_void_p
from os import makedirs, path
from tempfile import NamedTemporaryFile

import preprocessing
from climplicit import command
from formats import CNF
from preprocessing import PMC
from svo.heuristics import ForceXG, Mince

import config as CONFIG
from util.benchmarking import tic, toc
from util.cli import cli, formatting
from util.plugins import GitDependency, Install, Installable, ToolDependency
from util.runner import via_subprocess

from ..bdd import BDD

SO_LOCATION = path.join(CONFIG.TOOLS_DIR, "buddy", "libbdd.so")

URL_BUDDY = "https://github.com/obddimal/BuDDy"

# BuDDy's BDD type is a plain int handle into a single, process-global
# kernel (unlike CUDD's per-manager pointers), so all ctypes argtypes/restypes
# here are int-based and there is no per-instance manager struct to declare.


# BuDDy caps the *increase per resize* to 50000 nodes by default (aimed at
# 1990s memory budgets, see bdd_setmaxincrease's doc). Table doubling
# normally happens on resize, but past ~100k nodes this cap forces small,
# constant-size increments instead - i.e. an O(n) rehash every 50k nodes,
# which is ruinous for larger instances. Raise it well above what any
# realistic node table here will need.
MAX_NODE_INCREASE = 1 << 24

# bdd.py's controlled_dvo lets the compiled BDD grow up to this many nodes
# under manual DVO control before giving up and handing back to BuDDy's own
# automatic reordering (see the "limit <= 1 << 21" branch there). Unlike
# CUDD - which just preallocates its operator cache at a large fixed size
# (Cudd_Init's cacheSize=1<<22) up front - BuDDy's cache is a fixed size set
# once at bdd_init() and never grows on its own. A default cachesize of
# 1<<14 (16384) is tiny next to that, so instead default it to the same
# ceiling dvo_control operates under, avoiding cache-driven thrashing for
# the whole range dvo_control is meant to cover.
DVO_CONTROL_MAX_SIZE = 1 << 21


class BuDDy(BDD, Installable):

    # -----------------------------------------------------------------------------
    # CLI compilation (largely copy-pasted from CUDD's _compile - the DVO
    # heuristic names below ("win3c", "win4c", ...) are CUDD-specific and do
    # not exist in BuDDy's DVO enum; that mapping still needs to be fixed up)

    @classmethod
    @command(
        desc="CLI tool to build BDDs with BuDDy",
        descs={
            "best": 'Apply "ForceXG" strategy from Heß et al. (SPLC\'24)',
            "dvo": "Strategy for Dynamic Variable Ordering",
            "no_dvo_control": "Disable active DVO control from SPLC'24",
            "no_groups": "Do not exploit alternative groups / XORs of the CNF",
            "progress": "Show progress bar",
            "soft": "BDD compilation is interrupted at timeout with the partial BDD being stored",
            "save_varnames": "Export with variable names (if available)",
            "balanced": "Combine clauses using a balanced (divide-and-conquer) bracketing scheme instead of left-deep folding",
        },
        values={"dvo": lambda: BuDDy.available_dvo_heuristics()},
        ignores=["file_in", "file_out", "order"],
    )
    def _compile(
        cls,
        file_in,
        file_out=None,
        order=None,
        dvo="win3c",
        best=False,
        soft=False,
        no_dvo_control=False,
        no_groups=False,
        progress=False,
        save_varnames=False,
        balanced=False,
        **kwargs,
    ):

        varnames = None
        time_pre = None
        if best:
            tic()
            cnf = CNF(from_file=file_in)

            if save_varnames:
                varnames = cnf.variables_by_name

            constants = None

            if no_groups:
                cnf = cnf.expanded()

            if not (cnf.alternative_groups or cnf.xors):
                # plain input: simplify and recover alternative groups
                cnf, cores, deads = preprocessing.simplify_yield_backbone(cnf)
                constants = cores.union(deads)

                if not no_groups:
                    cnf = preprocessing.identify_alt_groups(cnf)

            n_groups = len(cnf.alternative_groups) + len(cnf.xors)

            if n_groups < 20:

                cnf = PMC.run(cnf)

                # Mince even with "bad" seed outperforms Force almost everytime
                order = Mince.run(cnf, seed = CONFIG.seed_or(42))
                limit = 1 << 17
                dvo = "win3c"

            else:
                order = ForceXG.run(
                    cnf,
                    constants=constants,
                    use_rank=True,
                )
                limit = 1 << 17
                dvo = "win3c"

            time_pre = toc()

            tic()
            # the balanced scheme has no equivalent of dvo_control's manual
            # reorder-threshold management, so instead of disabling DVO
            # outright, leave the library's own automatic reordering (dvo,
            # as constructed above) in charge over the live nodes for the
            # whole compile
            with BuDDy(order=order, dvo=dvo, dvo_limit=limit) as mgr:

                if balanced:
                    bdd = mgr.compile_balanced(
                        cnf,
                        progress=progress,
                        soft_timeout=soft if soft else 0,
                    )
                else:
                    bdd = mgr.compile_cnf(
                        cnf,
                        dvo_control=not no_dvo_control,
                        dco=no_dvo_control,
                        progress=progress,
                        soft_timeout=soft if soft else 0,
                    )

                meta = mgr.get_last_meta()

                size = mgr.size(bdd)
                time_kc = toc()

                time_export = None
                if file_out:
                    tic()
                    mgr.export_(
                        bdd,
                        file_out,
                        varnames=varnames,
                    )
                    time_export = toc()
        else:

            if order is None:
                cnf = CNF(from_file=file_in)
                order = cnf.get_order()

            if save_varnames:
                cnf = CNF(from_file=file_in)
                varnames = cnf.variables_by_name

            tic()
            with BuDDy(order=order, dvo=dvo) as mgr:
                cnf = CNF(from_file=file_in)

                if no_groups:
                    cnf = cnf.expanded()

                if balanced:
                    bdd = mgr.compile_balanced(
                        cnf,
                        progress=progress,
                        soft_timeout=soft if soft else 0,
                    )
                else:
                    bdd = mgr.compile_cnf(
                        cnf,
                        dvo_control=not no_dvo_control,
                        dco=no_dvo_control,
                        progress=progress,
                        soft_timeout=soft if soft else 0,
                    )

                meta = mgr.get_last_meta()

                size = mgr.size(bdd)
                time_kc = toc()

                time_export = None
                if file_out:
                    tic()
                    mgr.export_(
                        bdd,
                        file_out,
                        varnames=varnames,
                    )
                    time_export = toc()

        remaining_clauses_file = None
        if meta.get("interrupted"):
            remaining = meta.get("remaining_clauses") or []

            if remaining:
                cnf_remaining = CNF(from_clauses=remaining)
                cnf_remaining.nv = len(order)

                if varnames and not best:
                    cnf_remaining.comments = [
                        f"c {i} {name}" for i, name in enumerate(varnames, start=1)
                    ]

                tmp = NamedTemporaryFile(
                    delete=False, dir="/tmp", prefix="ddueruem-soft-", suffix=".dimacs"
                )
                tmp.close()
                cnf_remaining.to_file(tmp.name)
                remaining_clauses_file = tmp.name

            cli.warn(
                "BDD compilation was interrupted by soft timeout after",
                formatting.h(f"{soft}s"),
                "and",
                formatting.h(meta.get("clauses")),
                "of",
                formatting.h(meta.get("of_clauses")),
                "clauses",
            )

        return dict(
            size=size,
            time_pre=time_pre,
            time_kc=time_kc,
            time_export=time_export,
            interrupted=meta.get("interrupted", False),
            remaining_clauses_file=remaining_clauses_file,
        )

    @classmethod
    def format_dddmp(cls, file):
        """Converts export_'s raw bdd_fnsave dump (plus its appended trailer \
        lines) into a DDDMP file, in place.

        bdd_fnsave's format (see bddio.c:bdd_save/bdd_save_rec):
            line 1: "<n_nodes> <n_vars>" (or "0 0 <r>" for a constant BDD)
            line 2: n_vars ints, bddvar2level[var] for var in 0..n_vars-1
            next n_nodes lines: "<id> <var> <low> <high>", in child-before-
                parent (post-)order, referencing terminals directly as 0/1
            trailer (added by export_):
                n_vars ints - the original DIMACS (0-based) variable id for
                    each BuDDy variable index
                1 int - the actual root's raw BuDDy node id
        """
        with open(file) as fp:
            lines = fp.read().splitlines()

        header = [int(x) for x in lines[0].split()]

        if len(header) == 3:
            # constant BDD: "0 0 <r>"
            _, _, r = header
            root_id = 2 if r else 1
            n_vars = 0
            dddmp_nodes = []
            suppl_ids = []
            suppl_permids = []
        else:
            n_nodes, n_vars = header
            var2level = [int(x) for x in lines[1].split()]
            node_lines = [tuple(int(x) for x in line.split()) for line in lines[2 : 2 + n_nodes]]
            dimacs_ids = [int(x) for x in lines[2 + n_nodes].split()]
            raw_root = int(lines[2 + n_nodes + 1])

            # .ids/.permids list only the *support* variables - those that
            # actually appear as a node - not every declared variable (BuDDy
            # happily declares more than a formula ever uses); confirmed
            # against CUDD's own dddmp output, which does the same via
            # .nsuppvars. The DDDMP format requires .ids itself to be listed
            # in ascending (variable id) order - other readers enforce this
            # strictly (oxidd-cli rejects a file otherwise: "support
            # variables in .ids must be ascending") - so sort by id for
            # output, independently of the level-based ranking below.
            support_vars_set = {var for _, var, _, _ in node_lines}
            support_vars_by_id = sorted(support_vars_set, key=lambda v: dimacs_ids[v])
            suppl_ids = [dimacs_ids[v] for v in support_vars_by_id]
            suppl_permids = [var2level[v] for v in support_vars_by_id]

            # a node's dddmp "varid" is that variable's *rank* among support
            # variables only (dense, 0-based, ordered by level) - not its
            # absolute level in the full declared variable space, and not
            # its stable BuDDy index either. Confirmed against CUDD's own
            # dddmp output: with support variables at levels {4, 9, ..., 853}
            # (854 declared, only 649 ever used), node varids range densely
            # over 0..648, matching position-after-compaction, not the raw
            # (sparse) level - see ReadBDD.from_dddmp's `order = [x for x in
            # order if x != 0]` compaction step, which node varids must
            # already be pre-indexed for. This ranking is independent of the
            # .ids/.permids listing order above - ReadBDD.from_dddmp zips
            # (id, permid) pairs positionally and reindexes by level itself,
            # so it doesn't care what order they're listed in either way.
            support_vars_by_level = sorted(support_vars_set, key=lambda v: var2level[v])
            var_to_rank = {v: rank for rank, v in enumerate(support_vars_by_level)}

            # remap BuDDy's own node ids to dense sequential dddmp ids;
            # 1/2 are reserved for the False/True terminals
            id_map = {0: 1, 1: 2}
            dddmp_nodes = []

            for nid, var, low, high in node_lines:
                new_id = len(id_map) + 1
                id_map[nid] = new_id

                dddmp_nodes.append((new_id, var_to_rank[var], id_map[high], id_map[low]))

            root_id = id_map[raw_root]

        with open(file, "w") as fp:
            fp.write(".ver DDDMP-2.0\n")
            fp.write(".mode A\n")
            fp.write(".varinfo 1\n")
            fp.write(f".nnodes {len(dddmp_nodes) + 2}\n")
            fp.write(f".nvars {n_vars}\n")
            fp.write(f".nsuppvars {len(suppl_ids)}\n")
            fp.write(".ids " + " ".join(str(x) for x in suppl_ids) + "\n")
            fp.write(".permids " + " ".join(str(x) for x in suppl_permids) + "\n")
            fp.write(".nroots 1\n")
            fp.write(f".rootids {root_id}\n")
            fp.write(".nodes\n")
            fp.write("1 T 0 0 0\n")
            fp.write("2 T 1 0 0\n")

            for nid, level, high, low in dddmp_nodes:
                fp.write(f"{nid} {level} {level} {high} {low}\n")

            fp.write(".end\n")

    @classmethod
    def supports_structure(cls):
        return True

    @classmethod
    def supports_balanced_construction(cls):
        return True

    @classmethod
    def extract_meta(cls, call, file_out):
        """BuDDy is not run via via_subprocess, so returncode contains the actual meta data"""

        meta = call.returncode

        return dict(
            time_pre=meta.get("time_pre"),
            time_kc=meta.get("time_kc"),
            time_export=meta.get("time_export"),
            size=meta.get("size"),
            interrupted=meta.get("interrupted", False),
            remaining_clauses_file=meta.get("remaining_clauses_file"),
        )

    class DVO(BDD.DVO):
        """Reordering heuristics available in BuDDy (BDD_REORDER_* in bdd.h) - \
        named to line up with CUDD.DVO (WINxITE -> WINxC) for a uniform --dvo API"""

        OFF = 0
        WIN2 = 1
        WIN2C = 2
        SIFT = 3
        SIFTC = 4
        WIN3 = 5
        WIN3C = 6
        RANDOM = 7

        @classmethod
        def default(cls):
            return cls.WIN3C

    @classmethod
    def available_dvo_heuristics(cls):
        return sorted(iter(cls.DVO))

    @classmethod
    def bootstrap(cls):
        """Initialize the class with mappings of internal functions to the respective function in the shared library"""
        cls._buddy = CDLL(SO_LOCATION)

        cls._init = cls._buddy.bdd_init
        cls._init.argtypes = [c_int, c_int]
        cls._init.restype = c_int

        cls._done = cls._buddy.bdd_done
        cls._done.argtypes = []

        cls._isrunning = cls._buddy.bdd_isrunning
        cls._isrunning.restype = c_int

        # argtypes=[c_void_p] so we can just pass None (NULL) to fully
        # disable it - no Python callback, no printing, zero overhead
        cls._gbc_hook = cls._buddy.bdd_gbc_hook
        cls._gbc_hook.argtypes = [c_void_p]
        cls._gbc_hook.restype = c_void_p

        cls._setmaxincrease = cls._buddy.bdd_setmaxincrease
        cls._setmaxincrease.argtypes = [c_int]
        cls._setmaxincrease.restype = c_int

        cls._setcacheratio = cls._buddy.bdd_setcacheratio
        cls._setcacheratio.argtypes = [c_int]
        cls._setcacheratio.restype = c_int

        cls._setvarnum = cls._buddy.bdd_setvarnum
        cls._setvarnum.argtypes = [c_int]
        cls._setvarnum.restype = c_int

        cls._true = cls._buddy.bdd_true
        cls._true.restype = c_int

        cls._false = cls._buddy.bdd_false
        cls._false.restype = c_int

        cls._ithvar = cls._buddy.bdd_ithvar
        cls._ithvar.argtypes = [c_int]
        cls._ithvar.restype = c_int

        cls._nithvar = cls._buddy.bdd_nithvar
        cls._nithvar.argtypes = [c_int]
        cls._nithvar.restype = c_int

        cls._not = cls._buddy.bdd_not
        cls._not.argtypes = [c_int]
        cls._not.restype = c_int

        cls._and = cls._buddy.bdd_and
        cls._and.argtypes = [c_int, c_int]
        cls._and.restype = c_int

        cls._or = cls._buddy.bdd_or
        cls._or.argtypes = [c_int, c_int]
        cls._or.restype = c_int

        cls._xor = cls._buddy.bdd_xor
        cls._xor.argtypes = [c_int, c_int]
        cls._xor.restype = c_int

        cls._ite = cls._buddy.bdd_ite
        cls._ite.argtypes = [c_int, c_int, c_int]
        cls._ite.restype = c_int

        cls._addref = cls._buddy.bdd_addref
        cls._addref.argtypes = [c_int]
        cls._addref.restype = c_int

        cls._delref = cls._buddy.bdd_delref
        cls._delref.argtypes = [c_int]
        cls._delref.restype = c_int

        cls._var2level = cls._buddy.bdd_var2level
        cls._var2level.argtypes = [c_int]
        cls._var2level.restype = c_int

        cls._level2var = cls._buddy.bdd_level2var
        cls._level2var.argtypes = [c_int]
        cls._level2var.restype = c_int

        cls._setvarorder = cls._buddy.bdd_setvarorder
        cls._setvarorder.argtypes = [POINTER(c_int)]

        cls._reorder = cls._buddy.bdd_reorder
        cls._reorder.argtypes = [c_int]

        cls._autoreorder = cls._buddy.bdd_autoreorder
        cls._autoreorder.argtypes = [c_int]
        cls._autoreorder.restype = c_int

        cls._nodecount = cls._buddy.bdd_nodecount
        cls._nodecount.argtypes = [c_int]
        cls._nodecount.restype = c_int

        cls._getnodenum = cls._buddy.bdd_getnodenum
        cls._getnodenum.restype = c_int

        cls._satcount = cls._buddy.bdd_satcount
        cls._satcount.argtypes = [c_int]
        cls._satcount.restype = c_double

        cls._fnsave = cls._buddy.bdd_fnsave
        cls._fnsave.argtypes = [c_char_p, c_int]
        cls._fnsave.restype = c_int

    def __init__(self, dvo=None, order=None, nodesize=1 << 22, cachesize=DVO_CONTROL_MAX_SIZE, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self._isrunning():
            raise RuntimeError(
                "BuDDy uses a single global kernel and does not support "
                "multiple concurrent instances within one process"
            )

        self._init(nodesize, cachesize)
        self._nvars = 0

        # maps ddueruem's (0-based) variable id to BuDDy's internal variable
        # index (bdd_setvarnum only ever appends at the bottom of the current
        # order, and ddueruem varids need not be declared in index order)
        self._varmap = {}

        # avoid the default 50000-node-per-resize cap - see MAX_NODE_INCREASE
        self._setmaxincrease(MAX_NODE_INCREASE)

        # the fixed cachesize above already covers dvo_control's own range
        # (see DVO_CONTROL_MAX_SIZE), but dvo_control gives up and re-enables
        # BuDDy's automatic reordering once the BDD outgrows that - at which
        # point the node table can keep growing further still. A cache ratio
        # keeps the operator cache scaling with it from then on, instead of
        # staying frozen at its initial size for the rest of the compile.
        self._setcacheratio(4)

        # disable BuDDy's default GC hook, which prints straight to stdout
        self._gbc_hook(None)

        # establish the initial order before switching on autoreorder
        if order is not None:
            self.set_order(order)

        if dvo is None:
            self.dvo = self.DVO.default()
            self.disable_dvo()
        elif dvo == "off":
            # self.dvo must reflect OFF, not stay None (its value from
            # BDD.__init__) - controlled_dvo's "too big" branch reads it back
            # via self.dvo_selected/enable_dvo when handing control back to
            # the library, and DVO.get(None) blows up
            self.dvo = self.DVO.OFF
            self.disable_dvo()
        else:
            self.dvo = self.DVO.get(dvo)
            self.enable_dvo(self.dvo)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        self._done()

    def dvo_time(self):
        # BuDDy exposes no per-manager reordering-time query; the "dco" path
        # in bdd.py's compile_clauses (which uses this to detect when the
        # library did its own automatic reordering) simply stays inactive
        return None

    # -----------------------------------------------------------------------------

    def to_index(self, varid):
        return abs(varid) - 1

    def _ensure_var(self, varid):
        """Resolves ddueruem's (0-based) variable id to BuDDy's internal \
        index, allocating it (at the bottom of the current order) on first use"""
        index = self._varmap.get(varid)

        if index is None:
            index = self._nvars
            self._setvarnum(self._nvars + 1)
            self._varmap[varid] = index
            self._nvars += 1

        return index

    # -----------------------------------------------------------------------------
    # Constants and Primitives

    def zero(self):
        return self._false()

    def one(self):
        return self._true()

    def ithvar(self, varid):
        index = self._ensure_var(varid)
        out = self._ithvar(index)
        self.addref_(out)

        return out

    def nithvar(self, varid):
        index = self._ensure_var(varid)
        out = self._nithvar(index)
        self.addref_(out)

        return out

    # -----------------------------------------------------------------------------
    # Unary Operations

    def not_(self, obj, free_factors=True):
        out = self._not(obj)
        self.addref_(out)

        if free_factors:
            self.delref_(obj)

        return out

    # -----------------------------------------------------------------------------
    # Binary Operations

    def and_(self, lhs, rhs, free_factors=True):
        out = self._and(lhs, rhs)
        self.addref_(out)

        if free_factors:
            self.delref_(lhs)
            self.delref_(rhs)

        return out

    def or_(self, lhs, rhs, free_factors=True):
        out = self._or(lhs, rhs)
        self.addref_(out)

        if free_factors:
            self.delref_(lhs)
            self.delref_(rhs)

        return out

    def xor_(self, lhs, rhs, free_factors=True):
        out = self._xor(lhs, rhs)
        self.addref_(out)

        if free_factors:
            self.delref_(lhs)
            self.delref_(rhs)

        return out

    def intersect(self, lhs, rhs, free_factors=True):
        # BuDDy exposes no dedicated intersection primitive; conjunction is
        # the closest equivalent available
        return self.and_(lhs, rhs, free_factors)

    # -----------------------------------------------------------------------------
    # Meta Operations

    def ite(self, a, b, c, free_factors=True):
        out = self._ite(a, b, c)
        self.addref_(out)

        if free_factors:
            self.delref_(a)
            self.delref_(b)
            self.delref_(c)

        return out

    # -----------------------------------------------------------------------------
    # BuDDy Utilities

    def addref_(self, obj):
        # BuDDy signals errors via negative return codes, 0/1 are the valid
        # constants bddfalse/bddtrue - unlike CUDD's pointers, `obj` is
        # always "truthy" here, so we check sign instead
        if obj is not None and obj >= 0:
            self._addref(obj)

    def delref_(self, obj):
        if obj is not None and obj >= 0:
            self._delref(obj)

    # -----------------------------------------------------------------------------
    # Variable Ordering

    def get_order(self):
        index2varid = {index: varid for varid, index in self._varmap.items()}
        return [index2varid[self._level2var(level)] + 1 for level in range(self._nvars)]

    def set_order(self, order):
        # bdd_setvarorder used to be unusable here - a single call cost
        # O(bddvarnum^3) via mark_roots()/addDependencies() (fixed upstream,
        # see reorder.c) - so this used to sidestep it entirely by exploiting
        # that a freshly declared variable's initial level equals its
        # declaration sequence number, i.e. allocating variables in the
        # target order avoided ever needing to permute them. Now that
        # bdd_setvarorder is cheap again, declare-then-permute is simpler and
        # - unlike the birth-order trick - correct even if some of these
        # variables were already declared (in a different order) beforehand.
        order_min = min(order)
        varids = [x - order_min for x in order] if order_min > 0 else list(order)

        for varid in varids:
            self._ensure_var(varid)

        neworder = (c_int * len(varids))(*(self._varmap[varid] for varid in varids))
        self._setvarorder(neworder)

    def reorder(self, minsize, dvo=None):
        dvo = self.DVO.default() if dvo is None else self.DVO.get(dvo)

        # bdd_reorder(method) has no minsize gate of its own (unlike CUDD's
        # Cudd_ReduceHeap), so replicate it here: skip the reorder while the
        # table isn't big enough yet for it to be worth the cost - mirroring
        # Cudd_ReduceHeap's own "keys - dead < minsize" check, using BuDDy's
        # closest equivalent (total nodes still in use, incl. not-yet-
        # reclaimed dead ones)
        if self._getnodenum() < minsize:
            return

        return self._reorder(dvo)

    def enable_dvo(self, dvo):
        self.dvo = self.DVO.get(dvo)
        self._autoreorder(self.dvo)

    def disable_dvo(self):
        self._autoreorder(self.DVO.OFF)

    # -----------------------------------------------------------------------------
    # Queries

    def size(self, bdd):
        return self._nodecount(bdd)

    def has_model(self, bdd):
        return bdd != self._false()

    def count_models(self, bdd, variable_support=None):
        # BuDDy's bdd_satcount always relates to the total number of declared
        # variables; restricting to a smaller support is not exposed here
        return self._satcount(bdd)

    # -----------------------------------------------------------------------------
    # Import / Export

    def import_(self, file):
        pass

    def export_(self, root, filename, *args, **kwargs):
        # bdd_fnsave writes BuDDy's own format, which has no notion of the
        # original DIMACS variable identity (only its own internal indices,
        # which no longer match one-to-one since set_order started remapping
        # them - see _varmap). Append that mapping as a private trailer line
        # while the manager is still alive, so format_dddmp (called after
        # the manager has already closed) can convert to DDDMP correctly.
        self._fnsave(filename.encode("utf-8"), root)

        index2varid = {index: varid for varid, index in self._varmap.items()}
        dimacs_ids = [index2varid[i] for i in range(self._nvars)]

        with open(filename, "a") as fp:
            fp.write(" ".join(str(x) for x in dimacs_ids) + "\n")
            # the actual root, known here directly - format_dddmp has no
            # business inferring it from the node dump's structure
            fp.write(f"{root}\n")

        # export_ should hand back a file that's actually usable as DDDMP on
        # its own, not rely on callers to know to separately post-process it
        # (as BDD_Compiler.compile does)
        self.format_dddmp(filename)

    # -----------------------------------------------------------------------------
    # Installation

    @classmethod
    def build(cls):
        src_dir = path.join(CONFIG.CACHE_DIR, "buddy")
        so_path = path.join(src_dir, "src", ".libs", "libbdd.so")
        final_path = path.join(CONFIG.TOOLS_DIR, "buddy", "libbdd.so")

        via_subprocess("sh ./configure --enable-shared", cwd=src_dir)
        via_subprocess("make", cwd=src_dir)

        makedirs(path.dirname(final_path), exist_ok=True)
        shutil.copy2(so_path, final_path)

        BDD.register_plugin(BuDDy)

        return True

    @classmethod
    def check(cls):
        try:
            cls.bootstrap()
            return True
        except OSError:
            return False

    @classmethod
    def get_installable(cls):
        return Install(
            stub="buddy",
            full="BuDDy 2.4",
            dependencies=[
                ToolDependency("make"),
                GitDependency(target="buddy", url=URL_BUDDY),
            ],
            cls=cls,
        )


try:
    BuDDy.bootstrap()
    BDD.register_plugin(BuDDy)
except OSError:
    pass
