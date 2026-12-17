"""Supervised child processes.

Every program the GUI starts (roscore, roslaunch, ros2 run, python scripts,
XELA tools ...) is a *unit* managed here:

* started through ``bash -c`` with a complete, explicit environment
* attached to its own pseudo terminal, so it prints and buffers exactly like
  it does when typed into a real terminal (and interactive tools can be
  answered from the GUI)
* placed in its own session / process group
* receives SIGTERM automatically if the GUI backend dies (PR_SET_PDEATHSIG)
* output captured line by line into a ring buffer and a log file
* stopped politely first (SIGINT, like Ctrl-C in a terminal), then SIGTERM,
  then SIGKILL - including grandchildren such as the nodes of a roslaunch
"""
import collections
import ctypes
import fcntl
import os
import pty
import queue
import re
import signal
import struct
import subprocess
import termios
import threading
import time

from .hints import hint_for

_ANSI_RE = re.compile(
    r"\x1b\[[0-9;:?]*[ -/]*[@-~]|\x1b[()][A-Za-z0-9]|\x1b[=>78]|\x1b\][^\x07]*\x07|"
    r"[\x00-\x08\x0b\x0c\x0e-\x1a\x1c-\x1f\x7f]")
_ERR_RE = re.compile(
    r"\[\s*(ERROR|FATAL)\s*\]|Traceback \(most recent call last\)|\bERROR\b|\bFATAL\b|"
    r"Segmentation fault|process has died|\bError:", re.I)
_WARN_RE = re.compile(r"\[\s*WARN(ING)?\s*\]|\bWARN(ING)?\b", re.I)

PR_SET_PDEATHSIG = 1
try:
    _LIBC = ctypes.CDLL("libc.so.6", use_errno=True)
except OSError:  # pragma: no cover
    _LIBC = None


def strip_ansi(text):
    return _ANSI_RE.sub("", text)


def _preexec():
    # Runs in the child between fork and exec.
    if _LIBC is not None:
        _LIBC.prctl(PR_SET_PDEATHSIG, signal.SIGTERM, 0, 0, 0)


def pid_alive(pid):
    try:
        with open("/proc/%d/stat" % pid, "rb") as f:
            stat = f.read().decode("utf-8", "replace")
        return stat[stat.rindex(")") + 2] != "Z"
    except (OSError, ValueError, IndexError):
        return False


def descendants(pid):
    """All live descendant pids of ``pid``, read from /proc."""
    children = collections.defaultdict(list)
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            with open("/proc/%s/stat" % name, "rb") as f:
                stat = f.read().decode("utf-8", "replace")
            ppid = int(stat[stat.rindex(")") + 2:].split()[1])
        except (OSError, ValueError, IndexError):
            continue
        children[ppid].append(int(name))
    out, todo = [], [pid]
    while todo:
        p = todo.pop()
        for c in children.get(p, ()):
            out.append(c)
            todo.append(c)
    return out


def marked_pids(session_id=None, unit=None, not_session=None):
    """Processes of this user that carry the GUI's environment markers.

    Children inherit the environment, so this also finds grandchildren that
    moved to another session (roslaunch does that with every node).
    Returns [(pid, session, unit, backend_pid)].
    """
    out = []
    me = os.getuid()
    mypid = os.getpid()
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        pid = int(name)
        if pid == mypid:
            continue
        try:
            if os.stat("/proc/%d" % pid).st_uid != me:
                continue
            with open("/proc/%d/environ" % pid, "rb") as f:
                blob = f.read()
        except OSError:
            continue
        if b"USKIN_GUI_SESSION=" not in blob:
            continue
        sess = u = backend = None
        for item in blob.split(b"\0"):
            if item.startswith(b"USKIN_GUI_SESSION="):
                sess = item[18:].decode("utf-8", "replace")
            elif item.startswith(b"USKIN_GUI_UNIT="):
                u = item[15:].decode("utf-8", "replace")
            elif item.startswith(b"USKIN_GUI_BACKEND_PID="):
                backend = item[22:].decode("utf-8", "replace")
        if session_id is not None and sess != session_id:
            continue
        if not_session is not None and sess == not_session:
            continue
        if unit is not None and u != unit:
            continue
        if not pid_alive(pid):
            continue
        out.append((pid, sess, u, backend))
    return out


def _kill(pids, sig):
    for p in pids:
        try:
            os.kill(p, sig)
        except (ProcessLookupError, PermissionError):
            pass


class Unit:
    """Static description of something that can be started."""

    def __init__(self, name, title, command, env, cwd=None, group="misc", description="",
                 terminal=None, stop_signal=signal.SIGINT, stop_timeout=12.0, interactive=False,
                 ready_regex=None, sim=False):
        self.name = name
        self.title = title
        self.command = command            # shell text, run with bash -c
        self.env = dict(env)
        self.cwd = cwd
        self.group = group
        self.description = description
        self.terminal = list(terminal or [])   # what a human would type in a terminal
        self.stop_signal = stop_signal
        self.stop_timeout = float(stop_timeout)
        self.interactive = interactive    # show an input line in the GUI
        self.ready_regex = re.compile(ready_regex) if ready_regex else None
        self.sim = sim
        self.line_hook = None             # optional fn(text) -> True when the line is not meant for the log
        self.err_regex = None             # optional: what counts as an error line for this program (default: _ERR_RE)


class Proc:
    """Runtime state of one unit."""

    def __init__(self, name):
        self.name = name
        self.unit = None
        self.state = "stopped"     # stopped | starting | running | stopping | exited | failed
        self.pid = None
        self.started_at = None
        self.ended_at = None
        self.returncode = None
        self.ready = False
        self.health = ""
        self.log = collections.deque(maxlen=4000)
        self.log_seq = 0
        self.popen = None
        self.master_fd = None
        self.stop_requested = False
        self.log_file = None
        self.last_error = ""
        self.hint = ""             # plain-language explanation of the last well-known error line
        self.hint_t = 0.0
        self.generation = 0

    def public(self):
        u = self.unit
        return {
            "name": self.name,
            "title": u.title if u else self.name,
            "group": u.group if u else "misc",
            "description": u.description if u else "",
            "terminal": u.terminal if u else [],
            "sim": bool(u.sim) if u else False,
            "state": self.state,
            "pid": self.pid,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "returncode": self.returncode,
            "ready": self.ready,
            "health": self.health,
            "last_error": self.last_error,
            "hint": self.hint,
            "interactive": bool(u.interactive) if u else False,
            "log_seq": self.log_seq,
        }


class ProcManager:
    def __init__(self, log_dir, session_id):
        self.log_dir = log_dir
        self.session_id = session_id
        os.makedirs(log_dir, exist_ok=True)
        self._lock = threading.RLock()
        self.procs = {}
        self._listeners = []
        self._spawn_q = queue.Queue()
        self._spawner = threading.Thread(target=self._spawn_loop, name="spawner", daemon=True)
        self._spawner.start()
        self._closing = False
        # optional callbacks (see shmguard.py): before a program starts / after one had to be killed
        self.before_start = None
        self.after_kill = None

    def _hook(self, fn):
        if fn is not None:
            try:
                fn()
            except Exception:
                pass

    # ---------------------------------------------------------------- events
    def add_listener(self, fn):
        self._listeners.append(fn)

    def _emit(self, kind, payload):
        for fn in list(self._listeners):
            try:
                fn(kind, payload)
            except Exception:
                pass

    # ---------------------------------------------------------------- access
    def get(self, name):
        with self._lock:
            p = self.procs.get(name)
            if p is None:
                p = self.procs[name] = Proc(name)
            return p

    def is_active(self, name):
        with self._lock:
            p = self.procs.get(name)
            return bool(p and p.state in ("starting", "running", "stopping"))

    def is_running(self, name):
        with self._lock:
            p = self.procs.get(name)
            return bool(p and p.state in ("starting", "running"))

    def state(self, name):
        with self._lock:
            p = self.procs.get(name)
            return p.state if p else "stopped"

    def info(self, name):
        with self._lock:
            p = self.procs.get(name)
            return p.public() if p and p.unit is not None else None

    def snapshot(self):
        with self._lock:
            return {n: p.public() for n, p in self.procs.items() if p.unit is not None}

    def tail(self, name, after=0, limit=600):
        with self._lock:
            p = self.procs.get(name)
            if not p:
                return []
            rows = [r for r in p.log if r["i"] > after]
            return rows[-limit:]

    def set_health(self, name, ready, health=""):
        changed = False
        with self._lock:
            p = self.procs.get(name)
            if p and p.unit is not None and p.state in ("starting", "running") \
                    and (p.ready != bool(ready) or p.health != health):
                p.ready = bool(ready)
                p.health = health
                if ready:
                    p.hint = ""            # it works now: the explanation of an earlier error is obsolete
                changed = True
        if changed:
            self._emit("state", name)

    # ---------------------------------------------------------------- spawn
    def _spawn_loop(self):
        # Every child is forked from this one long-lived thread, because
        # PR_SET_PDEATHSIG fires when the *thread* that forked the child exits.
        while True:
            fn, box, done = self._spawn_q.get()
            try:
                box["result"] = fn()
            except Exception as e:  # noqa
                box["error"] = e
            done.set()

    def _in_spawner(self, fn):
        box, done = {}, threading.Event()
        self._spawn_q.put((fn, box, done))
        done.wait()
        if "error" in box:
            raise box["error"]
        return box.get("result")

    def start(self, unit):
        """Start ``unit`` (no-op if it is already active). Returns (ok, message)."""
        with self._lock:
            if self._closing:
                return False, "the GUI is shutting down"
            p = self.get(unit.name)
            if p.state in ("starting", "running"):
                return True, "already running"
            if p.state == "stopping":
                return False, "%s is still stopping - try again in a moment" % unit.title
            p.unit = unit
            p.state = "starting"
            p.ready = False
            p.health = ""
            p.returncode = None
            p.ended_at = None
            p.stop_requested = False
            p.last_error = ""
            p.hint, p.hint_t = "", 0.0
            p.started_at = time.time()
            p.generation += 1
            gen = p.generation
        for line in (unit.terminal or [unit.command]):
            self._log(p, "$ " + line, "cmd")
        try:
            self._in_spawner(lambda: self._spawn(p, unit, gen))
        except Exception as e:
            with self._lock:
                p.state = "failed"
                p.last_error = "could not start: %s" % e
                p.ended_at = time.time()
            self._log(p, "could not start: %s" % e, "err")
            self._emit("state", unit.name)
            return False, p.last_error
        with self._lock:
            if p.generation == gen and p.state == "starting":
                p.state = "running"
        self._emit("state", unit.name)
        return True, "started"

    def _spawn(self, p, unit, gen):
        self._hook(self.before_start)
        env = dict(unit.env)
        env["USKIN_GUI_SESSION"] = self.session_id
        env["USKIN_GUI_UNIT"] = unit.name
        env["USKIN_GUI_BACKEND_PID"] = str(os.getpid())
        try:
            p.log_file = open(os.path.join(self.log_dir, unit.name + ".log"), "a", buffering=1)
            p.log_file.write("\n===== %s  started %s =====\n" % (unit.name, time.strftime("%Y-%m-%d %H:%M:%S")))
        except OSError:
            p.log_file = None
        master, slave = pty.openpty()
        try:
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 250, 0, 0))
            attrs = termios.tcgetattr(slave)
            attrs[3] &= ~termios.ECHO            # do not echo what the GUI types
            termios.tcsetattr(slave, termios.TCSANOW, attrs)
        except (OSError, termios.error):
            pass
        try:
            popen = subprocess.Popen(["/bin/bash", "-c", unit.command], stdin=slave, stdout=slave, stderr=slave,
                                     env=env, cwd=unit.cwd, start_new_session=True, close_fds=True,
                                     preexec_fn=_preexec)
        except Exception:
            os.close(master)
            os.close(slave)
            raise
        os.close(slave)
        p.master_fd = master
        p.popen = popen
        p.pid = popen.pid
        threading.Thread(target=self._reader, args=(p, unit, master), name="log-" + unit.name, daemon=True).start()
        threading.Thread(target=self._waiter, args=(p, popen, master, gen), name="wait-" + unit.name,
                         daemon=True).start()

    # ---------------------------------------------------------------- logs
    def _log(self, p, text, lvl=None):
        if lvl is None:
            unit = getattr(p, "unit", None)
            if (getattr(unit, "err_regex", None) or _ERR_RE).search(text):
                lvl = "err"
            elif _WARN_RE.search(text):
                lvl = "warn"
            else:
                lvl = "info"
        with self._lock:
            p.log_seq += 1
            row = {"i": p.log_seq, "t": time.time(), "s": text[:3000], "l": lvl}
            p.log.append(row)
            f = p.log_file
        if f is not None:
            try:
                f.write(time.strftime("%H:%M:%S ") + text + "\n")
            except (OSError, ValueError):
                pass
        self._emit("log", {"unit": p.name, "row": row})
        return row

    def log(self, name, text, lvl="note"):
        """Append a line written by the backend itself to a unit's log."""
        return self._log(self.get(name), text, lvl)

    def _reader(self, p, unit, fd):
        buf = b""
        while True:
            try:
                chunk = os.read(fd, 65536)
            except OSError:
                break
            if not chunk:
                break
            buf += chunk
            parts = re.split(b"\r\n|\n", buf)
            buf = parts.pop()
            for raw in parts:
                self._handle_line(p, unit, raw)
            # An interactive prompt has no trailing newline: show it right away.
            tail = buf.rstrip()
            if tail and (tail.endswith(b":") or tail.endswith(b"?") or tail.endswith(b">") or len(buf) > 8192):
                self._handle_line(p, unit, buf)
                buf = b""
        if buf:
            self._handle_line(p, unit, buf)

    def _handle_line(self, p, unit, raw):
        text = raw.decode("utf-8", "replace")
        if "\r" in text:
            segs = [s for s in text.split("\r") if s.strip()]
            text = segs[-1] if segs else ""
        text = strip_ansi(text).rstrip()
        if not text.strip():
            return
        if unit.line_hook is not None:
            try:
                if unit.line_hook(text):
                    return
            except Exception:  # noqa - a faulty reader must never stop the output
                pass
        self._log(p, text)
        hint = hint_for(text)
        if hint:
            now = time.time()
            with self._lock:
                fresh = hint != p.hint or now - p.hint_t > 30.0      # a retry loop repeats its error every second
                if fresh:
                    p.hint, p.hint_t = hint, now
            if fresh:
                self._log(p, "   >> What this means: " + hint, "hint")
                self._emit("state", p.name)
        if unit.ready_regex is not None and not p.ready and unit.ready_regex.search(text):
            self.set_health(p.name, True, p.health)

    def _waiter(self, p, popen, master, gen):
        rc = popen.wait()
        time.sleep(0.25)                      # let the reader drain the last output
        try:
            os.close(master)                  # ends the reader even if a grandchild kept the pty
        except OSError:
            pass
        with self._lock:
            if p.generation != gen:
                return
            expected = p.stop_requested
            unit = p.unit
        if not expected:
            # The main process died by itself: do not leave half of a launch running.
            left = [x[0] for x in marked_pids(self.session_id, unit.name)]
            if left:
                _kill(left, signal.SIGINT)
                end = time.time() + 5.0
                while time.time() < end and [x for x in left if pid_alive(x)]:
                    time.sleep(0.1)
                _kill([x for x in left if pid_alive(x)], signal.SIGKILL)
        with self._lock:
            if p.generation != gen:
                return
            p.returncode = rc
            p.ended_at = time.time()
            p.ready = False
            p.master_fd = None
            if expected or rc == 0:
                p.state = "exited"
            else:
                p.state = "failed"
                p.last_error = "exited unexpectedly (exit code %s)" % rc
                if p.hint:
                    p.last_error += ". " + p.hint
            p.health = ""
            f, p.log_file = p.log_file, None
        self._log(p, "[process ended, exit code %s%s]" % (rc, " - stopped from the GUI" if expected else ""),
                  "note" if (expected or rc == 0) else "err")
        if f is not None:
            try:
                f.close()
            except OSError:
                pass
        self._emit("state", p.name)

    # ---------------------------------------------------------------- input
    def send_input(self, name, text):
        with self._lock:
            p = self.procs.get(name)
            fd = p.master_fd if p else None
            ok = bool(p and p.state in ("starting", "running") and fd is not None)
        if not ok:
            return False, "process is not running"
        try:
            os.write(fd, text.encode("utf-8"))
        except OSError as e:
            return False, str(e)
        self._log(p, "> " + text.replace("\n", "⏎"), "cmd")
        return True, "sent"

    # ---------------------------------------------------------------- stop
    def stop(self, name, wait=False, force=False):
        """Stop a unit: SIGINT (Ctrl-C) -> SIGTERM -> SIGKILL on the whole tree."""
        with self._lock:
            p = self.procs.get(name)
            if not p or p.state not in ("starting", "running"):
                return True, "not running"
            p.stop_requested = True
            p.state = "stopping"
            popen, unit = p.popen, p.unit
        self._emit("state", name)
        t = threading.Thread(target=self._stopper, args=(p, popen, unit, force), daemon=True, name="stop-" + name)
        t.start()
        if wait:
            t.join()
        return True, "stopping"

    def _stopper(self, p, popen, unit, force):
        if popen is None:
            return
        pid = popen.pid

        def family():
            pids = set(descendants(pid))
            pids.update(x[0] for x in marked_pids(self.session_id, unit.name))
            pids.discard(os.getpid())
            if popen.poll() is None:
                pids.add(pid)
            return [x for x in pids if pid_alive(x)]

        def wait_gone(seconds):
            end = time.time() + seconds
            while time.time() < end:
                if popen.poll() is not None and not family():
                    return True
                time.sleep(0.1)
            return popen.poll() is not None and not family()

        def group(sig):
            try:
                os.killpg(pid, sig)
            except (ProcessLookupError, PermissionError):
                pass

        if force:
            self._log(p, "[GUI] killing immediately (SIGKILL)", "note")
            fam = family()
            group(signal.SIGKILL)
            _kill(fam, signal.SIGKILL)
            wait_gone(3.0)
            self._hook(self.after_kill)
            return
        if unit.stop_signal == signal.SIGINT:
            self._log(p, "[GUI] stopping: sending SIGINT (the same as pressing Ctrl-C in the terminal)", "note")
        else:
            self._log(p, "[GUI] stopping: sending %s" % signal.Signals(unit.stop_signal).name, "note")
        group(unit.stop_signal)
        if wait_gone(unit.stop_timeout):
            return
        self._log(p, "[GUI] still running after %.0f s - sending SIGTERM" % unit.stop_timeout, "warn")
        fam = family()
        group(signal.SIGTERM)
        _kill(fam, signal.SIGTERM)
        if wait_gone(4.0):
            self._hook(self.after_kill)
            return
        self._log(p, "[GUI] still running - sending SIGKILL", "warn")
        fam = family()
        group(signal.SIGKILL)
        _kill(fam, signal.SIGKILL)
        if not wait_gone(3.0):
            self._log(p, "[GUI] could not stop every process of this unit: %s" % family(), "err")
        self._hook(self.after_kill)

    def kill_now(self, name):
        return self.stop(name, wait=True, force=True)

    def wait_stopped(self, name, timeout=30.0):
        end = time.time() + timeout
        while time.time() < end:
            if not self.is_active(name):
                return True
            time.sleep(0.05)
        return not self.is_active(name)

    def stop_many(self, names, timeout=30.0):
        """Stop several units one after another, in the given order."""
        for n in names:
            if self.is_running(n):
                self.stop(n)
                self.wait_stopped(n, timeout)

    def active_names(self):
        with self._lock:
            return [n for n, p in self.procs.items() if p.state in ("starting", "running", "stopping")]

    def shutdown(self, order=None, timeout=40.0):
        """Stop everything (used when the GUI exits)."""
        self._closing = True
        names = self.active_names()
        order = list(order or [])
        names.sort(key=lambda n: order.index(n) if n in order else -1)
        for n in names:
            self.stop(n)
        end = time.time() + timeout
        while time.time() < end and self.active_names():
            time.sleep(0.1)
        # last resort: nothing that carries our marker may survive
        left = [x[0] for x in marked_pids(self.session_id)]
        _kill(left, signal.SIGKILL)
        return not self.active_names()


def find_orphans(session_id):
    """Processes left behind by an earlier GUI session whose backend is gone.

    Only processes that carry the GUI's own environment marker are reported.
    Returns [(pid, unit_name, cmdline)].
    """
    out = []
    for pid, sess, unit, backend in marked_pids(not_session=session_id):
        if backend and backend.isdigit() and pid_alive(int(backend)) and _is_backend(int(backend)):
            continue  # belongs to another GUI instance that is still alive
        try:
            with open("/proc/%d/cmdline" % pid, "rb") as f:
                cmd = f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
        except OSError:
            cmd = ""
        out.append((pid, unit or "?", cmd[:160]))
    return out


def kill_orphans(session_id):
    orphans = find_orphans(session_id)
    pids = [o[0] for o in orphans]
    _kill(pids, signal.SIGINT)
    end = time.time() + 4.0
    while time.time() < end and [x for x in pids if pid_alive(x)]:
        time.sleep(0.1)
    _kill([x for x in pids if pid_alive(x)], signal.SIGKILL)
    return orphans


def _is_backend(pid):
    try:
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            return b"server.py" in f.read()
    except OSError:
        return False
