#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Allegro Hand + XELA uSkin + Manus glove - operator GUI (backend entry point).

    python3 app/server.py            real hardware
    python3 app/server.py --sim      practice mode: simulated hand / sensors / glove
    python3 app/server.py --check    print a system check and exit
    python3 app/server.py --status   say whether the GUI is running, and list its programs
    python3 app/server.py --stop     stop the running GUI and everything it started

Normally started through ./start_gui.sh, which also opens the browser window.
"""
import argparse
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(APP_DIR)
sys.path.insert(0, APP_DIR)

from uskin import __version__  # noqa: E402
from uskin.config import FINGERS, Config  # noqa: E402
from uskin.procman import pid_alive  # noqa: E402
from uskin.sysinfo import Inspector, port_open  # noqa: E402
from uskin.util import clean_env, tilde  # noqa: E402


def info_path(cfg):
    return os.path.join(cfg.log_root, "gui_instance.json")


def read_instance(cfg):
    try:
        with open(info_path(cfg)) as f:
            d = json.load(f)
        if pid_alive(int(d["pid"])) and port_open("127.0.0.1", int(d["port"]), 0.5):
            return d
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def open_browser(url, mode="auto"):
    """Open the GUI in its own window (Chrome/Chromium app mode), else the default browser."""
    if mode == "none" or not os.environ.get("DISPLAY"):
        return False
    env = clean_env()
    if mode in ("auto", "chrome"):
        for exe in ("google-chrome", "google-chrome-stable", "chromium-browser", "chromium"):
            path = shutil.which(exe)
            if path:
                try:
                    subprocess.Popen([path, "--app=" + url, "--new-window", "--window-size=1680,1000"], env=env,
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     start_new_session=True)
                    return True
                except OSError:
                    continue
    if shutil.which("xdg-open"):
        try:
            subprocess.Popen(["xdg-open", url], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
            return True
        except OSError:
            pass
    return False


def system_check(cfg):
    """Terminal version of the first steps of the Start-up page. Exit code 0 = ready."""
    ins = Inspector(cfg)
    snap = ins.snapshot()
    ok_all = True

    def line(ok, text, optional=False):
        nonlocal ok_all
        mark = "\033[32m OK \033[0m" if ok else ("\033[33m -- \033[0m" if optional else "\033[31mFAIL\033[0m")
        if not ok and not optional:
            ok_all = False
        print(" [%s] %s" % (mark, text))

    hw, ws = snap["hardware"], snap["workspaces"]
    print("\nAllegro Hand + uSkin + Manus - system check   (%s)\n" % tilde(cfg.root))
    print("Software")
    line(ws["noetic"], "ROS Noetic installed (/opt/ros/noetic)")
    line(ws["foxy"], "ROS 2 Foxy installed (/opt/ros/foxy)")
    line(ws["bridge"], "ros1_bridge installed (ros-foxy-ros1-bridge)")
    line(ws["ros1_built"], "ROS 1 workspace built (ros_ws/devel)")
    line(ws["ros2_built"], "Manus ROS 2 workspace built (manus_ros2_ws/install)")
    line(ws["xela_suite"], "XELA programs executable (xela_server, xela_conf, xela_viz)")
    print("Hardware")
    line(bool(hw["peak"]["device_nodes"]), "Hand: PEAK PCAN-USB adapter %s" % (", ".join(hw["peak"]["device_nodes"]) or "NOT found"))
    line(hw["esd"]["count"] >= 4, "Sensors: %d of 4 esd CAN-USB/2 adapters" % hw["esd"]["count"])
    line(hw["manus"]["count"] > 0, "Manus dongle %s" % ("found" if hw["manus"]["count"] else "not plugged in (teleoperation only)"), optional=True)
    line(bool(hw["cameras"]), "Camera devices: %s" % (", ".join(hw["cameras"]) or "none"), optional=True)
    print("CAN bus")
    cans = {c["name"]: c for c in snap["can"]}
    for f in FINGERS:
        s = cfg.sensor(f)
        c = cans.get(s["channel"])
        if c is None:
            line(False, "%s (%s): interface does not exist" % (s["channel"], f))
        else:
            line(c["ok"], "%s (%s): %s%s" % (s["channel"], f, "UP" if c["up"] else "DOWN",
                                             (", %s bit/s" % c["bitrate"]) if c["bitrate"] else ""))
    print("Sensor files")
    for f in FINGERS:
        x = snap["xela"][f]
        if not x["exists"]:
            line(False, "%s: missing" % x["path"])
        else:
            ids = ",".join(str(s.get("ctrl_id")) for s in x["sensors"])
            line(x["ok"], "%s: channel %s, ctrl_id %s, model %s, written %s" % (
                x["path"], x["can"].get("channel"), ids, "/".join(str(s.get("model")) for s in x["sensors"]),
                time.strftime("%Y-%m-%d %H:%M", time.localtime(x["mtime"]))))
    print("Other")
    line(snap["disk"]["free"] > 5 * 1024 ** 3, "Free disk space: %s" % snap["disk"]["human"])
    if snap["xela_log"]["exists"] and snap["xela_log"]["size"] > 1024 ** 3:
        line(False, "XELA server log is %s (%s) - see docs/08_KNOWN_ISSUES.md" % (snap["xela_log"]["human"], snap["xela_log"]["path"]), optional=True)
    print("\n%s\n" % ("Ready." if ok_all else "Not ready - fix the FAIL lines (CAN DOWN is normal after a reboot: bring it up first)."))
    return 0 if ok_all else 1


# Programs of the hand / sensor / glove stack, to recognise what runs outside the GUI.
_STACK_WORDS = ("roscore", "rosmaster", "roslaunch", "allegro_node_", "allegro_launch.py", "tactile_launch.py",
                "xela_server", "xela_service", "xela_conf", "xela_viz", "manus_data_publisher", "dynamic_bridge",
                "manusallegro", "_datacollection.py")


def _cmdline(pid):
    try:
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            return f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except OSError:
        return ""


def foreign_stack_programs(skip=()):
    """Hand / sensor / ROS programs of this user that were NOT started by the GUI: [(pid, cmdline)]."""
    from uskin.procman import marked_pids
    ours = set(x[0] for x in marked_pids()) | set(skip) | {os.getpid()}
    out = []
    me = os.getuid()
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        pid = int(name)
        if pid in ours:
            continue
        try:
            if os.stat("/proc/%d" % pid).st_uid != me:
                continue
        except OSError:
            continue
        cmd = _cmdline(pid)
        if not cmd or "server.py" in cmd:
            continue
        words = cmd.split()
        if os.path.basename(words[0]) not in ("python3", "python", "bash", "sh", "ros2", "roslaunch", "roscore",
                                              "rosmaster") and not any(w in words[0] for w in _STACK_WORDS):
            continue    # an editor that has one of these files open is not a running program
        first = " ".join(words[:6])
        if any(w in first for w in _STACK_WORDS):
            out.append((pid, cmd))
    return sorted(out)


def _print_foreign(skip=()):
    other = foreign_stack_programs(skip)
    if other:
        print("\nStarted in other terminals (NOT by the GUI) - left alone.  Stop them with Ctrl-C in their terminal:")
        for pid, cmd in other:
            print("  pid %-7d %s" % (pid, cmd[:110]))
    return other


def show_status(cfg):
    from uskin.procman import find_orphans, marked_pids
    inst = read_instance(cfg)
    if inst:
        print("The GUI is running: pid %s, %s mode, port %s" % (
            inst["pid"], "SIMULATION" if inst.get("sim") else "REAL HARDWARE", inst["port"]))
        print("  http://127.0.0.1:%d/?k=%s" % (inst["port"], inst["token"]))
        mine = [x for x in marked_pids(inst.get("session"))]
        units = sorted(set(x[2] or "?" for x in mine))
        print("  programs started by it: %s" % (", ".join(units) if units else "none"))
    else:
        print("The GUI is not running.   Start it with  ./start_gui.sh   (or  ./start_gui.sh --sim  to practise)")
    left = find_orphans(inst.get("session") if inst else None)
    if left:
        print("\nLeft behind by an earlier GUI session (./stop_all.sh ends them):")
        for pid, unit, cmd in left:
            print("  pid %-7d %-16s %s" % (pid, unit, cmd[:90]))
    _print_foreign()
    return 0


def stop_instance(cfg):
    """./stop_all.sh - end the running GUI (motors off, every program stopped) and clean up left-overs."""
    from uskin.procman import find_orphans, kill_orphans
    inst = read_instance(cfg)
    rc = 0
    if inst:
        pid = int(inst["pid"])
        print("Stopping the GUI (pid %d, %s mode): motors off, then every program it started ..." % (
            pid, "SIMULATION" if inst.get("sim") else "REAL HARDWARE"))
        sys.stdout.flush()
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError as e:
            print("  could not signal the GUI: %s" % e)
        end = time.time() + 80.0
        while time.time() < end and pid_alive(pid):
            time.sleep(0.25)
        if pid_alive(pid):
            print("  The GUI did not end within 80 s.  If the hand still holds a pose, switch its power supply off.\n"
                  "  Then end it the hard way:  kill -9 %d   and run ./stop_all.sh again." % pid)
            return 1
        print("  The GUI has stopped.")
    else:
        print("No GUI is running.")
    left = find_orphans(None)
    if left:
        print("Ending %d program(s) left behind by an earlier GUI session:" % len(left))
        for pid, unit, cmd in left:
            print("  pid %-7d %-16s %s" % (pid, unit, cmd[:90]))
        kill_orphans(None)
        still = find_orphans(None)
        if still:
            rc = 1
            print("  still alive: %s" % ", ".join(str(x[0]) for x in still))
        else:
            print("  done.")
    _print_foreign()
    return rc


def main():
    ap = argparse.ArgumentParser(description="Allegro Hand + XELA uSkin + Manus operator GUI")
    ap.add_argument("--sim", action="store_true", help="practice mode: simulated hand, sensors and glove")
    ap.add_argument("--port", type=int, default=None, help="HTTP port (default: gui.port of config/system.yaml)")
    ap.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    ap.add_argument("--check", action="store_true", help="print a system check and exit")
    ap.add_argument("--status", action="store_true", help="say whether the GUI is running and list its programs")
    ap.add_argument("--stop", action="store_true", help="stop the running GUI and every program it started")
    ap.add_argument("--root", default=ROOT, help=argparse.SUPPRESS)
    args = ap.parse_args()

    cfg = Config(args.root, sim=args.sim)
    if args.check:
        return system_check(cfg)
    if args.status:
        return show_status(cfg)
    if args.stop:
        return stop_instance(cfg)
    os.makedirs(cfg.log_root, exist_ok=True)
    port = int(args.port or cfg.get("gui", "port", default=8765))
    host = "127.0.0.1"

    inst = read_instance(cfg)
    if inst:
        url = "http://127.0.0.1:%d/?k=%s" % (inst["port"], inst["token"])
        if bool(inst.get("sim")) != bool(args.sim):
            print("A GUI in %s mode is already running (pid %s). Close it first: ./stop_all.sh"
                  % ("SIMULATION" if inst.get("sim") else "REAL HARDWARE", inst["pid"]))
            return 2
        print("The GUI is already running (pid %s). Opening its window again:\n  %s" % (inst["pid"], url))
        if not args.no_browser:
            open_browser(url, str(cfg.get("gui", "browser", default="auto")))
        return 0
    if port_open(host, port, 0.3):
        print("Port %d is already used by another program. Start with another port:  ./start_gui.sh --port %d"
              % (port, port + 1))
        return 2

    from uskin.core import App
    from uskin.web import Server

    token = secrets.token_urlsafe(24)
    app = App(cfg, port)
    try:
        httpd = Server((host, port), app, token, os.path.join(APP_DIR, "web"))
    except OSError as e:
        app.shutdown()
        print("Could not open port %d: %s" % (port, e))
        return 2
    stop = threading.Event()
    app.on_exit = stop.set
    signal.signal(signal.SIGINT, lambda *a: stop.set())
    signal.signal(signal.SIGTERM, lambda *a: stop.set())
    signal.signal(signal.SIGHUP, lambda *a: stop.set())

    fd = os.open(info_path(cfg), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"pid": os.getpid(), "port": port, "token": token, "sim": bool(args.sim),
                   "started": time.time(), "session": app.session}, f)

    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.2}, name="http", daemon=True).start()
    url = "http://127.0.0.1:%d/?k=%s" % (port, token)
    print("\n  Allegro Hand + uSkin + Manus GUI  v%s   [%s]" % (__version__, "SIMULATION" if args.sim else "REAL HARDWARE"))
    print("  %s" % url)
    print("  logs: %s" % tilde(app.log_dir))
    print("  Ctrl-C here (or 'Quit the GUI' on the Settings page) switches the motors off and stops\n  the GUI and every program it started.\n")
    sys.stdout.flush()
    if not args.no_browser:
        if not open_browser(url, str(cfg.get("gui", "browser", default="auto"))):
            print("  (no browser window could be opened - open the link above yourself)")

    try:
        while not stop.wait(0.5):
            pass
    except KeyboardInterrupt:
        pass
    print("\nShutting down: motors off, stopping every program ...")
    sys.stdout.flush()
    try:
        app.shutdown()
    finally:
        try:
            httpd.shutdown()
            httpd.server_close()
        except Exception:
            pass
        try:
            os.remove(info_path(cfg))
        except OSError:
            pass
    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
