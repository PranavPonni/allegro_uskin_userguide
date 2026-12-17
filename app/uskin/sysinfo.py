"""Read-only inspection of the computer: USB devices, CAN interfaces, ports,
files and workspaces.  Nothing in this module changes the system."""
import glob
import json
import os
import re
import socket
import time

from .config import FINGERS
from .util import human_size, local_ipv4, run

USB_PEAK = ("0c72", None)            # PEAK PCAN-USB   -> Allegro hand
USB_ESD = ("0ab4", "0010")           # esd CAN-USB/2    -> one per uSkin fingertip
USB_FOOT = ("3553", "b001")          # PCsensor foot switch
MANUS_VENDORS = ("3325",)            # MANUS dongle (udev rule 70-manus-hid.rules)
MANUS_PAIRS = (("1915", "83fd"),)


def _read(path, default=""):
    try:
        with open(path, "r", errors="replace") as f:
            return f.read().split("\n")[0].strip()
    except OSError:
        return default


def camera_list(paths):
    """[{"device", "name"}] of the nodes that deliver pictures (a webcam also has a metadata node, index 1)."""
    out = []
    for p in paths:
        node = os.path.basename(p)
        base = os.path.join("/sys/class/video4linux", node)
        if _read(os.path.join(base, "index"), "0") != "0":
            continue
        out.append({"device": int(re.sub(r"\D", "", node) or 0), "name": camera_name(node)})
    return out


def camera_name(device):
    """Product name of /dev/videoN ("" if unknown); ``device`` is N or "videoN"."""
    node = device if isinstance(device, str) else "video%d" % device
    return _read(os.path.join("/sys/class/video4linux", node, "name")).split(":")[0].strip()


def usb_devices():
    out = []
    for d in sorted(glob.glob("/sys/bus/usb/devices/*")):
        vid = _read(os.path.join(d, "idVendor"))
        if not vid:
            continue
        out.append({
            "path": os.path.basename(d), "vid": vid, "pid": _read(os.path.join(d, "idProduct")),
            "manufacturer": _read(os.path.join(d, "manufacturer")), "product": _read(os.path.join(d, "product")),
            "serial": _read(os.path.join(d, "serial")),
        })
    return out


def can_interfaces():
    """socketcan interfaces with state, bit rate and traffic counters."""
    rc, out, err = run(["ip", "-details", "-statistics", "-json", "link", "show", "type", "can"], timeout=4.0)
    res = []
    if rc != 0:
        return res
    try:
        data = json.loads(out or "[]")
    except ValueError:
        return res
    for itf in data:
        name = itf.get("ifname", "?")
        info = (itf.get("linkinfo") or {}).get("info_data") or {}
        xst = (itf.get("linkinfo") or {}).get("info_xstats") or {}
        st = itf.get("stats64") or {}
        dev = os.path.realpath("/sys/class/net/%s/device" % name)
        flags = itf.get("flags") or []
        res.append({
            "name": name,
            "up": "UP" in flags,
            "operstate": itf.get("operstate", ""),
            "state": info.get("state", ""),
            "bitrate": (info.get("bittiming") or {}).get("bitrate"),
            "restart_ms": info.get("restart_ms"),
            "rx_packets": (st.get("rx") or {}).get("packets", 0),
            "tx_packets": (st.get("tx") or {}).get("packets", 0),
            "rx_errors": (st.get("rx") or {}).get("errors", 0),
            "tx_errors": (st.get("tx") or {}).get("errors", 0),
            "bus_off": xst.get("bus_off", 0),
            "bus_error": xst.get("bus_error", 0),
            "restarts": xst.get("restarts", 0),
            "driver": os.path.basename(os.path.realpath(os.path.join(dev, "driver"))) if os.path.exists(dev) else "",
            "usb_path": os.path.basename(dev) if os.path.exists(dev) else "",
            "usb_serial": _read(os.path.join(os.path.dirname(dev), "serial")) if os.path.exists(dev) else "",
        })
    res.sort(key=lambda c: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", c["name"])])
    return res


def listening_ports(ports):
    """Who is listening on the given TCP ports: {port: {pid, cmd} | None}.

    Uses ``ss`` (no root needed for the user's own processes)."""
    rc, out, _ = run(["ss", "-H", "-ltnp"], timeout=4.0)
    res = {int(p): None for p in ports}
    if rc != 0:
        return res
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        local = parts[3]
        try:
            port = int(local.rsplit(":", 1)[1])
        except (ValueError, IndexError):
            continue
        if port not in res:
            continue
        m = re.search(r'users:\(\("([^"]*)",pid=(\d+)', line)
        entry = {"address": local, "pid": None, "name": "", "cmd": ""}
        if m:
            entry["name"] = m.group(1)
            entry["pid"] = int(m.group(2))
            try:
                with open("/proc/%d/cmdline" % entry["pid"], "rb") as f:
                    entry["cmd"] = f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()[:200]
            except OSError:
                pass
        res[port] = entry
    return res


def port_open(host, port, timeout=0.3):
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def parse_ini(path):
    """Parse a XELA .ini (duplicate keys / sections tolerated).

    Returns {"exists", "mtime", "size", "text", "can": {...}, "sensors": [{...}], "error"}"""
    info = {"path": path, "exists": False, "mtime": None, "size": 0, "text": "", "can": {}, "sensors": [],
            "error": ""}
    try:
        st = os.stat(path)
        with open(path, "r", errors="replace") as f:
            text = f.read()
    except OSError as e:
        info["error"] = str(e)
        return info
    info.update(exists=True, mtime=st.st_mtime, size=st.st_size, text=text)
    section = None
    cur = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        m = re.match(r"^\[(.+?)\]$", line)
        if m:
            section = m.group(1).strip()
            if section.lower().startswith("sensor"):
                cur = {}
                info["sensors"].append(cur)
            else:
                cur = None
            continue
        if "=" not in line:
            continue
        k, v = [x.strip() for x in line.split("=", 1)]
        if section and section.upper() == "CAN":
            info["can"][k] = v
        elif cur is not None:
            cur[k] = v
    if not info["can"].get("channel"):
        info["error"] = "no [CAN] channel entry"
    elif not info["sensors"]:
        info["error"] = "no [sensor] section"
    return info


class Inspector:
    def __init__(self, cfg):
        self.cfg = cfg
        self._cache = None
        self._cache_t = 0.0
        self._prev_can = {}

    def hardware(self):
        usb = usb_devices()
        esd = [u for u in usb if u["vid"] == USB_ESD[0] and u["pid"] == USB_ESD[1]]
        peak = [u for u in usb if u["vid"] == USB_PEAK[0]]
        manus = [u for u in usb if u["vid"] in MANUS_VENDORS or (u["vid"], u["pid"]) in MANUS_PAIRS]
        foot = [u for u in usb if (u["vid"], u["pid"]) == USB_FOOT]
        pcan_nodes = sorted(glob.glob("/dev/pcanusb*"))
        videos = sorted(glob.glob("/dev/video*"), key=lambda p: int(re.sub(r"\D", "", p) or 0))
        return {
            "peak": {"count": len(peak), "device_nodes": pcan_nodes},
            "esd": {"count": len(esd), "serials": [u["serial"] for u in esd]},
            "manus": {"count": len(manus), "devices": ["%s:%s %s" % (u["vid"], u["pid"], u["product"]) for u in manus],
                      "udev_rule": os.path.exists("/etc/udev/rules.d/70-manus-hid.rules")},
            "footswitch": {"count": len(foot)},
            "cameras": videos,
            "camera_list": camera_list(videos),
        }

    def can(self):
        now = time.time()
        cans = can_interfaces()
        for c in cans:
            prev = self._prev_can.get(c["name"])
            if prev and now > prev[0]:
                c["rx_rate"] = max(0.0, (c["rx_packets"] - prev[1]) / (now - prev[0]))
            else:
                c["rx_rate"] = 0.0
            self._prev_can[c["name"]] = (now, c["rx_packets"])
            want = int(self.cfg.get("tactile", "can_bitrate", default=1000000))
            c["ok"] = bool(c["up"] and c["bitrate"] == want and c["state"] not in ("BUS-OFF", "STOPPED"))
        return cans

    def xela_files(self):
        res = {}
        for f in FINGERS:
            s = self.cfg.sensor(f)
            info = parse_ini(s["config"])
            exp_model = self.cfg.get("tactile", "expected_model", default="uSCu")
            models = [x.get("model") for x in info["sensors"]]
            info["finger"] = f
            info["expected_channel"] = s["channel"]
            info["expected_model"] = exp_model
            info["channel_ok"] = info["can"].get("channel") == s["channel"]
            info["model_ok"] = bool(models) and all(m == exp_model for m in models)
            info["ok"] = bool(info["exists"] and not info["error"] and info["channel_ok"] and info["model_ok"])
            res[f] = info
        return res

    def workspaces(self):
        ros1 = os.path.exists(os.path.join(self.cfg.ros_ws, "devel", "setup.bash"))
        ros1_bins = [
            os.path.join(self.cfg.ros_ws, "devel", "lib", "allegro_hand_controllers", "allegro_node_grasp"),
            os.path.join(self.cfg.ros_ws, "devel", "lib", "python3", "dist-packages", "xela_server_ros", "msg"),
        ]
        ros2 = os.path.exists(os.path.join(self.cfg.manus_ws, "install", "setup.bash"))
        ros2_bin = os.path.join(self.cfg.manus_ws, "install", "manus_ros2", "lib", "manus_ros2", "manus_data_publisher")
        launch = os.path.join(self.cfg.ros_ws, "src", "allegro_hand_packages", "allegro_hand_controllers", "launch",
                              "allegro_hand.launch")
        joint_args = False
        try:
            with open(launch, "r") as f:
                joint_args = "JOINT_11_MOTOR_DIRECTION" in f.read()
        except OSError:
            pass
        return {
            "ros1_built": bool(ros1 and all(os.path.exists(p) for p in ros1_bins)),
            "ros2_built": bool(ros2 and os.path.exists(ros2_bin)),
            "noetic": os.path.exists("/opt/ros/noetic/setup.bash"),
            "foxy": os.path.exists("/opt/ros/foxy/setup.bash"),
            "bridge": os.path.exists("/opt/ros/foxy/lib/ros1_bridge/dynamic_bridge"),
            "xela_suite": all(os.access(os.path.join(self.cfg.xela_suite_dir, t), os.X_OK)
                              for t in ("xela_server", "xela_conf", "xela_viz")),
            "launch_has_joint_args": joint_args,
        }

    def xela_log(self):
        p = "/etc/xela/LOG/xela_server.log"
        try:
            size = os.path.getsize(p)
        except OSError:
            return {"path": p, "exists": False, "size": 0, "human": "-"}
        return {"path": p, "exists": True, "size": size, "human": human_size(size)}

    def disk(self):
        try:
            st = os.statvfs(self.cfg.root)
            free = st.f_bavail * st.f_frsize
            return {"free": free, "human": human_size(free)}
        except OSError:
            return {"free": 0, "human": "?"}

    def snapshot(self, max_age=1.5):
        now = time.time()
        if self._cache is not None and now - self._cache_t < max_age:
            return self._cache
        ports = [self.cfg.master_port()] + [self.cfg.sensor(f)["port"] for f in FINGERS]
        snap = {
            "t": now,
            "hardware": self.hardware(),
            "can": self.can(),
            "xela": self.xela_files(),
            "workspaces": self.workspaces(),
            "ports": {str(k): v for k, v in listening_ports(ports).items()},
            "ips": [{"iface": i, "ip": a} for i, a in local_ipv4()],
            "xela_log": self.xela_log(),
            "disk": self.disk(),
        }
        self._cache, self._cache_t = snap, now
        return snap
