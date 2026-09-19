from util.cli import cli, formatting



def describe_error(error):
    """An exception with its type (a bare KeyError(5) would only read "5"),
    anything else as it is"""

    if isinstance(error, BaseException):
        return f"{type(error).__name__}: {error}"

    return error


class Result:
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

    def render(self):

        if self.success:
            cli.say(formatting.check(), self.time_split)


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

    def render(self):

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
        elif self.timeouted:
            cli.say(
                f'Compilation {formatting.warn("timed out")} ({formatting.h(self.meta.get("file_in"))}, {formatting.h(self.meta.get("compiler"))})'
            )
        else:
            cli.warn(describe_error(self.meta.get("error")))
