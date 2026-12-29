<p align="center">
  <img src="ddueruem.jpg" alt="ddueruem" width="100%">
</p>

# ddueruem



## Supported Tools

_ddueruem_ comes with support for the following libraries. ``Support'' means at a minimum that _ddueruem_ is capable of installing and running these tools.

* Installing: `> ddueruem install <tool>`
* Running (the tool's CLI): `> ddueruem run <tool>`

For certain analyses and operations (BDD compilation, Uniform Sampling, T-Wise Sampling), _ddueruem_ also brings a unified CLI that wraps inputs and outputs.

 * BDD Compilation: `> bdd --help`
 * Uniform Sampling: `> usample --help`
 * T-Wise Sampling: `> tsample --help`

Furthermore, _ddueruem_ exposes a unified API for these categories (and also Model Counting), allowing tailored and connected usage (see demos).

### BDD Compilation (`plugins/bdd`)

* [BuDDy](https://github.com/obddimal/BuDDy)
* [CUDD 3.0.0](https://github.com/davidkebo/cudd)
* [CNF2OBDD](https://www.disc.lab.uec.ac.jp/toda/code/cnf2obdd.html)
* [Logic2BDD](https://github.com/davidfa71/Extending-Logic)
* [OxiDD](https://github.com/oxidd/oxidd) (CLI and Python bindings)

### Static Variable Ordering (`plugins/svo`)

Heuristics for computing BDD variable orders:

* Force, DetForce and ForceXG (Force on alternative groups / xors)
* Mince and ReMince (via [DiMagic](https://zenodo.org/records/15583680), see [Frameworks](#frameworks))
* Pre-CL-Size and Pre-CL-MinSpan (Mendonça et al., GPCE 2008, via [uvllang](https://pypi.org/project/uvllang/))
* Random and Rank

### d-DNNF Compilation

* [d4](https://github.com/SoftVarE-Group/d4v2)

### Model Counting (`plugins/counting`)

* ddnnife (see [Frameworks](#frameworks))
* [FastFMC](https://github.com/ShuangyuLyu/FastFMC) (`ddnnife` fork with faster counting)
* [Spur](https://github.com/ZaydH/spur)

### Uniform Sampling (`plugins/usampling`)

* [3dsampler](https://github.com/OBDDimal/3dsampler)
* [BDDSampler](https://github.com/davidfa71/BDDSampler)
* [CMSGen](https://github.com/meelgroup/cmsgen)
* [DivKC](https://github.com/serval-uni-lu/divkc)
* ddnnife (see [Frameworks](#frameworks))
* [decdnnf_rs](https://github.com/crillab/decdnnf_rs)
* [KUS](https://github.com/meelgroup/KUS)
* [Quicksampler](https://github.com/OBDDimal/quicksampler)
* [Smarch](https://github.com/jeho-oh/Smarch)
* [Spur](https://github.com/ZaydH/spur)
* [Unigen](https://github.com/meelgroup/unigen)

### T-Wise Sampling (`plugins/tsampling`)

* ddnnife (see [Frameworks](#frameworks))
* YASA (FeatJAR, see [Frameworks](#frameworks))

### Preprocessing (`plugins/preprocessing`)

External tools:

* [Arjun](https://github.com/meelgroup/arjun)
* [cnf2xnf](https://github.com/arminbiere/cnf2xnf) (xor recovery)
* [PMC](https://www.cril.univ-artois.fr/kc/pmc.html)

Built-in CNF simplifications (`--pre`): atomic sets (`atomic`, `atomicl`), backbone (`bb`), alternative groups (`alt`), xors (`xor`) and PMC (`pmc`).

### Frameworks
See  `plugins/frameworks`:

* [d4](https://github.com/SoftVarE-Group/d4v2)
* [ddnnife](https://github.com/SoftVarE-Group/d-dnnf-reasoner)
* [DiMagic](https://zenodo.org/records/15583680) (with [KaHyPar](https://github.com/kahypar/kahypar))
* [DivKC](https://github.com/serval-uni-lu/divkc)
* [FeatJAR](https://github.com/FeatureIDE/FeatJAR)

### Misc
See  `plugins/misc`:

* [FlowCutter](https://github.com/kit-algo/flow-cutter-pace17)
* [mech-uvl](https://github.com/mech-uvl/mech-uvl) (UVL well-formedness and type checker)
* [uvl2dimacs](https://github.com/rheradio/uvl2dimacs)
* uvllang (`uvl2cnf`, UVL to CNF)
* [UVL Sentinel](https://github.com/diverso-lab/uvl-sentinel) (UVL syntax checker and fixer)

## Setup

### Requirements
* Python 3.14+

### Installation
#### From PyPi (https://pypi.org/project/ddueruem/):
> `pip install ddueruem`

#### From Source:
* Clone this repository
* Create a [virtual environment](https://docs.python.org/3/library/venv.html): `python -m venv .venv`

* Activate the virtual environment: `source .venv/bin/activate`

* Install the dependencies: `pip install -e .`

* Execute the test suite: `python -m pytest tests`  or  `./run_tests.sh`


## How to cite
Please cite our [work from SPLC'22](https://dl.acm.org/doi/abs/10.1145/3503229.3547032):
```bibtex
@inproceedings{HMT+:SPLC22,
    author = {He\ss{}, Tobias and M\"{u}ller, Tobias and Sundermann, Chico and Th\"{u}m, Thomas},
    title = {ddueruem: a wrapper for feature-model analysis tools},
    year = 2022,
    isbn = {9781450392068},
    publisher = {Association for Computing Machinery},
    address = {New York, NY, USA},
    url = {https://doi.org/10.1145/3503229.3547032},
    doi = {10.1145/3503229.3547032},
    booktitle = {Proceedings of the 26th ACM International Systems and Software Product Line Conference - Volume B},
    pages = {54–57},
    numpages = {4},
    keywords = {benchmark, feature-model analysis, knowledge compilation, sampling},
    location = {Graz, Austria},
    series = {SPLC '22}
}
```

# Changelog

### v0.9.2
* Added support fort mech-uvl, uvl-sentinel, uvllang, FastFMC
* spur is installed from fork with fixes
* Improved BDD API and CLI

### v0.9.1
* Enhanced CLI
* Added explicit support for d4
* Added support for decdnnf_rs, uvl2dimacs
* Improved BDD Compilation with CUDD
* Homogenized dddmp exporting
* Many bug fixes