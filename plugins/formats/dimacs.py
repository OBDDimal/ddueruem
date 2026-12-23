import itertools
import re
import string
from tempfile import NamedTemporaryFile

from pysat.formula import CNF as PySAT_CNF

RE_VAR2NAME = re.compile(r"c\s+(?P<var>\d+)\s+(?P<name>.+[^\s]+)\s*$")


def _split_dialect(text):
    """Splits DIMACS text (as written by ddueruem-pre and dimagic) into plain
    CNF text, one-hot lines ("o l1 .. ln 0") and xors ("x l1 .. ln 0")."""

    plain = []
    alternative_groups = []
    xors = []

    for line in text.splitlines():
        head = line[:2]

        if head in ("o ", "x "):
            lits = [int(x) for x in line[2:].split()]

            if not lits or lits[-1] != 0:
                raise ValueError(f"Unterminated dialect line: {line!r}")

            (alternative_groups if head == "o " else xors).append(lits[:-1])
        else:
            plain.append(line)

    return "\n".join(plain), alternative_groups, xors


# an alternative group needs more (positive) members than this, smaller ones
# stay pairwise clauses
MIN_GROUP_SIZE = 2


class CNF(PySAT_CNF):
    """CNF with optional structure that is *known*, never computed on demand.

    - clauses: CNF clauses
    - alternative_groups: lists of variables of which at most one is true,
      their pairwise "at most one" clauses are not part of clauses. For
      `parent -> exactly one child` these are the children, the parent is
      kept in the clauses: (-parent | child1 | .. ) and (-child | parent)
    - xors: lists of literals whose XOR is true (XNF convention), their
      clauses are not part of clauses

    Files may use the dialect of ddueruem-pre and dimagic: "o l1 .. ln 0"
    (exactly one literal is true) and "x l1 .. ln 0" (xor) lines. On reading,
    an o-line is added to the clauses as it is (at least one), together with
    the pairs involving a negative literal (`child -> parent`), and its
    positive literals become an alternative group.

    Use expanded() to get an equivalent plain CNF."""

    # set if atomic sets renumbered the variables: original id -> signed new id
    old2new = None

    def __init__(
        self, nv=None, comments=None, *args, xors=None, alternative_groups=None, **kwargs
    ):
        one_hots, xs = [], []

        require_p = "from_file" in kwargs

        if require_p:
            with open(kwargs.pop("from_file"), "r") as fp:
                kwargs["from_string"] = fp.read()

        if "from_string" in kwargs:
            kwargs["from_string"], one_hots, xs = _split_dialect(kwargs["from_string"])

        super().__init__(*args, **kwargs)

        self.alternative_groups = (
            [list(g) for g in alternative_groups] if alternative_groups else []
        )
        self.xors = [list(x) for x in xors] if xors else xs

        self._absorb_one_hots(one_hots)

        if not (self.clauses or self.alternative_groups or self.xors):
            raise ValueError("DIMACS contains no clauses.")

        # FIXME
        # workaround around implementation of _compute_nv in python-sat
        # https://github.com/pysathq/pysat/blob/e6a6a2bf78aa7ad806f47a84aecd1b7bfd5b3b89/pysat/formula.py#L3039C5-L3039C27

        if "from_clauses" in kwargs:
            if nv is not None:
                self.nv = nv

            if comments is not None:
                self.comments = comments

            self.clauses = [sorted(clause, key=abs) for clause in self.clauses]

        if "from_string" in kwargs:
            pline = None

            for line in kwargs["from_string"].splitlines():
                if line.startswith("p"):
                    pline = re.split(r"\s+", line)
                    break

            if pline is None and require_p:
                raise ValueError("DIMACS file without p.")

            # nc = pline[3]     # maybe use for validation of #clauses in the future
            if pline is not None:
                self.nv = int(pline[2])

            for group in self.alternative_groups:
                self.nv = max(self.nv, *group)

            for xor in self.xors:
                self.nv = max(self.nv, *(abs(x) for x in xor))

            for line in one_hots:
                self.nv = max(self.nv, *(abs(x) for x in line))

        self._var2names = None
        self._names2var = None

    def _absorb_one_hots(self, lines):
        for line in lines:
            line = sorted(line, key=abs)

            # at least one, verbatim
            self.clauses.append(line)

            # the other pairs are "at most one" clauses, those with a
            # negative literal (`child -> parent`) stay clauses
            self.clauses.extend(
                [-a, -b] for a, b in itertools.combinations(line, 2) if a < 0 or b < 0
            )

            positives = [x for x in line if x > 0]

            if len(positives) > MIN_GROUP_SIZE:
                self.alternative_groups.append(positives)
            else:
                self.clauses.extend(
                    [-a, -b] for a, b in itertools.combinations(positives, 2)
                )

    @classmethod
    def _bare(cls, clauses, nv, comments=None, xors=None, alternative_groups=None):
        """Constructs a CNF directly from already-prepared fields, none of
        which are copied - hand over only fields you are not going to mutate
        elsewhere afterward. Bypasses pysat's own deep-copying constructor and
        our resort-on-ingest; for internal preprocessing code that already
        built exactly the fields it wants (e.g. after filtering clauses)."""

        cnf = cls.__new__(cls)
        PySAT_CNF.__init__(cnf)
        cnf.nv = nv
        cnf.clauses = clauses
        cnf.comments = comments if comments is not None else []
        cnf.xors = xors if xors is not None else []
        cnf.alternative_groups = alternative_groups if alternative_groups is not None else []
        cnf._var2names = None
        cnf._names2var = None

        return cnf

    def plain_clauses(self):
        """The clauses a plain SAT solver needs to see: self.clauses plus the
        pairwise "at most one" clauses for every alternative group and the
        2^(n-1) clauses for every n-ary XOR - equisatisfiable with, but not
        equivalent to, the original (that needs the "at least one" clauses
        too, already part of self.clauses - see the class docstring).

        Returns self.clauses BY REFERENCE, not a copy, when there is nothing
        to add (the common case: no alternative_groups, no xors) - safe as
        long as the result is only read (handed to a solver), never mutated.
        Only the alternative-group/xor-derived clauses are freshly built."""

        if not self.alternative_groups and not self.xors:
            return self.clauses

        extra = []

        for group in self.alternative_groups:
            extra.extend(
                [-x, -y] for x, y in itertools.combinations(sorted(group), 2)
            )

        for xor in self.xors:
            variables = sorted(abs(x) for x in xor)
            odd = sum(1 for x in xor if x < 0) % 2 == 0    # required parity of the variables

            for signs in itertools.product((1, -1), repeat=len(variables)):
                # forbids the one assignment that violates the parity
                if (sum(1 for s in signs if s < 0) % 2 == 1) == odd:
                    continue

                extra.append([s * v for s, v in zip(signs, variables)])

        # self.clauses referenced, not copied - only extra is fresh. A
        # caller that needs to mutate the result in place must copy it first.
        return self.clauses + extra

    def expanded(self):
        """Equivalent plain CNF (see plain_clauses()): a real CNF object, for
        callers that need one (writing a file, handing it to code that reads
        .nv/.comments/etc, or further processing it as a CNF). Returns self
        when there is nothing to expand - do not mutate the result in place
        without copying first in that case (see plain_clauses())."""

        if not self.alternative_groups and not self.xors:
            return self

        return CNF._bare(self.plain_clauses(), self.nv, comments=list(self.comments))

    def _one_hot_lines(self):
        """The alternative groups as o-lines, as far as the clauses allow: a
        group needs its "at least one" clause (with the parent, if any) and
        the `child -> parent` clauses. Returns the lines, the clauses they
        replace, and the groups that cannot be expressed this way."""

        present = {tuple(sorted(c, key=abs)) for c in self.clauses}

        by_positives = {}
        for clause in self.clauses:
            if len(clause) > 2:
                by_positives.setdefault(
                    frozenset(x for x in clause if x > 0), sorted(clause, key=abs)
                )

        lines, replaced, loose = [], set(), []

        for group in self.alternative_groups:
            line = by_positives.get(frozenset(group))

            if line is None:
                loose.append(group)
                continue

            needed = {tuple(line)} | {
                (-a, -b) for a, b in itertools.combinations(line, 2) if a < 0 or b < 0
            }

            if needed <= present:
                lines.append(line)
                replaced |= needed
            else:
                loose.append(group)

        return lines, replaced, loose

    def copy(self):
        cnf = CNF(
            from_clauses=self.clauses,
            nv=self.nv,
            comments=list(self.comments),
            xors=self.xors,
            alternative_groups=self.alternative_groups,
        )
        cnf.nv = self.nv

        return cnf

    def to_fp(self, file_pointer, comments=None, as_dnf=False, dialect=False):
        """dialect=False writes plain DIMACS (expanded), which every external
        tool understands; dialect=True writes "o"/"x" lines instead."""

        if not dialect:
            if self.alternative_groups or self.xors:
                return self.expanded().to_fp(file_pointer, comments, as_dnf)

            return super().to_fp(file_pointer, comments, as_dnf)

        lines, replaced, loose = self._one_hot_lines()

        clauses = [c for c in self.clauses if tuple(sorted(c, key=abs)) not in replaced]

        for group in loose:
            clauses.extend([-x, -y] for x, y in itertools.combinations(sorted(group), 2))

        for comment in list(self.comments) + list(comments or []):
            print(comment, file=file_pointer)

        print("p cnf", self.nv, len(clauses), file=file_pointer)

        for line in lines:
            print("o", *line, 0, file=file_pointer)

        for xor in self.xors:
            print("x", *xor, 0, file=file_pointer)

        for clause in clauses:
            print(*clause, 0, file=file_pointer)

    def to_file(self, fname, comments=None, as_dnf=False, compress_with="use_ext", dialect=False):
        if not dialect:
            return super().to_file(fname, comments, as_dnf, compress_with)

        with open(fname, "w") as fp:
            self.to_fp(fp, comments, dialect=True)

    @property
    def var2names(self):

        if self._var2names is None:
            self._var2names = {}

            for comment in self.comments:
                m = RE_VAR2NAME.match(comment)
                if m:
                    self._var2names[int(m["var"])] = m["name"].strip()

        return self._var2names

    @property
    def names2var(self):

        if self._names2var is None:

            self._names2var = {}

            if len(set(self.var2names.values())) < len(self.var2names.values()):
                raise ValueError("Cannot resolve names2var, duplicate names!")

            for k, v in self.var2names.items():
                self._names2var[v] = k

        return self._names2var

    @property
    def variables_by_name(self):

        if len(self.var2names) == 0:
            return [f"Feature-{i}" for i in range(1, self.nv + 1)]

        return list(self.var2names.values())

    def __str__(self):
        cw = sum(len(cl) for cl in self.clauses) / max(len(self.clauses), 1)

        return f"ddueruem.formats.CNF NV: {self.nv} | NC: {len(self.clauses)} | CW: {cw} | NA: {len(self.alternative_groups)} | NX: {len(self.xors)}"

    def get_order(self):

        order = []

        for comment in self.comments:

            m = re.match(r"c\s+(?P<id>\d+)", comment)

            order.append(int(m["id"]))

        return order

    @classmethod
    def get_order_in_file(cls, file):

        order = []

        with open(file) as fp:
            raw = fp.readlines()

        comments = [line for line in raw if line.startswith("c")]

        for comment in comments:

            m = re.match(r"c\s+(?P<id>\d+)", comment)

            order.append(int(m["id"]))

        return order

    def save_with_order(self, file_out, order, align_clauses=True, dialect=False):
        cnf = CNF(
            from_clauses=self.clauses,
            xors=self.xors,
            alternative_groups=self.alternative_groups,
        )

        if align_clauses:
            # FIXME: Quick & Dirty fix for cyclic dependency
            from svo import svo

            cnf.clauses = svo.span_order_clauses(cnf.clauses, order)

        cnf.nv = self.nv

        # the comments follow the header order, not the variable ids
        var2names = self.var2names

        if var2names:
            cnf.comments = [f"c {i} {var2names[i]}" for i in order]
        else:
            cnf.comments = [self.comments[i - 1] for i in order]

        cnf.to_file(file_out, dialect=dialect)

    def rebase(self, dropped, escape_varnames=False):

        used = max(
            itertools.chain(
                (abs(x) for clause in self.clauses for x in clause),
                (abs(x) for xor in self.xors for x in xor),
                (x for group in self.alternative_groups for x in group),
            ),
            default=0,
        )

        if used > self.nv:
            raise ValueError(
                f"variable {used} is used, but only {self.nv} variables are declared (p line)"
            )

        var2names = self.var2names

        if not var2names:
            var2names = {x: f"Variable{x}" for x in range(1, self.nv + 1)}

        dropped = set(dropped)

        old2new = {}

        varid = 1
        for x in range(1, self.nv + 1):
            if x in dropped:
                continue

            old2new[x] = varid
            varid += 1

        clauses_new = []
        for clause in self.clauses:
            clause_new = []
            for x in clause:
                if x < 0:
                    clause_new.append(-old2new[abs(x)])
                else:
                    clause_new.append(old2new[abs(x)])

            clauses_new.append(clause_new)

        self.alternative_groups = [
            [old2new[x] for x in group] for group in self.alternative_groups
        ]
        self.xors = [
            [(-1 if x < 0 else 1) * old2new[abs(x)] for x in xor] for xor in self.xors
        ]

        self.nv = len(old2new)
        self.clauses = clauses_new

        comments_new = []

        new2old = {v: k for k, v in old2new.items()}

        # keep the order of the header, it is the variable order
        new_ids = [old2new[k] for k in var2names if k in old2new]

        if len(new_ids) != len(old2new):
            new_ids = list(range(1, varid))

        for x in new_ids:
            varname = var2names[new2old[x]]

            if escape_varnames:
                varname = re.sub(r"\s+", "_", varname)

            comments_new.append(f"c {x} {varname}")

        self.comments = comments_new

        self._var2names = None
        self._names2var = None

    def sanitize_variable_names(self):
        self.rebase([], escape_varnames=True)

    def safe_names(self):
        """Variable id -> name, restricted to characters the SXFM tools accept
        and unique. Everything naming variables for them has to use this."""

        # splot2model's lexer has no quoting/escaping: its `id` token is
        # [a-zA-Z_0-9."+$/><-]*, so wrapping a name in quotes doesn't make
        # it atomic - '"' is just another literal id character there.
        # Any other character (e.g. "&", used as a separator when merging
        # atomic-set variable names) instead ends the token early and
        # splits the name into several unrelated/unknown features. So we
        # replace unsafe characters instead of quoting them.
        SAFE_CHARS = set(string.ascii_letters + string.digits + "._+$/><-")

        names, taken = {}, set()

        for var, name in sorted(self.var2names.items()):
            name = "".join(char if char in SAFE_CHARS else "_" for char in name)

            # e.g. "A&B" and "A_B" must stay two variables
            while name in taken:
                name = f"{name}_{var}"

            names[var] = name
            taken.add(name)

        return names

    def forced_true(self):
        """The variables set by a positive unit clause"""

        return [c[0] for c in self.clauses if len(c) == 1 and c[0] > 0]

    def to_sxfm(self, file_out):
        """Writes the CNF as SXFM feature model, returns the names used (see
        safe_names). SXFM always selects the root, so a variable has to be
        forced to true."""

        names = self.safe_names()
        clauses = self.expanded().clauses

        forced = self.forced_true()

        if not forced:
            raise ValueError("SXFM needs a root: no unit clause forces a variable to true")

        root_id = forced[-1]
        root_name = names[root_id]
        child_ids = [vid for vid in names if vid != root_id]

        lines = []
        lines.append('<?xml version="1.0" encoding="UTF-8" standalone="no"?>')
        lines.append('<feature_model name="foo">')
        lines.append("<feature_tree>")
        lines.append(f":r {root_name} ({root_name})")
        for var_id in child_ids:
            name = names[var_id]
            lines.append(f"\t:o {name} ({name})")
        lines.append("</feature_tree>")

        lines.append("<constraints>")
        index = 1
        for clause in clauses:
            if len(clause) == 1 and clause[0] == root_id:
                continue  # already encoded as the root feature
            terms = []
            for lit in clause:
                name = names[abs(lit)]
                terms.append(f"~{name}" if lit < 0 else name)
            lines.append(f"\tC{index}: {' or '.join(terms)}")
            index += 1
        lines.append("</constraints>")
        lines.append("</feature_model>")

        with open(file_out, "w+") as fp:
            fp.write("\n".join(lines))

        return names


def ensure_CNF2File(f, name="file_in"):
    def wrapper(*args, **kwargs):
        if isinstance(args[0], type):
            cls_or_self = args[0]

            if len(args) < 2:
                file_or_cnf = kwargs[name]
            else:
                file_or_cnf = args[1]
        else:
            cls_or_self = None

            if len(args) < 1:
                file_or_cnf = kwargs[name]
            else:
                file_or_cnf = args[0]

        if isinstance(file_or_cnf, CNF):
            with NamedTemporaryFile(suffix=".dimacs") as tf:
                file_tmp = tf.name

                # structure-aware consumers get the "o"/"x" lines, all others
                # the expanded plain CNF
                structured = getattr(cls_or_self, "supports_structure", None)
                dialect = bool(structured and structured())

                file_or_cnf.sanitize_variable_names()
                file_or_cnf.to_file(file_tmp, dialect=dialect)

                if cls_or_self:
                    return f(cls_or_self, file_tmp, *args[2:], **kwargs)
                else:
                    return f(file_tmp, *args[1:], **kwargs)

        return f(*args, **kwargs)

    return wrapper


def ensure_File2CNF(f):
    def wrapper(*args, **kwargs):
        if isinstance(args[0], type):
            cls_or_self = args[0]
            file_or_cnf = args[1]
        else:
            cls_or_self = None
            file_or_cnf = args[0]

        if not isinstance(file_or_cnf, CNF):
            cnf = CNF(from_file=file_or_cnf)

            if cls_or_self:
                return f(cls_or_self, cnf, *args[2:], **kwargs)
            else:
                return f(cnf, *args[1:], **kwargs)

        return f(*args, **kwargs)

    return wrapper


