#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stand-in for the XELA ``xela_server`` AppImage (SIMULATION ONLY).

It speaks the same WebSocket protocol as xela_server 1.7.7 so that the real
``xela_service`` ROS node of the ROS 1 workspace can be exercised without any
sensor hardware:

    {"message": 562, "time": ..., "sensors": 1, "type": "routine",
     "version": "...", "1": {"time": ..., "sensor": "1",
     "data": "9C40,9088,A7F8,...", "model": "uSCu", "taxels": 30},
     "sendtime": ...}

Only the Python standard library is used (a minimal RFC 6455 server).

The simulated fingertip reacts to
  * the simulated hand: reads <state-dir>/hand_state.json written by
    sim_hand.py and presses harder the more the finger is flexed
  * manual "pokes" written by the GUI to <state-dir>/touch.json
  * <state-dir>/fault.json to imitate an unplugged sensor
"""
import argparse
import base64
import configparser
import hashlib
import json
import math
import os
import random
import signal
import socket
import struct
import sys
import threading
import time

VERSION = "1.7.7_161703-sim"
GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

# uSCu layout as printed by the real xela_server (6x6 grid, 30 taxels,
# row-major, rows right-aligned).  (row, col) of every taxel index.
USCU_CELLS = (
    [(0, c) for c in (2, 3, 4, 5)] + [(1, c) for c in (1, 2, 3, 4, 5)] +
    [(2, c) for c in range(6)] + [(3, c) for c in range(6)] +
    [(4, c) for c in (1, 2, 3, 4, 5)] + [(5, c) for c in (2, 3, 4, 5)]
)
MODEL_TAXELS = {"uSCu": 30, "uSPa44": 16, "uSPa46": 24, "uSPr2F": 16}
FINGER_JOINTS = {"index": (1, 2, 3), "middle": (5, 6, 7), "ring": (9, 10, 11), "thumb": (13, 14, 15)}


def log(tag, text):
    sys.stdout.write("[%s]\t%s\n" % (tag, text))
    sys.stdout.flush()


def read_ini(path):
    """Return (bustype, channel, [(model, ctrl_id)])  -  duplicate keys are allowed."""
    cp = configparser.RawConfigParser(strict=False)
    with open(path, "r") as f:
        cp.read_file(f)
    bustype = cp.get("CAN", "bustype", fallback="socketcan")
    channel = cp.get("CAN", "channel", fallback="can0")
    sensors = []
    for sec in cp.sections():
        if sec.lower().startswith("sensor"):
            sensors.append((cp.get(sec, "model", fallback="uSPa44"), cp.get(sec, "ctrl_id", fallback="0")))
    return bustype, channel, sensors


def cells_for(n):
    if n == 30:
        return USCU_CELLS
    cols = 6 if n == 24 else 4
    return [(i // cols, i % cols) for i in range(n)]


class Client:
    def __init__(self, sock, addr):
        self.sock = sock
        self.addr = addr
        self.alive = True
        self.lock = threading.Lock()

    def send_text(self, text):
        data = text.encode("utf-8")
        n = len(data)
        if n < 126:
            head = struct.pack("!BB", 0x81, n)
        elif n < 65536:
            head = struct.pack("!BBH", 0x81, 126, n)
        else:
            head = struct.pack("!BBQ", 0x81, 127, n)
        with self.lock:
            try:
                self.sock.sendall(head + data)
            except OSError:
                self.alive = False

    def send_raw(self, frame):
        with self.lock:
            try:
                self.sock.sendall(frame)
            except OSError:
                self.alive = False

    def close(self):
        self.alive = False
        try:
            self.sock.close()
        except OSError:
            pass


def _recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("closed")
        buf += chunk
    return buf


def handshake(sock):
    sock.settimeout(5.0)
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(4096)
        if not chunk:
            return False
        data += chunk
        if len(data) > 65536:
            return False
    key = None
    for line in data.split(b"\r\n")[1:]:
        if b":" in line:
            k, v = line.split(b":", 1)
            if k.strip().lower() == b"sec-websocket-key":
                key = v.strip().decode()
    if not key:
        sock.sendall(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n")
        return False
    accept = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
    sock.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                  "Sec-WebSocket-Accept: %s\r\n\r\n" % accept).encode())
    sock.settimeout(None)
    return True


def client_reader(client):
    """Consume frames from the client: answer pings, honour close."""
    sock = client.sock
    try:
        while client.alive:
            b1, b2 = _recv_exact(sock, 2)
            opcode = b1 & 0x0F
            masked = b2 & 0x80
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack("!H", _recv_exact(sock, 2))[0]
            elif n == 127:
                n = struct.unpack("!Q", _recv_exact(sock, 8))[0]
            mask = _recv_exact(sock, 4) if masked else b""
            payload = _recv_exact(sock, n) if n else b""
            if masked and payload:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 0x8:
                client.send_raw(struct.pack("!BB", 0x88, 0))
                break
            if opcode == 0x9:
                client.send_raw(struct.pack("!BB", 0x8A, len(payload)) + payload if len(payload) < 126
                                else struct.pack("!BB", 0x8A, 0))
    except (ConnectionError, OSError, struct.error):
        pass
    client.close()


class Fingertip:
    """Synthetic raw taxel values for one sensor."""

    def __init__(self, finger, n_taxels, state_dir):
        self.finger = finger
        self.n = n_taxels
        self.cells = cells_for(n_taxels)
        self.state_dir = state_dir
        rnd = random.Random("uskin-sim-" + finger)
        self.base = [(37000 + rnd.randint(-1800, 1800), 37000 + rnd.randint(-1800, 1800),
                      43000 + rnd.randint(-2600, 2600)) for _ in range(n_taxels)]
        self.phase = [rnd.random() * 6.28 for _ in range(n_taxels)]
        self.rnd = random.Random()
        self.flex_force = 0.0
        self.poke_t = 0.0
        self.poke_force = 0.0
        self.poke_at = (2.5, 3.0)
        self.unplugged = False
        self._next_poll = 0.0
        self.force = 0.0

    def _read_json(self, name):
        try:
            with open(os.path.join(self.state_dir, name), "r") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def poll_files(self, now):
        if now < self._next_poll or not self.state_dir:
            return
        self._next_poll = now + 0.05
        hs = self._read_json("hand_state.json")
        if hs and now - float(hs.get("t", 0)) < 1.0 and self.finger in FINGER_JOINTS:
            q = hs.get("q") or []
            if len(q) >= 16:
                flex = sum(max(0.0, float(q[j])) for j in FINGER_JOINTS[self.finger])
                lo, hi = (1.7, 3.3) if self.finger != "thumb" else (1.2, 2.6)
                x = min(1.0, max(0.0, (flex - lo) / (hi - lo)))
                self.flex_force = x * x * (3 - 2 * x)
        else:
            self.flex_force = 0.0
        touch = self._read_json("touch.json") or {}
        t = touch.get(self.finger)
        if t and float(t.get("t", 0)) > self.poke_t:
            self.poke_t = float(t["t"])
            self.poke_force = min(1.0, max(0.0, float(t.get("force", 0.8))))
            self.poke_at = (float(t.get("row", 2.5)), float(t.get("col", 3.0)))
        fault = self._read_json("fault.json") or {}
        self.unplugged = bool(fault.get(self.finger))
        self.bus_down = fault.get(self.finger) == "bus"      # imitate a CAN interface that is DOWN

    def sample(self, now):
        self.poll_files(now)
        if self.unplugged:
            return None
        age = now - self.poke_t
        poke = self.poke_force * max(0.0, 1.0 - age / 1.5) if age >= 0 else 0.0
        if poke > 0:
            poke *= 0.85 + 0.15 * math.sin(age * 9.0)
        force = max(self.flex_force, poke)
        self.force += 0.25 * (force - self.force)          # low-pass like soft silicone
        cr, cc = self.poke_at if poke >= self.flex_force else (2.4 + 0.5 * math.sin(now * 0.7), 3.0 + 0.6 * math.cos(now * 0.5))
        ang = now * 0.9
        out = []
        for i, (r, c) in enumerate(self.cells):
            bx, by, bz = self.base[i]
            g = math.exp(-((r - cr) ** 2 + (c - cc) ** 2) / (2 * 1.25 ** 2))
            drift = 9.0 * math.sin(now * 0.11 + self.phase[i])
            dz = self.force * 2600.0 * g
            dx = self.force * 520.0 * g * math.cos(ang) + (c - cc) * self.force * 60.0 * g
            dy = self.force * 520.0 * g * math.sin(ang) + (r - cr) * self.force * 60.0 * g
            x = bx + dx + drift + self.rnd.uniform(-6, 6)
            y = by + dy - drift + self.rnd.uniform(-6, 6)
            z = bz + dz + drift + self.rnd.uniform(-7, 7)
            out.extend((int(min(65535, max(0, x))), int(min(65535, max(0, y))), int(min(65535, max(0, z)))))
        return out


def main():
    ap = argparse.ArgumentParser(prog="xela_server", description="XELA Sensor Server (simulation stand-in)")
    ap.add_argument("-f", "--file", default="/etc/xela/xServ.ini", help="Path to config file")
    ap.add_argument("-p", "--port", type=int, default=5000, help="Server port")
    ap.add_argument("-i", "--ip", default="127.0.0.1", help="Server IP")
    ap.add_argument("--finger", default="", help="thumb|index|middle|ring (simulation only)")
    ap.add_argument("--state-dir", default="", help="folder with hand_state.json / touch.json / fault.json")
    ap.add_argument("--rate", type=float, default=100.0)
    args = ap.parse_args()

    stop = threading.Event()
    # A shell that starts us with '&' leaves SIGINT ignored - install handlers explicitly.
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())

    print("   XELA Sensor Server | %s   *** SIMULATION - no hardware is used ***" % VERSION)
    sys.stdout.flush()
    try:
        bustype, channel, sensors = read_ini(args.file)
    except Exception as e:
        log("ERROR", "Cannot read config file %s: %s" % (args.file, e))
        return 1
    if not sensors:
        log("ERROR", "Config file %s has no [sensor] section" % args.file)
        return 1
    model, ctrl_id = sensors[0]
    n = MODEL_TAXELS.get(model, 16)
    finger = args.finger or os.path.splitext(os.path.basename(args.file))[0]
    tip = Fingertip(finger, n, args.state_dir)
    log("INFO", "Found 1 sensor")
    print("Sensor 1\n\tID: %s\n\tModel: %s\n\tTaxels: %d\n\tConfig: %s" % (ctrl_id, model, n, args.file))
    log("CAN", "Activating CAN bus '%s' on channel '%s' (simulated)" % (bustype, channel))

    host = "127.0.0.1" if args.ip in ("localhost", "") else args.ip
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        srv.bind((host, args.port))
    except OSError as e:
        log("ERROR", "OSError %s - cannot listen on %s:%d" % (e, host, args.port))
        return 1
    srv.listen(8)
    srv.settimeout(0.2)
    log("INFO", "{'ip': '%s', 'port': %d, 'connections': 0, 'sensors': ['%s'], 'message': 'Welcome'}"
        % (host, args.port, model))

    clients = []
    clients_lock = threading.Lock()

    def acceptor():
        while not stop.is_set():
            try:
                sock, addr = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                if not handshake(sock):
                    sock.close()
                    continue
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                sock.close()
                continue
            c = Client(sock, addr)
            threading.Thread(target=client_reader, args=(c,), daemon=True).start()
            with clients_lock:
                clients.append(c)
            log("INFO", "Client connected: %s:%s" % addr)

    threading.Thread(target=acceptor, daemon=True).start()

    period = 1.0 / max(1.0, args.rate)
    msg_no = 0
    nxt = time.monotonic()
    welcomed = set()
    last_data_time = time.time()
    was_unplugged = False
    bus_msg_t = 0.0
    while not stop.is_set():
        now = time.time()
        vals = tip.sample(now)
        if vals is None:
            if getattr(tip, "bus_down", False):
                if now - bus_msg_t >= 1.0:
                    # the words of the real xela_server 1.7.7 when its CAN interface is down
                    log("ERROR", "CAN bus not activated: CanOperationError: Failed to transmit: "
                                 "Network is down [Error Code 100], retry in 1 second")
                    bus_msg_t = now
                was_unplugged = True
            elif not was_unplugged:
                log("WARN", "No data from the sensor (simulated unplug) - sending zeros like the real server")
                was_unplugged = True
            data = [0] * (3 * n)              # the real server sends integer zeros without a sensor
        else:
            if was_unplugged:
                log("INFO", "Sensor data is back")
                was_unplugged = False
            last_data_time = now
            data = ",".join("%04X" % v for v in vals)
        msg_no += 1
        with clients_lock:
            live = [c for c in clients if c.alive]
            clients[:] = live
        for c in live:
            first = id(c) not in welcomed
            welcomed.add(id(c))
            msg = {"message": msg_no, "time": now, "sensors": 1, "type": "welcome" if first else "routine",
                   "version": VERSION,
                   "1": {"time": last_data_time, "sensor": "1", "data": data, "model": model, "taxels": n},
                   "sendtime": time.time()}
            c.send_text(json.dumps(msg))
        nxt += period
        delay = nxt - time.monotonic()
        if delay > 0:
            stop.wait(delay)
        else:
            nxt = time.monotonic()
    with clients_lock:
        for c in clients:
            c.close()
    srv.close()
    log("INFO", "Server stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
