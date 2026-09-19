from bdd.apis import BuDDy as BuDDy_API

from .compiler import BDD_Compiler


class BuDDy(BuDDy_API, BDD_Compiler):
    """CLI-facing plugin for BuDDy (https://github.com/jgcoded/BuDDy)"""

    pass


BDD_Compiler.register_plugin(BuDDy)
