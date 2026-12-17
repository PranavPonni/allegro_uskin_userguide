"""Small helpers shared by the backend modules."""
import json
import os
import subprocess
import time

try:
    import numpy as np
except Exception:  # pragma: no cover
    np = None

# Variables that are copied from the GUI's own environment into every child.
# Everything else (PYTHONPATH, LD_LIBRARY_PATH, ROS_*, AMENT_*, conda ...) is
# rebuilt from scratch by sourcing the right setup files, so a terminal that
# has both ROS 1 and ROS 2 sourced can never leak a mixed environment.
_PASS_ENV = (
    "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR",
    "DBUS_SESSION_BUS_ADDRESS", "WAYLAND_DISPLAY", "XDG_SESSION_TYPE", "XDG_CURRENT_DESKTOP",
    "XDG_DATA_DIRS", "XDG_CONFIG_DIRS", "PULSE_SERVER",
)
CLEAN_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"


def clean_env(extra=None):
    env = {k: os.environ[k] for k in _PASS_ENV if k in os.environ}
    env["PATH"] = CLEAN_PATH
    env.setdefault("HOME", os.path.expanduser("~"))
    env.setdefault("USER", os.environ.get("USER", ""))
    env.setdefault("LANG", "C.UTF-8")
    env["TERM"] = "xterm-256color"
    env["PYTHONUNBUFFERED"] = "1"
    if extra:
        env.update({k: str(v) for k, v in extra.items() if v is not None})
    return env


def run(argv, timeout=8.0, env=None, input_text=None):
    """Run a short command. Returns (returncode, stdout, stderr); never raises."""
    try:
        p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
                           env=env if env is not None else clean_env(), input=input_text,
                           universal_newlines=True)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return 124, "", "timed out after %.0f s" % timeout
    except (OSError, ValueError) as e:
        return 127, "", str(e)


def tilde(path):
    home = os.path.expanduser("~")
    path = str(path)
    if path == home or path.startswith(home + "/"):
        return "~" + path[len(home):]
    return path


def human_size(n):
    n = float(n)
    for unit in ("B", "kB", "MB", "GB", "TB"):
        if n < 1024.0 or unit == "TB":
            return ("%d %s" % (n, unit)) if unit == "B" else ("%.1f %s" % (n, unit))
        n /= 1024.0


def atomic_write(path, text):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = "%s.tmp%d" % (path, os.getpid())
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        with open(path, "r") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def json_default(o):
    if np is not None:
        if isinstance(o, np.ndarray):
            return o.tolist()
        if isinstance(o, np.integer):
            return int(o)
        if isinstance(o, np.floating):
            return float(o)
        if isinstance(o, np.bool_):
            return bool(o)
    if isinstance(o, (set, tuple)):
        return list(o)
    if isinstance(o, bytes):
        return o.decode("utf-8", "replace")
    return str(o)


def dumps(obj):
    return json.dumps(obj, separators=(",", ":"), default=json_default, allow_nan=False)


def safe_dumps(obj):
    """json.dumps that survives NaN / inf by turning them into null."""
    try:
        return dumps(obj)
    except ValueError:
        return json.dumps(_denan(obj), separators=(",", ":"), default=json_default)


def _denan(o):
    if isinstance(o, float):
        return o if (o == o and o not in (float("inf"), float("-inf"))) else None
    if isinstance(o, dict):
        return {k: _denan(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_denan(v) for v in o]
    if np is not None and isinstance(o, np.ndarray):
        return _denan(o.tolist())
    if np is not None and isinstance(o, np.floating):
        return _denan(float(o))
    return o


def stamp():
    return time.strftime("%Y%m%d_%H%M%S")


def local_ipv4():
    """IPv4 addresses assigned to this computer: [(interface, address)]."""
    rc, out, _ = run(["ip", "-j", "-4", "addr", "show"], timeout=4.0)
    res = []
    if rc == 0:
        try:
            for itf in json.loads(out):
                for a in itf.get("addr_info", []):
                    if a.get("family") == "inet":
                        res.append((itf.get("ifname", "?"), a.get("local")))
        except ValueError:
            pass
    return res
