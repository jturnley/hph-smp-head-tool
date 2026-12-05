"""Progress lines for the long steps of a run, shared by the women's and men's sides, so the log keeps moving while
heads are read and converted: a line every few seconds and one when the step is done."""
import time

from i18n import tr, trn


class Ticker:
    """Call step() once per item. Every `every` seconds, and after the last item, `line(done, total)` (a translated
    sentence) is passed to `out`."""

    def __init__(self, total, line, out=print, every=5.0):
        self.total, self.line, self.out, self.every = total, line, out, every
        self.done = 0
        self.last = time.monotonic()

    def step(self, n=1):
        self.done += n
        now = time.monotonic()
        if self.done >= self.total or now - self.last >= self.every:
            self.last = now
            self.out(self.line(self.done, self.total))


def plugins_line(n):
    return trn("The load order has {n} active plugin.", "The load order has {n} active plugins.", n).format(n=n)


def found_line(n):
    return trn("Found {n} FaceGen head to check.", "Found {n} FaceGen heads to check.", n).format(n=n)


def checked_line(done, total):
    return tr("Checked {done} of {total} FaceGen heads…").format(done=done, total=total)


def converting_line(n):
    return trn("Converting {n} head…", "Converting {n} heads…", n).format(n=n)


def converted_line(done, total):
    return tr("Converted {done} of {total} heads…").format(done=done, total=total)


def duration(seconds):
    """A run's length in words: "4 min 05 s" or "38 s"."""
    s = int(round(seconds))
    if s < 60:
        return tr("{seconds} s").format(seconds=s)
    return tr("{minutes} min {seconds:02d} s").format(minutes=s // 60, seconds=s % 60)
