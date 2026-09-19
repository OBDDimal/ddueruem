import glob
import sys
from os import path

import config as CONFIG

from ..bdd import BDD

STUB = "oxidd-py"

DVO_UNSUPPORTED = "OxiDD's python bindings do not support dynamic variable ordering"


class OxiDD(BDD):

    @classmethod
    def bootstrap(cls):
        """Make the oxidd python bindings importable from their isolated venv \
        and cache references to the classes we use"""

        venv_dir = path.join(CONFIG.CACHE_DIR, STUB, ".venv")
        site_packages = glob.glob(path.join(venv_dir, "lib", "python3.*", "site-packages"))

        if not site_packages:
            raise ImportError(f"No {STUB} venv found at {venv_dir}")

        if site_packages[0] not in sys.path:
            sys.path.insert(0, site_packages[0])

        import oxidd.bdd as oxidd_bdd
        import oxidd.util as oxidd_util

        cls._BDDManager = oxidd_bdd.BDDManager
        cls._DDDMPFile = oxidd_util.DDDMPFile

    def __init__(
        self,
        dvo=None,
        order=None,
        inner_node_capacity=1 << 22,
        apply_cache_capacity=1 << 18,
        threads=1,
        *args,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)

        if dvo is not None and dvo != "off":
            raise NotImplementedError(DVO_UNSUPPORTED)

        # tracked so import_bdds can tell whether this manager is already
        # big enough for a given file, or needs to be rebuilt larger - see
        # its own comment for why that's necessary
        self._inner_node_capacity = inner_node_capacity
        self._apply_cache_capacity = apply_cache_capacity
        self._threads = threads

        self.mgr = self._BDDManager(inner_node_capacity, apply_cache_capacity, threads)

        if order is not None:
            self.set_order(order)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        pass

    # -----------------------------------------------------------------------------

    def to_index(self, varid):
        return abs(varid) - 1

    # -----------------------------------------------------------------------------
    # Constants and Primitives

    def zero(self):
        return self.mgr.false()

    def one(self):
        return self.mgr.true()

    def _ensure_var(self, varid):
        # unlike CUDD, oxidd does not auto-create variables on first use
        if varid >= self.mgr.num_vars():
            self.mgr.add_vars(varid + 1 - self.mgr.num_vars())

    def ithvar(self, varid):
        self._ensure_var(varid)
        return self.mgr.var(varid)

    def nithvar(self, varid):
        self._ensure_var(varid)
        return self.mgr.not_var(varid)

    # -----------------------------------------------------------------------------
    # Unary Operations

    def not_(self, obj, free_factors=True):
        return ~obj

    # -----------------------------------------------------------------------------
    # Binary Operations

    def and_(self, lhs, rhs, free_factors=True):
        return lhs & rhs

    def or_(self, lhs, rhs, free_factors=True):
        return lhs | rhs

    def xor_(self, lhs, rhs, free_factors=True):
        return lhs ^ rhs

    def intersect(self, lhs, rhs, free_factors=True):
        # oxidd's bindings expose no dedicated intersection primitive;
        # conjunction is the closest equivalent available
        return lhs & rhs

    # -----------------------------------------------------------------------------
    # Meta Operations

    def ite(self, a, b, c, free_factors=True):
        return a.ite(b, c)

    # -----------------------------------------------------------------------------
    # Variable Ordering

    def get_order(self):
        return [self.mgr.level_to_var(level) + 1 for level in range(self.mgr.num_vars())]

    def set_order(self, order):
        n = len(order)

        if self.mgr.num_vars() < n:
            self.mgr.add_vars(n - self.mgr.num_vars())

        order_min = min(order)
        if order_min > 0:
            order = [x - order_min for x in order]

        self.mgr.set_var_order(order)

    def reorder(self, minsize, dvo=None):
        raise NotImplementedError(DVO_UNSUPPORTED)

    def enable_dvo(self, dvo):
        raise NotImplementedError(DVO_UNSUPPORTED)

    def disable_dvo(self):
        raise NotImplementedError(DVO_UNSUPPORTED)

    def available_dvo_heuristics(self):
        raise NotImplementedError(DVO_UNSUPPORTED)

    # -----------------------------------------------------------------------------
    # Queries

    def size(self, bdd):
        return bdd.node_count()

    def has_model(self, bdd):
        return bdd.satisfiable()

    def count_models(self, bdd, variable_support=None):
        if variable_support is None:
            variable_support = self.mgr.num_vars()

        return bdd.sat_count_float(variable_support)

    # -----------------------------------------------------------------------------
    # Import / Export

    def import_(self, file, *args, **kwargs):
        return self.import_bdds(file, *args, **kwargs)[0]

    def import_bdds(self, file, support_vars=None):
        with self._DDDMPFile(file) as f:
            # OxiDD's node/apply-cache capacity is fixed at manager
            # construction, not grown on demand - exceeding it raises
            # DDMemoryError outright (confirmed empirically; there is no
            # resize/grow entry point in the bindings). A manager sized for
            # everyday interactive use is nowhere near enough for an
            # arbitrarily large dumped BDD, so don't just default to a
            # large capacity up front either - that wastes real memory
            # (~80MB at rest for a 1<<26 manager vs ~5MB at this class's
            # normal default) for every *other* manager that never needs
            # it. The file's own header already says exactly how big this
            # one needs to be, so only rebuild the manager, right-sized,
            # when the current one actually falls short.
            if f.num_nodes > self._inner_node_capacity:
                self._inner_node_capacity = f.num_nodes
                self.mgr = self._BDDManager(
                    self._inner_node_capacity, self._apply_cache_capacity, self._threads
                )

            # the manager needs at least as many variables declared as the
            # file's support before import_dddmp can place nodes on them -
            # it doesn't grow the variable count itself (unlike ithvar/
            # nithvar's lazy _ensure_var elsewhere in this class)
            if self.mgr.num_vars() < f.num_vars:
                self.mgr.add_vars(f.num_vars - self.mgr.num_vars())

            if support_vars is None:
                support_vars = f.support_var_order

            # import_dddmp requires support_vars sorted by each variable's
            # *current* level in this manager - freshly added variables
            # start out in natural (creation) order, essentially never
            # already matching the file's actual order, so that order has
            # to be established explicitly first
            self.mgr.set_var_order(support_vars)

            return self.mgr.import_dddmp(f, support_vars)

    def export_(self, root, *args, **kwargs):
        return self.export_bdds([root], *args, **kwargs)

    def export_bdds(self, roots, filename, varnames=None, complement_edges=False):

        if complement_edges:
            raise NotImplementedError(
                "Complement-edge export requires OxiDD's BCDD manager, not wired up here"
            )

        if varnames:
            self.mgr.export_dddmp_with_names(filename, list(zip(roots, varnames)))
        else:
            self.mgr.export_dddmp(filename, roots)

    # -----------------------------------------------------------------------------
    # Installation

    @classmethod
    def check(cls):
        """Checks whether the oxidd python bindings are installed - installation \
        itself is handled by the CLI-facing compilers.OxiDDPy plugin"""
        try:
            cls.bootstrap()
            return True
        except (ImportError, IndexError, FileNotFoundError):
            return False


try:
    OxiDD.bootstrap()
    BDD.register_plugin(OxiDD)
except (ImportError, IndexError, FileNotFoundError):
    pass
