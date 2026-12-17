"""The application object: owns every subsystem and the live state.

Threads
  monitor      0.25 s : hub supervision, health of every unit, control ownership
  inspector    2 s    : USB / CAN / files / ports snapshot (read-only)
  broadcaster  30 Hz  : pushes telemetry, state changes and log lines to the browsers
"""
import collections
import json
import os
import shutil
import tempfile
import threading
import time


from . import __version__
from .actions import Actions
from .camera import Camera
from .config import FINGERS, JOINT_FINGER, JOINT_LABELS, JOINT_LIMITS, LIB_COMMANDS
from .datasets import Datasets
from .hubs import HubServer
from .learn import UNIT as LEARN_UNIT, Learn
from .procman import ProcManager, find_orphans
from .recorder import Recorder, tactile_valid
from .shmguard import ShmGuard
from .steps import build_steps
from .sysinfo import Inspector, port_open
from .units import STOP_ORDER, Units
from .util import read_json, safe_dumps, stamp
from .xela import XelaConfigurator


class Client:
    """One connected browser tab (server-sent events)."""

    def __init__(self):
        self.q = collections.deque(maxlen=400)
        self.cv = threading.Condition()
        self.closed = False

    def push(self, event, data):
        with self.cv:
            self.q.append((event, data))
            self.cv.notify()

    def pop(self, timeout=10.0):
        with self.cv:
            if not self.q and not self.closed:
                self.cv.wait(timeout)
            if self.q:
                return self.q.popleft()
            return None


class App(Actions):
    def __init__(self, cfg, port):
        self.cfg = cfg
        self.port = int(port)
        self.started = time.time()
        self.session = "%s_%d" % (stamp(), os.getpid())
        self.log_dir = os.path.join(cfg.log_root, self.session)
        os.makedirs(self.log_dir, exist_ok=True)
        self._prune_logs()
        self.pm = ProcManager(self.log_dir, self.session)
        # ROS 2 shared-memory ports of killed programs must not be reused (see shmguard.py);
        # the first pass runs before this session starts its first ROS 2 program
        self.shm = ShmGuard(cfg.ros_domain_id() or 0, log=lambda text, lvl="note": self.pm.log("gui", text, lvl))
        self.shm.sweep(full=True)
        self.shm.start()
        self.pm.before_start = self.shm.sweep
        self.pm.after_kill = self.shm.sweep
        self.units = Units(cfg)
        self.inspector = Inspector(cfg)
        self.camera = Camera()
        self.camera2 = Camera("SIMULATED CAMERA 2")
        self.datasets = Datasets(cfg)
        self.xela = XelaConfigurator(cfg, self.pm, self.units, on_change=self.dirty, on_files=self.rescan_system)
        self.xela.ensure_sim_files()
        self.recorder = Recorder(cfg, self, self.camera, on_change=self.dirty, camera2=self.camera2)
        self.learn = Learn(cfg, self)

        self._lock = threading.RLock()
        self._tm_lock = threading.Lock()
        self._clients = []
        self._dirty = True
        self._closing = threading.Event()
        self._inspect_lock = threading.Lock()      # one system scan at a time (inspector thread / rescan_system)
        self._log_buf = []
        self._last_state_json = ""
        self.events = collections.deque(maxlen=120)      # activity list shown in the GUI
        self._event_seq = 0

        # ---- live data from the hubs
        self.t_hand = None
        self.t_cmd = None
        self.t_lib = {"last": "", "t": None, "seq": 0}
        self.t_tac = {f: None for f in FINGERS}
        self.t_jog = {"enabled": False, "target": [0.0] * 16, "out": [0.0] * 16, "speed": 0.8}
        self.t_conn = {"lib": 0, "cmd": 0}
        self.t_gloves = {}
        self.graph1 = None
        self.graph1_t = 0.0
        self.graph2 = None
        self.graph2_t = 0.0

        # ---- derived state
        self.system = None
        self.health = {}
        self.external = {}
        self.control = {"owner": "none", "foreign": [], "estop_t": None, "estop_msg": ""}
        self._owned_t = 0.0          # last moment one of OUR senders (sliders, teleop, script) owned the hand
        self._estop_until = 0.0      # nothing may switch the motors on again before this time
        self._policy_until = 0.0     # a policy run from a terminal (hu run) has the joint control until this time
        self.tare = {f: None for f in FINGERS}
        self.tare_t = None
        self._valid_since = {f: None for f in FINGERS}
        self.sequence = {"running": False, "name": "", "step": "", "log": [], "ok": None, "cancel": False}
        self.can_job = {"running": False, "message": "", "ok": None, "t": None}
        self.baseline = {"running": False, "progress": 0.0, "result": None}
        self.sim_can = {("sim%d" % i): False for i in range(4)}
        self.sim_ctl = {"glove": {"mode": "wave", "curl": [0.0] * 5, "spread": 1.0}, "fault": {f: False for f in FINGERS}}
        self.orphans = []
        self._hub_next = {"hub1": 0.0, "hub2": 0.0}
        self._hub_fail = {"hub1": 0, "hub2": 0}
        self._hub2_recycled = 0.0
        self._shm_seen = set()
        self._hub_quiet = 0.0
        self._hotkeys = None
        # practice mode keeps its own saved poses, so practising never adds a pose to the real hand's list
        self.poses_path = os.path.join(cfg.sim_dir if cfg.sim else os.path.join(cfg.root, "config"), "poses.json")
        self.touch_test = {f: False for f in FINGERS}
        self.zero_report = None

        if cfg.sim:
            os.makedirs(cfg.sim_dir, exist_ok=True)
            self._write_sim_files()

        # ---- hub link
        base = os.environ.get("XDG_RUNTIME_DIR")
        if not base or not os.access(base, os.W_OK):
            base = tempfile.gettempdir()
        self.sock_dir = tempfile.mkdtemp(prefix="uskin_gui_", dir=base)
        self.sock_path = os.path.join(self.sock_dir, "hub.sock")
        self.hub = HubServer(self.sock_path, self._on_hub_msg, self._on_hub_connect, self._on_hub_disconnect)

        self.pm.add_listener(self._on_pm_event)
        for u in self.units.all_static():
            self.pm.get(u.name).unit = u
        self.camera.overlay_fn = self._camera_overlay
        self.camera2.overlay_fn = self._camera_overlay

        try:
            self.orphans = [{"pid": p, "unit": u, "cmd": c} for p, u, c in find_orphans(self.session)]
        except Exception:
            self.orphans = []

        self._threads = [
            threading.Thread(target=self._monitor_loop, name="monitor", daemon=True),
            threading.Thread(target=self._inspect_loop, name="inspector", daemon=True),
            threading.Thread(target=self._broadcast_loop, name="broadcast", daemon=True),
        ]
        for t in self._threads:
            t.start()
        self.note("info", "GUI backend started (%s mode)" % ("SIMULATION" if cfg.sim else "REAL HARDWARE"))
        if cfg.load_error:
            self.note("warn", cfg.load_error)
        self._apply_hotkeys()

    # ================================================================ plumbing
    def _prune_logs(self, keep=30):
        try:
            names = sorted(n for n in os.listdir(self.cfg.log_root)
                           if os.path.isdir(os.path.join(self.cfg.log_root, n)) and n[:8].isdigit())
        except OSError:
            return
        for n in names[:-keep]:
            shutil.rmtree(os.path.join(self.cfg.log_root, n), ignore_errors=True)

    def dirty(self):
        self._dirty = True

    def note(self, level, text):
        """Activity entry + toast in every browser."""
        with self._lock:
            self._event_seq += 1
            ev = {"i": self._event_seq, "t": time.time(), "level": level, "text": str(text)}
            self.events.append(ev)
        self.pm.log("gui", str(text), {"error": "err", "warn": "warn"}.get(level, "info"))
        self._push_all("toast", safe_dumps(ev))
        self.dirty()

    def _on_pm_event(self, kind, payload):
        if kind == "log":
            row = payload["row"]
            with self._lock:
                self._log_buf.append({"u": payload["unit"], "i": row["i"], "t": row["t"], "s": row["s"], "l": row["l"]})
        else:
            self.dirty()
            name = payload
            if name == LEARN_UNIT:
                self.learn.on_unit_state()        # a job of the Learn page reports its own end
                return
            info = self.pm.info(name)
            if info and info["state"] == "failed" and name not in ("hub1", "hub2"):
                tail = [r["s"] for r in self.pm.tail(name, limit=40) if r["l"] == "err"]
                self.note("error", "%s stopped unexpectedly. %s" % (info["title"], tail[-1] if tail else info["last_error"]))

    # ---------------------------------------------------------------- clients
    def add_client(self):
        c = Client()
        with self._lock:
            self._clients.append(c)
        c.push("state", self.state_json())
        c.push("tare", self.tare_json())
        return c

    def remove_client(self, c):
        c.closed = True
        with self._lock:
            if c in self._clients:
                self._clients.remove(c)

    def _push_all(self, event, data):
        with self._lock:
            clients = list(self._clients)
        for c in clients:
            c.push(event, data)

    # ================================================================ hubs
    def _on_hub_connect(self, name):
        if name != "ros1_hub" and time.time() < self._hub_quiet:
            self.pm.log("gui", "ROS 2 link connected again", "note")      # our own restart: no toast
        else:
            self.note("info", "%s connected" % ("ROS 1 link" if name == "ros1_hub" else "ROS 2 link"))
        key = "hub1" if name == "ros1_hub" else "hub2"
        self._hub_fail[key] = 0

    def _on_hub_disconnect(self, name):
        with self._tm_lock:
            if name == "ros1_hub":
                self.t_hand = None
                self.t_cmd = None
                self.t_tac = {f: None for f in FINGERS}
                self.t_jog = dict(self.t_jog, enabled=False)
                self.graph1 = None
            else:
                self.t_gloves = {}
                self.graph2 = None
        self.dirty()

    def _on_hub_msg(self, name, m):
        t = m.get("t")
        now = time.time()
        if t == "tm":
            with self._tm_lock:
                h = m.get("hand")
                if h is None:
                    self.t_hand = None
                else:
                    cur = self.t_hand or {}
                    if "pos" in h:
                        cur["pos"], cur["vel"], cur["eff"] = h["pos"], h["vel"], h["eff"]
                    cur["seq"], cur["t"], cur["hz"] = h["seq"], now - h["age"], h["hz"]
                    self.t_hand = cur if "pos" in cur else None
                c = m.get("cmd")
                if c is None:
                    self.t_cmd = None
                else:
                    cur = self.t_cmd or {}
                    if "pos" in c:
                        cur["pos"] = c["pos"]
                    cur["seq"], cur["t"], cur["hz"], cur["len"] = c["seq"], now - c["age"], c["hz"], c["len"]
                    self.t_cmd = cur if "pos" in cur else None
                lib = m.get("lib") or {}
                self.t_lib = {"last": lib.get("last", ""), "seq": lib.get("seq", 0),
                              "t": (now - lib["age"]) if lib.get("age") is not None else None}
                for f, d in (m.get("tac") or {}).items():
                    if f not in self.t_tac:
                        continue
                    if d is None:
                        self.t_tac[f] = None
                        continue
                    cur = self.t_tac[f] or {}
                    if "raw" in d:
                        cur["raw"] = d["raw"]
                    cur.update(seq=d["seq"], t=now - d["age"], hz=d["hz"], model=d["model"], n=d["n"],
                               n_sensors=d["n_sensors"])
                    self.t_tac[f] = cur if "raw" in cur else None
                if m.get("jog"):
                    self.t_jog = m["jog"]
                if m.get("conn"):
                    self.t_conn = m["conn"]
        elif t == "manus":
            with self._tm_lock:
                gl = {}
                for idx, d in (m.get("gloves") or {}).items():
                    cur = self.t_gloves.get(idx) or {}
                    if "erg" in d:
                        cur["erg"] = d["erg"]
                    cur.update(seq=d["seq"], t=now - d["age"], hz=d["hz"], glove_id=d["glove_id"], side=d["side"],
                               erg_count=d["erg_count"], raw_node_count=d.get("raw_node_count", 0))
                    if "erg" in cur:
                        gl[idx] = cur
                self.t_gloves = gl
        elif t == "graph":
            self.graph1 = {"nodes": m.get("nodes") or [], "pubs": m.get("pubs") or {}, "subs": m.get("subs") or {}}
            self.graph1_t = now
        elif t == "graph2":
            self.graph2 = m
            self.graph2_t = now
        elif t == "event":
            kind = m.get("kind")
            if kind == "jog_disabled":
                self.note("warn", "Joint control was switched off automatically: %s" % m.get("reason", ""))
            elif kind in ("master_lost", "master_restarted"):
                self.note("warn", "The ROS master %s - reconnecting the GUI link."
                          % ("went away" if kind == "master_lost" else "was restarted"))

    def hub1(self, obj, timeout=2.0):
        """Send a command to the ROS 1 hub and wait for the answer -> (ok, message)."""
        if not self.hub.connected("ros1_hub"):
            return False, "The GUI is not connected to ROS 1 yet - start roscore (step 'ROS master') first."
        return self.hub.request("ros1_hub", obj, timeout)

    def hub2(self, obj, timeout=2.0):
        if not self.hub.connected("manus_hub"):
            return False, "The ROS 2 link of the GUI is not running yet."
        return self.hub.request("manus_hub", obj, timeout)

    # ================================================================ live-data accessors
    # (also the data source of the recorder)
    def hand(self):
        with self._tm_lock:
            h = self.t_hand
            if not h:
                return None
            return {"pos": h["pos"], "vel": h["vel"], "eff": h["eff"], "age": time.time() - h["t"], "hz": h["hz"]}

    def command(self):
        with self._tm_lock:
            c = self.t_cmd
            if not c:
                return None
            return {"pos": c["pos"], "age": time.time() - c["t"], "hz": c["hz"], "len": c["len"]}

    def tactile(self, finger):
        with self._tm_lock:
            t = self.t_tac.get(finger)
            if not t:
                return None
            return {"raw": t["raw"], "age": time.time() - t["t"], "n": t["n"], "model": t["model"],
                    "seq": t["seq"], "hz": t["hz"], "n_sensors": t["n_sensors"]}

    def glove_index(self):
        topic = str(self.cfg.get("manus", "topic", default="/manus_glove_0"))
        digits = "".join(ch for ch in topic.rsplit("_", 1)[-1] if ch.isdigit())
        return digits or "0"

    def manus(self):
        """The glove the teleoperation listens to (topic + side filter), or None."""
        idx = self.glove_index()
        side = str(self.cfg.get("manus", "side_filter", default="") or "").strip().lower()
        with self._tm_lock:
            g = self.t_gloves.get(idx)
            if not g:
                return None
            if side and str(g.get("side", "")).strip().lower() != side:
                return None
            return {"glove_id": g["glove_id"], "side": g["side"], "erg": g["erg"], "erg_count": g["erg_count"],
                    "age": time.time() - g["t"], "hz": g["hz"], "idx": idx}

    def context(self):
        return {
            "gui_version": __version__,
            "hand": {k: self.cfg.get("hand", k) for k in ("side", "controller", "num")},
            "teleop_script": self.cfg.get("manus", "teleop_script") if self.pm.is_running("teleop") else None,
            "control_owner": self.control.get("owner"),
            "tactile_configs": {f: self.cfg.sensor(f)["config"] for f in FINGERS},
        }

    def _camera_overlay(self):
        lines = []
        h = self.hand()
        if h:
            lines.append("hand: " + " ".join("%.1f" % v for v in h["pos"][:8]))
            lines.append("      " + " ".join("%.1f" % v for v in h["pos"][8:16]))
        r = self.recorder
        if r.state == "recording":
            lines.append("REC episode%s  timestep %d" % (r.episode_index, r.timestep))
        return lines

    # ================================================================ monitor
    def _monitor_loop(self):
        k = 0
        while not self._closing.is_set():
            try:
                self._supervise_hubs()
                if self.hub.connected("ros1_hub"):
                    self.hub.send("ros1_hub", {"op": "ping"})
                self._update_health()
                if k % 8 == 0:
                    self.dirty()
            except Exception as e:  # noqa - the monitor must survive anything
                self.pm.log("gui", "monitor error: %r" % e, "err")
            k += 1
            self._closing.wait(0.25)

    def _supervise_hubs(self):
        now = time.time()
        master_up = port_open("127.0.0.1", self.cfg.master_port(), 0.2)
        self._master_ok = master_up
        want = {"hub1": master_up, "hub2": True}
        # Shared-memory ports that the guard set aside stay mapped by the ROS 2 link program.
        # When no other ROS 2 program runs, restart the link once so that they can be deleted.
        held = set(self.shm.snapshot()["held"])
        self._shm_seen &= held
        if (held - self._shm_seen and self.pm.is_running("hub2") and now - self._hub2_recycled > 30.0
                and not any(self.pm.is_active(n) for n in ("manus_pub", "bridge", "teleop", "script"))):
            self._shm_seen = held                 # one restart per set of ports, even if others keep some mapped
            self._hub2_recycled = now
            self._hub_quiet = now + 20.0
            self._hub_next["hub2"] = 0.0
            self.pm.log("gui", "ROS 2 link: restarting once to let go of the set-aside shared-memory ports", "note")
            self.pm.stop("hub2")
        for key in ("hub1", "hub2"):
            if not want[key] or self.pm.is_active(key) or now < self._hub_next[key]:
                continue
            unit = self.units.hub1(self.sock_path) if key == "hub1" else self.units.hub2(self.sock_path)
            self._hub_fail[key] += 1
            self._hub_next[key] = now + min(20.0, 2.0 * self._hub_fail[key])
            self.pm.start(unit)

    def _update_health(self):
        now = time.time()
        exp_n = int(self.cfg.get("tactile", "expected_taxels", default=30))
        health = {}
        master_up = getattr(self, "_master_ok", False)
        health["roscore"] = {"ok": master_up, "text": "ROS master answering on port %d" % self.cfg.master_port()
                             if master_up else "no ROS master on port %d" % self.cfg.master_port()}
        self.pm.set_health("roscore", master_up, health["roscore"]["text"] if master_up else "starting ...")

        h = self.hand()
        hand_ok = bool(h and h["age"] < 0.5 and len(h["pos"]) >= 16)
        health["hand"] = {"ok": hand_ok, "hz": h["hz"] if h else 0.0,
                          "text": ("joint_states at %.0f Hz" % h["hz"]) if hand_ok else "no joint_states"}
        self.pm.set_health("hand", hand_ok, health["hand"]["text"] if hand_ok else "waiting for joint_states ...")

        tac = {}
        for f in FINGERS:
            t = self.tactile(f)
            fresh = bool(t and t["age"] < 0.5)
            valid = fresh and tactile_valid(t["raw"])
            ok = valid and t["n"] == exp_n
            if ok:
                text = "%.0f Hz · %s · %d taxels" % (t["hz"], t["model"], t["n"])
            elif not fresh:
                text = "no data"
            elif not valid:
                text = "connected, but every reading is zero - the sensor does not answer"
            else:
                text = "%d taxels instead of %d - wrong model in the .ini file?" % (t["n"], exp_n)
            tac[f] = {"ok": ok, "fresh": fresh, "valid": valid, "text": text, "hz": t["hz"] if t else 0.0,
                      "model": t["model"] if t else "", "n": t["n"] if t else 0}
            self.pm.set_health("tactile_" + f, ok, text if fresh else "waiting for sensor data ...")
            # automatic display zero once a sensor has delivered valid data for one second
            if ok:
                if self._valid_since[f] is None:
                    self._valid_since[f] = now
                elif self.tare[f] is None and now - self._valid_since[f] > 1.0:
                    self.tare[f] = [list(r) for r in t["raw"]]
                    self.tare_t = now
                    self._push_all("tare", self.tare_json())
            else:
                self._valid_since[f] = None
                if not fresh and self.tare[f] is not None:
                    self.tare[f] = None
                    self._push_all("tare", self.tare_json())
        health["tactile"] = tac

        g = self.manus()
        with self._tm_lock:
            gloves = {i: {"side": d["side"], "glove_id": d["glove_id"], "hz": d["hz"], "age": now - d["t"],
                          "erg_count": d["erg_count"]} for i, d in self.t_gloves.items()}
        glove_ok = bool(g and g["age"] < 1.0)
        if glove_ok:
            mtext = "%s glove (id %s) at %.0f Hz" % (g["side"], g["glove_id"], g["hz"])
        elif any(d["age"] < 1.0 for d in gloves.values()):
            mtext = "a glove is publishing, but not the one configured (topic %s, side %s)" % (
                self.cfg.get("manus", "topic"), self.cfg.get("manus", "side_filter"))
        else:
            mtext = "no glove data"
        health["manus"] = {"ok": glove_ok, "text": mtext, "gloves": gloves}
        self.pm.set_health("manus_pub", glove_ok, mtext if glove_ok else "waiting for a glove (switched on? paired?) ...")

        g1 = self.graph1 if (self.graph1 and now - self.graph1_t < 6.0) else None
        nodes = (g1 or {}).get("nodes") or []
        bridge_ok = any(n.startswith("/ros_bridge") for n in nodes)
        health["bridge"] = {"ok": bridge_ok, "text": "ros_bridge node is registered with the ROS master"
                            if bridge_ok else "no ros_bridge node"}
        self.pm.set_health("bridge", bridge_ok, health["bridge"]["text"] if bridge_ok else "connecting ...")

        c = self.command()
        cmd_ok = bool(c and c["age"] < 0.5 and c["hz"] > 5.0)
        teleop_running = self.pm.is_running("teleop")
        health["teleop"] = {"ok": bool(teleop_running and cmd_ok), "hz": c["hz"] if c else 0.0,
                            "text": ("joint commands reach the hand at %.0f Hz" % c["hz"]) if (teleop_running and cmd_ok)
                            else "no joint commands on the ROS 1 side"}
        self.pm.set_health("teleop", health["teleop"]["ok"],
                           health["teleop"]["text"] if health["teleop"]["ok"] else "waiting for the first command ...")

        prefix = self.cfg.hand_topic_prefix()
        cmd_pubs = [n for n in ((g1 or {}).get("pubs") or {}).get("/%s/joint_cmd" % prefix, []) if n != "/uskin_gui_hub"]
        hand_nodes = ((g1 or {}).get("pubs") or {}).get("/%s/joint_states" % prefix, [])
        jog_on = bool(self.t_jog.get("enabled"))
        script_info = self.pm.info("script")
        script_cmd = bool(self.pm.is_running("script") and script_info and
                          any(x in script_info["title"] for x in ("teleop.py", "leader_datacollection.py")))
        if teleop_running:
            owner = "teleop"
        elif jog_on:
            owner = "jog"
        elif script_cmd:
            owner = "script"
        else:
            owner = "none"
        if owner != "none":
            self._owned_t = now
        foreign = []
        # Commands that arrive while none of our senders is active belong to another program. The last
        # messages of our own stream are still "fresh" for a moment after it stops: they do not count.
        if cmd_ok and owner == "none" and (now - c["age"]) > self._owned_t + 0.7:
            foreign = cmd_pubs or ["unknown publisher"]
        with self._lock:
            changed = (owner != self.control["owner"] or foreign != self.control["foreign"])
            self.control["owner"] = owner
            self.control["foreign"] = foreign
        ext = {
            "roscore": bool(master_up and not self.pm.is_active("roscore")),
            "hand": bool(hand_ok and not self.pm.is_active("hand")),
            "tactile": {f: bool(tac[f]["fresh"] and not self.pm.is_active("tactile_" + f)) for f in FINGERS},
            "manus_pub": bool(any(d["age"] < 1.0 for d in gloves.values()) and not self.pm.is_active("manus_pub")),
            "bridge": bool(bridge_ok and not self.pm.is_active("bridge")),
            "commander": bool(foreign),
            "hand_nodes": hand_nodes, "cmd_publishers": cmd_pubs,
        }
        if ext != self.external or health != self.health or changed:
            self.dirty()
        self.external = ext
        self.health = health

    def _inspect_once(self, force=False):
        with self._inspect_lock:
            snap = self.inspector.snapshot(max_age=0.0 if force else 0.5)
            if self.cfg.sim:
                snap = dict(snap)
                snap["can"] = self.sim_can_list()
            keep = dict(snap)
            keep.pop("t", None)
            cmp = safe_dumps(keep)
            if self.system is None or cmp != self._system_cmp:
                self._system_cmp = cmp
                self.system = snap
                self.dirty()

    def _inspect_loop(self):
        while not self._closing.is_set():
            try:
                self._inspect_once()
            except Exception as e:  # noqa
                self.pm.log("gui", "inspector error: %r" % e, "err")
            self._closing.wait(2.0)

    def rescan_system(self):
        """Look at the sensor files, the CAN interfaces and the ports again right now.

        Called when the GUI knows that something has just changed (xela_conf rewrote a sensor file, a
        file was restored or corrected, the CAN bus was switched), so that no page shows the state of
        two seconds ago - for example a sensor file as it was before the GUI's own corrections."""
        try:
            self._inspect_once(force=True)
        except Exception as e:  # noqa
            self.pm.log("gui", "inspector error: %r" % e, "err")

    _system_cmp = ""

    def can_list(self):
        """CAN interfaces as the GUI sees them (simulated ones in simulation)."""
        if self.cfg.sim:
            return self.sim_can_list()
        return (self.system or {}).get("can") or []

    def sim_can_list(self):
        out = []
        for i, f in enumerate(FINGERS):
            name = "sim%d" % i
            up = bool(self.sim_can.get(name))
            running = self.pm.is_running("tactile_" + f)
            out.append({"name": name, "up": up, "operstate": "UP" if up else "DOWN",
                        "state": "ERROR-ACTIVE" if up else "STOPPED", "bitrate": 1000000 if up else None,
                        "restart_ms": 100 if up else None, "rx_packets": 0, "tx_packets": 0, "rx_errors": 0,
                        "tx_errors": 0, "bus_off": 0, "bus_error": 0, "restarts": 0, "driver": "simulated",
                        "usb_path": "", "usb_serial": "SIM%04d" % i, "rx_rate": 3000.0 if (up and running) else 0.0,
                        "ok": up})
        return out

    # ================================================================ broadcast
    def _broadcast_loop(self):
        hz = float(self.cfg.get("gui", "telemetry_hz", default=30) or 30)
        period = 1.0 / min(60.0, max(5.0, hz))
        nxt = time.monotonic()
        last_state = 0.0
        last_logs = 0.0
        while not self._closing.is_set():
            now = time.monotonic()
            with self._lock:
                have_clients = bool(self._clients)
            if have_clients:
                self._push_all("tm", self.tm_json())
                if now - last_logs >= 0.1:
                    last_logs = now
                    with self._lock:
                        rows, self._log_buf = self._log_buf, []
                    if rows:
                        self._push_all("log", safe_dumps({"rows": rows[-800:]}))
                if (self._dirty and now - last_state >= 0.2) or now - last_state >= 1.0:
                    self._dirty = False
                    last_state = now
                    self._push_all("state", self.state_json())
            else:
                with self._lock:
                    self._log_buf = self._log_buf[-2000:]
            nxt += period
            delay = nxt - time.monotonic()
            if delay > 0:
                self._closing.wait(delay)
            else:
                nxt = time.monotonic()

    @staticmethod
    def _r(vals, nd=4):
        return [round(float(v), nd) for v in vals]

    def live_obs(self):
        """GET /api/obs: the live observation for a program that drives the hand through the joint control."""
        o = self.recorder.live_obs()
        with self._tm_lock:
            j = dict(self.t_jog)
        with self._lock:
            o["owner"] = self.control["owner"]
            o["estop_t"] = self.control["estop_t"]
        o["policy"] = self.policy_driving()           # a learned policy is feeding the joint control right now
        o["jog"] = {"enabled": bool(j.get("enabled")), "speed": j.get("speed"),
                    "target": [float(v) for v in j.get("target", [])],
                    "out": [float(v) for v in j.get("out", [])]}
        cam = self.camera.status()
        o["camera"] = {"opened": bool(cam["opened"]), "frame_seq": cam["frame_seq"],
                       "width": cam["width"], "height": cam["height"]}
        o["sim"] = bool(self.cfg.sim)
        o["now"] = time.time()
        return o

    def tm_json(self):
        now = time.time()
        with self._tm_lock:
            h, c = self.t_hand, self.t_cmd
            frame = {"now": now}
            frame["hand"] = ({"age": round(now - h["t"], 3), "hz": h["hz"], "pos": self._r(h["pos"]),
                              "vel": self._r(h["vel"], 3), "eff": self._r(h["eff"], 4)} if h else None)
            frame["cmd"] = ({"age": round(now - c["t"], 3), "hz": c["hz"], "len": c["len"],
                             "pos": self._r(c["pos"][:16])} if c else None)
            lib = self.t_lib
            frame["lib"] = {"last": lib["last"], "age": round(now - lib["t"], 2) if lib["t"] else None}
            tac = {}
            for f in FINGERS:
                t = self.t_tac[f]
                tac[f] = ({"age": round(now - t["t"], 3), "hz": t["hz"], "n": t["n"], "model": t["model"],
                           "raw": t["raw"]} if t else None)
            frame["tac"] = tac
            j = self.t_jog
            frame["jog"] = {"enabled": bool(j.get("enabled")), "target": self._r(j.get("target", [])),
                            "out": self._r(j.get("out", [])), "speed": j.get("speed", 0.8)}
            idx = self.glove_index()
            g = self.t_gloves.get(idx)
            frame["glove"] = ({"age": round(now - g["t"], 3), "hz": g["hz"], "side": g["side"],
                               "glove_id": g["glove_id"], "idx": idx,
                               "erg": {k: round(v, 2) for k, v in g["erg"].items()}} if g else None)
        r = self.recorder
        frame["rec"] = {"state": r.state, "timestep": r.timestep if r.state == "recording" else 0,
                        "elapsed": round(now - r._t_start, 2) if r.state == "recording" else 0.0}
        frame["owner"] = self.control["owner"]
        return safe_dumps(frame)

    def tare_json(self):
        return safe_dumps({"t": self.tare_t, "fingers": self.tare})

    # ================================================================ state
    def poses(self):
        builtin = [
            {"name": "Straight (zero pose)", "builtin": True,
             "q": [0.0] * 12 + [JOINT_LIMITS[12][0], 0.0, 0.0, 0.0]},
            {"name": "Half curl", "builtin": True,
             "q": [0.0, 0.6, 0.6, 0.4] * 3 + [0.4, 0.2, 0.2, 0.2]},
        ]
        user = read_json(self.poses_path, default={}) or {}
        out = list(builtin)
        for name in sorted(user):
            q = user[name]
            if isinstance(q, list) and len(q) == 16:
                out.append({"name": name, "builtin": False, "q": [float(v) for v in q]})
        return out

    def _hand_ctl(self):
        name, words, joint_cmd = self.controller_caps()
        return {"name": name, "lib": (None if words is None else sorted(words)), "joint_cmd": bool(joint_cmd)}

    def state(self):
        cfg = self.cfg
        # Order matters: the results of jobs (CAN job, sensor wizard) are read FIRST and the system scan
        # (self.system) after them.  A job refreshes the scan before it reports its result, so a state that
        # shows "finished" can never carry the CAN tiles or sensor files from before the job.
        can_job = dict(self.can_job)
        units = self.pm.snapshot()
        ip, reason = self.units.tactile_ip()
        sensors = cfg.sensors()
        xela = self.xela.status()
        xela["backups"] = {f: self.xela.backups(f)[:8] for f in FINGERS}
        xela["reference"] = {f: os.path.isfile(self.xela.reference_path(f)) for f in FINGERS}
        # what a person types in a terminal to configure each finger (shown by the wizard)
        xela["commands"] = {f: self.units.xela_conf(sensors[f]["channel"], sensors[f]["config"], f).terminal
                            for f in FINGERS}
        xela["scan_seconds"] = 5 if cfg.sim else 13
        xela["backup_dir"] = self.xela.backup_dir()
        rec = self.recorder.status()
        rec["preflight"] = self.recorder.preflight()
        g2 = self.graph2 if (self.graph2 and time.time() - self.graph2_t < 6.0) else None
        with self._lock:
            control = dict(self.control)
            events = list(self.events)[-60:]
        control["policy"] = self.policy_driving()     # the joint control is fed by a policy, not by the sliders
        control["policy_from"] = ("learn" if self.learn.driving() else "terminal") if control["policy"] else ""
        with self._lock:
            seq = dict(self.sequence)
            seq["log"] = list(seq["log"])[-40:]
        st = {
            "version": __version__, "sim": cfg.sim, "session": self.session, "time": time.time(),
            "uptime": time.time() - self.started, "root": cfg.root,
            "config": cfg.snapshot(), "config_error": cfg.load_error,
            "config_files": {"system": cfg.path, "overrides": cfg.override_path, "changed": cfg.overrides},
            "sensors": sensors,
            "units": units,
            "system": self.system,
            "can": self.can_list(),
            "tactile_ip": {"ip": ip, "reason": reason},
            "master": {"port": cfg.master_port(), "uri": cfg.master_uri(), "domain": cfg.ros_domain_id()},
            "shm": self.shm.snapshot(),
            "hubs": {"ros1": self.hub.connected("ros1_hub"), "ros2": self.hub.connected("manus_hub")},
            "graph": {
                "ros1_nodes": (self.graph1 or {}).get("nodes") or [],
                "ros2_nodes": (g2 or {}).get("nodes") or [],
                "ros2_cmd_publishers": (g2 or {}).get("cmd_publishers", 0),
                "ros2_glove_publishers": (g2 or {}).get("glove_publishers") or {},
            },
            "health": self.health, "external": self.external, "control": control,
            "steps": build_steps(self),
            "sequence": seq,
            "can_job": can_job,
            "xela": xela,
            "recorder": rec,
            "camera": self.camera.status(),
            "camera2": self.camera2.status(),
            "tare": {"t": self.tare_t, "fingers": {f: self.tare[f] is not None for f in FINGERS}},
            "baseline": {k: v for k, v in self.baseline.items()},
            "touch_test": dict(self.touch_test),
            "poses": self.poses(),
            "zero_report": self.zero_report,
            "teleop_scripts": self.units.teleop_scripts(),
            "lab_scripts": self.units.scripts(),
            "lab_script_dir": cfg.lab_script_dir, "lab_launcher_dir": cfg.lab_launcher_dir,
            "lib_commands": LIB_COMMANDS, "joint_limits": JOINT_LIMITS, "joint_labels": JOINT_LABELS,
            "hand_ctl": self._hand_ctl(),
            "joint_finger": JOINT_FINGER, "fingers": list(FINGERS),
            "orphans": self.orphans,
            "sim_ctl": self.sim_ctl if cfg.sim else None,
            "events": events,
            "data_roots": self.datasets.roots(),
            "hotkeys": bool(self._hotkeys),
            "learn": self.learn.status(),
        }
        return st

    def state_json(self):
        try:
            return safe_dumps(self.state())
        except Exception as e:  # noqa - never break the stream
            return json.dumps({"error": "state error: %r" % e})

    # ================================================================ shutdown
    def shutdown(self):
        if self._closing.is_set():
            return
        try:
            if self.recorder.state == "recording":
                self.recorder.finish(False)
        except Exception:
            pass
        self._closing.set()
        for cam in (self.camera, self.camera2):
            try:
                cam.close()
            except Exception:
                pass
        if self._hotkeys is not None:
            try:
                self._hotkeys.stop()
            except Exception:
                pass
        # motors off before the stack goes away (only if a controller is listening)
        try:
            if self.hub.connected("ros1_hub") and self.t_conn.get("lib", 0) > 0 and self.pm.is_running("hand"):
                if self.pm.is_running("teleop"):
                    self.pm.kill_now("teleop")
                self.hub.request("ros1_hub", {"op": "estop"}, 2.0)
        except Exception:
            pass
        self.pm.shutdown(order=STOP_ORDER, timeout=45.0)
        self.shm.close()
        self.hub.close()
        shutil.rmtree(self.sock_dir, ignore_errors=True)
        with self._lock:
            for c in self._clients:
                c.closed = True
                with c.cv:
                    c.cv.notify_all()
