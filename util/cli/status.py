"""Live terminal status display for run_for sessions, backed by rich.

The live region is deliberately bounded: a progress bar plus one row per
*currently running* job (at most ``max_workers`` of them). Each job's result
is printed once, above the live region, so finished work lands in ordinary
scrollback instead of a table that is rebuilt every frame - a run_for over
thousands of args stays O(running) to render.
"""

import time as _time

from rich.console import Group
from rich.live import Live
from rich.progress import BarColumn, MofNCompleteColumn, Progress
from rich.spinner import Spinner
from rich.table import Table
from rich.text import Text


class _DynamicRenderable:
    """Delegates to StatusDisplay._render() on every Live refresh tick."""

    def __init__(self, display):
        self._display = display

    def __rich_console__(self, console, options):
        yield from console.render(self._display._render(), options)


def _label(arg):
    """Short display label for a run_for argument.

    run_for unpacks a tuple element as ``fn(*arg)``, so show the arg(s)
    themselves rather than the ``('foo',)`` tuple repr.
    """
    if isinstance(arg, tuple):
        arg = arg[0] if len(arg) == 1 else " ".join(str(a) for a in arg)
    text = str(arg)
    return "…" + text[-59:] if len(text) > 60 else text


class StatusDisplay:
    """Context-manager that shows a live run_for progress display.

    Auto-refreshes at 20 fps via rich's Live background thread; just call
    :meth:`set_running` and :meth:`set_done` as jobs change state.

    Parameters
    ----------
    args:
        The argument list passed to run_for (used for row labels).
    """

    def __init__(self, args):
        self._labels = [_label(arg) for arg in args]
        self._running = {}  # slot index -> perf_counter start time
        self._done = 0
        self._spinner = Spinner("dots")
        self._progress = Progress(
            BarColumn(bar_width=30),
            MofNCompleteColumn(),
            auto_refresh=False,
        )
        self._task = self._progress.add_task("", total=len(self._labels))
        self._live = Live(_DynamicRenderable(self), refresh_per_second=20)

    def __enter__(self):
        self._live.__enter__()
        return self

    def __exit__(self, *exc):
        self._live.__exit__(*exc)

    def log(self, *args, **kwargs):
        """Print above the live region (into normal scrollback)."""
        self._live.console.print(*args, **kwargs)

    def set_running(self, i, t0):
        """Mark slot *i* as running, started at perf_counter time *t0*."""
        self._running[i] = t0

    def set_done(self, i, result, wall_elapsed=0.0):
        """Mark slot *i* finished and print its result line to scrollback.

        *wall_elapsed* is the parent-side wall time for the job (process
        startup + fn + any subprocess calls) - the accurate total duration.
        """
        self._running.pop(i, None)
        self._done += 1
        self._progress.update(self._task, completed=self._done)
        self.log(self._result_line(self._labels[i], result, wall_elapsed))

    @staticmethod
    def _result_line(label, result, wall_elapsed):
        if result.timed_out:
            style = "blue"
            return Text.assemble(("⏱ ", style), (label, style),
                                 (f"  timeout ({wall_elapsed:.1f}s)", style))
        if result.error is not None:
            return Text.assemble(("✗ ", "bold red"), (label, "red"),
                                 (f"  {result.error}", "red"))
        return Text.assemble(("✓ ", "bold green"), (label, "green"),
                             (f"  ({wall_elapsed:.2f}s)", "green"))

    def _render(self):
        now = _time.perf_counter()
        table = Table(box=None, show_header=False, padding=(0, 1))
        for i, t0 in sorted(self._running.items(), key=lambda kv: kv[1]):
            table.add_row(
                self._spinner.render(now),
                Text(self._labels[i]),
                Text(f"({now - t0:.1f}s)", style="dim"),
            )
        return Group(self._progress, table)
