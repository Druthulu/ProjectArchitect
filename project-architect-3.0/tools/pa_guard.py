#!/usr/bin/env python
"""pa_guard.py -- run one long command under a guard: a stall stop, progress, a status file (3.34).

    PY tools/pa_guard.py --log <file> --estimate <seconds> [--stall-min 10] [--cpu-pct 5] [--sample 15]
                         [--grace 10] [--tail 30] -- <cmd> [args...]
    PY tools/pa_guard.py --release <file>    the run goes on without the shell that started it, which ends at once
    PY tools/pa_guard.py --wait <file>       takes a run over: ends when it ends, as the shell that started it would
    PY tools/pa_guard.py --stop <file>       stops a run

3.37.3, the handover: the guard and its run live in a process of their own; the shell the agent started only waits for
them. So a run can change hands: the coder releases it (its shell ends while its cache is warm, so the run's end never
wakes it), the expert waits for it with a shell of its own. Without a release nothing changed: a waiting shell that is
stopped or killed stops the run (`<file>.guard.wait`, the waiting process's id; `.release` and `.stop`, the requests).

Starts <cmd> in a new process group (POSIX: a new session; Windows: CREATE_NEW_PROCESS_GROUP and a job object with
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE, the child assigned at once), stdin closed, stdout and stderr appended to --log
(folders made), PYTHONUNBUFFERED=1. Its first output line, at once: `pa_guard: status <status file's absolute path>`
(3.34.2: the statusline and the stop line find the file from the shell's output, however the command was written).
Every --sample seconds: the run's CPU time, its group and every process started under it, one that started its own
session or group included (3.34.2; Linux/WSL: /proc, utime+stime and the reaped children's cutime+cstime; macOS:
`ps -A -o pid=,ppid=,pgid=,stat=,time=`; Windows: the job's basic accounting), so cores = dCPU / dwall; the log's
size; new log text read for `PROGRESS:` lines (`n/m`, commas allowed; `<count> <word> left`), one pace point per
sample, the last 20 kept.
ETA: from progress when two points span 60 s or more, else estimate - elapsed while the estimate lasts (then none);
`eta_basis` says which. 3.37.4: the pace runs up to now, so the time left grows while a count stands still; none while the outermost of nested counts is still 0 (the inner one says nothing yet about
the whole run); `least_s` then says how long the count at work needs by its own pace: the run can't end before that.
3.39.1: a count that starts when every other one is full is the run's next stage, timed by its own pace.
A count can say what the run does now: `PROGRESS: final 13/22: checking the cookbook index` (3.39.2, the developer: a bare
`checks 3/20` "means nothing"); its label, the word before the number, stays the same from step to step. A run whose
counts were full for its last REMIND_S or longer ends with a line asking for that.
Stall: cores under --cpu-pct/100 and nothing new in the log, both for --stall-min minutes (3.36.11: a `PROGRESS:` line
repeating its count's last text is nothing new, so a reporter printing the same count on a timer hides no stall):
`PA_GUARD STALL ...` appended
to the log, the run stopped, its group and its processes outside it (TERM, then KILL after --grace; Windows:
CTRL_BREAK, then TerminateJobObject), exit 124. The stall is the only stop: 3.34.2 removed the overrun stop (twice
the estimate, exit 125); a long run is never cut off for its time. Else the command's own exit code.
Status file `<log>.guard.json` (atomic, each sample and the end): v, cmd, log, pid, started, estimate, updated, state
(running|done|stalled|stopped), rc, cores, log_bytes, progress {text, n, m, left, unit, label, at} | null,
run (3.37.3: this start's id) and guard_pid, levels [{label, text, n, m, left, at}] (3.34.4: nested counts, outermost first; 3.39.1: those of
the stage at work), progress_new (3.36.11: when a count last changed, else null; the statusline's "no progress" mark),
output_new (3.39.1: when the log last held anything new, a repeated count aside, else null; its "no output" mark), eta_s, eta_basis, least_s (3.37.4), last_line, ended, reason. Prints at the end `pa_guard: rc <n> · <elapsed> · <state>` and the log's last --tail lines.
Contract: docs/pa3-build/3.3/3.34-shell-status-and-titles.md C1. Stdlib only.
"""

import argparse
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time
import uuid

try:                          # UTF-8 output even when not started with -X utf8; LF on Windows too
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", newline="\n")
except Exception:
    pass

WINDOWS = os.name == "nt"
RC_STALL = 124
KEEP_POINTS = 20
# Signals that stop the guard's whole run (TaskStop sends TERM/KILL to the shell on POSIX). On Windows TaskStop
# terminates the guard outright and the job object (KILL_ON_JOB_CLOSE) takes the children with it; a Ctrl+C or
# Ctrl+Break the guard receives is handled like POSIX SIGINT.
STOP_SIGNALS = ("SIGINT", "SIGBREAK") if WINDOWS else ("SIGTERM", "SIGINT", "SIGHUP")
PACE_SPAN_S = 60
READ_CAP = 1 << 20            # new log text read per sample at most (the newest MiB)
PROGRESS_RE = re.compile(r"^\s*PROGRESS:\s*(.*)")
PAIR_RE = re.compile(r"(\d[\d,]*)\s*/\s*(\d[\d,]*)")
LEFT_RE = re.compile(r"(\d[\d,]*)\s+([A-Za-z_][\w-]*)\s+left\b")
MAX_LEVELS = 3                # 3.34.4: nested counts kept (outermost first)
REMIND_S = 300                # 3.39.2: counts full this long before the end: the work after them had none (reminder)


def _int(s):
    return int(s.replace(",", ""))


def parse_progress(line):
    """A `PROGRESS:` line -> {text, n, m, left, unit, label} (absent parts None); any other line -> None.
    3.34.4: `label` names the count (`batches` in `batches 2/7`, `keys` in `keys 41/187`, the unit of `<n> <unit>
    left`), so nested counts keep a level each."""
    mo = PROGRESS_RE.match(line)
    if not mo:
        return None
    text = mo.group(1).strip()
    p = {"text": text[:200], "n": None, "m": None, "left": None, "unit": None, "label": ""}
    pair = PAIR_RE.search(text)
    if pair:
        p["n"], p["m"] = _int(pair.group(1)), _int(pair.group(2))
        before = text[:pair.start()].strip().rstrip(":").strip()
        after = text[pair.end():].split()
        p["label"] = (before or (after[0] if after else "")).lower()
    left = LEFT_RE.search(text)
    if left:
        p["left"], p["unit"] = _int(left.group(1)), left.group(2)
        p["label"] = p["label"] or left.group(2).lower()
    return p


def _full(lv):
    """A count that has reached its end: `8/8`, `0 rows left`."""
    if lv.get("n") is not None and lv.get("m") is not None:
        return lv["n"] >= lv["m"]
    return lv.get("left") == 0


def take_level(levels, p):
    """3.34.4: `p` into `levels` (a list, outermost first, in order of each label's first line, at most MAX_LEVELS).
    A level whose count moves clears the levels inside it until they print again, so a finished inner count is never
    read against the next outer step.
    3.39.1 (bfm: `overlays`, `base-units`, `baseo-objects`, `newo-objects` one after another, the fourth never got a
    place): a new count that starts when every other one is full is the run's next stage, not a share of the last one:
    the finished ones go (3.39.2: all of them; the row says what the run does now)."""
    for i, lv in enumerate(levels):
        if lv["label"] == p["label"]:
            if lv.get("n") != p.get("n"):
                for inner in levels[i + 1:]:
                    inner.update(text=None, n=None, m=None, left=None)
            lv.update(p)
            return
    counts = [lv for lv in levels if lv.get("n") is not None or lv.get("left") is not None]
    if counts and all(_full(lv) for lv in counts):
        del levels[:]
    if len(levels) < MAX_LEVELS:
        levels.append(dict(p))


def _counted(levels):
    return [lv for lv in levels if lv.get("n") is not None and lv.get("m")]


def overall_fraction(levels):
    """3.34.4: the done fraction of nested `n/m` levels (an outer step plus the inner share of it); None without a count."""
    counted = _counted(levels)
    f = 0.0
    for lv in reversed(counted):
        f = (lv["n"] + min(1.0, max(0.0, f))) / float(lv["m"])
    return min(1.0, max(0.0, f)) if counted else None


def _pace_left(points, goal, now=None):
    """Seconds left to `goal` by the pace of (at, value) points, one per change; None when they span under PACE_SPAN_S
    or don't rise. 3.37.4 (bfm: `keys 181/566` stood still for 9 minutes, the time left with it): a count that takes
    longer than its steps did so far is slower by that much, so the time left grows while nothing moves; one that is
    full and stands says nothing about what the run still does."""
    if len(points) < 2:
        return None
    span = float(points[-1][0] - points[0][0])
    late = max(0.0, (now or points[-1][0]) - points[-1][0] - span / (len(points) - 1))
    done, left = points[-1][1] - points[0][1], goal - points[-1][1]
    if span + late < PACE_SPAN_S or done <= 0 or (left <= 0 and late >= PACE_SPAN_S):
        return None
    return max(0, int(round(left * (span + late) / done)))


def compute_eta(points, estimate, elapsed, fractions=(), now=None):
    """(eta_s, basis): from the pace when two points span PACE_SPAN_S or more, else from the estimate. 3.34.4: with
    nested counts, from the pace of the overall fraction (`fractions`: (at, fraction) points), which the inner count moves."""
    nm = [p for p in points if p.get("n") is not None and p.get("m") is not None]
    lf = [p for p in points if p.get("left") is not None]
    for pts, goal in ((fractions, 1.0), ([(p["at"], p["n"]) for p in nm], nm[-1]["m"] if nm else 0),
                      ([(p["at"], -p["left"]) for p in lf], 0)):
        left = _pace_left(pts, goal, now)
        if left is not None:
            return left, "progress"
    if elapsed >= estimate:       # 3.34.2: past its estimate a run goes on; no countdown it no longer has
        return None, None
    return int(round(estimate - elapsed)), "estimate"


class Pace(object):
    """The time left by a run's counts, one `add` per sample.
    3.37.4 (bfm: `keys 0/566`, `rounds 0/1`, `wide-plans 53/374` printed one after another, not nested: 2,792 h left, and its
    coder was told to hand over on that): whether an inner count is a share of the outermost one shows only when the outermost
    moves. While it is 0 there is no time left, only `least_s`; when it first moves, the points taken before it are dropped
    (kept, they still said 493 h at `keys 181/566`).
    3.39.1: a full count before others is a finished stage: what follows is timed by its own pace, from its own start."""

    def __init__(self, estimate):
        self.estimate = estimate
        self.at_work = None       # 3.39.1: the label of the outermost count that isn't a finished stage
        self.points = []          # the last KEEP_POINTS counts, one per change
        self.fractions = []       # 3.34.4: (at, f) points of the overall fraction, one per change
        self.stage = []           # 3.37.4: the same for the count at work while the outermost is 0
        self.stage_of = None      # its label
        self.nested = False       # two counted levels were seen
        self.outer = 0            # the outermost of them at the last sample

    def add(self, latest, levels, now, elapsed):
        """`latest`: this sample's newest count or None. Returns (eta_s, eta_basis, least_s)."""
        if latest and not (self.points and all(latest.get(k) == self.points[-1].get(k) for k in ("label", "n", "m", "left"))):
            self.points.append(latest)
            del self.points[:-KEEP_POINTS]
        counted = _counted(levels)
        while len(counted) > 1 and _full(counted[0]):
            counted = counted[1:]
        if counted and counted[0]["label"] != self.at_work:
            if self.at_work is not None:                    # the next stage: nothing of the last one's pace
                self.points = [p for p in self.points[-1:] if p["label"] == counted[0]["label"]]
                self.fractions, self.stage, self.stage_of, self.nested, self.outer = [], [], None, False, 0
            self.at_work = counted[0]["label"]
        self.nested = self.nested or len(counted) >= 2
        if self.nested and counted:
            outer, self.outer = self.outer, counted[0]["n"]
            if self.outer == 0:
                return None, None, self._least(counted, now)
            if outer == 0 or self.outer < outer:            # it moved for the first time, or started over
                self.fractions, self.stage = [], []
            # one level is left when the outermost moves, until an inner one prints again: its own share goes on
            f = overall_fraction(counted)
            if not self.fractions or f > self.fractions[-1][1]:             # never backwards (an inner count printed first)
                self.fractions.append((now, f))
                del self.fractions[:-KEEP_POINTS]
            return compute_eta((), self.estimate, elapsed, self.fractions, now) + (None,)
        return compute_eta(self.points, self.estimate, elapsed, now=now) + (None,)

    def _least(self, counted, now):
        """Seconds left of the levels from the first one that has moved, by their own pace; None while that isn't known."""
        while counted and counted[0]["n"] == 0:
            counted = counted[1:]
        if not counted:
            return None
        f = overall_fraction(counted)
        if counted[0]["label"] != self.stage_of or (self.stage and f < self.stage[-1][1]):
            self.stage, self.stage_of = [], counted[0]["label"]
        if not self.stage or f > self.stage[-1][1]:
            self.stage.append((now, f))
            del self.stage[:-KEEP_POINTS]
        return _pace_left(self.stage, 1.0, now)


def fmt_elapsed(s):
    s = int(s)
    if s >= 3600:
        return "%dh %02dm" % (s // 3600, s % 3600 // 60)
    if s >= 60:
        return "%dm %02ds" % (s // 60, s % 60)
    return "%ds" % s


# --- the run's CPU ---------------------------------------------------------------------------------------------
# 3.34.2 (bfm: its watchdog.py starts each batch with start_new_session=True, so the work left the guard's group: the
# guard read 0.001 cores and stopped a busy run as a stall): the run is the guard's group and every process started
# under it, found by parent pid, whatever group or session it moved to.

def _table_proc():
    """Linux/WSL: {pid: (ppid, pgrp, CPU seconds with its reaped children's, zombie)} from /proc."""
    tck = float(os.sysconf("SC_CLK_TCK"))
    table = {}
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            with open("/proc/%s/stat" % name, "rb") as fh:
                raw = fh.read().decode("ascii", "replace")
        except OSError:
            continue
        f = raw[raw.rfind(")") + 2:].split()      # f[0] is field 3 (state), f[1] ppid, f[2] pgrp
        try:
            cpu = (int(f[11]) + int(f[12]) + int(f[13]) + int(f[14])) / tck   # utime stime cutime cstime
            table[int(name)] = (int(f[1]), int(f[2]), cpu, f[0] == "Z")
        except (IndexError, ValueError):
            continue
    return table


def _ps_time(t):
    days = 0
    if "-" in t:
        d, t = t.split("-", 1)
        days = int(d)
    secs = 0.0
    for part in t.split(":"):
        secs = secs * 60 + float(part)
    return days * 86400 + secs


def _table_ps():
    """macOS (no /proc): the same table from `ps`; None when it cannot run."""
    try:
        out = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,pgid=,stat=,time="], stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    table = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) != 5:
            continue
        try:
            table[int(parts[0])] = (int(parts[1]), int(parts[2]), _ps_time(parts[4]), parts[3].startswith("Z"))
        except ValueError:
            continue
    return table


def _table():
    return _table_proc() if os.path.isdir("/proc/self") else _table_ps()


def run_members(table, pgid):
    """The run's pids: the group's and every descendant of them (by parent pid), one in its own group included."""
    kids = {}
    for pid, row in table.items():
        kids.setdefault(row[0], []).append(pid)
    members = set(pid for pid, row in table.items() if row[1] == pgid)
    stack = list(members)
    while stack:
        for child in kids.get(stack.pop(), ()):
            if child not in members:
                members.add(child)
                stack.append(child)
    return members


class _Job(object):
    """Windows: a kill-on-close job object holding the child and everything it starts."""

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.ct = ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        k.CreateJobObjectW.restype = wintypes.HANDLE
        k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
        k.SetInformationJobObject.restype = wintypes.BOOL
        k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        k.AssignProcessToJobObject.restype = wintypes.BOOL
        k.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
                                                ctypes.POINTER(wintypes.DWORD)]
        k.QueryInformationJobObject.restype = wintypes.BOOL
        k.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        k.TerminateJobObject.restype = wintypes.BOOL
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.CloseHandle.restype = wintypes.BOOL
        self.k = k

        class IO(ctypes.Structure):
            _fields_ = [(n, ctypes.c_ulonglong) for n in (
                "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

        class Basic(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                        ("SchedulingClass", wintypes.DWORD)]

        class Ext(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", Basic), ("IoInfo", IO),
                        ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

        class Acct(ctypes.Structure):
            _fields_ = [("TotalUserTime", ctypes.c_int64), ("TotalKernelTime", ctypes.c_int64),
                        ("ThisPeriodTotalUserTime", ctypes.c_int64), ("ThisPeriodTotalKernelTime", ctypes.c_int64),
                        ("TotalPageFaultCount", wintypes.DWORD), ("TotalProcesses", wintypes.DWORD),
                        ("ActiveProcesses", wintypes.DWORD), ("TotalTerminatedProcesses", wintypes.DWORD)]

        self.Acct = Acct
        self.h = k.CreateJobObjectW(None, None)
        if not self.h:
            raise OSError(ctypes.get_last_error(), "CreateJobObjectW")
        ext = Ext()
        ext.BasicLimitInformation.LimitFlags = 0x2000          # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not k.SetInformationJobObject(self.h, 9, ctypes.byref(ext), ctypes.sizeof(ext)):   # ExtendedLimit
            err = ctypes.get_last_error()
            k.CloseHandle(self.h)
            raise OSError(err, "SetInformationJobObject")

    def assign(self, proc):
        if not self.k.AssignProcessToJobObject(self.h, int(proc._handle)):
            raise OSError(self.ct.get_last_error(), "AssignProcessToJobObject")

    def cpu(self):
        a = self.Acct()
        if not self.k.QueryInformationJobObject(self.h, 1, self.ct.byref(a), self.ct.sizeof(a), None):  # BasicAcct
            return None
        return (a.TotalUserTime + a.TotalKernelTime) / 1e7      # 100 ns units

    def terminate(self):
        return bool(self.k.TerminateJobObject(self.h, 1))


def run_cpu(pgid, job):
    """CPU seconds the run has used (its group and every process started under it), or None when it cannot be read.
    Windows: the job holds every process the child starts."""
    try:
        if WINDOWS:
            return job.cpu() if job else None
        table = _table()
        if table is None:
            return None
        return sum(table[pid][2] for pid in run_members(table, pgid))
    except Exception:
        return None


# --- stopping --------------------------------------------------------------------------------------------------

def _group_alive(pgid):
    try:
        os.killpg(pgid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def _outside(pgid):
    """3.34.2: the run's live processes outside its group (a child that started its own session or group)."""
    try:
        table = _table()
    except Exception:
        return set()
    if not table:
        return set()
    return set(pid for pid in run_members(table, pgid) if table[pid][1] != pgid and not table[pid][3])


def _signal_run(pgid, pids, sig):
    try:
        os.killpg(pgid, sig)
    except (ProcessLookupError, PermissionError):
        pass
    for pid in pids:
        try:
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError):
            pass


def _any_alive(pids):
    """Whether any of `pids` still runs (a zombie has ended)."""
    if not pids:
        return False
    try:
        table = _table()
    except Exception:
        table = None
    if table is not None:
        return any(pid in table and not table[pid][3] for pid in pids)
    for pid in pids:
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            continue
        except PermissionError:
            return True
    return False


def stop_group(proc, job, grace):
    """Stops the whole run. POSIX: the group, and (3.34.2) every process of the run outside it, found before the
    group goes (once its parent dies an orphan is no one's descendant) and again while the grace runs; only pids
    found as the run's descendants are signalled."""
    deadline = time.time() + grace
    if WINDOWS:
        try:
            os.kill(proc.pid, signal.CTRL_BREAK_EVENT)
        except Exception:
            pass
        try:
            proc.wait(timeout=grace)
        except subprocess.TimeoutExpired:
            pass
        if not (job and job.terminate()):
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        proc.wait()
        return
    pgid = proc.pid
    seen = _outside(pgid)
    _signal_run(pgid, seen, signal.SIGTERM)
    while time.time() < deadline:
        new = _outside(pgid) - seen
        if new:
            seen |= new
            _signal_run(pgid, new, signal.SIGTERM)
        if proc.poll() is not None and not _group_alive(pgid) and not _any_alive(seen):
            break
        time.sleep(0.1)
    _signal_run(pgid, seen | _outside(pgid), signal.SIGKILL)
    proc.wait()


# --- the log and the status file -------------------------------------------------------------------------------

def _size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def read_tail(path, nlines, chunk=256 * 1024):
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            end = fh.tell()
            fh.seek(max(0, end - chunk))
            data = fh.read()
    except OSError:
        return []
    lines = data.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if end > chunk:
        lines = lines[1:]
    while lines and not lines[-1].strip():
        lines.pop()
    return lines[-nlines:] if nlines > 0 else []


def last_line(path):
    lines = [ln for ln in read_tail(path, 50, 8192) if ln.strip()]
    return lines[-1].strip()[:200] if lines else None


def write_status(path, status):
    tmp = "%s.tmp%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(status, fh, ensure_ascii=False)
        fh.write("\n")
    for i in range(5):            # Windows: a reader holding the file open makes the replace fail for a moment
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if i == 4:
                raise
            time.sleep(0.05)


class LogReader(object):
    """Reads the log's new text from an offset; yields the complete lines."""

    def __init__(self, path):
        self.path = path
        self.off = _size(path)
        self.buf = ""

    def lines(self, final=False):
        size = _size(self.path)
        if size < self.off:
            self.off = 0
        if size > self.off:
            if size - self.off > READ_CAP:
                self.off, self.buf = size - READ_CAP, ""
            try:
                with open(self.path, "rb") as fh:
                    fh.seek(self.off)
                    data = fh.read(size - self.off)
            except OSError:
                data = b""
            self.off += len(data)
            self.buf += data.decode("utf-8", "replace")
        parts = self.buf.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        self.buf = "" if final else parts.pop()
        return parts


def _stdout_is(path):
    """3.34.3 (bfm: `… pa_guard.py --log X … -- … > X`): whether the guard's own output is its log. That output
    writes from the file's start (`>` does not append), so its closing lines would overwrite the log's first part."""
    try:
        mine, log = os.fstat(sys.stdout.fileno()), os.stat(path)
    except (OSError, ValueError, AttributeError):
        return False
    return mine.st_ino != 0 and (mine.st_dev, mine.st_ino) == (log.st_dev, log.st_ino)


def _say(log, own, lines):
    """The guard's own lines: appended to the log when its output is the log (`own`), else to its output."""
    text = "".join(ln + "\n" for ln in lines)
    if own:
        with open(log, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        return
    sys.stdout.write(text)
    sys.stdout.flush()


def append_log(path, text):
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write("\n" + text + "\n")


# --- main ------------------------------------------------------------------------------------------------------

class _Stopped(Exception):
    """Raised by the stop-signal handler to break the sampling loop out of `proc.wait`."""


def _arm_stop_signals(caught):
    """Installs the stop handlers: the first signal is recorded in `caught` and raises _Stopped; later ones and any
    after `caught.append(None)` (disarmed) are ignored, so the group's stop is never cut short."""
    def on_signal(signum, frame):
        if not caught:
            caught.append(signum)
            raise _Stopped()
    for name in STOP_SIGNALS:
        sig = getattr(signal, name, None)
        if sig is not None:
            try:
                signal.signal(sig, on_signal)
            except (OSError, ValueError):
                pass


def parse_args(argv):
    if "--" not in argv:
        sys.stderr.write("pa_guard: usage: pa_guard.py --log <file> --estimate <s> [options] -- <cmd> [args...]\n"
                         "       or: pa_guard.py --release|--wait|--stop <the run's log>\n")
        sys.exit(2)
    i = argv.index("--")
    ap = argparse.ArgumentParser(prog="pa_guard.py", description="Run one command under PA3's guard.")
    ap.add_argument("--log", required=True)
    ap.add_argument("--estimate", type=float, required=True, help="expected seconds")
    ap.add_argument("--stall-min", type=float, default=10.0)
    ap.add_argument("--cpu-pct", type=float, default=5.0)
    ap.add_argument("--sample", type=float, default=15.0)
    ap.add_argument("--grace", type=float, default=10.0)
    ap.add_argument("--tail", type=int, default=30)
    ap.add_argument("--run-id", default="", help=argparse.SUPPRESS)      # the guard's own second process
    a = ap.parse_args(argv[:i])
    a.cmd = argv[i + 1:]
    if not a.cmd:
        ap.error("no command after --")
    return a


# --- 3.37.3: the run's own process, and the shells that wait for it ---------------------------------------------

TICK_S = 1.0                  # how often the guard looks for a request and at its waiting shell
START_S = 30.0                # how long a start waits for the guard's own process
WAIT_EXT, RELEASE_EXT, STOP_EXT = ".guard.wait", ".guard.release", ".guard.stop"


def _read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except (OSError, ValueError):
        return ""


def _write(path, text):
    tmp = "%s.tmp%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text + "\n")
    os.replace(tmp, path)


def _drop(*paths):
    for path in paths:
        try:
            os.remove(path)
        except OSError:
            pass


def read_status(log):
    """The run's status file, {} when missing or mid-replace."""
    try:
        d = json.loads(_read(log + ".guard.json") or "{}")
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def pid_alive(pid):
    """Whether process `pid` runs (a POSIX zombie, ended and not yet collected, does not)."""
    if not pid or pid <= 0:
        return False
    if WINDOWS:
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = ctypes.c_void_p
        k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        h = k.OpenProcess(0x00100000, False, int(pid))       # SYNCHRONIZE
        if not h:
            return ctypes.get_last_error() == 5              # access denied: it is there
        try:
            return k.WaitForSingleObject(h, 0) == 0x102      # WAIT_TIMEOUT: still running
        finally:
            k.CloseHandle(h)
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    try:
        with open("/proc/%d/stat" % int(pid), encoding="utf-8", errors="replace") as fh:
            return fh.read().rpartition(")")[2].split()[0] not in ("Z", "X")
    except (OSError, IndexError):
        pass
    if sys.platform == "darwin":
        r = subprocess.run(["ps", "-o", "stat=", "-p", str(int(pid))], capture_output=True, text=True)
        return bool(r.stdout.strip()) and not r.stdout.strip().startswith("Z")
    return True


def _int_or_0(text):
    try:
        return int(text)
    except ValueError:
        return 0


class Requests(object):
    """The guard's side: a stop asked for (`--stop`, or a waiting shell told to stop), or its waiting shell gone without a
    release, seen twice in a row."""

    def __init__(self, log):
        self.log, self.gone = log, 0

    def stop(self):
        """(exit code, reason, the log's words) when the run must stop, else None."""
        asked = _read(self.log + STOP_EXT)
        if asked:
            n = _int_or_0(asked) or 15
            return 128 + n, "stopped by a request", "stopped by a signal (%s)" % signal.Signals(n).name
        if os.path.exists(self.log + RELEASE_EXT):
            self.gone = 0
            return None
        pid = _int_or_0(_read(self.log + WAIT_EXT))
        self.gone = self.gone + 1 if pid and not pid_alive(pid) else 0
        return (143, "its shell was stopped", "its shell was stopped") if self.gone >= 2 else None


def listen(log):
    """A waiting shell told to stop passes it on to the guard: as ever, stopping the shell stops the run. Returns the list
    the signal is kept in."""
    caught = []

    def on_signal(signum, frame):
        if not caught:
            caught.append(signum)
            _write(log + STOP_EXT, str(int(signum)))
    for name in STOP_SIGNALS:
        sig = getattr(signal, name, None)
        if sig is not None:
            try:
                signal.signal(sig, on_signal)
            except (OSError, ValueError):
                pass
    return caught


def free(log):
    """Whether a new run may start on `log`. A run whose shell was just stopped is stopped first and waited out: seeing the
    new shell, it would go on beside the new run. One still waited for, or released, is at work: no second run."""
    s = read_status(log)
    if s.get("state") != "running" or not pid_alive(s.get("guard_pid")):
        return True
    if os.path.exists(log + RELEASE_EXT) or pid_alive(_int_or_0(_read(log + WAIT_EXT))):
        return False
    _write(log + STOP_EXT, "15")
    end = time.time() + 60
    while time.time() < end:
        if read_status(log).get("state") != "running" or not pid_alive(s.get("guard_pid")):
            return True
        time.sleep(0.1)
    return False


def start(argv, log):
    """Starts the guard's own process for this run; returns the run's id, or None when it did not come up."""
    run = uuid.uuid4().hex[:12]
    _write(log + WAIT_EXT, str(os.getpid()))
    args = [sys.executable, "-X", "utf8", os.path.abspath(__file__), "--run-id", run] + argv
    with open(log, "ab") as err:                             # an error of the guard's own goes into the log
        kw = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err, close_fds=True)
        if WINDOWS:   # a hidden console (none at all would open a window per command), outside the shell's job object
            flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
            try:
                p = subprocess.Popen(args, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **kw)
            except OSError:                                  # a job that lets nothing out: as the guard always was
                p = subprocess.Popen(args, creationflags=flags, **kw)
        else:
            p = subprocess.Popen(args, start_new_session=True, **kw)
    end = time.time() + START_S
    while time.time() < end:
        if read_status(log).get("run") == run:
            return run
        if p.poll() is not None and read_status(log).get("run") != run:
            return None
        time.sleep(0.05)
    return None


def reminder(s):
    """3.39.2 (bfm: nine `make tools-health` runs, each 11 minutes at work past its only count, none ever changed): the line
    for the coder at the end of a run whose counts were all full for its last REMIND_S or longer; [] for any other."""
    counts = [c for c in (s.get("levels") or []) + [s.get("progress") or {}]
              if c.get("n") is not None or c.get("left") is not None]
    if s.get("state") != "done" or not s.get("ended") or not s.get("progress_new") or not counts \
            or not all(_full(c) for c in counts) or s["ended"] - s["progress_new"] < REMIND_S:
        return []
    return ["pa_guard: every count was full for the last %s of this run's %s, and nothing said what it was doing. Before it runs "
            "again, make that work print a line as each step starts: `PROGRESS: final <done>/<steps>: <what it does now, in "
            "plain words>`" % (fmt_elapsed(s["ended"] - s["progress_new"]), fmt_elapsed(s["ended"] - s["started"]))]


def wait_run(log, own, run, tail, caught):
    """A waiting shell (`caught`: listen()'s): until the run ends (its exit code), is released or taken over by another (0)."""
    began, lost = time.time(), 0
    while True:
        s = read_status(log)
        if s and s.get("run") != run:
            _say(log, own, ["pa_guard: another run writes this log now"])
            return 1
        if s and s.get("state") != "running":
            end_line = "pa_guard: rc %d · %s · %s" % (s.get("rc") or 0, fmt_elapsed((s.get("ended") or time.time()) - s["started"]),
                                                      s["state"])
            # own: the tail is the log already
            _say(log, own, [end_line] + reminder(s) + ([] if own else read_tail(log, tail)))
            return int(s.get("rc") or 0)
        if not caught:
            if _int_or_0(_read(log + WAIT_EXT)) not in (0, os.getpid()):
                _say(log, own, ["pa_guard: handed over, the run goes on: %s" % log])
                return 0
            if os.path.exists(log + RELEASE_EXT):
                _say(log, own, ["pa_guard: released, the run goes on: %s" % log])
                return 0
        lost = lost + 1 if s and not pid_alive(s.get("guard_pid")) else 0
        if lost >= 5:
            _say(log, own, ["pa_guard: the guard of this run is gone; the log's last lines:"] + ([] if own else read_tail(log, tail)))
            return 1
        time.sleep(0.1 if time.time() - began < 5 else 0.5)


def request(kind, log, tail=30):
    """`--release`, `--wait`, `--stop`: 0 done, 1 when no run of this log is at work."""
    s = read_status(log)
    if s.get("state") != "running" or not pid_alive(s.get("guard_pid")):
        if kind == "--wait" and s.get("ended"):              # it ended meanwhile: the answer it would have given
            return wait_run(log, False, s.get("run"), tail, [])
        print("pa_guard: no run is at work on %s (%s)" % (log, s.get("state") or "no status file"))
        return 1
    if kind == "--wait":
        _say(log, False, ["pa_guard: status %s" % (log + ".guard.json")])
        _write(log + WAIT_EXT, str(os.getpid()))             # first the new shell, then the release goes: never neither
        _drop(log + RELEASE_EXT)
        return wait_run(log, False, s.get("run"), tail, listen(log))
    if kind == "--stop":
        _write(log + STOP_EXT, "15")
        end = time.time() + 60
        while time.time() < end and read_status(log).get("state") == "running":
            time.sleep(0.2)
        print("pa_guard: %s: %s" % (read_status(log).get("state"), log))
        return 0
    _write(log + RELEASE_EXT, str(int(time.time())))
    old, end = _int_or_0(_read(log + WAIT_EXT)), time.time() + 15
    while time.time() < end and pid_alive(old):              # its shell ends now, not when its agent has gone cold
        time.sleep(0.1)
    print("pa_guard: released: the run goes on by itself, no shell waits for it. Take it over with: --wait %s" % log)
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) == 2 and argv[0] in ("--release", "--wait", "--stop"):
        return request(argv[0], os.path.abspath(argv[1]))
    a = parse_args(argv)
    log = os.path.abspath(a.log)
    if a.run_id:
        return guard(a, log)
    if os.path.dirname(log):
        os.makedirs(os.path.dirname(log), exist_ok=True)
    # 3.34.2: the status line, read back from the shell's output file; 3.34.3: before the work starts, so it is the
    # first line (the work printed first when it came after), and appended when the output is the log itself.
    own = _stdout_is(log)
    _say(log, own, ["pa_guard: status %s" % (log + ".guard.json")])
    if not free(log):
        _say(log, own, ["pa_guard: not started: a run is at work on this log (`--wait` takes it over, `--stop` ends it)"])
        return 2
    _drop(log + RELEASE_EXT, log + STOP_EXT)
    caught = listen(log)
    run = start(argv, log)
    if run is None:
        _say(log, own, ["pa_guard: the guard did not start"])
        return 127
    return wait_run(log, own, run, a.tail, caught)


def guard(a, log):
    """The run and its guard, in their own process: starts the command, follows it, writes the status file."""
    spath = log + ".guard.json"
    cmd_text = subprocess.list2cmdline(a.cmd) if WINDOWS else shlex.join(a.cmd)
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    reader = LogReader(log)
    started = time.time()
    status = {"v": 1, "run": a.run_id, "guard_pid": os.getpid(), "cmd": cmd_text[:300], "log": log, "pid": None,
              "started": started, "estimate": a.estimate,
              "updated": started, "state": "running", "rc": None, "cores": None, "log_bytes": _size(log),
              "progress": None, "levels": [], "progress_new": None, "output_new": None, "eta_s": None,
              "eta_basis": None, "least_s": None, "last_line": None, "ended": None, "reason": None}

    job = None
    kw = {}
    if WINDOWS:
        kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        try:
            job = _Job()
        except Exception:
            job = None
    else:
        kw["start_new_session"] = True
    with open(log, "ab") as out:
        try:
            proc = subprocess.Popen(a.cmd, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=env,
                                    **kw)
        except OSError as e:
            out.write(("pa_guard: cannot start: %s\n" % e).encode("utf-8"))
            proc = None
    if job and proc:
        try:
            job.assign(proc)
        except Exception:
            job = None
    if proc is None:
        rc, state, reason = 127, "done", "cannot start"
    else:
        status["pid"] = proc.pid
        rc, state, reason = None, "running", None
    pace = Pace(a.estimate)
    levels = []                   # 3.34.4: nested PROGRESS counts, outermost first
    seen = {}                     # 3.36.11: each count's last text, by label
    cpu_prev, t_prev = run_cpu(proc.pid, job) if proc else None, started
    last_active = started
    write_status(spath, status)

    def take_sample(now, final=False):
        """Reads the log's new lines into the status; returns whether they held anything new: a line that is not a
        `PROGRESS:` line, or a count whose text changed (3.36.11, bfm's side reporter: the same counts appended every
        90 s kept the log growing, so a stuck run would never read as a stall)."""
        latest = None
        fresh = False
        for ln in reader.lines(final):
            p = parse_progress(ln)
            if p:
                p["at"] = now
                latest = p
                take_level(levels, p)
                if seen.get(p["label"]) != p["text"]:
                    seen[p["label"]] = p["text"]
                    status["progress_new"] = now
                    fresh = True
            elif ln.strip():
                fresh = True
        if fresh:
            status["output_new"] = now
        if latest:
            status["progress"] = latest
        # 3.34.4: the levels (outermost first) for the row; their pace gives the time left
        status["levels"] = [{k: lv.get(k) for k in ("label", "text", "n", "m", "left", "at")} for lv in levels
                            if lv.get("text")]
        status["eta_s"], status["eta_basis"], status["least_s"] = pace.add(latest, levels, now, now - started)
        status["log_bytes"] = _size(log)
        status["last_line"] = last_line(log)
        status["updated"] = now
        return fresh

    caught = []
    asked = Requests(log)
    next_sample = time.time() + a.sample
    if proc is not None:
        _arm_stop_signals(caught)
    try:
        while proc is not None:
            try:
                rc = proc.wait(timeout=max(0.01, min(TICK_S, next_sample - time.time())))
                break
            except subprocess.TimeoutExpired:
                pass
            stop = asked.stop()
            if stop:
                state, (rc, reason, said) = "stopped", stop
                append_log(log, "PA_GUARD STOPPED %ds: %s" % (time.time() - started, said))
                stop_group(proc, job, a.grace)
                break
            now = time.time()
            if now < next_sample:
                continue
            next_sample = now + a.sample
            cpu = run_cpu(proc.pid, job)
            cores = None
            if cpu is not None and cpu_prev is not None:
                cores = max(0.0, cpu - cpu_prev) / max(1e-6, now - t_prev)
            cpu_prev, t_prev = cpu, now
            partial = reader.buf
            fresh = take_sample(now)
            if reader.buf != partial:
                status["output_new"] = now
            # 3.36.11: activity is new text in the log (a partial line still being written counts), never a repeated
            # count; was any growth of the log's size
            if cores is None or cores >= a.cpu_pct / 100.0 or fresh or reader.buf != partial:
                last_active = now
            status["cores"] = None if cores is None else round(cores, 3)
            elapsed = now - started
            # The log keeps the greppable `PA_GUARD STALL <elapsed>s: …` line; `reason` (the statusline's red row and
            # the conversation's stop line) is the plain part. 3.34.2: a stall is the only stop; a run past its
            # estimate goes on (the developer: "not force timelimits").
            if now - last_active >= a.stall_min * 60:
                state, rc = "stalled", RC_STALL
                reason = "no CPU and no output for %g min" % a.stall_min
                append_log(log, "PA_GUARD STALL %ds: %s" % (elapsed, reason))
                stop_group(proc, job, a.grace)
                break
            write_status(spath, status)
    except _Stopped:
        state, rc, reason = "stopped", 128 + caught[0], "stopped by a request"
        append_log(log, "PA_GUARD STOPPED %ds: stopped by a signal (%s)" % (time.time() - started,
                                                                          signal.Signals(caught[0]).name))
        stop_group(proc, job, a.grace)
    caught.append(None)           # disarmed: a signal from here on is ignored

    ended = time.time()
    if state == "running":
        state = "done"
    take_sample(ended, final=True)
    status.update(state=state, rc=rc, ended=ended, reason=reason)
    _drop(log + RELEASE_EXT, log + STOP_EXT, log + WAIT_EXT)      # before the end shows: the next run writes its own
    write_status(spath, status)
    return rc


if __name__ == "__main__":
    sys.exit(main())
