from abc import ABC, abstractmethod
from os import remove
from tempfile import NamedTemporaryFile

import config as CONFIG
import preprocessing
from climplicit import command, tool
from formats import CNF, ensure_CNF2File
from svo import SVO
from svo.svo import compute_span

from util.benchmarking import tic, toc
from util.cli import cli, formatting
from util.plugins import Extendable
from util.result import BDDResult
from util.runner import with_timeout

import random


def _validate_pre(value):
    steps = value.replace(",", " ").split()
    bad = [step for step in steps if step not in preprocessing.PRE_ALIASES]

    if bad:
        return False, (
            f"unknown --pre step(s): {', '.join(bad)}; "
            f"choose from: {', '.join(preprocessing.PRE_ALIASES)}"
        )

    try:
        preprocessing.check_pre_steps(steps)
    except ValueError as e:
        return False, str(e)

    return True, None


def _collapse_bare_tokens(argv, flag):
    """climplicit has no nargs="+" for optional flags, so `--pre bb atomic pmc`
    would otherwise parse as --pre=bb followed by two stray positionals. Comma-
    join any bare (non "-"-prefixed) tokens following *flag* into one token before
    climplicit ever sees argv, so both `--pre bb atomic pmc` and `--pre
    bb,atomic,pmc` work identically."""

    argv = list(argv)
    result = []
    i = 0

    while i < len(argv):
        arg = argv[i]
        result.append(arg)
        i += 1

        if arg == flag:
            values = []
            while i < len(argv) and not argv[i].startswith("-"):
                values.append(argv[i])
                i += 1
            if values:
                result.append(",".join(values))

    return result


@tool("bdd", desc="CLI tool to build BDDs")
class BDD_Compiler(ABC, Extendable):

    @classmethod
    @command(
        desc="""
        Compile BDDs from DIMACS CNF.

        See `bdd compiler --help` for compiler-specific options and limitations, e.g.:
        `bdd cudd --help`
        """,
        shorts={"file_out": "o", "verbose": "v", "quiet": "q"},
        pseudos={"file_out": "out"},
        values={
            "compiler": lambda: BDD_Compiler.get_plugin_stubs(),
            "svo": lambda: SVO.get_plugin_stubs(),
        },
        validators={"pre": _validate_pre},
        metavars={"pre": " | ".join(preprocessing.PRE_ALIASES)},
        descs={
            "file_in": "Path to input CNF in DIMACS format",
            "file_out": "Path for exporting the BDD to",
            "best": "Use compiler-specific pre, svo and build configuration",
            "pre": "Preprocessing steps to run, in order",
            "svo": "Static Variable Ordering to perform",
            "timeout": "Timeout in s",
            "seed": "Seed for all randomness (orderings, random DVO), for reproducible runs",
            "quiet": "Silences all terminal output",
            "verbose": "Prints result to the command line",
        },
        resolvers={"compiler": (lambda x: BDD_Compiler.get_plugin(x), "_compile")},
    )
    def build_with(
        cls,
        compiler,
        file_in,
        file_out=None,
        best=False,
        pre: str = None,
        svo=None,
        timeout: int = None,
        seed: int = None,
        quiet=False,
        verbose=False,
        **kwargs,
    ):
        if seed is not None:
            CONFIG.set_seed(seed)

        if quiet and verbose:
            cli.warn(
                f'Both {formatting.h("quiet")} and {formatting.h("verbose")} have been specified. Aborting.',
                error=True,
            )
            return

        if best and (pre or svo):
            cli.say(
                f'Note that {formatting.h("--best")} superseeds {formatting.h("--pre")} and {formatting.h("--svo")}',
                error=True,
            )
            pre = svo = None

        result = cls.get_plugin(compiler)._pipeline(
            file_in,
            file_out=file_out,
            best=best,
            pre=pre.replace(",", " ").split() if pre else None,
            svo=svo,
            timeout=timeout,
            **kwargs,
        )

        result.add_meta("compiler", compiler)

        result.render()

    @classmethod
    @ensure_CNF2File
    def best(cls, file_in, file_out=None, **kwargs):
        """API entry for --best: preprocessing, ordering and compilation with
        the compiler's best settings. file_in is a file name or a CNF."""

        return cls._pipeline(file_in, file_out=file_out, best=True, **kwargs)

    @classmethod
    def _pipeline(
        cls, file_in, file_out=None, best=False, pre=None, svo=None, order=None, **kwargs
    ):
        """pre -> svo -> compile. pre (a list of steps) and svo are replaced by
        best_pre and best_svo if best is set. Returns the result of compile,
        its time_pre covers pre and svo."""

        time_pre = None
        time_svo = None
        pre_tmp = None
        alternative_file = None
        old2new = None

        source = file_in

        try:
            if best or pre:
                tic()
                cnf = CNF(from_file=file_in)

                if best:
                    cnf = cls.best_pre(cnf, **kwargs)
                    old2new = cnf.old2new
                else:
                    cnf = preprocessing.apply_pre(pre, cnf)

                time_pre = toc()

                # alternative groups / xors found by pre survive in the dialect,
                # for compilers without support (see supports_structure) they
                # are expanded to plain clauses
                pre_tmp = NamedTemporaryFile(suffix=".dimacs")
                cnf.to_file(pre_tmp.name, dialect=cls.supports_structure())
                file_in = pre_tmp.name

            if best or svo is not None:
                tic()

                if best:
                    order = cls.best_svo(file_in, **kwargs)

                    # a path instead of an order: a file superseding the DIMACS
                    if isinstance(order, str):
                        alternative_file, order = order, None
                else:
                    order = SVO.get_plugin(svo).run(file_in)

                time_svo = toc()

            result = cls.compile(
                file_in,
                file_out=file_out,
                order=order,
                best=best,
                alternative_file=alternative_file,
                **kwargs,
            )
        except TimeoutError as e:
            return BDDResult(success=False, timeout=True, file_in=source, error=e)
        except Exception as e:
            return BDDResult(success=False, timeout=False, file_in=source, error=e)
        finally:
            if alternative_file is not None:
                remove(alternative_file)

            if pre_tmp is not None:
                pre_tmp.close()

        pre_time_total = sum(t for t in (time_pre, time_svo) if t) or None
        if pre_time_total is not None:
            result.add_time("time_pre", pre_time_total)

        # the BDD is over the renumbered variables, undoing that is up to the
        # caller, see ReadBDD.undo_atomic_sets and expand_atomic_sets
        if old2new is not None:
            result.meta["old2new"] = old2new

        return result

    @classmethod
    @ensure_CNF2File
    def compile(
        cls,
        file_in,
        file_out=None,
        order=None,
        best=False,
        timeout=None,
        soft=False,
        balanced=False,
        alternative_file=None,
        **kwargs,
    ):
        """meta function for BDD compilation. alternative_file is handed to the
        compiler in place of the DIMACS file, file_in may then be None."""

        if soft and cls.supports_soft_timeout():
            if timeout:
                soft, timeout = timeout, None
            else:
                cli.warn(
                    formatting.h("--soft"),
                    "is ignored, as",
                    formatting.h("--timeout"),
                    "was not specified.",
                )
        elif soft and not cls.supports_soft_timeout():
            cli.warn(
                formatting.h("--soft"),
                "is ignored, as",
                formatting.h(cls.__name__),
                "lacks support.",
            )

        if balanced and not cls.supports_balanced_construction():
            cli.warn(
                formatting.h("--balanced"),
                "is ignored, as",
                formatting.h(cls.__name__),
                "lacks support.",
            )
            balanced = False

        try:
            if not cls.check():
                raise Exception(f"{cls.__name__} is not installed, aborting")

            with NamedTemporaryFile(suffix=".dimacs") as ntf:
                if alternative_file is None:
                    file_tmp = ntf.name

                    cnf = CNF(from_file=file_in)
                    cnf.sanitize_variable_names()
                    dialect = cls.supports_structure()
                    if order is not None:
                        cnf.save_with_order(file_tmp, order, align_clauses=True, dialect=dialect)
                    else:
                        cnf.to_file(file_tmp, dialect=dialect)
                else:
                    file_tmp = alternative_file

                call = with_timeout(
                    cls.best_compile if best else cls._compile,
                    file_tmp,
                    file_out,
                    order=order,
                    timeout=timeout,
                    best=best,
                    soft=soft,
                    balanced=balanced,
                    **kwargs,
                )

            extracted = cls.extract_meta(call, file_out)

            return BDDResult(
                meta=dict(
                    success=True,
                    timeout=False,
                    size=extracted.get("size"),
                    times=dict(
                        time_pre=extracted.get("time_pre"),
                        time_kc=extracted.get("time_kc"),
                        time_export=extracted.get("time_export"),
                    ),
                    file_in=file_in,
                    file_out=file_out,
                    interrupted=extracted.get("interrupted", False),
                    remaining_clauses_file=extracted.get("remaining_clauses_file"),
                )
            )
        except TimeoutError as e:
            return BDDResult(success=False, timeout=True, file_in=file_in, error=e)
        except Exception as e:
            return BDDResult(success=False, timeout=False, file_in=file_in, error=e)

    # the stages of --best / best(), by default a plain compilation

    @classmethod
    def best_pre(cls, cnf, **kwargs):
        return cnf

    @classmethod
    def best_svo(cls, file_in, **kwargs):
        return None

    @classmethod
    def best_compile(cls, file_in, file_out=None, **kwargs):
        return cls._compile(file_in, file_out, **kwargs)

    @classmethod
    @abstractmethod
    def _compile(cls):
        pass

    @classmethod
    @abstractmethod
    def extract_meta(cls):
        pass

    @classmethod
    @abstractmethod
    def format_dddmp(cls):
        pass

    @classmethod
    def supports_soft_timeout(cls):
        return False

    @classmethod
    def supports_structure(cls):
        """Whether the compiler exploits alternative groups / xors of the CNF
        (dialect DIMACS). If not, they are handed over as plain clauses."""
        return False

    @classmethod
    def supports_balanced_construction(cls):
        return False


_climplicit_main = BDD_Compiler.main.__func__


@classmethod
def _main_with_pre_collapse(cls, argv=None):
    import sys

    argv = list(sys.argv[1:] if argv is None else argv)
    argv = _collapse_bare_tokens(argv, "--pre")

    return _climplicit_main(cls, argv)


BDD_Compiler.main = _main_with_pre_collapse
