from .flowcutter import FLOWCUTTER
from .mechuvl import MECHUVL
from .uvl2dimacs import UVL2DIMACS
from .uvllang import UVLLANG
from .uvlsentinel import UVLSENTINEL


def get_plugins_dict():
    return dict(uvl2cnf = UVLLANG, uvl2dimacs = UVL2DIMACS, mechuvl = MECHUVL, uvlsentinel = UVLSENTINEL, flowcutter = FLOWCUTTER)
