<p align="center">
  <img src="ddueruem.jpg" alt="ddueruem" width="100%">
</p>

# ddueruem



## Supported Tools

_ddueruem_ comes with ``support'' for the following tools. ``Support'' means at a minimum that _ddueruem_ is capable of installing and running them. The name in `code` is the one to use on the command line.

* Installing: `> ddueruem install <tool>`
* Running (the tool's own CLI): `> ddueruem run <tool> [args...]`

> Tools are not shipped with _ddueruem_ (license, yada yada, ...), install them with `ddueruem install <tool>` or their `install()` function before first use. Many of them are built from source and **may require system-wide libraries and build tools**, which _ddueruem_ checks for but does not install (no sudo sandwiches, sry). See [system dependencies](#system-dependencies).

For certain analyses and operations (BDD compilation, Uniform Sampling, T-Wise Sampling), _ddueruem_ also brings a unified CLI that wraps inputs and outputs.

 * BDD Compilation: `> bdd --help`
 * Uniform Sampling: `> usample --help`
 * T-Wise Sampling: `> tsample --help`

These exit with 0 on success, 1 on failure, 2 on wrong arguments, and 124 on a timeout.

Furthermore, _ddueruem_ exposes a unified API for these categories (and also model counting), allowing tailored and connected usage (see demos).

### BDD Compilation (`plugins/bdd`)

* [BuDDy 2.4](https://github.com/obddimal/BuDDy) `buddy`
* [CNF2OBDD](https://www.disc.lab.uec.ac.jp/toda/code/cnf2obdd.html) `cnf2obdd`
* [CUDD 3.0.0](https://github.com/davidkebo/cudd) `cudd`
* [Logic2BDD](https://github.com/davidfa71/Extending-Logic) `logic2bdd`
* [OxiDD](https://github.com/oxidd/oxidd) `oxidd` (its Python bindings are available through the API)

### Variable Ordering (`plugins/svo`)

Static orderings, selected with `bdd <compiler> --svo <name>`:

* FORCE variants: `force`, `detforce`, `forcexg`
* MINCE variants: `mince`, `remince` (see [Dimagic](#frameworks))
* Pre-CL (Mendonca et al., GPCE'08): `precl-size`, `precl-minspan`
* Baselines: `random`, `rank`

### d-DNNF Compilation

* [d4](https://github.com/SoftVarE-Group/d4v2) `d4`
* ddnnife (see [Frameworks](#frameworks))

### Model Counting (`plugins/counting`)

Available through the API:

* [Spur](https://github.com/ZaydH/spur)
* ddnnife (see [Frameworks](#frameworks))

### Uniform Sampling (`plugins/usampling`)

* [3dsampler](https://github.com/OBDDimal/3dsampler) `3dsampler`
* [BDDSampler](https://github.com/davidfa71/BDDSampler) `bddsampler`
* [CMSGen](https://github.com/meelgroup/cmsgen) `cmsgen`
* ddnnife (see [Frameworks](#frameworks))
* [decdnnf_rs](https://github.com/crillab/decdnnf_rs) `decdnnf_rs`
* [DivKC](https://github.com/serval-uni-lu/divkc) `divkc`
* [KUS](https://github.com/meelgroup/KUS) `kus`
* [Quicksampler](https://github.com/OBDDimal/quicksampler) `quicksampler`
* [Smarch](https://github.com/jeho-oh/Smarch) `smarch`
* [Spur](https://github.com/ZaydH/spur) `spur`
* [Unigen](https://github.com/meelgroup/unigen) `unigen`

### T-Wise Sampling (`plugins/tsampling`)

* ddnnife (see [Frameworks](#frameworks))
* YASA `yasa` (see [FeatJAR](#frameworks))

### Preprocessing (`plugins/preprocessing`)

* [Arjun](https://github.com/meelgroup/arjun) `arjun`
* [cnf2xnf](https://github.com/arminbiere/cnf2xnf) `cnf2xnf`
* [PMC](https://www.cril.univ-artois.fr/kc/pmc.html) `pmc`

Steps for `bdd <compiler> --pre <step...>`: `atomic`, `atomicl` (atomic sets), `bb` (backbone), `pmc`, `alt` (alternative groups), and `xor`.

### Frameworks (`plugins/frameworks`)

* [ddnnife](https://github.com/SoftVarE-Group/d-dnnf-reasoner) `ddnnife`
* [Dimagic](https://zenodo.org/records/15583680) `dimagic`
* [FeatJAR](https://github.com/FeatureIDE/FeatJAR) `featjar`

### Misc (`plugins/misc`)

* [FlowCutter](https://github.com/kit-algo/flow-cutter-pace17) `flowcutter`
* [mech-uvl](https://github.com/mech-uvl/mech-uvl) `mechuvl`
* [UVL Sentinel](https://github.com/diverso-lab/uvl-sentinel) `uvlsentinel`
* uvl2cnf, part of [uvllang](https://pypi.org/project/uvllang/) `uvl2cnf`
* [uvl2dimacs](https://github.com/rheradio/uvl2dimacs) `uvl2dimacs`

## Setup

### Requirements
* Python 3.14+

#### System dependencies
Which of these you need depends on the tools you install. `ddueruem install` reports missing ones for you to install with your system's package manager. Prebuilt binaries are for x86_64 Linux.

* Build tools: `make`, `cmake`, `ninja`, `g++`, `git`, `flex`, `bison`, `gperf`
* Libraries: GMP (`libgmp`), zlib (`libz`), Flex (`libfl`)
* Language toolchains: Rust (`cargo`), Java (`java`), .NET (`dotnet`), Dafny (`dafny`)

### Installation
#### From PyPi (https://pypi.org/project/ddueruem/):
> `pip install ddueruem`

#### From Source:
* Clone this repository
* Create a [virtual environment](https://docs.python.org/3/library/venv.html): `python -m venv .venv`

* Activate the virtual environment: `source .venv/bin/activate`

* Install the dependencies: `pip install -e .`, or `pip install -e ".[dev]"` to also run the tests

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

### v0.10.0

**Added**
* BDD compilation with BuDDy, and the OxiDD Python bindings in the API
* Static variable orderings `precl-size` and `precl-minspan`
* `bdd`: preprocessing with `--pre`, and reproducible runs with `--seed`
* Support for FlowCutter, mech-uvl, UVL Sentinel and uvl2cnf

**Changed** (may require adapting scripts)
* Requires `climplicit>=0.2.0`
* Failed runs now exit with 1 and timeouts with 124, errors go to stderr
* `ddueruem run` forwards all arguments unchanged and returns the tool's exit code
* `tsample`: `--t` is now `-t`

**Fixed**
* `--quiet` silences all output again

### v0.9.1
* Enhanced CLI
* Added explicit support for d4
* Added support for decdnnf_rs, uvl2dimacs
* Improved BDD Compilation with CUDD
* Homogenized dddmp exporting
* Many bug fixes