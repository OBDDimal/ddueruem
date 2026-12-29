from util.plugins import Executable
from util.runner import via_subprocess

from tempfile import NamedTemporaryFile


class UVLLANG(Executable):

    @classmethod
    def plain(cls, args):

        return via_subprocess(
            f"uvl2cnf {args}",
            debug = True,
            rc = None
        )

    @classmethod
    def uvl2dimacs(cls, file_in, file_out = None):

        with NamedTemporaryFile(suffix = ".dimacs") as fp:
            file_out = file_out if file_out is not None else fp.name
            call = via_subprocess(f'uvl2cnf {file_in} {file_out if file_out is not None else ""}')
        
        return call

    @classmethod
    def check(cls):
        # Installed via dependency
        return True
