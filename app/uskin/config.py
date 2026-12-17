"""Configuration loading / saving and all path resolution in one place."""
import copy
import os
import threading

import yaml

FINGERS = ("thumb", "index", "middle", "ring")

# Allegro joint order used on every topic (index, middle, ring, thumb).
JOINT_FINGER = ["index"] * 4 + ["middle"] * 4 + ["ring"] * 4 + ["thumb"] * 4
JOINT_LABELS = [
    "index abd", "index MCP", "index PIP", "index DIP",
    "middle abd", "middle MCP", "middle PIP", "middle DIP",
    "ring abd", "ring MCP", "ring PIP", "ring DIP",
    "thumb rot", "thumb abd", "thumb MCP", "thumb IP",
]
# Joint limits from allegro_hand_description_{left,right}.urdf (identical for
# both hands).  [lower, upper] in rad.
JOINT_LIMITS = [
    [-0.47, 0.47], [-0.196, 1.61], [-0.174, 1.709], [-0.227, 1.618],
    [-0.47, 0.47], [-0.196, 1.61], [-0.174, 1.709], [-0.227, 1.618],
    [-0.47, 0.47], [-0.196, 1.61], [-0.174, 1.709], [-0.227, 1.618],
    [0.263, 1.396], [-0.105, 1.163], [-0.189, 1.644], [-0.162, 1.719],
]

# Grasp-library commands understood by allegro_node_grasp (lib_cmd topic) and
# the key that the terminal keyboard node maps to each of them.
LIB_COMMANDS = [
    {"cmd": "home", "key": "H", "title": "Home", "desc": "Move to the BHand home pose."},
    {"cmd": "ready", "key": "R", "title": "Ready", "desc": "Ready pose (fingers pre-shaped for grasping)."},
    {"cmd": "grasp_3", "key": "G", "title": "Grasp 3", "desc": "Three-finger grasp."},
    {"cmd": "grasp_4", "key": "F", "title": "Grasp 4", "desc": "Four-finger grasp."},
    {"cmd": "pinch_it", "key": "P", "title": "Pinch I-T", "desc": "Pinch with index and thumb."},
    {"cmd": "pinch_mt", "key": "M", "title": "Pinch M-T", "desc": "Pinch with middle and thumb."},
    {"cmd": "envelop", "key": "E", "title": "Envelop", "desc": "Power (enveloping) grasp."},
    {"cmd": "gravcomp", "key": "Z", "title": "Gravity comp", "desc": "Gravity compensation: fingers float and can be moved by hand."},
    {"cmd": "off", "key": "O", "title": "Motors OFF", "desc": "Zero torque. Fingers go limp."},
    {"cmd": "save", "key": "S", "title": "Save pose", "desc": "Store the current joint angles as the PD target."},
    {"cmd": "pdControl", "key": "Space", "title": "PD hold", "desc": "Joint PD control towards the stored target."},
]

# The lib_cmd words each controller program understands (read from the driver sources in
# ros_ws/src/allegro_hand_packages/allegro_hand_controllers/src).  None = all of LIB_COMMANDS.
# "torque" does not listen to joint_cmd at all (it takes torque_cmd), so sliders and the glove cannot move it.
# In that program the words "save" and "on" do not save a pose: they switch torque control ON.  The GUI
# has no torque commands to send, so for "torque" it offers Motors OFF only.
CONTROLLER_LIB = {
    "grasp": None,
    "pd": ("home", "off", "save", "pdControl"),
    "velsat": ("home", "off", "save", "pdControl"),
    "torque": ("off",),
}

DEFAULTS = {
    "hand": {
        "side": "left", "controller": "grasp", "num": 0, "rviz": False,
        "joint_11_position_direction": 1, "joint_11_motor_direction": -1,
        "joint_9_position_offset": 0.059648843, "joint_10_position_offset": 0.0252975,
        "joint_11_position_offset": 1.72404684, "ring_flexion_zero_on_start": False,
    },
    "tactile": {
        "ip": "192.168.11.26", "ip_mode": "auto", "expected_model": "uSCu", "expected_taxels": 30,
        "launch_stagger_sec": 3, "can_bitrate": 1000000, "can_restart_ms": 100,
        "sensors": {
            "thumb": {"enable": True, "ns": "thumb_tip", "port": 5000, "channel": "can0", "config": "/etc/xela/thumb.ini"},
            "index": {"enable": True, "ns": "index_tip", "port": 5050, "channel": "can1", "config": "/etc/xela/index.ini"},
            "middle": {"enable": True, "ns": "middle_tip", "port": 5100, "channel": "can2", "config": "/etc/xela/middle.ini"},
            "ring": {"enable": True, "ns": "ring_tip", "port": 5150, "channel": "can3", "config": "/etc/xela/ring.ini"},
        },
    },
    "manus": {
        "topic": "/manus_glove_0", "side_filter": "Left", "connection_mode": "integrated", "host_ip": "",
        "host_discovery_seconds": 5, "auto_pair": True, "teleop_script": "manusallegro.py", "teleop_args": "",
    },
    "recorder": {
        "data_root": "data", "dataset": "my_first_task", "mode": "manus", "max_timestep": 200, "ctrl_freq": 10.0,
        "camera_device": 0, "camera_enabled": True,
        "camera2_device": 2, "camera2_enabled": True, "video_fps": 20.0, "video_width": 640, "video_height": 480,
        "command_timeout": 0.5, "require_all_sensors": True, "global_hotkeys": False, "extra_data_roots": [],
    },
    "jog": {"max_speed": 0.8, "publish_rate": 100},
    "gui": {"port": 8765, "browser": "auto", "telemetry_hz": 30},
}


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _prune(over, base):
    """The part of `over` that really differs from `base` (same nesting; leaves equal to base are dropped)."""
    out = {}
    for k, v in (over or {}).items():
        known = isinstance(base, dict) and k in base
        b = base[k] if known else None
        if isinstance(v, dict) and isinstance(b, dict):
            sub = _prune(v, b)
            if sub:
                out[k] = sub
        elif not known or type(v) is bool and type(b) is not bool or v != b:
            out[k] = copy.deepcopy(v)
    return out


class Config:
    """Thread-safe view of config/system.yaml plus derived paths."""

    def __init__(self, bundle_root, sim=False):
        self.root = os.path.abspath(bundle_root)
        self.sim = bool(sim)
        # config/system.yaml is the documented, hand-edited description of the lab
        # set-up; the GUI never rewrites it.  What is changed in the GUI goes to a
        # small override file (a separate one for simulation / practice).
        self.path = os.path.join(self.root, "config", "system.yaml")
        if self.sim:
            self.override_path = os.path.join(self.root, "data", "_simulation", "gui_settings.yaml")
        else:
            self.override_path = os.path.join(self.root, "config", "gui_settings.yaml")
        self._lock = threading.RLock()
        self.data = copy.deepcopy(DEFAULTS)
        self.base = copy.deepcopy(DEFAULTS)    # system.yaml alone, without the GUI's own changes
        self.overrides = {}                    # the GUI's own changes: only values that differ from system.yaml
        self.load_error = None
        self.load()

    # ------------------------------------------------------------------ io
    def load(self):
        with self._lock:
            self.load_error = None
            try:
                with open(self.path, "r") as f:
                    raw = yaml.safe_load(f) or {}
                if not isinstance(raw, dict):
                    raise ValueError("top level must be a mapping")
                self.data = _merge(DEFAULTS, raw)
            except FileNotFoundError:
                self.data = copy.deepcopy(DEFAULTS)
                self.load_error = "config/system.yaml not found - using built-in defaults"
            except Exception as e:  # malformed yaml
                self.data = copy.deepcopy(DEFAULTS)
                self.load_error = "config/system.yaml could not be parsed (%s) - using defaults" % e
            self._normalise()
            self.base = copy.deepcopy(self.data)
            self.overrides = {}
            try:
                with open(self.override_path, "r") as f:
                    over = yaml.safe_load(f) or {}
                if isinstance(over, dict):
                    self.data = _merge(self.data, over)
                    self.overrides = _prune(over, self.base)
            except FileNotFoundError:
                pass
            except Exception as e:
                self.load_error = "%s could not be parsed (%s) - ignoring it" % (os.path.basename(self.override_path), e)
            self._normalise()

    def _normalise(self):
        d = self.data
        d["hand"]["side"] = str(d["hand"].get("side", "left")).lower()
        if d["hand"]["side"] not in ("left", "right"):
            d["hand"]["side"] = "left"
        d["hand"]["controller"] = str(d["hand"].get("controller", "grasp")).lower()
        if d["hand"]["controller"] not in ("grasp", "pd", "velsat", "torque"):
            d["hand"]["controller"] = "grasp"
        sensors = d["tactile"].get("sensors") or {}
        for f in FINGERS:
            s = _merge(DEFAULTS["tactile"]["sensors"][f], sensors.get(f) or {})
            s["port"] = int(s["port"])
            s["enable"] = bool(s["enable"])
            sensors[f] = s
        d["tactile"]["sensors"] = {f: sensors[f] for f in FINGERS}
        r = d["recorder"]
        r["max_timestep"] = max(1, int(r["max_timestep"]))
        r["ctrl_freq"] = min(100.0, max(1.0, float(r["ctrl_freq"])))
        r["extra_data_roots"] = [str(x) for x in (r.get("extra_data_roots") or [])]

    def save(self):
        """Write the GUI's own changes to the override file (system.yaml is never touched).

        Only values that differ from system.yaml are kept; when none is left the file is removed."""
        with self._lock:
            if not self.overrides:
                try:
                    os.remove(self.override_path)
                except FileNotFoundError:
                    pass
                return
            os.makedirs(os.path.dirname(self.override_path), exist_ok=True)
            header = (
                "# Settings changed in the GUI.  They OVERRIDE config/system.yaml.\n"
                "# Delete this file (or press 'Drop all changes made here' on the Settings page)\n"
                "# to return to the documented lab defaults.\n\n"
            )
            tmp = self.override_path + ".tmp"
            with open(tmp, "w") as f:
                f.write(header)
                yaml.safe_dump(self.overrides, f, default_flow_style=False, sort_keys=False)
            os.replace(tmp, self.override_path)

    def update(self, patch):
        with self._lock:
            self.data = _merge(self.data, patch)
            self._normalise()
            self.overrides = _prune(_merge(self.overrides, patch), self.base)
            self.save()

    def reset_overrides(self):
        with self._lock:
            try:
                os.remove(self.override_path)
            except FileNotFoundError:
                pass
            self.load()

    def snapshot(self):
        with self._lock:
            return copy.deepcopy(self.data)

    def get(self, *keys, default=None):
        with self._lock:
            cur = self.data
            for k in keys:
                if not isinstance(cur, dict) or k not in cur:
                    return default
                cur = cur[k]
            return copy.deepcopy(cur)

    # --------------------------------------------------------------- paths
    @property
    def ros_ws(self):
        return os.path.join(self.root, "ros_ws")

    @property
    def manus_ws(self):
        return os.path.join(self.root, "manus_ros2_ws")

    @property
    def app_dir(self):
        return os.path.join(self.root, "app")

    @property
    def terminal_dir(self):
        """The launchers and scripts (the 'terminal method')."""
        for name in ("terminal", "lab_terminal"):
            p = os.path.join(self.root, name)
            if os.path.isdir(os.path.join(p, "script")):
                return p
        return os.path.join(self.root, "terminal")

    @property
    def lab_script_dir(self):
        return os.path.join(self.terminal_dir, "script")

    @property
    def lab_launcher_dir(self):
        return os.path.join(self.terminal_dir, "launcher")

    @property
    def xela_suite_dir(self):
        return os.path.join(self.ros_ws, "src", "xela_package", "xela_suite_linux")

    @property
    def description_dir(self):
        return os.path.join(self.ros_ws, "src", "allegro_hand_packages", "allegro_hand_description")

    @property
    def docs_dir(self):
        return os.path.join(self.root, "docs")

    @property
    def log_root(self):
        return os.path.join(self.root, "logs")

    @property
    def sim_dir(self):
        return os.path.join(self.root, "data", "_simulation")

    @property
    def xela_backup_dir(self):
        return os.path.join(self.root, "config", "xela_backups")

    def data_root(self):
        p = self.get("recorder", "data_root", default="data") or "data"
        p = os.path.expanduser(str(p))
        if not os.path.isabs(p):
            p = os.path.join(self.root, p)
        p = os.path.normpath(p)
        if self.sim:
            return os.path.join(p, "_simulation", "datasets")
        return p

    def data_roots(self):
        """All folders the Data page may read: [(label, path, writable)]."""
        roots = [("GUI recordings" if not self.sim else "Simulation recordings", self.data_root(), True)]
        if self.sim:
            real = self.get("recorder", "data_root", default="data") or "data"
            real = os.path.expanduser(str(real))
            if not os.path.isabs(real):
                real = os.path.join(self.root, real)
            roots.append(("GUI recordings (real)", os.path.normpath(real), False))
        seen = {os.path.realpath(r[1]) for r in roots}
        own = os.path.join(self.root, "data")                # still listed after the save folder was moved elsewhere
        if os.path.isdir(own) and os.path.realpath(own) not in seen:
            seen.add(os.path.realpath(own))
            roots.append(("GUI data folder", own, not self.sim))
        for p in self.get("recorder", "extra_data_roots", default=[]) or []:
            p = os.path.expanduser(str(p))
            if os.path.isdir(p) and os.path.realpath(p) not in seen:      # not twice when it is also the save folder
                seen.add(os.path.realpath(p))
                roots.append((os.path.basename(p.rstrip("/")) or p, p, False))
        return roots

    def sensor(self, finger):
        s = self.get("tactile", "sensors", finger)
        if s is None:
            raise KeyError(finger)
        if self.sim:
            # Never touch the real /etc/xela, the real CAN bus or the real ports
            # while practising in simulation.
            s["config"] = os.path.join(self.sim_dir, "etc_xela", "%s.ini" % finger)
            s["channel"] = "sim%d" % FINGERS.index(finger)
            s["port"] = int(s["port"]) + 10000
        return s

    # ------------------------------------------------- ROS network identity
    # Simulation uses its own ROS 1 master port and its own ROS 2 domain, so a
    # simulated command can never reach a real hand controller on this PC.
    def master_port(self):
        return 11411 if self.sim else 11311

    def master_uri(self):
        return "http://localhost:%d" % self.master_port()

    def ros_domain_id(self):
        return "77" if self.sim else None

    def sensors(self):
        return {f: self.sensor(f) for f in FINGERS}

    def hand_topic_prefix(self):
        return "allegroHand_%d" % int(self.get("hand", "num", default=0))
