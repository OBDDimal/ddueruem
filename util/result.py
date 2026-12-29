import sys
import traceback

from util.cli import cli, formatting

# exit code for a timeout, as used by timeout(1)
EXIT_TIMEOUT = 124


def describe_error(error):
    """An exception with its type (a bare KeyError(5) would only read "5"),
    anything else as it is"""

    if isinstance(error, BaseException):
        return f"{type(error).__name__}: {error}"

    return error


def error_line(error):
    """The last line of an error, which is where tools say what went wrong"""

    lines = str(describe_error(error) or "").strip().splitlines()

    return lines[-1] if lines else "unknown error"


class Result:
    # what failed, for the message of an unsuccessful result
    action = "Operation"

    def __init__(self, result=None, **kwargs):
        self._result = result

        meta = kwargs.get("meta")

        if meta is None:
            meta = kwargs

        if meta:
            for k, v in list(meta.items()):
                if v is None:
                    meta.pop(k)


        self._meta = meta if meta else {}
        self._success = False
        self._timeouted = False

        if meta is not None:
            self._success = meta.get("success", False)
            self._timeouted = meta.get("timeout", False)

    @property
    def success(self):
        return self._success

    @property
    def timeouted(self):
        return self._timeouted

    @property
    def result(self):
        return self._result

    @property
    def meta(self):
        return self._meta

    def add_time(self, name, time):
        if time:
            self.meta.setdefault("times", {})[name] = time

    def add_meta(self, key, value):
        self.meta[key] = value

    @property
    def time_total(self):

        time = sum([x for x in self.meta.get("times", {}).values() if x])
        time = f"{time:.2f}s" if time else ""

        if time is not None:
            return f"{formatting.bold(time)}"

    @property
    def time_split(self):

        times = self.meta.get("times", {})

        if len(times) <= 1:
            return self.time_total

        time = sum([x for x in times.values() if x])
        time = f"{time:.2f}s" if time else ""

        time_kc = times.get("time_kc")
        time_kc = f"{time_kc:.3f}s" if time_kc else time_kc

        time_pre = times.get("time_pre")
        time_pre = f"{time_pre:.3f}s" if time_pre else time_pre

        time_export = times.get("time_export")
        time_export = f"{time_export:.3f}s" if time_export else time_export

        times = [
            f"PRE: {time_pre}" if time_pre else "",
            f"KC: {time_kc}" if time_kc else "",
            f"EXPORT: {time_export}" if time_export else "",
        ]
        times = ", ".join([x for x in times if x])

        return f"{formatting.bold(time)} ({times})"

    def __str__(self):
        meta = self.meta

        if self.result is not None:
            return f'Result[Success: {self.success}, Timout: {self.timeout} {meta.get("file_in")} -> {meta.get("file_out")}'
        elif meta.get("timeout", False) is True:
            return f'Timeout ({meta.get("file_in")})'
        elif self.success:
            return f'Success {meta.get("file_in")} -> {meta.get("file_out")} ({self.time_split})'
        else:
            return (
                f'Emtpy Result (error: {describe_error(meta.get("error", ""))}) ({meta.get("file_in")})'
            )

    def render(self, verbose=False):

        if self.success:
            cli.say(formatting.check(), self.time_split)
        else:
            self.render_failure(verbose)

    def render_failure(self, verbose=False):
        """One line on stderr, the traceback too if verbose"""

        subject = ", ".join(
            str(self.meta[key]) for key in ("file_in", "compiler") if key in self.meta
        )

        if self.timeouted:
            cli.error(f"{self.action} timed out ({subject})", error=True)
            return

        error = self.meta.get("error")
        cli.error(f"{self.action} failed ({subject}): {error_line(error)}", error=True)

        if verbose and isinstance(error, BaseException):
            traceback.print_exception(error)

    def exit_on_failure(self):
        """For commands: exit with 1 after a failure, 124 after a timeout"""

        if not self.success:
            sys.exit(EXIT_TIMEOUT if self.timeouted else 1)


class ResultIterable(Result):

    def __len__(self):
        return len(self.result)

    def __iter__(self):
        return iter(self.result)

    def __str__(self):
        meta = self.meta

        if self.result is not None:
            return f'Result[{len(self.result)}] {meta.get("file_in")} -> {meta.get("file_out")}'
        elif self.timeouted:
            return f'Emtpy Result (t/o) ({meta.get("file_in")})'
        else:
            return (
                f'Emtpy Result (error: {describe_error(meta.get("error", ""))}) ({meta.get("file_in")})'
            )


class BDDResult(Result):
    action = "Compilation"

    def render(self, verbose=False):

        if self.success:
            if self.meta.get("interrupted"):
                cli.warn(
                    "Compilation was interrupted; remaining clauses saved to",
                    formatting.h(self.meta.get("remaining_clauses_file")),
                )

            cli.say(
                formatting.timeout() if self.meta.get("interrupted") else formatting.check(),
                f'{self.time_split}, Size: {self.meta.get("size", 0):,} nodes',
            )
        else:
            self.render_failure(verbose)
