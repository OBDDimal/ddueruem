"""General tool wrapper

To install tool:
> ddueruem install <tool>

To run tool:
> ddueruem run tool --help"""

import shlex
import sys

import frameworks
import preprocessing
import misc

from bdd import BDD_Compiler
from climplicit import command, tool
from svo import SVO
from tsampling import TSampler
from usampling import USampler

from util.cli import cli, formatting
from util.plugins import Executable


@tool("ddueruem", desc="Wraps raw tools but ensures dependencies etc.")
class DDUERUEM:

    @classmethod
    def _find_tool(cls, stub):

        stub2plugin = USampler.get_plugins_dict()
        stub2plugin.update(TSampler.get_plugins_dict())
        stub2plugin.update(SVO.get_plugins_dict())
        stub2plugin.update(BDD_Compiler.get_plugins_dict())
        stub2plugin.update(preprocessing.get_plugins_dict())
        stub2plugin.update(frameworks.get_plugins_dict())
        stub2plugin.update(misc.get_plugins_dict())

        if tool := stub2plugin.get(stub.strip().lower()):
            return tool
        else:
            cli.warn("Tool", formatting.h(stub), "is not available in ddueruem.", error=True)

    @classmethod
    @command(descs={"stub": "Tool to install"})
    def install(cls, stub):
        """Install a tool and its dependencies"""

        tool = cls._find_tool(stub)

        if tool is None:
            sys.exit(1)

        if tool.check():
            cli.say(
                formatting.check(),
                formatting.h(stub),
                formatting.good("is already installed"),
            )
        else:
            tool.install()
            if tool.check():
                cli.say(
                    formatting.check(),
                    formatting.h(stub),
                    formatting.good("was successfully installed"),
                )
            else:
                cli.error(
                    f"Installation for {formatting.h(stub)} failed!", error=True
                )
                sys.exit(1)


    @classmethod
    @command(
        verbatim=True,
        descs={"stub": "Tool to run", "args": "Passed to the tool unchanged"},
    )
    def run(cls, stub, *args):
        """Run a tool's own command line interface"""

        tool = cls._find_tool(stub)

        if tool is None:
            sys.exit(1)

        if not issubclass(tool, Executable):
            cli.say(formatting.h(stub), "does not have a CLI.", error=True)
            sys.exit(1)

        if not tool.check():
            cli.warn(formatting.h(stub), "is not installed.", error=True)
            sys.exit(1)

        code = tool.plain(shlex.join(args)).returncode

        # killed by a signal: report it the way a shell does
        sys.exit(code if code >= 0 else 128 - code)
