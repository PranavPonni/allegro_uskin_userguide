"""The guided start-up shown on the Start-up page.

Every step mirrors one step of the terminal procedure (lab manual PDF +
terminal method): what it is for, the exact commands a person would type, and its
live status.  The GUI buttons run the same commands.
"""
import os
import time

from .config import FINGERS
from .util import tilde


def _fmt_time(t):
    if not t:
        return "?"
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t))


def _unit_state(app, name):
    info = app.pm.info(name)
    return info["state"] if info else "stopped"


def _status_from_unit(app, name, ok, external=False):
    st = _unit_state(app, name)
    if ok:
        return "ok"
    if st in ("starting", "running", "stopping"):
        return "busy"
    if st == "failed":
        return "error"
    if external:
        return "ok"
    return "todo"


def build_steps(app):
    cfg = app.cfg
    sim = cfg.sim
    system = app.system or {}
    hw = system.get("hardware") or {}
    ws = system.get("workspaces") or {}
    health = app.health or {}
    ext = app.external or {}
    sensors = cfg.sensors()
    enabled = [f for f in FINGERS if sensors[f]["enable"]]
    units = app.units
    steps = []

    # ---------------------------------------------------------------- 1 power / cables
    if sim:
        steps.append({
            "id": "power", "title": "Power and cables", "status": "ok", "page": "mission",
            "detail": "Simulation: no hardware is used. In the lab you would check the cables here.",
            "why": "The hand talks through one PEAK PCAN-USB adapter. Every fingertip sensor has its own "
                   "esd CAN-USB/2 adapter (can0 ... can3). The Manus glove needs its USB dongle.",
            "terminal": ["lsusb | grep -e 0c72: -e 0ab4:      # hand adapter (PEAK), sensor adapters (esd)", "ls /dev/pcanusb*", "ip -br link show type can"],
        })
    else:
        peak = (hw.get("peak") or {})
        esd = (hw.get("esd") or {})
        manus = (hw.get("manus") or {})
        cams = hw.get("cameras") or []
        parts, missing = [], []
        if peak.get("device_nodes"):
            parts.append("hand adapter %s" % ", ".join(peak["device_nodes"]))
        else:
            missing.append("PEAK PCAN-USB adapter of the hand (no /dev/pcanusb*)")
        n_esd = int(esd.get("count") or 0)
        if n_esd >= len(enabled):
            parts.append("%d sensor CAN adapters" % n_esd)
        else:
            missing.append("%d of %d esd CAN-USB/2 sensor adapters" % (len(enabled) - n_esd, len(enabled)))
        parts.append("Manus dongle %s" % ("found" if manus.get("count") else "not plugged in (only needed for teleoperation)"))
        parts.append("%d camera device(s)" % len(cams))
        steps.append({
            "id": "power", "title": "Power and cables",
            "status": "ok" if not missing else ("todo" if not system else "warn"), "page": "mission",
            "detail": ("Missing: " + "; ".join(missing) + ". ") if missing else "; ".join(parts) + ".",
            "why": "The hand talks through one PEAK PCAN-USB adapter and needs its 12 V supply switched on. "
                   "Every fingertip sensor has its own esd CAN-USB/2 adapter (can0 ... can3). "
                   "The Manus glove needs its USB dongle.",
            "terminal": ["lsusb | grep -e 0c72: -e 0ab4:      # hand adapter (PEAK), sensor adapters (esd)", "ls /dev/pcanusb*", "ip -br link show type can"],
        })

    # ---------------------------------------------------------------- 2 software
    built = bool(ws.get("ros1_built") and ws.get("ros2_built") and ws.get("xela_suite"))
    miss = [n for n, k in (("ROS 1 workspace (ros_ws)", "ros1_built"), ("Manus ROS 2 workspace", "ros2_built"),
                           ("XELA programs", "xela_suite"), ("ROS Noetic", "noetic"), ("ROS 2 Foxy", "foxy"),
                           ("ros1_bridge", "bridge")) if ws and not ws.get(k)]
    steps.append({
        "id": "build", "title": "Software is built", "page": "tools",
        "status": "ok" if (built and not miss) else ("todo" if not ws else "error"),
        "detail": "ROS 1 workspace, Manus ROS 2 workspace and XELA programs are ready." if not miss
        else "Not ready: " + ", ".join(miss) + ". Run scripts/build_all.sh once.",
        "why": "Both workspaces are part of this folder, so nothing here depends on another folder. "
               "They only have to be built once (or again after you change C++ code or messages).",
        "terminal": ["cd %s" % tilde(cfg.root), "./scripts/build_all.sh"],
    })

    # ---------------------------------------------------------------- 3 CAN
    cans = {c["name"]: c for c in app.can_list()}
    chans = [sensors[f]["channel"] for f in enabled]
    up = [c for c in chans if cans.get(c, {}).get("ok")]
    absent = [c for c in chans if c not in cans]
    if len(up) == len(chans) and chans:
        st, detail = "ok", "%s are UP at 1 Mbit/s." % ", ".join(chans)
    elif absent and not sim:
        st, detail = "warn", "Interface(s) %s do not exist - sensor adapter unplugged?" % ", ".join(absent)
    elif up:
        st, detail = "warn", "UP: %s. Still DOWN: %s." % (", ".join(up), ", ".join(c for c in chans if c not in up))
    else:
        st, detail = "todo", "All sensor CAN interfaces are DOWN (normal after a reboot or after re-plugging)."
    if app.can_job.get("running"):
        st = "busy"
    term = []
    for c in chans:
        if sim:
            term.append("(simulated) ip link set dev %s up" % c)
        else:
            term.append("sudo ip link set dev %s type can bitrate %d restart-ms %d" % (
                c, int(cfg.get("tactile", "can_bitrate", default=1000000)),
                int(cfg.get("tactile", "can_restart_ms", default=100))))
            term.append("sudo ip link set dev %s up" % c)
    steps.append({
        "id": "can", "title": "Bring the CAN bus up", "status": st, "detail": detail, "page": "sensors",
        "why": "The sensors speak CAN at 1 Mbit/s. Linux leaves the interfaces DOWN after every boot and after "
               "every re-plug, so this is always the first thing to do. It needs the administrator password.",
        "terminal": term, "button": {"label": "Bring up", "action": "can_up"},
    })

    # ---------------------------------------------------------------- 4 sensor config
    xfiles = (system.get("xela") or {})
    bad, rows = [], []
    for f in enabled:
        info = xfiles.get(f) or {}
        if not info.get("exists"):
            bad.append("%s.ini is missing" % f)
            continue
        ids = ", ".join(str(s.get("ctrl_id", "?")) for s in info.get("sensors") or [])
        rows.append("%s: %s, ctrl_id %s, %s, written %s" % (
            f, info.get("can", {}).get("channel", "?"), ids,
            "/".join(str(s.get("model", "?")) for s in info.get("sensors") or []) or "?", _fmt_time(info.get("mtime"))))
        if info.get("error"):
            bad.append("%s.ini: %s" % (f, info["error"]))
        elif not info.get("channel_ok"):
            bad.append("%s.ini uses channel %s, expected %s" % (f, info.get("can", {}).get("channel"), info.get("expected_channel")))
        elif not info.get("model_ok"):
            bad.append("%s.ini does not say model = %s" % (f, info.get("expected_model")))
    job = app.xela.status().get("job")
    if job and job.get("phase") != "done":
        st = "busy"
    elif bad:
        st = "warn" if rows else "todo"
    else:
        st = "ok" if xfiles else "todo"
    first = sensors[enabled[0]] if enabled else sensors["thumb"]
    steps.append({
        "id": "sensor_config", "title": "Sensor configuration files (xela_conf)", "status": st, "page": "sensors",
        "detail": ("Problem: " + "; ".join(bad) + ". ") if bad else (
            "%d files valid, newest written %s." % (len(rows), _fmt_time(max(
                (xfiles.get(f) or {}).get("mtime") or 0 for f in enabled))) if rows else "checking ..."),
        "more": rows,
        "why": "xela_conf scans a CAN channel for a sensor. When it finds one and you answer y, it REWRITES the "
               ".ini file in %s. A freshly rewritten file is the proof that the sensor is alive and answering. "
               "Do it when a sensor was replaced or re-plugged, or whenever a sensor gives no data."
               % os.path.dirname(first["config"]),
        "terminal": units.xela_conf(first["channel"], first["config"]).terminal + ["y        (then Enter, when it asks 'Save:')"],
        "button": {"label": "Sensors", "page": "sensors"},
    })

    # ---------------------------------------------------------------- 5 roscore
    master_ok = bool((health.get("roscore") or {}).get("ok"))
    steps.append({
        "id": "roscore", "title": "ROS master (roscore)", "page": "mission", "unit": "roscore",
        "status": _status_from_unit(app, "roscore", master_ok),
        "detail": ((health.get("roscore") or {}).get("text", "")
                   + (" (started outside the GUI)" if ext.get("roscore") else "")),
        "why": "Every ROS 1 program registers with the master. roslaunch would start one by itself, but then it "
               "dies together with that launch - a separate roscore keeps the rest alive.",
        "terminal": units.roscore().terminal,
        "button": {"label": "Start", "action": "unit_start", "args": {"name": "roscore"}},
    })

    # ---------------------------------------------------------------- 6 hand
    hh = health.get("hand") or {}
    steps.append({
        "id": "hand", "title": "Hand controller", "page": "hand", "unit": "hand",
        "status": _status_from_unit(app, "hand", bool(hh.get("ok"))),
        "detail": (hh.get("text", "") + (" (started outside the GUI)" if ext.get("hand") else "")
                   + (". Motors are OFF until you press a pose button." if hh.get("ok") else "")),
        "why": "allegro_node_grasp reads the 16 joint angles (333 Hz) and drives the motors. It starts with the "
               "motors OFF. The GUI buttons replace the keyboard node of the terminal method (H = home ...).",
        "terminal": units.hand().terminal,
        "button": {"label": "Start", "action": "unit_start", "args": {"name": "hand"}, "confirm": not sim},
    })

    # ---------------------------------------------------------------- 7 tactile
    th = health.get("tactile") or {}
    okf = [f for f in enabled if (th.get(f) or {}).get("ok")]
    states = [_unit_state(app, "tactile_" + f) for f in enabled]
    if enabled and len(okf) == len(enabled):
        st = "ok"
    elif any(s == "failed" for s in states):
        st = "error"
    elif any(s in ("starting", "running", "stopping") for s in states):
        st = "busy" if not okf else "warn"
    else:
        st = "todo"
    term = []
    for f in enabled:
        t = units.tactile(f).terminal
        term += (t if not term else t[-1:] if not sim else t[-2:])
    steps.append({
        "id": "tactile", "title": "Tactile publishers (one per fingertip)", "status": st, "page": "sensors",
        "detail": ("All %d fingertips are publishing." % len(enabled)) if st == "ok" else
                  "No fingertip is publishing yet." if st == "todo" and not okf else "  |  ".join(
            "%s: %s" % (f, (th.get(f) or {}).get("text", "no data")) for f in enabled if f not in okf),
        "more": ["%s: %s" % (f, (th.get(f) or {}).get("text", "no data")) for f in enabled],
        "why": "For each finger, xela_server reads the sensor from its CAN channel and xela_service publishes "
               "/<finger>_tip/xServTopic (30 taxels x 3 axes, 100 Hz). They start 3 s apart.",
        "terminal": term,
        "button": {"label": "Start all", "action": "start_all", "args": {"what": "tactile"}},
    })

    # ---------------------------------------------------------------- 8 verify sensors
    tt = app.touch_test
    passed = [f for f in enabled if tt.get(f)]
    if enabled and len(passed) == len(enabled):
        st, detail = "ok", "Touch test passed for %s." % ", ".join(passed)
    elif len(okf) < len(enabled):
        st, detail = "todo", "Start the tactile publishers first."
    else:
        st = "todo"
        detail = "Still to test: %s." % ", ".join(f for f in enabled if f not in passed)
    steps.append({
        "id": "verify", "title": "Zero and touch-test the sensors", "status": st, "detail": detail, "page": "sensors",
        "why": "Zeroing stores the resting value of every taxel (the same offset the terminal collector subtracts). "
               "The touch test proves that the file called thumb.ini really is the thumb: press each fingertip "
               "and watch the right picture light up.",
        "terminal": ["cd %s" % tilde(cfg.xela_suite_dir),
                     "./xela_viz -f %s -p %d      # the vendor's viewer, one per finger" % (first["config"], first["port"])],
        "button": {"label": "Touch test", "page": "sensors"},
    })

    # ---------------------------------------------------------------- 9 manus
    mh = health.get("manus") or {}
    steps.append({
        "id": "manus_pub", "title": "Manus glove publisher", "page": "teleop", "unit": "manus_pub",
        "status": _status_from_unit(app, "manus_pub", bool(mh.get("ok"))), "optional": True,
        "detail": mh.get("text", "") + (" (started outside the GUI)" if ext.get("manus_pub") else ""),
        "why": "manus_data_publisher (ROS 2) talks to the glove through the USB dongle and publishes the finger "
               "angles on /manus_glove_0. Its log must say '1 glove(s)'.",
        "terminal": units.manus_pub().terminal + ["ros2 topic list | grep manus      # check, in a second terminal"],
        "button": {"label": "Start", "action": "unit_start", "args": {"name": "manus_pub"}},
    })

    # ---------------------------------------------------------------- 10 bridge
    bh = health.get("bridge") or {}
    steps.append({
        "id": "bridge", "title": "ROS 1 <-> ROS 2 bridge", "page": "teleop", "unit": "bridge",
        "status": _status_from_unit(app, "bridge", bool(bh.get("ok"))), "optional": True,
        "detail": bh.get("text", "") + (" (started outside the GUI)" if ext.get("bridge") else ""),
        "why": "The glove lives in ROS 2 (Foxy), the hand in ROS 1 (Noetic). ros1_bridge carries the joint "
               "commands across. It must be started with BOTH environments sourced - the only place where "
               "mixing them is correct.",
        "terminal": units.bridge().terminal,
        "button": {"label": "Start", "action": "unit_start", "args": {"name": "bridge"}},
    })

    # ---------------------------------------------------------------- 11 teleop
    te = health.get("teleop") or {}
    try:
        tterm = units.teleop().terminal
    except ValueError:
        tterm = []
    steps.append({
        "id": "teleop", "title": "Teleoperation (glove drives the hand)", "page": "teleop", "unit": "teleop",
        "status": _status_from_unit(app, "teleop", bool(te.get("ok"))), "optional": True,
        "detail": te.get("text", "") if app.pm.is_running("teleop") else "Not running. Started on the Glove page.",
        "why": "manusallegro.py maps the glove angles to the 16 joint targets and publishes them at 40 Hz. "
               "When it starts and when it stops it sends the straight 'home' pose, so the hand MOVES.",
        "terminal": tterm,
        "button": {"label": "Glove", "page": "teleop"},
    })

    # ---------------------------------------------------------------- 12 record
    rec = app.recorder
    if rec.state == "recording":
        st, detail = "busy", "Recording episode%s, timestep %d." % (rec.episode_index, rec.timestep)
    elif rec.state == "armed":
        st, detail = "ok", "Armed. Press S on the Home page to start an episode."
    else:
        st, detail = "todo", "Not armed. Dataset: %s" % tilde(rec.dataset_dir())
    steps.append({
        "id": "record", "title": "Record demonstrations", "status": st, "detail": detail, "page": "home",
        "why": "One episode = one folder with timestep0.pkl ... and episode_video.mp4, exactly the format the "
               "training code reads. Keys: s start, y keep, n discard - as in manus_datacollection.py.",
        "terminal": ["source /opt/ros/foxy/setup.bash", "source %s" % tilde(units.ws1),
                     "cd %s" % tilde(cfg.lab_script_dir), "python3 manus_datacollection.py     # s / y / n / q"],
        "button": {"label": "Home", "page": "home"},
    })
    for i, s in enumerate(steps):
        s["n"] = i + 1
    return steps
