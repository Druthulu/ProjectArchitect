#!/usr/bin/env python
"""pa_guard.py -- run one long command under a guard: a stall stop, progress, a status file (3.34).

    PY tools/pa_guard.py --log <file> --estimate <seconds> [--stall-min 10] [--cpu-pct 5] [--sample 15]
                         [--grace 10] [--tail 30] -- <cmd> [args...]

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
`eta_basis` says which.
Stall: cores under --cpu-pct/100 and nothing new in the log, both for --stall-min minutes (3.36.11: a `PROGRESS:` line
repeating its count's last text is nothing new, so a reporter printing the same count on a timer hides no stall):
`PA_GUARD STALL ...` appended
to the log, the run stopped, its group and its processes outside it (TERM, then KILL after --grace; Windows:
CTRL_BREAK, then TerminateJobObject), exit 124. The stall is the only stop: 3.34.2 removed the overrun stop (twice
the estimate, exit 125); a long run is never cut off for its time. Else the command's own exit code.
Status file `<log>.guard.json` (atomic, each sample and the end): v, cmd, log, pid, started, estimate, updated, state
(running|done|stalled|stopped), rc, cores, log_bytes, progress {text, n, m, left, unit, label, at} | null,
levels [{label, text, n, m, at}] (3.34.4: nested counts, outermost first), progress_new (3.36.11: when a count
last changed, else null; the statusline's "no progress" mark), eta_s, eta_basis, last_line, ended, reason. Prints at the end `pa_guard: rc <n> · <elapsed> · <state>` and the log's last --tail lines.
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


def take_level(levels, p):
    """3.34.4: `p` into `levels` (a list, outermost first, in order of each label's first line, at most MAX_LEVELS).
    A level whose count moves clears the levels inside it until they print again, so a finished inner count is never
    read against the next outer step."""
    for i, lv in enumerate(levels):
        if lv["label"] == p["label"]:
            if lv.get("n") != p.get("n"):
                for inner in levels[i + 1:]:
                    inner.update(text=None, n=None, m=None, left=None)
            lv.update(p)
            return
    if len(levels) < MAX_LEVELS:
        levels.append(dict(p))


def overall_fraction(levels):
    """3.34.4: the run's done fraction from two or more nested `n/m` levels (an outer step plus the inner share of it),
    else None."""
    counted = [lv for lv in levels if lv.get("n") is not None and lv.get("m")]
    if len(counted) < 2:
        return None
    f = 0.0
    for lv in reversed(counted):
        f = (lv["n"] + min(1.0, max(0.0, f))) / float(lv["m"])
    return min(1.0, max(0.0, f))


def compute_eta(points, estimate, elapsed, fractions=()):
    """(eta_s, basis): from the pace when two points span PACE_SPAN_S or more, else from the estimate. 3.34.4: with
    nested counts, from the pace of the overall fraction (`fractions`: {at, f} points), which the inner count moves."""
    if len(fractions) >= 2 and fractions[-1]["at"] - fractions[0]["at"] >= PACE_SPAN_S:
        rate = (fractions[-1]["f"] - fractions[0]["f"]) / float(fractions[-1]["at"] - fractions[0]["at"])
        if rate > 0:
            return max(0, int(round((1.0 - fractions[-1]["f"]) / rate))), "progress"
    nm = [p for p in points if p.get("n") is not None and p.get("m") is not None]
    if len(nm) >= 2 and nm[-1]["at"] - nm[0]["at"] >= PACE_SPAN_S:
        rate = (nm[-1]["n"] - nm[0]["n"]) / float(nm[-1]["at"] - nm[0]["at"])
        if rate > 0:
            return max(0, int(round((nm[-1]["m"] - nm[-1]["n"]) / rate))), "progress"
    lf = [p for p in points if p.get("left") is not None]
    if len(lf) >= 2 and lf[-1]["at"] - lf[0]["at"] >= PACE_SPAN_S:
        rate = (lf[0]["left"] - lf[-1]["left"]) / float(lf[-1]["at"] - lf[0]["at"])
        if rate > 0:
            return max(0, int(round(lf[-1]["left"] / rate))), "progress"
    if elapsed >= estimate:       # 3.34.2: past its estimate a run goes on; no countdown it no longer has
        return None, None
    return int(round(estimate - elapsed)), "estimate"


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
        sys.stderr.write("pa_guard: usage: pa_guard.py --log <file> --estimate <s> [options] -- <cmd> [args...]\n")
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
    a = ap.parse_args(argv[:i])
    a.cmd = argv[i + 1:]
    if not a.cmd:
        ap.error("no command after --")
    return a


def main(argv=None):
    a = parse_args(sys.argv[1:] if argv is None else argv)
    log = os.path.abspath(a.log)
    if os.path.dirname(log):
        os.makedirs(os.path.dirname(log), exist_ok=True)
    spath = log + ".guard.json"
    cmd_text = subprocess.list2cmdline(a.cmd) if WINDOWS else shlex.join(a.cmd)
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    # 3.34.2: the status line, read back from the shell's output file; 3.34.3: before the work starts, so it is the
    # first line (the work printed first when it came after), and appended when the output is the log itself.
    own = _stdout_is(log)
    _say(log, own, ["pa_guard: status %s" % spath])
    reader = LogReader(log)
    started = time.time()
    status = {"v": 1, "cmd": cmd_text[:300], "log": log, "pid": None, "started": started, "estimate": a.estimate,
              "updated": started, "state": "running", "rc": None, "cores": None, "log_bytes": _size(log),
              "progress": None, "levels": [], "progress_new": None, "eta_s": None, "eta_basis": None,
              "last_line": None, "ended": None, "reason": None}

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
    points = []
    levels = []                   # 3.34.4: nested PROGRESS counts, outermost first
    fractions = []                # 3.34.4: {at, f} points of the overall fraction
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
        if latest:
            status["progress"] = latest
            points.append(latest)
            del points[:-KEEP_POINTS]
        # 3.34.4: the levels (outermost first) for the row, and the overall fraction's pace for the time left
        status["levels"] = [{k: lv.get(k) for k in ("label", "text", "n", "m", "at")} for lv in levels
                            if lv.get("text")]
        f = overall_fraction(levels)
        if f is not None:
            f = max(f, fractions[-1]["f"]) if fractions else f      # never backwards (an inner count printed first)
            fractions.append({"at": now, "f": f})
            del fractions[:-KEEP_POINTS]
        status["eta_s"], status["eta_basis"] = compute_eta(points, a.estimate, now - started, fractions)
        status["log_bytes"] = _size(log)
        status["last_line"] = last_line(log)
        status["updated"] = now
        return fresh

    caught = []
    if proc is not None:
        _arm_stop_signals(caught)
    try:
        while proc is not None:
            try:
                rc = proc.wait(timeout=a.sample)
                break
            except subprocess.TimeoutExpired:
                pass
            now = time.time()
            cpu = run_cpu(proc.pid, job)
            cores = None
            if cpu is not None and cpu_prev is not None:
                cores = max(0.0, cpu - cpu_prev) / max(1e-6, now - t_prev)
            cpu_prev, t_prev = cpu, now
            partial = reader.buf
            fresh = take_sample(now)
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
    write_status(spath, status)
    end_line = "pa_guard: rc %d · %s · %s" % (rc, fmt_elapsed(ended - started), state)
    _say(log, own, [end_line] if own else [end_line] + read_tail(log, a.tail))    # own: the tail is the log already
    return rc


if __name__ == "__main__":
    sys.exit(main())
