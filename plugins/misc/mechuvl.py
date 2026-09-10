import shutil
from os import makedirs, path

import config as CONFIG
from util.plugins import GitDependency, Executable, Install, Installable, ToolDependency
from util.runner import via_subprocess

STUB = "mech-uvl"
URL = "https://github.com/mech-uvl/mech-uvl"

EXE_PATH = path.join(CONFIG.TOOLS_DIR, STUB, STUB)


class MECHUVL(Installable, Executable):

    @classmethod
    def plain(cls, args):

        via_subprocess(
            f"{EXE_PATH} {args}",
            debug = True,
            rc = None
        )


    @classmethod
    def build(cls):
        """
        Implements build from Installable, builds mechuvl after all dependencies have been procured
        """

        source_dir = path.join(CONFIG.CACHE_DIR, STUB)
        tool_dir = path.join(CONFIG.TOOLS_DIR, STUB)

        via_subprocess("git submodule update --init --recursive", cwd = source_dir)
        via_subprocess("dotnet publish src/tool/MechUvl.Tool.csproj -c Release -r linux-x64 --self-contained true -p:PublishSingleFile=true -o ./dist", cwd = source_dir)

        makedirs(tool_dir, exist_ok = True)
        shutil.copy2(path.join(source_dir, "dist", "mech-uvl"), tool_dir)



    @classmethod
    def check(cls):
        """Implements check from Installable, tests if mechuvl is installed correctly"""

        if not path.exists(EXE_PATH):
            return False

        call = via_subprocess(EXE_PATH, rc = 0)

        return call.stdout.startswith("mech-uvl tool")

    @classmethod
    def get_installable(cls):
        """Generates the install package for mechuvl"""

        return Install(
            stub=STUB,
            dependencies=[
                GitDependency(target=f"{STUB}", url=URL),
                ToolDependency("dafny")
            ],
            cls=cls,
        )
