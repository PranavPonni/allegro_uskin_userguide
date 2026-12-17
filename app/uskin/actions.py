"""Everything a button of the GUI can do.  Mixed into core.App.

Every action is a method ``a_<name>(params) -> (ok, message[, data])``.
Nothing here trusts the browser: names, numbers and paths are validated.
"""
import glob
import os
import re
import shutil
import signal
import subprocess
import threading
import time

import numpy as np

from .config import CONTROLLER_LIB, FINGERS, JOINT_LABELS, JOINT_LIMITS, LIB_COMMANDS
from .procman import kill_orphans, marked_pids, pid_alive
from . import folders
from .recorder import DATASET_RE, tactile_valid
from .sysinfo import listening_ports, parse_ini, port_open
from .units import FOXY, NOETIC, STOP_ORDER
from .util import atomic_write, clean_env, read_json, run, safe_dumps, stamp, tilde

LIB_NAMES = {c["cmd"] for c in LIB_COMMANDS}
COMMANDING_SCRIPTS = ("teleop.py", "leader_datacollection.py")
POSE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.()+-]{0,39}$")
CAN_NAME_RE = re.compile(r"^can\d{1,2}$")


class Actions:
    # ================================================================ dispatcher
    def act(self, name, params):
        fn = getattr(self, "a_" + str(name), None)
        if fn is None or not re.match(r"^[a-z0-9_]+$", str(name)):
            return {"ok": False, "msg": "unknown action %r" % name}
        try:
            res = fn(params if isinstance(params, dict) else {})
        except (ValueError, KeyError, TypeError) as e:
            return {"ok": False, "msg": str(e) or "invalid request"}
        except Exception as e:  # noqa
            self.pm.log("gui", "action %s failed: %r" % (name, e), "err")
            return {"ok": False, "msg": "internal error: %r" % e}
        if isinstance(res, dict):
            return res
        out = {"ok": bool(res[0]), "msg": str(res[1])}
        if len(res) > 2:
            out["data"] = res[2]
        self.dirty()
        return out

    # ================================================================ helpers
    def _wait(self, cond, timeout, step=0.1):
        end = time.time() + timeout
        while time.time() < end:
            if cond():
                return True
            if self._closing.is_set():
                return False
            time.sleep(step)
        return bool(cond())

    def _master_up(self):
        return port_open("127.0.0.1", self.cfg.master_port(), 0.25)

    def _ensure_master(self, timeout=20.0):
        if self._master_up():
            return True, "ROS master is running"
        if not self.pm.is_active("roscore"):
            ok, msg = self.pm.start(self.units.roscore())
            if not ok:
                return False, "could not start roscore: %s" % msg
        if self._wait(lambda: self._master_up() or not self.pm.is_active("roscore"), timeout) and self._master_up():
            return True, "roscore started"
        return False, "roscore did not come up - read its log"

    def _refresh_units(self):
        """Re-register the static units so the commands shown follow the settings."""
        for u in self.units.all_static():
            p = self.pm.get(u.name)
            if p.state not in ("starting", "running", "stopping"):
                p.unit = u

    # ================================================================ units
    def start_unit(self, name, p=None):
        p = p or {}
        if name == "roscore":
            if self._master_up() and not self.pm.is_active("roscore"):
                return True, ("A ROS master is already running on port %d (started outside the GUI) - "
                              "the GUI uses it." % self.cfg.master_port())
            return self.pm.start(self.units.roscore())
        if name == "hand":
            return self._start_hand(p.get("rviz"))
        if name.startswith("tactile_") and name[8:] in FINGERS:
            return self._start_tactile(name[8:])
        if name.startswith("xela_viz_") and name[9:] in FINGERS:
            f = name[9:]
            if not (self.health.get("tactile") or {}).get(f, {}).get("fresh") and not self.pm.is_running("tactile_" + f):
                return False, "Start the tactile publisher of the %s finger first - xela_viz connects to its server." % f
            if not os.environ.get("DISPLAY"):
                return False, "No graphical display available for xela_viz."
            return self.pm.start(self.units.xela_viz(f))
        if name == "rviz":
            if self.cfg.sim:
                return False, "RViz needs the real controller launch. In simulation use the 3-D view of the GUI."
            if not (self.health.get("hand") or {}).get("ok"):
                return False, "Start the hand controller first."
            return self.pm.start(self.units.rviz())
        if name == "manus_pub":
            if self.pm.is_active("manus_pub"):
                return True, "already running"
            if self.external.get("manus_pub"):
                return False, "A glove publisher is already running outside the GUI - stop it there first."
            hw = ((self.system or {}).get("hardware") or {}).get("manus") or {}
            ok, msg = self.pm.start(self.units.manus_pub())
            if ok and not self.cfg.sim and not hw.get("count"):
                return True, ("Glove publisher started, but no Manus dongle is plugged in - it will wait until "
                              "you plug the dongle in and switch the glove on.")
            return ok, msg
        if name == "bridge":
            if self.pm.is_active("bridge"):
                return True, "already running"
            if self.external.get("bridge"):
                return False, "A ros1_bridge is already running outside the GUI - the GUI uses it."
            ok, msg = self._ensure_master()
            if not ok:
                return False, msg
            return self.pm.start(self.units.bridge())
        if name == "teleop":
            return self._start_teleop(p.get("script"), p.get("args"), bool(p.get("force")))
        raise ValueError("unknown program %r" % name)

    def _start_hand(self, rviz=None):
        if self.pm.is_active("hand"):
            return True, "already running"
        if self.external.get("hand"):
            return False, ("A hand controller is already running outside the GUI (%s). The GUI shows and commands "
                           "it; stop it in its own terminal with Ctrl-C if you want the GUI to start it."
                           % ", ".join(self.external.get("hand_nodes") or ["unknown node"]))
        if not self.cfg.sim:
            ws = ((self.system or {}).get("workspaces") or {})
            if ws and not ws.get("ros1_built"):
                return False, "The ROS 1 workspace is not built - run scripts/build_all.sh first."
            if not glob.glob("/dev/pcanusb*"):
                return False, ("The PEAK PCAN-USB adapter of the hand was not found (no /dev/pcanusb*). Plug in the "
                               "USB cable of the hand and switch its power supply on.")
        ok, msg = self._ensure_master()
        if not ok:
            return False, msg
        return self.pm.start(self.units.hand(rviz))

    def _start_tactile(self, f):
        s = self.cfg.sensor(f)
        name = "tactile_" + f
        if self.pm.is_active(name):
            return True, "already running"
        if not s["enable"]:
            return False, "The %s sensor is disabled in the settings." % f
        if (self.external.get("tactile") or {}).get(f):
            return False, "The %s sensor is already being published outside the GUI." % f
        job = self.xela.status().get("job")
        if job and job.get("phase") != "done" and (job.get("finger") == f or job.get("scan_channel") == s["channel"]):
            return False, "The sensor configuration (xela_conf) is using this sensor right now - finish it first."
        info = parse_ini(s["config"])
        if not info["exists"]:
            return False, "%s does not exist - run the sensor configuration (Sensors page) first." % s["config"]
        if info["error"]:
            return False, "%s is not a valid sensor file (%s) - run the sensor configuration again." % (s["config"], info["error"])
        chan = info["can"].get("channel")
        can = next((c for c in self.can_list() if c["name"] == chan), None)
        if can is None:
            return False, ("CAN interface %s (named in %s) does not exist - is the USB-CAN adapter of this "
                           "finger plugged in?" % (chan, os.path.basename(s["config"])))
        if not can["up"]:
            return False, "CAN interface %s is DOWN - bring the CAN bus up first." % chan
        used = listening_ports([s["port"]]).get(s["port"])
        if used:
            return False, ("TCP port %d is already in use by %s (pid %s). Stop that program first: Tools "
                           "page -> Ports -> 'Who is using it?'." % (s["port"], used.get("name") or "a program", used.get("pid") or "?"))
        ok, msg = self._ensure_master()
        if not ok:
            return False, msg
        return self.pm.start(self.units.tactile(f))

    def _start_teleop(self, script=None, args=None, force=False):
        if self.pm.is_active("teleop"):
            return True, "already running"
        if self._policy_guard():
            return False, self._policy_guard()
        if self.recorder.state == "recording" and self.recorder.settings.get("mode") != "manus":
            return False, "An episode is being recorded in another mode - finish it first."
        if self._estop_guard():
            return False, self._estop_guard()
        if not (self.health.get("hand") or {}).get("ok"):
            return False, "The hand controller is not running (no joint_states)."
        if self._no_joint_cmd():
            return False, self._no_joint_cmd()
        if not (self.health.get("bridge") or {}).get("ok"):
            return False, "Start the ROS 1 <-> ROS 2 bridge first - without it the commands never reach the hand."
        if self.control.get("foreign"):
            return False, ("Another program is already sending joint commands (%s). Stop it first - two "
                           "senders make the hand jump." % ", ".join(self.control["foreign"]))
        if self.pm.is_running("script") and any(x in (self.pm.info("script") or {}).get("title", "")
                                                 for x in COMMANDING_SCRIPTS):
            return False, "A lab script that commands the hand is running - stop it first."
        g = self.manus()
        if (g is None or g["age"] > 1.0) and not force:
            return False, ("No data from the Manus glove on %s (side filter '%s'). Start the glove publisher, switch "
                           "the glove on and check that its log says '1 glove(s)'."
                           % (self.cfg.get("manus", "topic"), self.cfg.get("manus", "side_filter")))
        if self.t_jog.get("enabled"):
            self.hub1({"op": "jog_disable"})
        unit = self.units.teleop(script, args)
        ok, msg = self.pm.start(unit)
        if ok:
            self.note("warn", "Teleoperation started: the hand moves to the straight home pose, then follows the glove.")
        return ok, msg

    def a_unit_start(self, p):
        return self.start_unit(str(p.get("name", "")), p)

    def a_unit_stop(self, p):
        name = str(p.get("name", ""))
        if name not in self.pm.snapshot() and name not in ("hub1", "hub2"):
            raise ValueError("unknown program %r" % name)
        if name == "hand" and self.recorder.state == "recording":
            return False, "An episode is being recorded - finish it first."
        if name == "roscore":
            deps = [n for n in ("hand", "bridge", "teleop") + tuple("tactile_" + f for f in FINGERS)
                    if self.pm.is_running(n)]
            if deps:
                return False, ("Stop these first, they need the ROS master: %s (or use 'Stop everything')."
                               % ", ".join(deps))
        if name == "bridge" and self.pm.is_running("teleop"):
            return False, "Stop the teleoperation first - it sends its commands through the bridge."
        motors_off = False
        if name == "hand" and self.pm.is_running("hand") and (self.health.get("hand") or {}).get("ok"):
            # never let the controller go away with a torque command still standing
            self.estop("Stop hand controller")
            motors_off = True
        ok, msg = self.pm.stop(name)
        if name == "teleop" and ok:
            return True, "Stopping the teleoperation: it sends the straight home pose once more, then exits."
        if motors_off and ok:
            return True, "Motors OFF was sent first; the hand controller is stopping."
        return ok, msg

    def a_unit_kill(self, p):
        name = str(p.get("name", ""))
        if name not in self.pm.snapshot():
            raise ValueError("unknown program %r" % name)
        def body():
            if name == "hand" and self.pm.is_running("hand") and (self.health.get("hand") or {}).get("ok"):
                self.estop("Kill hand controller")      # motors off while the controller can still hear it
            self.pm.kill_now(name)
        threading.Thread(target=body, daemon=True).start()
        return True, "killing %s" % name

    def a_unit_input(self, p):
        name = str(p.get("name", ""))
        if name not in ("script",):
            raise ValueError("this program does not take input")
        text = str(p.get("text", ""))[:500]
        return self.pm.send_input(name, text + "\n")

    def a_logs(self, p):
        name = str(p.get("name", ""))
        rows = self.pm.tail(name, after=int(p.get("after", 0)), limit=min(4000, int(p.get("limit", 800))))
        return True, "ok", {"rows": rows, "info": self.pm.info(name)}

    # ================================================================ sequences
    def _seq_log(self, text, level="info"):
        with self._lock:
            self.sequence["log"].append({"t": time.time(), "text": text, "level": level})
            self.sequence["step"] = text
        self.dirty()

    def _run_sequence(self, name, fn):
        with self._lock:
            if self.sequence["running"]:
                return False, "'%s' is still running" % self.sequence["name"]
            self.sequence = {"running": True, "name": name, "step": "", "log": [], "ok": None, "cancel": False}

        def body():
            ok, msg = False, ""
            try:
                ok, msg = fn()
            except Exception as e:  # noqa
                ok, msg = False, "internal error: %r" % e
            level = "ok" if ok else "error"
            if not ok and msg == "cancelled":
                level = "warn"
                msg = ("Cancelled. The programs that were already started keep running - "
                       "'Stop everything' ends them.")
            self._seq_log(msg, level)
            with self._lock:
                self.sequence["running"] = False
                self.sequence["ok"] = ok
            self.note(level, "%s: %s" % (name, msg))

        threading.Thread(target=body, name="sequence", daemon=True).start()
        self.dirty()
        return True, "%s started" % name

    def _cancelled(self):
        return bool(self.sequence.get("cancel")) or self._closing.is_set()

    def _seq_core(self, with_hand=True, with_tactile=True):
        sensors = self.cfg.sensors()
        enabled = [f for f in FINGERS if sensors[f]["enable"]]
        if with_tactile:
            cans = {c["name"]: c for c in self.can_list()}
            down = []
            for f in enabled:
                if self.pm.is_running("tactile_" + f) or (self.external.get("tactile") or {}).get(f):
                    continue
                ch = parse_ini(sensors[f]["config"])["can"].get("channel") or sensors[f]["channel"]
                if not cans.get(ch, {}).get("up"):
                    down.append(ch)
            if down:
                return False, "CAN interface(s) %s are DOWN - bring the CAN bus up first (step 3)." % ", ".join(sorted(set(down)))
        self._seq_log("Starting the ROS master ...")
        ok, msg = self._ensure_master()
        if not ok:
            return False, msg
        if self._cancelled():
            return False, "cancelled"
        if with_hand and not (self.health.get("hand") or {}).get("ok"):
            self._seq_log("Starting the hand controller ...")
            ok, msg = self._start_hand()
            if not ok:
                return False, msg
            if not self._wait(lambda: (self.health.get("hand") or {}).get("ok") or not self.pm.is_active("hand")
                              or self._cancelled(), 25.0) or not (self.health.get("hand") or {}).get("ok"):
                return False, ("The hand controller gives no joint_states. Is the hand powered and its USB cable "
                               "plugged in? Read the log of 'Allegro hand controller'.")
            self._seq_log("Hand controller is publishing joint_states.", "ok")
        failed = []
        if with_tactile:
            stagger = float(self.cfg.get("tactile", "launch_stagger_sec", default=3) or 0)
            started = []
            for f in enabled:
                if self._cancelled():
                    return False, "cancelled"
                if (self.health.get("tactile") or {}).get(f, {}).get("ok"):
                    continue
                self._seq_log("Starting the %s tactile publisher ..." % f)
                ok, msg = self._start_tactile(f)
                if not ok:
                    failed.append("%s (%s)" % (f, msg))
                    self._seq_log("%s: %s" % (f, msg), "error")
                    continue
                started.append(f)
                self._wait(self._cancelled, stagger)
            for f in started:
                self._wait(lambda f=f: (self.health.get("tactile") or {}).get(f, {}).get("ok")
                           or not self.pm.is_active("tactile_" + f) or self._cancelled(), 30.0)
                if (self.health.get("tactile") or {}).get(f, {}).get("ok"):
                    self._seq_log("%s sensor is publishing." % f, "ok")
                else:
                    why = (self.health.get("tactile") or {}).get(f, {}).get("text", "no data")
                    failed.append("%s (%s)" % (f, why))
                    self._seq_log("%s sensor: %s" % (f, why), "error")
        if failed:
            return False, "Not everything is running: " + "; ".join(failed)
        return True, "Core system is running."

    def _seq_manus(self):
        self._seq_log("Starting the Manus glove publisher ...")
        if not (self.health.get("manus") or {}).get("ok") and not self.pm.is_active("manus_pub"):
            ok, msg = self.start_unit("manus_pub")
            if not ok:
                return False, msg
        self._wait(lambda: (self.health.get("manus") or {}).get("ok") or self._cancelled(), 25.0)
        if self._cancelled():
            return False, "cancelled"
        if not (self.health.get("manus") or {}).get("ok"):
            self._seq_log("No glove data yet - check the dongle and switch the glove on.", "warn")
        self._seq_log("Starting the ROS 1 <-> ROS 2 bridge ...")
        if not (self.health.get("bridge") or {}).get("ok"):
            ok, msg = self.start_unit("bridge")
            if not ok:
                return False, msg
            self._wait(lambda: (self.health.get("bridge") or {}).get("ok") or not self.pm.is_active("bridge")
                       or self._cancelled(), 20.0)
        if not (self.health.get("bridge") or {}).get("ok"):
            return False, "The bridge did not come up - read its log."
        if not (self.health.get("manus") or {}).get("ok"):
            return False, "Bridge is running, but there is still no glove data."
        return True, "Glove publisher and bridge are running. Start the teleoperation on the Glove page (or with Start on the Home page)."

    def _seq_session(self):
        """The one-click start of the Home page: everything the chosen recording mode needs,
        in the order of the lab manual.  Parts that already run are left alone."""
        mode = str(self.recorder.settings.get("mode", "manus"))
        problems = []
        ok, msg = self._seq_core(True, True)
        if not ok:
            if msg == "cancelled" or not (self.health.get("hand") or {}).get("ok"):
                return False, msg                      # without the hand nothing further makes sense
            problems.append(msg)
        if self._cancelled():
            return False, "cancelled"
        if mode == "manus":
            ok, msg = self._seq_manus()
            if not ok:
                if msg == "cancelled":
                    return False, msg
                problems.append(msg)
            elif not (self.health.get("teleop") or {}).get("ok"):
                self._seq_log("Starting the teleoperation: the hand moves to the straight home pose, "
                              "then follows the glove ...", "warn")
                ok, msg = self._start_teleop()
                if not ok:
                    problems.append("Teleoperation: " + msg)
                else:
                    self._wait(lambda: (self.health.get("teleop") or {}).get("ok")
                               or not self.pm.is_active("teleop") or self._cancelled(), 25.0)
                    if (self.health.get("teleop") or {}).get("ok"):
                        self._seq_log("The glove is driving the hand.", "ok")
                    elif self._cancelled():
                        return False, "cancelled"
                    else:
                        problems.append("The teleoperation script sends no joint commands yet - read its log "
                                        "(Glove page).")
        elif mode == "jog":
            if not self.t_jog.get("enabled"):
                self._seq_log("Switching joint control on: the hand holds the pose it has right now ...", "warn")
                ok, msg = self.a_jog_enable({})
                if ok:
                    self._seq_log("Joint control is ON - move the hand with the sliders of the Hand page.", "ok")
                else:
                    problems.append("Joint control: " + msg)
        if self._cancelled():
            return False, "cancelled"
        for n, title in self._cameras_to_open():
            self._seq_log("Opening %s ..." % title.lower())
            try:
                ok, msg = self.a_camera_open({"camera": n})
            except Exception as e:  # noqa
                ok, msg = False, str(e)
            if ok:
                self._seq_log("%s is open." % title, "ok")
            else:
                problems.append("%s: %s" % (title, msg))
        if problems:
            return False, "Started, but not everything: " + "; ".join(problems)
        return True, "Everything is running. Keep the fingertips free and arm the recorder."

    def a_start_all(self, p):
        what = str(p.get("what", "core"))
        if what == "session":
            return self._run_sequence("Start the system", self._seq_session)
        if what == "core":
            return self._run_sequence("Start core system", lambda: self._seq_core(True, True))
        if what == "tactile":
            return self._run_sequence("Start tactile publishers", lambda: self._seq_core(False, True))
        if what == "manus":
            return self._run_sequence("Start Manus chain", self._seq_manus)
        if what == "everything":
            def both():
                ok, msg = self._seq_core(True, True)
                if not ok:
                    return ok, msg
                return self._seq_manus()
            return self._run_sequence("Start everything", both)
        raise ValueError("unknown sequence")

    def a_sequence_cancel(self, p):
        with self._lock:
            self.sequence["cancel"] = True
        return True, "cancelling"

    def a_stop_all(self, p):
        if self.recorder.state == "recording":
            self.recorder.finish(False)

        def body():
            if (self.health.get("hand") or {}).get("ok"):
                self._seq_log("Motors OFF ...")
                self.estop("Stop everything")
            names = [n for n in STOP_ORDER if n not in ("hub1", "hub2") and self.pm.is_running(n)]
            for n in names:
                self._seq_log("Stopping %s ..." % (self.pm.info(n) or {}).get("title", n))
                self.pm.stop(n)
                self.pm.wait_stopped(n, 30.0)
            # "everything" includes the recorder and the camera: nothing is left half-on
            try:
                if self.recorder.state == "armed":
                    self.recorder.disarm()
                for cam in (self.camera, self.camera2):
                    if cam.status()["opened"]:
                        cam.close()
            except Exception as e:  # noqa
                self._seq_log("Recorder / camera: %s" % e, "warn")
            return True, "Everything is stopped."
        return self._run_sequence("Stop everything", body)

    # ================================================================ hand
    def controller_caps(self):
        """What the running hand controller understands: (name, lib words or None = all, listens to joint_cmd).

        Only a controller the GUI started on the real hand is known.  The simulated hand behaves like "grasp",
        and for a controller started in a terminal the type cannot be seen from outside - no restriction then.
        """
        name = str(self.cfg.get("hand", "controller", default="grasp"))
        if self.cfg.sim or not self.pm.is_active("hand"):
            return name, None, True
        words = CONTROLLER_LIB.get(name)
        return name, (None if words is None else set(words)), name != "torque"

    def _no_joint_cmd(self):
        name, _, joint_cmd = self.controller_caps()
        if joint_cmd:
            return None
        return ("The controller '%s' listens to torque commands only: joint commands (sliders, saved poses, "
                "glove) do not move the hand. Choose the controller 'grasp' on the Settings page." % name)

    def a_lib(self, p):
        cmd = str(p.get("cmd", ""))
        if cmd not in LIB_NAMES:
            raise ValueError("unknown hand command %r" % cmd)
        name, words, _ = self.controller_caps()
        if words is not None and cmd not in words:
            return False, ("The controller '%s' does not know '%s' - it only understands: %s. For all pose buttons "
                           "choose the controller 'grasp' on the Settings page."
                           % (name, cmd, ", ".join(c["cmd"] for c in LIB_COMMANDS if c["cmd"] in words)))
        if cmd != "off" and self.control.get("owner") in ("teleop", "script"):
            return False, ("The teleoperation is running and would override this at once. Stop it first "
                           "(or press E-STOP).")
        if cmd == "off":
            return self.estop("Motors OFF button")
        if cmd != "save" and self._policy_guard():
            return False, self._policy_guard()
        if cmd != "save" and self._estop_guard():
            return False, self._estop_guard()
        if cmd != "save" and self.control.get("foreign"):
            return False, ("Another program is sending joint commands (%s) and would override this at once."
                           % ", ".join(self.control["foreign"]))
        return self.hub1({"op": "lib", "cmd": cmd})

    def a_hold(self, p):
        if self.control.get("owner") in ("teleop", "script"):
            return False, "The teleoperation is running - stop it first."
        if self._policy_guard():
            return False, self._policy_guard()
        name, words, _ = self.controller_caps()
        if words is not None and "pdControl" not in words:
            return False, "The controller '%s' has no position hold (it is a pure torque controller)." % name
        if self._estop_guard():
            return False, self._estop_guard()
        return self.hub1({"op": "hold"})

    def policy_driving(self):
        """A policy feeds the joint control: a run started on the Learn page, or ``hu run`` in a terminal."""
        return self.learn.driving() or time.time() < self._policy_until

    def _policy_guard(self, p=None):
        """Refusal text while a policy drives the hand, else None.
        The policy's own commands carry the mark ``policy``; everything else has to wait (or stop it)."""
        if p and p.get("policy"):
            return None
        if self.learn.driving():
            return "A policy is driving the hand - stop it first (Learn page), or press E-STOP."
        if time.time() < self._policy_until:
            return "A policy is driving the hand - stop it first (Ctrl-C in its terminal), or press E-STOP."
        return None

    def _policy_hold(self, p):
        """A command of ``hu run`` carries the mark ``policy``: the number of seconds the policy keeps the joint
        control from now on (long while it moves to the start pose, short once it sends a target every step), so
        that a run started in a terminal locks the sliders as one started on the Learn page does. Its last
        command is marked "end". A run that dies without saying so is forgotten when the time is over."""
        mark = p.get("policy")
        if mark == "end":
            self._policy_until = 0.0
        elif mark:
            try:
                seconds = float(mark)                 # True counts as 1
            except (TypeError, ValueError):
                seconds = 3.0
            self._policy_until = time.time() + min(30.0, max(1.0, seconds))

    def _estop_guard(self):
        """Refusal text while an E-STOP is being carried out / was pressed a moment ago, else None."""
        if time.time() < self._estop_until:
            return "The motors were switched off a moment ago (E-STOP / Motors OFF) - wait a second, then try again."
        return None

    def estop(self, reason="E-STOP"):
        """Motors off, and make sure nothing of ours switches them on again."""
        t0 = time.time()
        self._estop_until = t0 + 6.0      # nothing may re-enable the motors while this runs ...
        self._policy_until = 0.0          # whatever policy was driving has lost the joint control
        killed = []
        if self.pm.is_running("teleop"):
            killed.append("teleoperation")
            threading.Thread(target=self.pm.kill_now, args=("teleop",), daemon=True).start()
        info = self.pm.info("script") or {}
        if self.pm.is_running("script") and any(x in info.get("title", "") for x in COMMANDING_SCRIPTS):
            killed.append("lab script")
            threading.Thread(target=self.pm.kill_now, args=("script",), daemon=True).start()
        self.hub.send("ros1_hub", {"op": "jog_disable"})
        ok, msg = self.hub1({"op": "estop"}, timeout=3.0)
        if killed:
            # a late joint command would put the controller back into PD mode: repeat once the senders are gone
            self.pm.wait_stopped("teleop", 4.0)
            self.pm.wait_stopped("script", 4.0)
            ok, msg = self.hub1({"op": "estop"}, timeout=3.0)
        time.sleep(0.3)
        c = self.command()
        still = bool(c and c["age"] < 0.25)
        text = msg
        if killed:
            text += " (%s killed)" % " and ".join(killed)
        if still:
            ok = False
            text = ("Motors OFF was sent, but joint commands are STILL arriving from another program (%s). It can "
                    "switch the motors on again - stop it now, or cut the power of the hand."
                    % (", ".join(self.external.get("cmd_publishers") or ["unknown"])))
        with self._lock:
            self.control["estop_t"] = time.time()
            self.control["estop_msg"] = text
        self._estop_until = time.time() + 0.5     # ... and for a moment afterwards (in-flight clicks)
        self.note("warn" if ok else "error", "%s: %s  [%.1f s]" % (reason, text, time.time() - t0))
        return ok, text

    def a_estop(self, p):
        return self.estop("E-STOP")

    def a_envelop_torque(self, p):
        return self.hub1({"op": "envelop_torque", "value": float(p.get("value"))})

    def a_jog_enable(self, p):
        if self._policy_guard(p):
            return False, self._policy_guard(p)
        if self._estop_guard():
            return False, self._estop_guard()
        if self.pm.is_running("teleop"):
            return False, "Stop the Manus teleoperation first - only one program may command the joints."
        if self.control.get("owner") == "script":
            return False, "A lab script is commanding the hand - stop it first."
        if self.control.get("foreign"):
            return False, ("Another program is sending joint commands (%s) - stop it first."
                           % ", ".join(self.control["foreign"]))
        if self._no_joint_cmd():
            return False, self._no_joint_cmd()
        speed = p.get("speed")
        speed = float(speed) if speed is not None else float(self.cfg.get("jog", "max_speed", default=0.8))
        ok, msg = self.hub1({"op": "jog_enable", "speed": speed})
        if ok:
            self._policy_hold(p)
        return ok, ("Joint control ON: the hand now holds its current pose and follows the sliders." if ok else msg)

    def a_jog_disable(self, p):
        self._policy_until = 0.0
        ok, msg = self.hub1({"op": "jog_disable"})
        return ok, ("Joint control OFF. The controller keeps holding the last target until you press "
                    "another pose button or Motors OFF." if ok else msg)

    def a_jog_target(self, p):
        q = p.get("q")
        if not isinstance(q, list) or len(q) != 16:
            raise ValueError("16 joint values are required")
        if self._policy_guard(p):
            return False, self._policy_guard(p)
        m = {"op": "jog_target", "q": [float(v) for v in q]}
        if p.get("speed") is not None:
            m["speed"] = float(p["speed"])
        ok, msg = self.hub1(m, timeout=1.0)
        if ok:
            self._policy_hold(p)
        return ok, msg

    def a_jog_speed(self, p):
        if self._policy_guard(p):
            return False, self._policy_guard(p)
        v = min(3.0, max(0.05, float(p.get("speed"))))
        self.hub.send("ros1_hub", {"op": "jog_speed", "speed": v})
        self._policy_hold(p)
        return True, "speed limit %.2f rad/s" % v

    def a_pose_save(self, p):
        name = str(p.get("name", "")).strip()
        if not POSE_NAME_RE.match(name):
            raise ValueError("Pose name: 1-40 letters, digits, spaces or _ . ( ) + -")
        h = self.hand()
        if not h or h["age"] > 0.5:
            return False, "No joint angles from the hand."
        poses = read_json(self.poses_path, default={}) or {}
        poses[name] = [round(float(v), 4) for v in h["pos"][:16]]
        atomic_write(self.poses_path, safe_dumps(poses))
        return True, "Pose '%s' saved (the angles the hand has right now)." % name

    def a_pose_delete(self, p):
        name = str(p.get("name", ""))
        poses = read_json(self.poses_path, default={}) or {}
        if name not in poses:
            return False, "No such saved pose (built-in poses cannot be deleted)."
        del poses[name]
        atomic_write(self.poses_path, safe_dumps(poses))
        return True, "Pose '%s' deleted." % name

    def a_pose_go(self, p):
        name = str(p.get("name", ""))
        pose = next((x for x in self.poses() if x["name"] == name), None)
        if pose is None:
            raise ValueError("unknown pose")
        if not self.t_jog.get("enabled"):
            return False, "Switch joint control ON first."
        if self._policy_guard():
            return False, self._policy_guard()
        return self.hub1({"op": "jog_target", "q": pose["q"]}, timeout=1.0)

    def a_zero_check(self, p):
        h = self.hand()
        if not h or h["age"] > 0.5:
            return False, "No joint angles from the hand - start the hand controller first."
        tol = min(0.5, max(0.01, float(p.get("tolerance", 0.1))))
        rows = []
        for i in range(16):
            lo, hi = JOINT_LIMITS[i]
            has_zero = lo <= 0.0 <= hi
            pos = float(h["pos"][i])
            dev = pos if has_zero else None
            rows.append({"joint": i, "label": JOINT_LABELS[i], "pos": round(pos, 4), "has_zero": has_zero,
                         "dev": round(dev, 4) if dev is not None else None,
                         "deg": round(dev * 57.2958, 1) if dev is not None else None,
                         "ok": (abs(dev) <= tol) if dev is not None else None,
                         "outside": bool(pos < lo - 0.05 or pos > hi + 0.05)})
        worst = max((abs(r["dev"]) for r in rows if r["dev"] is not None), default=0.0)
        rep = {"t": time.time(), "tolerance": tol, "rows": rows, "max_dev": round(worst, 4),
               "ok": all(r["ok"] is not False for r in rows), "lib_last": self.t_lib.get("last", ""),
               "side": self.cfg.get("hand", "side")}
        self.zero_report = rep
        try:
            atomic_write(os.path.join(self.log_dir, "zero_check_%s.json" % stamp()), safe_dumps(rep))
        except OSError:
            pass
        return True, ("All joints read within %.2f rad of zero." % tol if rep["ok"] else
                      "Largest deviation from zero: %.3f rad (%.1f deg)." % (worst, worst * 57.2958)), rep

    # ================================================================ CAN
    def can_script(self, action, names, force=False):
        """Shell lines (run as root) that bring the given interfaces up / down."""
        bitrate = int(self.cfg.get("tactile", "can_bitrate", default=1000000))
        restart = int(self.cfg.get("tactile", "can_restart_ms", default=100))
        cur = {c["name"]: c for c in self.can_list()}
        lines, skipped = [], []
        for n in names:
            if not CAN_NAME_RE.match(n) or n not in cur:
                raise ValueError("unknown CAN interface %r" % n)
            c = cur[n]
            if action == "up":
                if c["up"] and c["bitrate"] == bitrate and c["state"] not in ("BUS-OFF", "STOPPED") and not force:
                    skipped.append(n)
                    continue
                if c["up"]:
                    lines.append("ip link set dev %s down" % n)      # the bit rate can only be set while down
                lines.append("ip link set dev %s type can bitrate %d restart-ms %d" % (n, bitrate, restart))
                lines.append("ip link set dev %s up" % n)
            else:
                if c["up"]:
                    lines.append("ip link set dev %s down" % n)
                else:
                    skipped.append(n)
        return lines, skipped

    def _run_root(self, lines, password=None, method="auto"):
        """Run shell lines as root. Returns (ok, message, need_password)."""
        script = "set -e\n" + "\n".join(lines)
        argv = ["/bin/sh", "-c", script]
        rc, _, _ = run(["sudo", "-n", "true"], timeout=6.0)
        if rc == 0:
            rc, out, err = run(["sudo", "-n"] + argv, timeout=40.0)
            return rc == 0, (err or out).strip() or "done", False
        if password:
            rc, out, err = run(["sudo", "-S", "-k", "-p", ""] + argv, timeout=40.0, input_text=str(password) + "\n")
            if rc == 0:
                return True, "done", False
            low = (err or "").lower()
            if "incorrect password" in low or "try again" in low or "no password was provided" in low:
                return False, "Wrong password.", True
            if "not in the sudoers" in low or "not allowed" in low:
                return False, "This user may not use sudo - ask the PC administrator.", False
            return False, (err or out).strip()[-400:] or "sudo failed", False
        if method in ("auto", "pkexec") and shutil.which("pkexec") and os.environ.get("DISPLAY"):
            rc, out, err = run(["pkexec"] + argv, timeout=180.0)
            if rc == 0:
                return True, "done", False
            if rc in (126, 127):
                return False, "The password dialog was cancelled or the password was wrong.", True
            return False, (err or out).strip()[-400:] or "pkexec failed (exit code %d)" % rc, False
        return False, "The administrator password is needed.", True

    def _can_job(self, action, names, password, method, force):
        def body():
            try:
                if self.cfg.sim:
                    time.sleep(0.8)
                    for n in names:
                        self.sim_can[n] = (action == "up")
                    ok, msg = True, "simulated CAN interfaces are %s" % ("UP" if action == "up" else "DOWN")
                else:
                    lines, skipped = self.can_script(action, names, force)
                    if not lines:
                        ok, msg = True, "Nothing to do - %s already %s." % (", ".join(skipped), "up" if action == "up" else "down")
                    else:
                        ok, msg, need = self._run_root(lines, password, method)
                        self.can_job["need_password"] = bool(need)
                        if ok:
                            time.sleep(0.6)
                            self.inspector._cache = None
                            cur = {c["name"]: c for c in self.inspector.can()}
                            if action == "up":
                                bad = [n for n in names if not cur.get(n, {}).get("ok")]
                                ok = not bad
                                msg = ("CAN interfaces %s are UP at 1 Mbit/s." % ", ".join(names)) if ok else (
                                    "The commands ran, but %s is still not up - look at 'ip -details link show %s'."
                                    % (", ".join(bad), bad[0]))
                            else:
                                msg = "CAN interfaces %s are DOWN." % ", ".join(names)
            except ValueError as e:
                ok, msg = False, str(e)
            except Exception as e:  # noqa
                ok, msg = False, "internal error: %r" % e
            self.rescan_system()       # the CAN tiles show the new state together with the result
            self.can_job.update(running=False, ok=ok, message=msg, t=time.time())
            self.note("ok" if ok else "error", msg)

        self.can_job = {"running": True, "ok": None, "message": "working ...", "t": time.time(), "action": action,
                        "need_password": False}
        threading.Thread(target=body, name="can-job", daemon=True).start()

    def _can_names(self, p):
        names = p.get("names")
        cur = [c["name"] for c in self.can_list()]
        if not names:
            sensors = self.cfg.sensors()
            names = [sensors[f]["channel"] for f in FINGERS if sensors[f]["enable"] and sensors[f]["channel"] in cur]
            if not self.cfg.sim:
                names = [n for n in cur if n in names] or cur
        names = [str(n) for n in names]
        for n in names:
            if n not in cur:
                raise ValueError("CAN interface %s does not exist" % n)
        if not names:
            raise ValueError("No CAN interface was found - are the sensor adapters plugged in?")
        return names

    def a_can_preview(self, p):
        """The commands 'Bring CAN up' would run (shown before asking for the password)."""
        names = self._can_names(p)
        if self.cfg.sim:
            return True, "simulation", {"lines": ["(simulated) ip link set dev %s up" % n for n in names],
                                         "skipped": [], "sudo_ok": True, "pkexec": False}
        lines, skipped = self.can_script(str(p.get("action", "up")), names, bool(p.get("force")))
        rc, _, _ = run(["sudo", "-n", "true"], timeout=6.0)
        return True, "ok", {"lines": ["sudo " + l for l in lines], "skipped": skipped, "sudo_ok": rc == 0,
                            "pkexec": bool(shutil.which("pkexec") and os.environ.get("DISPLAY"))}

    def a_can_up(self, p):
        if self.can_job.get("running"):
            return False, "A CAN command is already running."
        names = self._can_names(p)
        force = bool(p.get("force"))
        if force:
            busy = [f for f in FINGERS if self.pm.is_active("tactile_" + f) and self.cfg.sensor(f)["channel"] in names]
            if busy:
                return False, "Stop the tactile publishers (%s) before resetting their CAN interfaces." % ", ".join(busy)
        self._can_job("up", names, p.get("password"), str(p.get("method", "auto")), force)
        return True, "Bringing %s up ..." % ", ".join(names)

    def a_can_down(self, p):
        if self.can_job.get("running"):
            return False, "A CAN command is already running."
        names = self._can_names(p)
        busy = [f for f in FINGERS if self.pm.is_active("tactile_" + f) and self.cfg.sensor(f)["channel"] in names]
        if busy or self.xela.busy():
            return False, "Stop the tactile publishers / the sensor configuration first (%s)." % (", ".join(busy) or "xela_conf")
        self._can_job("down", names, p.get("password"), str(p.get("method", "auto")), False)
        return True, "Taking %s down ..." % ", ".join(names)

    # ================================================================ XELA configuration
    def a_xela_start(self, p):
        finger = str(p.get("finger", ""))
        return self.xela.start(finger, p.get("scan_channel") or None, p.get("store_channel") or None,
                               bool(p.get("dry_run")), can_state=self.can_list())

    def a_xela_answer(self, p):
        text = str(p.get("text", "")).strip().lower()
        if text not in ("y", "n"):
            raise ValueError("answer y or n")
        return self.xela.answer(text)

    def a_xela_cancel(self, p):
        return self.xela.cancel()

    def a_xela_restore(self, p):
        return self.xela.restore(str(p.get("finger", "")), str(p.get("name", "")))

    def a_xela_fix(self, p):
        return self.xela.fix(str(p.get("finger", "")))

    def a_xela_file(self, p):
        finger = str(p.get("finger", ""))
        if finger not in FINGERS:
            raise ValueError("unknown finger")
        info = parse_ini(self.cfg.sensor(finger)["config"])
        return True, "ok", info

    # ================================================================ sensors: zero / baseline / touch test
    def a_tare(self, p):
        """Store the resting values used by the pictures of the GUI."""
        acc = {f: [] for f in FINGERS}
        last = {f: -1 for f in FINGERS}
        end = time.time() + 0.5
        while time.time() < end:
            for f in FINGERS:
                t = self.tactile(f)
                if t and t["age"] < 0.3 and t["seq"] != last[f] and tactile_valid(t["raw"]):
                    acc[f].append(np.asarray(t["raw"], dtype=np.int64))
                    last[f] = t["seq"]
            time.sleep(0.008)
        done = []
        for f in FINGERS:
            if acc[f]:
                self.tare[f] = np.rint(np.stack(acc[f]).mean(axis=0)).astype(np.int64).tolist()
                done.append(f)
        if not done:
            return False, "No sensor is delivering valid data - nothing to zero."
        self.tare_t = time.time()
        self._push_all("tare", self.tare_json())
        return True, "Zero stored for: %s. Do this only while nothing touches the fingertips." % ", ".join(done)

    def a_baseline_record(self, p):
        if self.baseline.get("running"):
            return False, "A resting-data recording is already running."
        seconds = min(60.0, max(1.0, float(p.get("seconds", 5.0))))
        fingers = [f for f in FINGERS if (self.health.get("tactile") or {}).get(f, {}).get("ok")]
        if not fingers:
            return False, "No sensor is delivering valid data."

        def body():
            acc = {f: [] for f in fingers}
            last = {f: -1 for f in fingers}
            t0 = time.time()
            while time.time() - t0 < seconds and not self._closing.is_set():
                for f in fingers:
                    t = self.tactile(f)
                    if t and t["age"] < 0.3 and t["seq"] != last[f]:
                        acc[f].append(np.asarray(t["raw"], dtype=np.int64))
                        last[f] = t["seq"]
                self.baseline["progress"] = min(1.0, (time.time() - t0) / seconds)
                time.sleep(0.005)
            res = {"t": time.time(), "seconds": seconds, "fingers": {}, "file": None}
            arrays = {}
            for f in fingers:
                if len(acc[f]) < 5:
                    res["fingers"][f] = {"samples": len(acc[f]), "error": "too few samples"}
                    continue
                a = np.stack(acc[f])                      # (N, taxels, 3)
                arrays[f] = a
                std = a.std(axis=0)                       # (taxels, 3)
                mean = a.mean(axis=0)
                per_taxel = std.max(axis=1)
                med = float(np.median(per_taxel))
                dead = [int(i) for i in np.where((a.max(axis=0) <= 1).any(axis=1) | (per_taxel == 0))[0]]
                noisy = [int(i) for i in np.where(per_taxel > max(25.0, 4.0 * med))[0]]
                drift = np.abs(a[-max(1, len(a) // 5):].mean(axis=0) - a[:max(1, len(a) // 5)].mean(axis=0)).max()
                res["fingers"][f] = {
                    "samples": int(a.shape[0]), "rate": round(a.shape[0] / seconds, 1),
                    "mean": [round(float(v), 1) for v in mean.mean(axis=0)],
                    "noise": [round(float(v), 2) for v in std.mean(axis=0)],
                    "noise_max": round(float(per_taxel.max()), 2), "dead": dead, "noisy": noisy,
                    "drift": round(float(drift), 1), "taxel_noise": [round(float(v), 2) for v in per_taxel],
                    "ok": not dead and not noisy,
                }
            if arrays:
                d = os.path.join(self.cfg.sim_dir if self.cfg.sim else os.path.join(self.cfg.root, "data"), "calibration")
                try:
                    os.makedirs(d, exist_ok=True)
                    path = os.path.join(d, "resting_%s.npz" % stamp())
                    np.savez_compressed(path, **arrays)
                    res["file"] = path
                except OSError as e:
                    res["file_error"] = str(e)
            self.baseline = {"running": False, "progress": 1.0, "result": res}
            bad = [f for f, r in res["fingers"].items() if not r.get("ok")]
            self.note("ok" if not bad else "warn", "Resting data recorded for %s.%s" % (
                ", ".join(res["fingers"]), (" Check: " + ", ".join(bad)) if bad else " All taxels look healthy."))

        self.baseline = {"running": True, "progress": 0.0, "result": self.baseline.get("result")}
        threading.Thread(target=body, name="baseline", daemon=True).start()
        return True, "Recording %.0f s of resting data - do not touch the fingertips." % seconds

    def a_touch_test_set(self, p):
        f = str(p.get("finger", ""))
        if f == "reset":
            self.touch_test = {x: False for x in FINGERS}
            return True, "touch test reset"
        if f not in FINGERS:
            raise ValueError("unknown finger")
        self.touch_test[f] = bool(p.get("passed", True))
        return True, "%s: touch test %s" % (f, "passed" if self.touch_test[f] else "cleared")

    # ================================================================ simulation controls
    def _write_sim_files(self):
        d = self.cfg.sim_dir
        os.makedirs(d, exist_ok=True)
        atomic_write(os.path.join(d, "glove_ctl.json"), safe_dumps(self.sim_ctl["glove"]))
        atomic_write(os.path.join(d, "fault.json"), safe_dumps(self.sim_ctl["fault"]))
        if not os.path.exists(os.path.join(d, "touch.json")):
            atomic_write(os.path.join(d, "touch.json"), "{}")

    def _need_sim(self):
        if not self.cfg.sim:
            raise ValueError("only available in simulation mode")

    def a_sim_touch(self, p):
        self._need_sim()
        f = str(p.get("finger", ""))
        if f not in FINGERS:
            raise ValueError("unknown finger")
        path = os.path.join(self.cfg.sim_dir, "touch.json")
        cur = read_json(path, default={}) or {}
        cur[f] = {"t": time.time(), "force": min(1.0, max(0.0, float(p.get("force", 0.8)))),
                  "row": min(5.0, max(0.0, float(p.get("row", 2.5)))), "col": min(5.0, max(0.0, float(p.get("col", 3.0))))}
        atomic_write(path, safe_dumps(cur))
        return True, "simulated press on the %s fingertip" % f

    def a_sim_fault(self, p):
        self._need_sim()
        f = str(p.get("finger", ""))
        if f not in FINGERS:
            raise ValueError("unknown finger")
        self.sim_ctl["fault"][f] = bool(p.get("on"))
        self._write_sim_files()
        return True, ("The simulated %s sensor is now UNPLUGGED (it answers nothing)." % f if p.get("on")
                      else "The simulated %s sensor is plugged in again." % f)

    def a_sim_glove(self, p):
        self._need_sim()
        g = self.sim_ctl["glove"]
        if "mode" in p:
            if p["mode"] not in ("wave", "fist", "pinch", "open", "manual"):
                raise ValueError("unknown glove mode")
            g["mode"] = p["mode"]
        if "curl" in p:
            c = [min(1.0, max(0.0, float(v))) for v in list(p["curl"])[:5]]
            g["curl"] = c + [0.0] * (5 - len(c))
        if "spread" in p:
            g["spread"] = min(1.5, max(0.0, float(p["spread"])))
        self._write_sim_files()
        return True, "simulated glove: %s" % g["mode"]

    # ================================================================ manus
    def a_vibrate(self, p):
        vals = [min(1.0, max(0.0, float(v))) for v in (p.get("intensities") or [0.6] * 5)][:5]
        return self.hub2({"op": "vibrate", "glove": int(p.get("glove", self.glove_index())), "intensities": vals,
                          "duration": float(p.get("duration", 0.4))})

    def a_teleop_start(self, p):
        return self._start_teleop(p.get("script"), p.get("args"), bool(p.get("force")))

    def a_teleop_stop(self, p):
        return self.a_unit_stop({"name": "teleop"})

    # ================================================================ recorder
    def a_rec_settings(self, p):
        patch = p.get("patch") or {}
        ok, msg = self.recorder.set_settings(patch)
        return ok, msg

    # ---------------------------------------------------------------- where the episodes are saved
    def _folder_scope(self):
        """Practice mode keeps its recordings inside its own folder; the real system may save anywhere."""
        if not self.cfg.sim:
            return None
        root = self.cfg.data_root()
        os.makedirs(root, exist_ok=True)
        return root

    def _bundle(self):
        """(this folder, its data folder): inside this folder only the data folder takes recordings"""
        base = os.path.normpath(self.cfg.root)
        return base, os.path.join(base, "data")

    def _folder_shortcuts(self):
        if self.cfg.sim:
            return [("Practice data", self.cfg.data_root())]
        own = os.path.join(self.cfg.root, "data")
        out = [("GUI data", own), ("Home", os.path.expanduser("~"))]
        cur = self.cfg.data_root()
        if os.path.realpath(cur) != os.path.realpath(own):
            out.insert(0, ("Current", cur))
        return out

    def a_fs_list(self, p):
        """The sub-folders of one folder, for the folder chooser of the Home page."""
        scope = self._folder_scope()
        raw = str(p.get("path") or "").strip()
        path = folders.clean(raw, base=self.cfg.data_root()) if raw else self.recorder.dataset_dir()
        return True, "", folders.listing(path, inside=scope, shortcuts=self._folder_shortcuts(), bundle=self._bundle())

    def a_fs_mkdir(self, p):
        scope = self._folder_scope()
        parent = folders.clean(p.get("path"))
        if scope is not None and not folders.is_inside(parent, scope, allow_equal=True):
            raise ValueError(folders.PRACTICE_ONLY)
        path = folders.make(parent, p.get("name"), inside=scope, bundle=self._bundle())
        return True, "Folder created.", {"path": path}

    def a_rec_folder(self, p):
        """Save the episodes in this folder from now on.  It is created with the first episode."""
        if self.recorder.state == "recording":
            return False, "cannot change the folder while an episode is being recorded"
        scope = self._folder_scope()
        root = os.path.normpath(self.cfg.data_root())
        path = folders.clean(p.get("path"), base=root)
        err = folders.target_error(path, scope, self._bundle())
        if err:
            return False, err
        said = "Episodes are saved in %s." % tilde(path)
        # Inside the data folder of this GUI, or inside the present data folder, only the dataset changes.
        # Anywhere else the folder above the chosen one becomes the data folder.
        bundle, own = self._bundle()
        for base in ([root] if scope is not None or own == root else [own, root]):
            if not path.startswith(base.rstrip(os.sep) + os.sep):
                continue
            rel = os.path.relpath(path, base)
            if not DATASET_RE.match(rel) or ".." in rel:
                continue
            if base == root:
                ok, msg = self.recorder.set_settings({"dataset": rel})
                return ok, said if ok else msg
            return self._data_folder(base, rel, said)
        if scope is not None:
            return False, folders.PRACTICE_ONLY
        parent, name = os.path.dirname(path), os.path.basename(path)
        if not DATASET_RE.match(name):
            return False, folders.NAME_RULE
        return self._data_folder(parent, name, said)

    def _data_folder(self, folder, dataset, said):
        """Make `folder` the data folder (kept relative when it lies in this bundle) and `dataset` the dataset."""
        bundle = os.path.normpath(self.cfg.root)
        stored = os.path.relpath(folder, bundle) if folder.startswith(bundle + os.sep) else folder
        self.cfg.update({"recorder": {"data_root": stored, "dataset": dataset}})
        self.recorder.reload_settings()
        self.recorder.on_change()
        return True, said

    def _cameras_to_open(self):
        """[(1 | 2, title)]: the cameras the recorder wants that are not open yet."""
        s = self.recorder.settings
        out = []
        if s.get("camera_enabled"):
            if not self.camera.status()["opened"]:
                out.append((1, "Camera"))
            if s.get("camera2_enabled") and not self.camera2.status()["opened"]:
                out.append((2, "Camera 2"))
        return out

    def _camera_of(self, p):
        """params {"camera": 2} means the second camera; without it the first one."""
        n = int(p.get("camera", 1))
        if n not in (1, 2):
            raise ValueError("camera must be 1 or 2")
        return n, (self.camera if n == 1 else self.camera2), (self.camera2 if n == 1 else self.camera)

    def a_camera_open(self, p):
        n, cam, other = self._camera_of(p)
        key = "camera_device" if n == 1 else "camera2_device"
        r = self.cfg.get("recorder")
        dev = p.get("device", r.get(key, 0 if n == 1 else 2))
        dev = int(dev)
        if not 0 <= dev <= 63:
            raise ValueError("camera device must be 0 ... 63")
        st = other.status()
        if st["opened"] and st["device"] == dev:
            return False, "/dev/video%d is already used by %s - choose another device" % (
                dev, "camera 2" if n == 1 else "camera 1")
        if "device" in p and dev != r.get(key):
            self.cfg.update({"recorder": {key: dev}})
        return cam.open(device=dev, width=int(r.get("video_width", 640)), height=int(r.get("video_height", 480)),
                        fps=float(r.get("video_fps", 20.0)), synthetic=self.cfg.sim,
                        mjpg=n == 2)

    def a_camera_close(self, p):
        if self.recorder.state == "recording":
            return False, "An episode is being recorded."
        self._camera_of(p)[1].close()
        return True, "camera closed"

    def a_rec_arm(self, p):
        for n, title in self._cameras_to_open():
            ok, msg = self.a_camera_open({"camera": n})
            if not ok:
                self.note("warn", "%s: %s - episodes will have no %s." % (title, msg, "video" if n == 1 else "second video"))
        return self.recorder.arm()

    def a_rec_disarm(self, p):
        return self.recorder.disarm()

    def a_rec_retare(self, p):
        return self.recorder.retare()

    def a_rec_start(self, p):
        return self.recorder.start_episode()

    def a_rec_keep(self, p):
        return self.recorder.finish(True)

    def a_rec_discard(self, p):
        return self.recorder.finish(False)

    def a_rec_trash_last(self, p):
        return self.recorder.trash_last()

    def _apply_hotkeys(self):
        want = bool(self.cfg.get("recorder", "global_hotkeys", default=False))
        if not want:
            if self._hotkeys is not None:
                try:
                    self._hotkeys.stop()
                except Exception:
                    pass
                self._hotkeys = None
            return
        if self._hotkeys is not None:
            return
        try:
            from pynput import keyboard
        except Exception as e:  # noqa
            self.note("warn", "Global record keys are not available (pynput: %s)." % e)
            return

        def on_press(key):
            ch = getattr(key, "char", None)
            if ch == "s":
                self.recorder.start_episode()
            elif ch == "y":
                self.recorder.finish(True)
            elif ch == "n":
                self.recorder.finish(False)

        try:
            self._hotkeys = keyboard.Listener(on_press=on_press)
            self._hotkeys.daemon = True
            self._hotkeys.start()
        except Exception as e:  # noqa
            self._hotkeys = None
            self.note("warn", "Global record keys could not be started: %s" % e)

    # ================================================================ data
    def a_data_trash_episode(self, p):
        return self.datasets.trash_episode(p.get("root"), str(p.get("dataset", "")), str(p.get("episode", "")))

    # ================================================================ tools
    def a_port_info(self, p):
        port = int(p.get("port"))
        if not 1 <= port <= 65535:
            raise ValueError("port must be 1 ... 65535")
        entry = listening_ports([port]).get(port)
        if not entry:
            return True, "Nothing is listening on port %d." % port, {"port": port, "entry": None}
        unit = None
        if entry.get("pid"):
            for pid, sess, u, backend in marked_pids(self.session):
                if pid == entry["pid"]:
                    unit = u
        entry["unit"] = unit
        entry["title"] = (self.pm.info(unit) or {}).get("title") if unit else None
        return True, "Port %d: %s (pid %s)" % (port, entry.get("name") or "?", entry.get("pid") or "unknown"), {
            "port": port, "entry": entry}

    def a_kill_pid(self, p):
        port = int(p.get("port"))
        pid = int(p.get("pid"))
        entry = listening_ports([port]).get(port)
        if not entry or entry.get("pid") != pid:
            return False, "pid %d is not (or no longer) the program listening on port %d." % (pid, port)
        if pid in (os.getpid(), os.getppid()) or pid < 2:
            return False, "refusing to kill the GUI itself"
        for mpid, sess, unit, backend in marked_pids(self.session):
            if mpid == pid and unit:
                self.pm.stop(unit)
                return True, "That is '%s' of this GUI - stopping it properly." % ((self.pm.info(unit) or {}).get("title") or unit)
        try:
            os.kill(pid, signal.SIGTERM)
            for _ in range(20):
                if not pid_alive(pid):
                    break
                time.sleep(0.1)
            if pid_alive(pid):
                os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except PermissionError:
            return False, ("pid %d belongs to another user. In a terminal: sudo kill -9 %d   (the PID, not the "
                           "port number)." % (pid, pid))
        time.sleep(0.3)
        return (not pid_alive(pid)), ("pid %d ended - port %d is free." % (pid, port) if not pid_alive(pid)
                                      else "pid %d is still alive" % pid)

    def a_orphans_kill(self, p):
        gone = kill_orphans(self.session)
        self.orphans = []
        return True, "%d left-over process(es) of an earlier GUI session ended." % len(gone)

    def a_script_start(self, p):
        fn = str(p.get("file", ""))
        if self.pm.is_active("script"):
            return False, "Another lab script is still running - stop it first."
        if fn in COMMANDING_SCRIPTS:
            if self.control.get("owner") != "none" or self.control.get("foreign"):
                return False, "Something else is commanding the hand - stop it first."
            if self._estop_guard():
                return False, self._estop_guard()
        if fn == "manus_datacollection.py" and self.recorder.state != "idle":
            return False, "Disarm the GUI recorder first - both would use the camera."
        unit = self.units.script(fn, str(p.get("args", "")))
        if fn.endswith("datacollection.py"):
            for cam in (self.camera, self.camera2):
                if cam.status()["opened"]:
                    cam.close()
        return self.pm.start(unit)

    def a_script_stop(self, p):
        return self.pm.stop("script")

    # ================================================================ learning (the Learn page)
    def a_learn_convert(self, p):
        return self.learn.convert(p)

    def a_learn_train(self, p):
        return self.learn.train(p)

    def a_learn_resume(self, p):
        return self.learn.resume(p)

    def a_learn_eval(self, p):
        return self.learn.evaluate(p)

    def a_learn_run(self, p):
        return self.learn.run_policy(p)

    def a_learn_stop(self, p):
        return self.learn.stop()

    def a_learn_answer(self, p):
        return self.learn.answer(bool(p.get("yes")))

    def a_learn_delete(self, p):
        return self.learn.delete(p)

    def a_open_terminal(self, p):
        kind = str(p.get("env", "ros1"))
        if kind not in ("ros1", "ros2", "bridge", "plain"):
            raise ValueError("unknown environment")
        if not shutil.which("gnome-terminal"):
            return False, "gnome-terminal is not installed."
        u = self.units
        lines = ["[ -f /etc/bash.bashrc ] && . /etc/bash.bashrc"]
        extra = {}
        if kind == "ros1":
            lines += ["source %s" % NOETIC, "source '%s'" % u.ws1, "export ROS_MASTER_URI=%s" % self.cfg.master_uri()]
            title, hint = "ROS 1 (Noetic)", "rostopic list     rostopic hz /%s/joint_states" % self.cfg.hand_topic_prefix()
        elif kind == "ros2":
            lines += ["source %s" % FOXY, "source '%s'" % u.ws2]
            title, hint = "ROS 2 (Foxy)", "ros2 topic list | grep manus     ros2 topic hz /manus_glove_0"
        elif kind == "bridge":
            lines += ["source %s" % NOETIC, "source %s" % FOXY, "export ROS_MASTER_URI=%s" % self.cfg.master_uri()]
            title, hint = "ROS 1 + ROS 2 (bridge only)", "ros2 run ros1_bridge dynamic_bridge"
        else:
            title, hint = "plain terminal", ""
        if self.cfg.sim and kind in ("ros2", "bridge"):
            lines.append("export ROS_DOMAIN_ID=%s ROS_LOCALHOST_ONLY=1" % self.cfg.ros_domain_id())
        lines.append("cd '%s'" % self.cfg.root)
        lines.append("PS1='\\[\\e[1;36m\\](%s)\\[\\e[0m\\] \\w \\$ '" % title)
        lines.append("echo 'Environment: %s%s'" % (title, ("   -   try:  " + hint) if hint else ""))
        rc = os.path.join(self.log_dir, "terminal_%s.bashrc" % kind)
        atomic_write(rc, "\n".join(lines) + "\n")
        try:
            subprocess.Popen(["gnome-terminal", "--title", "uSkin GUI - " + title, "--", "bash", "--rcfile", rc, "-i"],
                             env=clean_env(extra), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            return False, "could not open a terminal: %s" % e
        return True, "Terminal opened with the %s environment." % title

    # ================================================================ settings
    _SETTABLE = {
        "hand": {"side": str, "controller": str, "rviz": bool},
        "tactile": {"ip": str, "ip_mode": str, "launch_stagger_sec": float, "expected_model": str,
                    "expected_taxels": int},
        "manus": {"topic": str, "side_filter": str, "connection_mode": str, "host_ip": str,
                  "host_discovery_seconds": int, "auto_pair": bool, "teleop_script": str, "teleop_args": str},
        "recorder": {"camera_device": int, "camera2_device": int, "video_fps": float, "global_hotkeys": bool},
        "jog": {"max_speed": float},
    }

    def a_settings_update(self, p):
        patch = p.get("patch") or {}
        clean = {}
        for sect, keys in patch.items():
            if sect not in self._SETTABLE or not isinstance(keys, dict):
                raise ValueError("unknown settings section %r" % sect)
            for k, v in keys.items():
                if sect == "tactile" and k == "sensors":
                    for f, sv in (v or {}).items():
                        if f not in FINGERS or not isinstance(sv, dict):
                            raise ValueError("unknown sensor %r" % f)
                        out = {}
                        if "enable" in sv:
                            out["enable"] = bool(sv["enable"])
                        if "port" in sv:
                            port = int(sv["port"])
                            if not 1024 <= port <= 49151:
                                raise ValueError("port must be 1024 ... 49151")
                            out["port"] = port
                        if "channel" in sv:
                            if not CAN_NAME_RE.match(str(sv["channel"])):
                                raise ValueError("channel must look like can0")
                            out["channel"] = str(sv["channel"])
                        if "config" in sv:
                            path = os.path.abspath(os.path.expanduser(str(sv["config"])))
                            if not path.endswith(".ini"):
                                raise ValueError("the sensor file must end in .ini")
                            out["config"] = path
                        clean.setdefault("tactile", {}).setdefault("sensors", {})[f] = out
                    continue
                if k not in self._SETTABLE[sect]:
                    raise ValueError("unknown setting %s.%s" % (sect, k))
                typ = self._SETTABLE[sect][k]
                val = bool(v) if typ is bool else typ(v)
                clean.setdefault(sect, {})[k] = val
        h = clean.get("hand", {})
        if "side" in h and h["side"] not in ("left", "right"):
            raise ValueError("hand side must be left or right")
        if "controller" in h and h["controller"] not in ("grasp", "pd", "velsat", "torque"):
            raise ValueError("unknown controller")
        if h and self.pm.is_active("hand"):
            return False, "Stop the hand controller before changing the hand settings."
        t = clean.get("tactile", {})
        if "ip_mode" in t and t["ip_mode"] not in ("auto", "config", "localhost"):
            raise ValueError("ip_mode must be auto, config or localhost")
        if "ip" in t and t["ip"] and not re.match(r"^[A-Za-z0-9_.:-]{1,64}$", t["ip"]):
            raise ValueError("invalid IP address")
        if "expected_model" in t and not re.match(r"^[A-Za-z0-9_]{1,16}$", t["expected_model"]):
            raise ValueError("invalid model name")
        notes = []       # values that were outside their range and have been limited - said in the answer

        def limit(d, key, lo, hi, label):
            if key in d:
                v = min(hi, max(lo, d[key]))
                if v != d[key]:
                    notes.append("%s limited to %g" % (label, v))
                d[key] = v

        limit(t, "launch_stagger_sec", 0.0, 20.0, "pause between the publishers")
        if t and any(self.pm.is_active("tactile_" + f) for f in FINGERS):
            return False, "Stop the tactile publishers before changing the sensor settings."
        m = clean.get("manus", {})
        if "topic" in m and not re.match(r"^/manus_glove_[0-3]$", m["topic"]):
            raise ValueError("glove topic must be /manus_glove_0 ... /manus_glove_3")
        if "side_filter" in m and m["side_filter"] not in ("Left", "Right", ""):
            raise ValueError("side filter must be Left, Right or empty")
        if "connection_mode" in m and m["connection_mode"] not in ("integrated", "local", "remote"):
            raise ValueError("connection mode must be integrated, local or remote")
        if "host_ip" in m and m["host_ip"] and not re.match(r"^[A-Za-z0-9_.:-]{1,64}$", m["host_ip"]):
            raise ValueError("invalid host address")
        if "teleop_script" in m and m["teleop_script"] not in self.units.teleop_scripts():
            raise ValueError("unknown teleoperation script")
        if "teleop_args" in m:
            for a in m["teleop_args"].split():
                if not all(ch.isalnum() or ch in "-_.=" for ch in a):
                    raise ValueError("invalid teleoperation argument %r" % a)
        if m and (self.pm.is_active("manus_pub") or self.pm.is_active("teleop")):
            return False, "Stop the glove publisher and the teleoperation before changing the Manus settings."
        j = clean.get("jog", {})
        limit(j, "max_speed", 0.05, 3.0, "slider speed")
        r = clean.get("recorder", {})
        for key in ("camera_device", "camera2_device"):
            if key in r and not 0 <= r[key] <= 63:
                raise ValueError("camera device must be 0 ... 63")
        limit(r, "video_fps", 1.0, 60.0, "video frames per second")
        if not clean:
            return False, "nothing to change"
        self.cfg.update(clean)
        self._refresh_units()
        self.recorder.reload_settings()
        self._apply_hotkeys()
        if "max_speed" in j and not self.policy_driving():      # a running policy keeps its own speed limit
            self.hub.send("ros1_hub", {"op": "jog_speed", "speed": j["max_speed"]})
        where = tilde(self.cfg.override_path) if self.cfg.overrides else "every value equals config/system.yaml again"
        return True, "Settings saved (%s).%s" % (where, (" Note: " + "; ".join(notes) + ".") if notes else "")

    def a_settings_reload(self, p):
        busy = [n for n in self.pm.active_names() if n not in ("hub1", "hub2")]
        if busy:
            return False, "Stop the running programs first (%s)." % ", ".join(busy)
        self.cfg.load()
        self._refresh_units()
        self.recorder.reload_settings()
        self._apply_hotkeys()
        return (self.cfg.load_error is None), (self.cfg.load_error or "config/system.yaml loaded again.")

    def a_settings_reset(self, p):
        busy = [n for n in self.pm.active_names() if n not in ("hub1", "hub2")]
        if busy:
            return False, "Stop the running programs first (%s)." % ", ".join(busy)
        if self.recorder.state != "idle":
            return False, "Disarm the recorder first."
        self.cfg.reset_overrides()
        self._refresh_units()
        self.recorder.reload_settings()
        self._apply_hotkeys()
        return True, "All GUI changes dropped - the settings are those of config/system.yaml again."

    def a_shutdown(self, p):
        cb = getattr(self, "on_exit", None)
        if cb is None:
            return False, "not available"
        threading.Thread(target=cb, daemon=True).start()
        return True, "The GUI is shutting down: motors off, every program stopped."
