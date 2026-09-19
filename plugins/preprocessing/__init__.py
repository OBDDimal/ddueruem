from functools import partial

from .arjun import Arjun
from .cnf2xnf import cnf2xnf
from .pmc import PMC
from .pp_atomic_sets import *
from .pp_backbone import *
from .pp_variable_groups import *


def get_plugins_dict():
    return dict(arjun=Arjun, pmc=PMC, cnf2xnf=cnf2xnf)


# aliases for --pre steps: short CLI-facing name -> callable(cnf) -> cnf
# "alt" and "xor" don't rewrite the formula's semantics but recover structure:
# they fill cnf.alternative_groups / cnf.xors (and shrink cnf.clauses
# accordingly), which structure-aware consumers (ForceXG, CUDD, BuDDy) pick up
# from the CNF itself.
PRE_ALIASES = {
    "atomic": simplify_atomic_sets,
    "atomicl": partial(simplify_atomic_sets, literal_sets=True),
    "bb": simplify_backbone,
    "pmc": PMC.run,
    "alt": identify_alt_groups,
    "xor": cnf2xnf.identify_xors,
}

# structure-recovering steps, they always come after all other steps: those
# work on the plain, expanded formula and would drop the structure. The order
# among these two is only a convention: xor sees the expanded formula, so
# after alt it could consume pairwise clauses of a group (still sound, the
# constraints are then redundant), before alt the group might not be detected
LAST_STEPS = ["alt", "xor"]

# steps that do the same thing in different strength
EXCLUSIVE_STEPS = [("atomic", "atomicl")]


def check_pre_steps(steps):
    """Raises ValueError for mutually exclusive steps"""

    for a, b in EXCLUSIVE_STEPS:
        if a in steps and b in steps:
            raise ValueError(f"--pre steps {a} and {b} are mutually exclusive")


def order_pre_steps(steps):
    """Returns steps with "alt" and "xor" moved behind all other steps,
    warning if any other step had to be moved in front of them."""

    check_pre_steps(steps)

    ordered = [s for s in steps if s not in LAST_STEPS]
    ordered += [s for s in LAST_STEPS if s in steps]

    seen_last = False
    moved = False

    for step in steps:
        if step in LAST_STEPS:
            seen_last = True
        elif seen_last:
            moved = True

    if moved:
        from util.cli import cli

        cli.warn(
            "--pre steps alt and xor run after all other steps, order used:",
            " -> ".join(ordered),
        )

    return ordered


def apply_pre(steps, cnf):
    """Applies a sequence of --pre step aliases to cnf, feeding each step's
    output into the next. Returns the resulting cnf.

    "alt" and "xor" are forced to the end (see order_pre_steps), as "atomic",
    "bb" and "pmc" work on the plain, expanded formula and would drop the
    structure they recovered."""

    for step in order_pre_steps(steps):
        cnf = PRE_ALIASES[step](cnf)

    return cnf
