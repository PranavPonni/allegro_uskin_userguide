"""Unix-socket server the two hub nodes (ROS 1 / ROS 2) connect to.

One JSON object per line in both directions.  The hubs push telemetry; the
backend sends commands and can wait for the matching ``ack``.
"""
import itertools
import json
import os
import socket
import threading


class HubServer:
    def __init__(self, path, on_message, on_connect=None, on_disconnect=None):
        self.path = path
        self.on_message = on_message
        self.on_connect = on_connect
        self.on_disconnect = on_disconnect
        self._lock = threading.Lock()
        self._conns = {}            # name -> (socket, write lock)
        self._waiters = {}          # id -> [event, reply]
        self._ids = itertools.count(1)
        self._closing = False
        if os.path.exists(path):
            os.unlink(path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self._srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._srv.bind(path)
        os.chmod(path, 0o600)
        self._srv.listen(8)
        threading.Thread(target=self._accept_loop, name="hub-accept", daemon=True).start()

    def _accept_loop(self):
        while not self._closing:
            try:
                conn, _ = self._srv.accept()
            except OSError:
                break
            threading.Thread(target=self._serve, args=(conn,), name="hub-conn", daemon=True).start()

    def _serve(self, conn):
        name = None
        f = conn.makefile("rb")
        wlock = threading.Lock()
        try:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    m = json.loads(line.decode("utf-8"))
                except ValueError:
                    continue
                if name is None:
                    name = str(m.get("hello") or "")
                    if not name:
                        break
                    with self._lock:
                        old = self._conns.get(name)
                        self._conns[name] = (conn, wlock)
                    if old:
                        try:
                            old[0].close()
                        except OSError:
                            pass
                    if self.on_connect:
                        self.on_connect(name)
                    continue
                if m.get("t") == "ack":
                    with self._lock:
                        w = self._waiters.pop(m.get("id"), None)
                    if w:
                        w[1] = m
                        w[0].set()
                    continue
                try:
                    self.on_message(name, m)
                except Exception:
                    pass
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass
            gone = False
            with self._lock:
                if name and self._conns.get(name, (None,))[0] is conn:
                    del self._conns[name]
                    gone = True
            if gone and self.on_disconnect:
                self.on_disconnect(name)

    def connected(self, name):
        with self._lock:
            return name in self._conns

    def send(self, name, obj):
        with self._lock:
            c = self._conns.get(name)
        if not c:
            return False
        data = (json.dumps(obj, separators=(",", ":")) + "\n").encode("utf-8")
        with c[1]:
            try:
                c[0].sendall(data)
                return True
            except OSError:
                return False

    def request(self, name, obj, timeout=2.0):
        """Send a command and wait for its ack. Returns (ok, message)."""
        if not self.connected(name):
            return False, "not connected"
        rid = next(self._ids)
        ev = threading.Event()
        w = [ev, None]
        with self._lock:
            self._waiters[rid] = w
        obj = dict(obj)
        obj["id"] = rid
        if not self.send(name, obj):
            with self._lock:
                self._waiters.pop(rid, None)
            return False, "could not send"
        if not ev.wait(timeout):
            with self._lock:
                self._waiters.pop(rid, None)
            return False, "no answer within %.1f s" % timeout
        return bool(w[1].get("ok")), str(w[1].get("msg", ""))

    def close(self):
        self._closing = True
        try:
            self._srv.close()
        except OSError:
            pass
        with self._lock:
            conns = list(self._conns.values())
            self._conns.clear()
        for c, _ in conns:
            try:
                c.close()
            except OSError:
                pass
        try:
            os.unlink(self.path)
        except OSError:
            pass
