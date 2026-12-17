"""Keeps a killed ROS 2 program from leaving a dead shared-memory port behind.

Why this exists
---------------
ROS 2 Foxy's Fast DDS gives every program two shared-memory "ports"
(``/dev/shm/fastrtps_port<N>``) and shows that it owns them with a locked file
``/dev/shm/fastrtps_port<N>_el``. A program that ends normally hands its ports
back. A program that is killed (E-STOP, a stop that had to use SIGKILL, a crash)
does not: the port can stay clogged, and Fast DDS 2.1 does not always notice.
The next program that takes the same port then hears nothing - for example a
teleoperation script that runs but never receives the glove.

What the guard does
-------------------
* A lock file that exists but is no longer locked means "the owner ended without
  cleaning up" - the same test that Fast DDS's own ``fastdds shm clean`` uses.
  The guard takes that lock and keeps it, so new programs skip the port and use
  the next free one.
* A port that nobody owns and that no running process has mapped is deleted.
  Whoever needs that number next creates a fresh one.

Nothing that a running program owns or has mapped is ever touched, and only the
ports of the GUI's own ROS 2 domain are looked at. Every error is swallowed: the
guard may fail to help, but it can never stop the GUI.
"""

import fcntl
import os
import re
import threading
import time

SHM_DIR = "/dev/shm"
MIN_AGE = 0.5        # s - a younger lock file may belong to a program that is starting right now
SCAN_EVERY = 5.0     # s - how often /proc is searched for programs that still map a port

_PORT_RE = re.compile(r"^fastrtps_port(\d{1,5})(_el)?$")
_MAP_RE = re.compile(rb"fastrtps_port(\d{1,5})\b")
_FOREIGN_HINTS = (b"ros", b"fastdds", b"fastrtps", b"manus")


def domain_ports(domain):
    """First and last Fast DDS port number of one ROS 2 domain."""
    base = 7400 + 250 * int(domain)
    return base, base + 249


class ShmGuard:
    def __init__(self, domain=0, log=None, shm_dir=SHM_DIR):
        try:
            self.domain = int(domain or 0)
        except (TypeError, ValueError):
            self.domain = 0
        self.first, self.last = domain_ports(self.domain)
        self.dir = shm_dir
        self._log = log
        self._lock = threading.RLock()
        self._held = {}            # port number -> descriptor of the lock file we keep
        self._last_scan = 0.0
        self._warned = 0.0
        self._thread = None
        self._stop = threading.Event()
        self.set_aside = 0
        self.removed = 0

    # ------------------------------------------------------------------ public
    def sweep(self, full=False):
        """One pass. ``full`` (start-up) also removes unused ports that have no lock file."""
        try:
            with self._lock:
                self._sweep(full)
        except Exception as e:                      # never let the guard hurt the GUI
            if time.time() - self._warned > 60:
                self._warned = time.time()
                self._say("ROS 2 shared-memory guard: %r" % (e,), "warn")

    def start(self, interval=1.0):
        if self._thread is not None:
            return

        def loop():
            while not self._stop.wait(interval):
                self.sweep()

        self._thread = threading.Thread(target=loop, name="shm-guard", daemon=True)
        self._thread.start()

    def close(self):
        """Last pass (the GUI's own programs are gone by now), then give every lock back."""
        self._stop.set()
        try:
            with self._lock:
                self._last_scan = 0.0
                self._sweep(False)
                for n in list(self._held):
                    self._release(n)
        except Exception:
            pass

    def snapshot(self):
        with self._lock:
            return {"domain": self.domain, "held": sorted(self._held), "set_aside": self.set_aside,
                    "removed": self.removed}

    # ---------------------------------------------------------------- internals
    def _say(self, text, level="note"):
        if self._log is not None:
            try:
                self._log(text, level)
            except Exception:
                pass

    def _path(self, n, lock=False):
        return os.path.join(self.dir, "fastrtps_port%d%s" % (n, "_el" if lock else ""))

    def _listing(self):
        ports = {}
        for name in os.listdir(self.dir):
            m = _PORT_RE.match(name)
            if not m:
                continue
            n = int(m.group(1))
            if self.first <= n <= self.last:
                ports.setdefault(n, {"seg": False, "el": False})["el" if m.group(2) else "seg"] = True
        return ports

    def _same_file(self, fd, path):
        try:
            a, b = os.fstat(fd), os.stat(path)
        except OSError:
            return False
        return a.st_nlink > 0 and (a.st_ino, a.st_dev) == (b.st_ino, b.st_dev)

    def _try_lock(self, n, create=False, min_age=0.0):
        """Descriptor of port n's lock file if nobody alive holds it, else None."""
        path = self._path(n, True)
        try:
            fd = os.open(path, os.O_RDONLY | (os.O_CREAT if create else 0), 0o664)
        except OSError:
            return None
        try:
            if min_age and time.time() - os.fstat(fd).st_mtime < min_age:
                raise BlockingIOError()
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if not self._same_file(fd, path):        # removed or replaced while we were opening it
                raise BlockingIOError()
            return fd
        except OSError:
            os.close(fd)
            return None

    def _release(self, n):
        fd = self._held.pop(n, None)
        if fd is not None:
            try:
                os.close(fd)                         # closing the descriptor gives the lock back
            except OSError:
                pass

    def _unlink(self, path):
        try:
            os.unlink(path)
            return True
        except OSError:
            return False

    def _mapped(self):
        """Port numbers some running process has mapped; None if that cannot be told for sure."""
        found = set()
        for name in os.listdir("/proc"):
            if not name.isdigit():
                continue
            try:
                with open("/proc/%s/maps" % name, "rb") as f:
                    data = f.read()
            except PermissionError:
                # another account's process: if it looks like a ROS program, do not guess
                try:
                    with open("/proc/%s/cmdline" % name, "rb") as f:
                        cmd = f.read().lower()
                except OSError:
                    continue
                if any(k in cmd for k in _FOREIGN_HINTS):
                    return None
                continue
            except OSError:
                continue                             # the process ended meanwhile
            if b"fastrtps_port" in data:
                found.update(int(x) for x in _MAP_RE.findall(data))
        return found

    def _sweep(self, full):
        ports = self._listing()
        # 1. forget locks whose file somebody removed
        for n, fd in list(self._held.items()):
            if not self._same_file(fd, self._path(n, True)):
                self._release(n)
        # 2. a lock file without a living owner: keep the lock, so the port is not reused
        fresh = []
        for n in sorted(ports):
            if ports[n]["el"] and n not in self._held:
                fd = self._try_lock(n, min_age=MIN_AGE)
                if fd is not None:
                    self._held[n] = fd
                    fresh.append(n)
        if fresh:
            self.set_aside += len(fresh)
            self._say("ROS 2 shared memory: port%s %s left behind by a program that did not end normally - "
                      "set aside, the next program uses a fresh one"
                      % ("s" if len(fresh) > 1 else "", ", ".join(map(str, fresh))))
        # 3. delete what nobody owns and nobody has mapped
        loose = [n for n in sorted(ports) if ports[n]["seg"] and not ports[n]["el"]] if full else []
        now = time.time()
        if not (self._held or loose) or (not full and now - self._last_scan < SCAN_EVERY):
            return
        self._last_scan = now
        temp = {}
        for n in loose:                              # own them for the moment of the check
            fd = self._try_lock(n, create=True)
            if fd is not None:
                temp[n] = fd
        mapped = self._mapped()
        gone = []
        for n in sorted(set(self._held) | set(temp)):
            fd = self._held.get(n, temp.get(n))
            keep = mapped is None or n in mapped
            if not keep:
                self._unlink(self._path(n))
            if (not keep or n in temp) and self._same_file(fd, self._path(n, True)):
                self._unlink(self._path(n, True))
            if n in temp:
                os.close(fd)
            elif not keep:
                self._release(n)
            if not keep:
                gone.append(n)
        if gone:
            self.removed += len(gone)
            self._say("ROS 2 shared memory: removed %d unused port file%s (%s)"
                      % (len(gone), "s" if len(gone) > 1 else "", ", ".join(map(str, gone))))
