from tempfile import NamedTemporaryFile

import preprocessing
import pytest
from bdd import BDD
from bdd.apis import BuDDy
from bdd.apis import OxiDD as OxiDD_API
from bdd.compilers import CUDD, OxiDDPy
from formats import CNF
from svo.heuristics import Force, ForceXG

# (api: the BDD_API implementation to instantiate directly, installer: the
# Installable owning its dependencies - CUDD and BuDDy are both in one class,
# OxiDD's python bindings split this across bdd.apis.OxiDD/bdd.compilers.OxiDDPy)
BACKENDS = [
    pytest.param(CUDD, CUDD, id="cudd"),
    pytest.param(OxiDD_API, OxiDDPy, id="oxidd"),
    pytest.param(BuDDy, BuDDy, id="buddy"),
]


@pytest.mark.parametrize("api,installer", BACKENDS)
def test_bdd_api_install(api, installer):
    installer.install()

    assert api.check()


@pytest.mark.depends(on=["test_bdd_api_install"])
@pytest.mark.parametrize("api,installer", BACKENDS)
def test_simple_bdd_compilation(api, installer):

    with api() as mgr:

        bdd = mgr.compile_file("__examples/sandwich.dimacs")
        assert mgr.count_models(bdd) == 2808


testdata = [
    ("__examples/jhipster.dimacs", 26256),
    (
        "__examples/busybox.dimacs",
        2061138519356781760670618805653750167349287991336595876373542198990734653489713239449032049664199494301454199336000050382457451123894821886472278234849758979132037884598159833615564800000000000000000000,
    ),
    ("__examples/financialServices01.dimacs", 97451212554676),
]


# CUDD-only
@pytest.mark.depends(on=["test_bdd_api_install[cudd]"])
@pytest.mark.parametrize("data", [*testdata])
def test_complex_bdd_compilation(data):

    filepath, expected_ssat = data

    for complement_edges in [False, True]:

        with NamedTemporaryFile(suffix=".dddmp") as file:
            CUDD.compile(filepath, file_out=file.name, complement_edges = complement_edges, best=True)
            bdd = BDD(from_file=file.name)

            model_counts = bdd.count_models()
            assert model_counts == expected_ssat

            cardinalities = bdd.compute_cardinalities()
            assert max(cardinalities.values()) == expected_ssat

            sample = bdd.sample_uniform()

            for config in sample:
                assert bdd.verify(config)


# CUDD-only
@pytest.mark.depends(on=["test_bdd_api_install[cudd]"])
@pytest.mark.parametrize("data", testdata)
def test_complex_bdd_compilation_ase(data):

    filepath, expected_ssat = data

    cnf2 = CNF(from_file=filepath)

    cnf = preprocessing.simplify_atomic_sets(cnf2)

    order1 = ForceXG.run(cnf)
    order2 = Force.run(cnf, order=[])

    assert len(order1) == len(order2)
    assert set(order1) == set(order2)

    with NamedTemporaryFile(suffix=".dddmp") as file:
        CUDD.compile(cnf, file.name, best=True)
        bdd = BDD(from_file=file.name)
        model_counts = bdd.count_models()
        assert model_counts == expected_ssat


# CUDD and BuDDy only exploit structure, OxiDD compiles it through the same chain
@pytest.mark.depends(on=["test_bdd_api_install"])
@pytest.mark.parametrize("api,installer", BACKENDS)
@pytest.mark.parametrize("balanced", [False, True])
def test_structured_compilation_chain(api, installer, balanced):
    # alternative groups (at most one), the parent of the second one in the
    # clauses, an xor (odd parity over literals)
    cnf = CNF(
        from_clauses=[[1, 2, 3], [-7, 4, 5, 6], [-4, 7], [-5, 7], [-6, 7]],
        nv=7,
        xors=[[-7, 1, 4]],
        alternative_groups=[[1, 2, 3], [4, 5, 6]],
    )

    with api() as mgr:
        compile_ = mgr.compile_balanced if balanced else mgr.compile_cnf

        structured = compile_(cnf)
        plain = compile_(cnf.expanded())

        assert mgr.count_models(structured) == mgr.count_models(plain)

        # brute force
        expected = 0
        for bits in range(1 << 7):
            v = [None] + [bool(bits >> i & 1) for i in range(7)]
            if (v[1] + v[2] + v[3]) != 1 or (v[4] + v[5] + v[6]) > 1:
                continue
            if v[7] != bool(v[4] or v[5] or v[6]):
                continue
            if (not v[7]) ^ v[1] ^ v[4]:
                expected += 1

        assert mgr.count_models(structured) == expected


@pytest.mark.depends(on=["test_bdd_api_install"])
@pytest.mark.parametrize("api,installer", BACKENDS)
@pytest.mark.parametrize(
    "file_test,expected",
    [("__examples/sandwich.dimacs", 2808), ("__examples/jhipster.dimacs", 26256)],
)
def test_structured_compilation_detected(api, installer, file_test, expected):
    cnf_alt = preprocessing.identify_alt_groups(CNF(from_file=file_test))

    assert cnf_alt.alternative_groups

    order = ForceXG.run(cnf_alt)

    with api(order=order) as mgr:
        assert mgr.count_models(mgr.compile_cnf(cnf_alt)) == expected


# CUDD-only
@pytest.mark.depends(on=["test_bdd_api_install[cudd]"])
def test_best_reads_structure_from_cnf(tmp_path):
    cnf_alt = preprocessing.identify_alt_groups(
        CNF(from_file="__examples/financialServices01.dimacs")
    )
    file_in = str(tmp_path / "in.dimacs")
    cnf_alt.to_file(file_in, dialect=True)

    with NamedTemporaryFile(suffix=".dddmp") as file:
        CUDD.compile(file_in, file_out=file.name, best=True)

        assert BDD(from_file=file.name).count_models() == 97451212554676


@pytest.mark.depends(on=["test_bdd_api_install"])
@pytest.mark.parametrize("api,installer", [b for b in BACKENDS if b.id != "oxidd"])
@pytest.mark.parametrize("dvo_control", [False, True])
def test_dvo_off_disables_dvo_control(api, installer, dvo_control):
    cnf = CNF(from_file="__examples/jhipster.dimacs")

    with api(dvo="off", order=list(range(1, cnf.nv + 1))) as mgr:
        bdd = mgr.compile_cnf(cnf, dvo_control=dvo_control)

        assert mgr.count_models(bdd) == 26256

        # dvo_control never took over: it would have set its limit and left
        # the manager's DVO switched off by itself
        assert mgr.dvo_limit is None
        assert mgr.dvo == mgr.DVO.get("off")
