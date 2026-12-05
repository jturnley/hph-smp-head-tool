"""Runs the jobs (women's heads, men's head and NPCs, morph extensions) one after another on a thread, sending
their printed output to the window."""
import re
import sys
import traceback

from PySide6.QtCore import QThread, Signal

import hph_smp_tool as tool

# English codes for how a job ended; the window turns them into text.
DONE, FAILED, MISSING, BLOCKED = "done", "failed", "missing", "blocked"


class _Stream:
    def __init__(self, emit, err):
        self.emit, self.err = emit, err

    def write(self, s):
        if s:
            self.emit(s, self.err)

    def flush(self):
        pass


class Worker(QThread):
    """jobs: [(kind, argv)] with kind "women", "men" or "morphs". Signals: log(text, is_error), job(index, kind),
    ended(index, kind, code, message), report(path)."""
    log = Signal(str, bool)
    job = Signal(int, str)
    ended = Signal(int, str, str, str)
    report = Signal(str)

    def __init__(self, jobs):
        super().__init__()
        self.jobs = jobs

    def _emit(self, text, err):
        self.log.emit(text, err)
        m = re.search(r"report: (.+\.csv)", text) or re.search(r"is in (.+\.csv)\.", text)
        if m:
            self.report.emit(m.group(1).strip())

    def run(self):
        old = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = _Stream(self._emit, False), _Stream(self._emit, True)
        try:
            for i, (kind, argv) in enumerate(self.jobs):
                self.job.emit(i, kind)
                code, msg = self._one(kind, argv)
                self.ended.emit(i, kind, code, msg)
                if code != DONE:
                    break
        finally:
            sys.stdout, sys.stderr = old

    def _one(self, kind, argv):
        errors = []
        if kind == "men":
            from hph_male_plus import cli as male
            # the men's tool prints its errors to stderr and returns a code
            grab = sys.stderr
            sys.stderr = _Stream(lambda s, e: (errors.append(s), self._emit(s, True)), True)
            try:
                rc = male.main(argv)
            except SystemExit as e:
                rc = e.code or 0
            except Exception as e:  # noqa: BLE001 (shown to the user, with the traceback in the log)
                traceback.print_exc()
                return FAILED, f"{type(e).__name__}: {e}"
            finally:
                sys.stderr = grab
            return (DONE, "") if not rc else (FAILED, "".join(errors).strip())
        try:
            tool.main(argv)
            return DONE, ""
        except tool.MissingRequirement as e:
            return MISSING, str(e)
        except tool.GeneratedOutputEnabled as e:
            return BLOCKED, str(e)
        except (tool.ToolError, SystemExit) as e:
            return FAILED, str(e)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            return FAILED, f"{type(e).__name__}: {e}"
