from tempfile import NamedTemporaryFile

import preprocessing
import pytest
from counting import Counter
from formats import CNF
from frameworks import DDNNIFE
from frameworks import FeatJar
from preprocessing import PMC, Arjun


@pytest.mark.parametrize(
    "file_test",
    [
        "__examples/busybox.dimacs",
        "__examples/jhipster.dimacs",
        "__examples/berkeleydb.dimacs",
        "__examples/automotive01.dimacs",
        "__examples/ea2468.dimacs",
    ],
)
def test_atomic_set_elimination(file_test):

    cnf = CNF(from_file=file_test)

    cnf_ase, cores1, deads1 = preprocessing.simplify_atomic_sets(
        cnf, yield_core_dead=True
    )

    assert len(cores1) <= 1
    assert len(deads1) <= 1

    counter = Counter()

    assert counter.count(cnf) == counter.count(cnf_ase)

    cnf_ase_cd, cores2, deads2 = preprocessing.simplify_yield_backbone(cnf_ase)

    assert cores1 == cores2
    assert deads1 == deads2

    assert cnf_ase.nv == cnf_ase_cd.nv

    assert counter.count(cnf) == counter.count(cnf_ase_cd)
    assert counter.count(cnf_ase) == counter.count(cnf_ase_cd)


@pytest.mark.parametrize(
    "file_test",
    [
        "__examples/busybox.dimacs",
        "__examples/jhipster.dimacs",
        "__examples/berkeleydb.dimacs",
        "__examples/automotive01.dimacs",
        "__examples/ea2468.dimacs",
    ],
)
def test_atomic_set_detection(file_test):

    cnf = CNF(from_file=file_test)
    asets, cores, deads = preprocessing.compute_atomic_sets(cnf, yield_core_dead=True)

    if len(cores) > 1:
        assert cores in asets
    else:
        assert cores not in asets

    if len(deads) > 1:
        assert deads in asets
    else:
        assert deads not in asets

    cache = set()

    for aset in asets:
        for x in aset:
            if x in cache:
                assert False

            cache.add(x)


def test_ddnnife_install():
    DDNNIFE.install()

    assert DDNNIFE.check()


@pytest.mark.depends(on=["test_ddnnife_install", "test_atomic_set_detection"])
@pytest.mark.parametrize(
    "file_test",
    [
        "__examples/busybox.dimacs",
        "__examples/jhipster.dimacs",
        "__examples/berkeleydb.dimacs",
        "__examples/automotive01.dimacs",
        "__examples/ea2468.dimacs",
    ],
)
def test_atomic_set_detection_ddnnife(file_test):

    cnf = CNF(from_file=file_test)

    asets_ddueruem = preprocessing.compute_atomic_sets(cnf)
    hashs1 = {hash(str(sorted(aset))) for aset in asets_ddueruem}

    asets_ddnnife = DDNNIFE.compute_atomic_sets(file_test)
    hashs2 = {hash(str(sorted(aset))) for aset in asets_ddnnife}

    assert hashs1 == hashs2


def test_featjar_install():
    FeatJar.install()

    assert FeatJar.check()


@pytest.mark.depends(on=["test_featjar_install", "test_atomic_set_detection"])
@pytest.mark.parametrize(
    "file_test",
    [
        "__examples/busybox.dimacs",
        "__examples/jhipster.dimacs",
        "__examples/berkeleydb.dimacs",
        "__examples/automotive01.dimacs",
        "__examples/ea2468.dimacs",
    ],
)
def test_atomic_set_detection_featjar(file_test):

    cnf = CNF(from_file=file_test)

    asets_ddueruem = preprocessing.compute_atomic_sets(cnf)
    hashs1 = {hash(str(sorted(aset))) for aset in asets_ddueruem}

    asets_featjar = FeatJar.compute_atomic_sets(file_test)
    hashs2 = {hash(str(sorted(aset))) for aset in asets_featjar}

    assert hashs1 == hashs2


@pytest.mark.parametrize(
    "file_test",
    [
        "__examples/busybox.dimacs",
        "__examples/jhipster.dimacs",
        "__examples/berkeleydb.dimacs",
        "__examples/automotive01.dimacs",
        "__examples/ea2468.dimacs",
    ],
)
def test_xor_detection_detection(file_test):

    cnf = CNF(from_file=file_test)

    cnf_alt = preprocessing.identify_alt_groups(cnf)
    alt_groups_raw = cnf_alt.alternative_groups

    # detection leaves the input untouched and moves clauses into groups
    assert not cnf.alternative_groups
    assert len(cnf_alt.clauses) <= len(cnf.clauses)

    # the groups replace their pairwise clauses without changing the formula
    def normalized(clauses):
        return {tuple(sorted(c, key=abs)) for c in clauses}

    assert normalized(cnf_alt.expanded().clauses) == normalized(cnf.clauses)

    grouped_variables, alt_groups = preprocessing.merge_alt_groups(alt_groups_raw)

    for ag in alt_groups:
        for x in ag:
            if x not in grouped_variables:
                assert False

    for ag in alt_groups_raw:
        for x in ag:
            if abs(x) not in grouped_variables:
                assert False

    cache = set()
    for ag in alt_groups:

        for x in ag:
            if x in cache:
                assert False

            cache.add(x)


@pytest.mark.parametrize(
    "file_test",
    [
        "__examples/busybox.dimacs",
        "__examples/jhipster.dimacs",
        "__examples/berkeleydb.dimacs",
        "__examples/automotive01.dimacs",
        "__examples/ea2468.dimacs",
    ],
)
def test_core_dead_detection(file_test):

    cnf = CNF(from_file=file_test)

    cores1, deads1 = preprocessing.compute_core_deads(cnf)
    _, cores2, deads2 = preprocessing.compute_atomic_sets(cnf, yield_core_dead=True)

    assert isinstance(cores1, set)
    assert isinstance(cores2, set)

    assert isinstance(deads1, set)
    assert isinstance(deads2, set)

    assert cores1 == cores2
    assert deads1 == deads2


# PMC
def test_pmc_install():
    PMC.install()

    assert PMC.check()


@pytest.mark.depends(on=["test_pmc_install"])
@pytest.mark.parametrize(
    "file_test",
    [
        "__examples/busybox.dimacs",
        "__examples/jhipster.dimacs",
        "__examples/berkeleydb.dimacs",
        "__examples/automotive01.dimacs",
        "__examples/ea2468.dimacs",
    ],
)
def test_pmc(file_test):

    cnf = CNF(from_file=file_test)

    cnf_pp = PMC.run(file_test)

    assert cnf.nv == cnf_pp.nv

    counter = Counter()

    assert counter.count(cnf) == counter.count(cnf_pp)


# Arjun
def test_arjun_install():
    Arjun.install()

    assert Arjun.check()


@pytest.mark.depends(on=["test_arjun_install"])
@pytest.mark.parametrize(
    "file_test",
    [
        "__examples/busybox.dimacs",
        "__examples/jhipster.dimacs",
        "__examples/berkeleydb.dimacs",
        "__examples/automotive01.dimacs",
        "__examples/ea2468.dimacs",
    ],
)
def test_arjun(file_test):

    cnf = CNF(from_file=file_test)

    with NamedTemporaryFile(suffix=".dimacs") as ntf:
        Arjun.run(file_test, ntf.name, preserve_count=True)

        cnf_pp = CNF(from_file=ntf.name)

    # Arjun does typically not preserve the variables
    # assert cnf.nv == cnf_pp.nv

    # Arjun does typically not preserve the model count, but we force it by adding free variables
    counter = Counter()

    assert counter.count(cnf) == counter.count(cnf_pp)


def test_dialect_roundtrip(tmp_path):
    dialect = "p cnf 5 1\no -1 2 3 4 0\nx -1 5 0\n-5 2 0\n"
    file_in = tmp_path / "in.dimacs"
    file_in.write_text(dialect)

    cnf = CNF(from_file=str(file_in))

    # the o-line verbatim, plus the pairs with the negative literal
    # (child -> parent) are clauses, the positive literals are the group
    assert sorted(cnf.clauses) == sorted(
        [[-5, 2], [-1, 2, 3, 4], [1, -2], [1, -3], [1, -4]]
    )
    assert cnf.alternative_groups == [[2, 3, 4]]
    assert cnf.xors == [[-1, 5]]
    assert cnf.nv == 5

    # dialect survives a write / read cycle ...
    file_out = tmp_path / "out.dimacs"
    cnf.to_file(str(file_out), dialect=True)

    assert "o -1 2 3 4 0" in file_out.read_text()

    cnf2 = CNF(from_file=str(file_out))

    assert (sorted(cnf2.clauses), cnf2.alternative_groups, cnf2.xors) == (
        sorted(cnf.clauses),
        cnf.alternative_groups,
        cnf.xors,
    )

    # ... while the default writes plain, semantically identical DIMACS
    file_plain = tmp_path / "plain.dimacs"
    cnf.to_file(str(file_plain))
    plain = CNF(from_file=str(file_plain))

    assert not plain.alternative_groups and not plain.xors
    assert sorted(plain.clauses) == sorted(cnf.expanded().clauses)
    # 5 clauses, 3 pairwise for the group, 2 for the xor
    assert len(plain.clauses) == 10
