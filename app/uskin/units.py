"""Every program the GUI can start, with the exact command line.

Each unit also carries ``terminal``: the lines a person would type in a fresh
terminal to do the same thing by hand.  The GUI shows them next to every
button, so the student learns the terminal method while using the GUI.

Real mode  : the same commands as the terminal method / the lab manual (PDF).
Simulation : the hardware programs are replaced by the stand-ins in app/sim,
             everything else (roscore, xela_service, ros1_bridge,
             manusallegro.py ...) is the real program.
"""
import glob
import os
import shlex
import signal

from .config import FINGERS
from .procman import Unit
from .util import clean_env, local_ipv4, tilde

NOETIC = "/opt/ros/noetic/setup.bash"
FOXY = "/opt/ros/foxy/setup.bash"

# Order used when everything is shut down (first = stopped first).
STOP_ORDER = ["script", "xela_conf", "teleop", "bridge", "manus_pub", "xela_viz_thumb", "xela_viz_index",
              "xela_viz_middle", "xela_viz_ring", "rviz", "tactile_ring", "tactile_middle", "tactile_index",
              "tactile_thumb", "hand", "hub2", "hub1", "roscore"]

# Scripts of terminal/script that can be run as-is.
# env: ros1 = Noetic + bundled catkin workspace, both = Foxy first, then the
# catkin workspace (what `source scripts/env_ros1.sh` gives).
LAB_SCRIPTS = [
    {"file": "example_motion.py", "env": "ros1", "needs": ["hand"],
     "desc": "Print the 16 joint angles at 10 Hz."},
    {"file": "example_tactile.py", "env": "ros1", "needs": ["tactile"],
     "desc": "Print the raw thumb fingertip readings."},
    {"file": "example_multimodal.py", "env": "ros1", "needs": ["hand", "tactile"],
     "desc": "Read hand and tactile data together."},
    {"file": "index_visualizer.py", "env": "ros1", "needs": ["tactile"],
     "desc": "Matplotlib heat-map window for the index fingertip."},
    {"file": "thumb_visualizer.py", "env": "ros1", "needs": ["tactile"],
     "desc": "Matplotlib heat-map window for the thumb fingertip."},
    {"file": "manus_datacollection.py", "env": "both", "needs": ["hand", "tactile", "manus"],
     "desc": "The terminal Manus data collector (global keys: s start, y keep, n discard, q quit)."},
    {"file": "direct_teaching_datacollection.py", "env": "ros1", "needs": ["hand", "tactile"],
     "desc": "Direct-teaching collector for thumb+middle (motors off, keys s / y / n / q)."},
    {"file": "leader_datacollection.py", "env": "ros1", "needs": ["hand", "tactile"],
     "desc": "Leader-device collector. Needs the leader hardware and the package allegro_leader (not part of this folder)."},
    {"file": "teleop.py", "env": "ros1", "needs": ["hand"],
     "desc": "Leader-device teleoperation. Needs the leader hardware and the package allegro_leader (not part of this folder)."},
    {"file": "longrecord.py", "env": "plain", "needs": [],
     "desc": "Record a long camera video (no ROS)."},
    {"file": "dataplot.py", "env": "plain", "needs": [],
     "desc": "Matplotlib plots of one episode. Argument: the episode folder (or edit EPISODE_DIR in the file)."},
    {"file": "data_inspect.py", "env": "plain", "needs": [],
     "desc": "Print the tactile statistics of one timestep pickle. Argument: the .pkl file (or edit file_path in the file)."},
]


def q(s):
    return shlex.quote(str(s))


class Units:
    def __init__(self, cfg):
        self.cfg = cfg

    # ------------------------------------------------------------ environments
    def env_ros1(self):
        return clean_env({"ROS_MASTER_URI": self.cfg.master_uri(), "ROSCONSOLE_STDOUT_LINE_BUFFERED": "1"})

    def env_ros2(self):
        extra = {}
        if self.cfg.sim:
            extra["ROS_DOMAIN_ID"] = self.cfg.ros_domain_id()
            extra["ROS_LOCALHOST_ONLY"] = "1"
        return clean_env(extra)

    def env_both(self):
        e = self.env_ros2()
        e.update({"ROS_MASTER_URI": self.cfg.master_uri(), "ROSCONSOLE_STDOUT_LINE_BUFFERED": "1"})
        return e

    @property
    def ws1(self):
        return os.path.join(self.cfg.ros_ws, "devel", "setup.bash")

    @property
    def ws2(self):
        return os.path.join(self.cfg.manus_ws, "install", "setup.bash")

    def src1(self):
        return "source %s && source %s" % (NOETIC, q(self.ws1))

    def src2(self):
        return "source %s && source %s" % (FOXY, q(self.ws2))

    def _t_src1(self):
        lines = ["source %s" % NOETIC, "source %s" % tilde(self.ws1)]
        if self.cfg.sim:
            lines.append("export ROS_MASTER_URI=%s" % self.cfg.master_uri())
        return lines

    def _t_src2(self):
        lines = ["source %s" % FOXY, "source %s" % tilde(self.ws2)]
        if self.cfg.sim:
            lines.append("export ROS_DOMAIN_ID=%s ROS_LOCALHOST_ONLY=1" % self.cfg.ros_domain_id())
        return lines

    # ------------------------------------------------------------ core
    def roscore(self):
        port = self.cfg.master_port()
        cmd = "roscore" if port == 11311 else "roscore -p %d" % port
        return Unit("roscore", "ROS master (roscore)", "%s && exec %s" % (self.src1(), cmd), self.env_ros1(),
                    group="core", stop_timeout=12,
                    description="The ROS 1 master. The hand controller and the tactile publishers register here.",
                    terminal=self._t_src1() + [cmd], ready_regex=r"started core service \[/rosout\]",
                    sim=self.cfg.sim)

    def hub1(self, socket_path):
        sensors = ",".join("%s=%s" % (f, s["ns"]) for f, s in self.cfg.sensors().items())
        cmd = "%s && exec python3 %s --socket %s --prefix %s --sensors %s --jog-rate %s --jog-speed %s" % (
            self.src1(), q(os.path.join(self.cfg.app_dir, "nodes", "ros1_hub.py")), q(socket_path),
            q(self.cfg.hand_topic_prefix()), q(sensors), q(self.cfg.get("jog", "publish_rate", default=100)),
            q(self.cfg.get("jog", "max_speed", default=0.8)))
        return Unit("hub1", "GUI link to ROS 1", cmd, self.env_ros1(), group="gui", stop_timeout=5,
                    description="Helper node of the GUI: reads the hand and the tactile topics, sends the "
                                "commands of the GUI buttons.", terminal=["(started automatically by the GUI)"],
                    sim=self.cfg.sim)

    def hub2(self, socket_path):
        cmd = "%s && exec python3 %s --socket %s --cmd-topic %s" % (
            self.src2(), q(os.path.join(self.cfg.app_dir, "nodes", "manus_hub.py")), q(socket_path),
            q("/%s/joint_cmd" % self.cfg.hand_topic_prefix()))
        return Unit("hub2", "GUI link to ROS 2", cmd, self.env_ros2(), group="gui", stop_timeout=5,
                    description="Helper node of the GUI: reads the Manus glove topics.",
                    terminal=["(started automatically by the GUI)"], sim=self.cfg.sim)

    # ------------------------------------------------------------ hand
    def hand_roslaunch_args(self, rviz=None):
        h = self.cfg.get("hand")
        rviz = h.get("rviz") if rviz is None else rviz
        zero = bool(h.get("ring_flexion_zero_on_start", False))
        args = [
            "HAND:=%s" % h["side"],
            "VISUALIZE:=%s" % ("true" if rviz else "false"),
            # Never the ROS slider window (launcher option "slidebar"): joint_state_publisher_gui commands the hand
            # from its first second, as part of this very launch, so E-STOP could not keep the motors off.
            "JSP_GUI:=false",
            "CONTROLLER:=%s" % h["controller"],
            # The GUI buttons replace the keyboard node (it needs a real terminal).
            "KEYBOARD:=false",
            # The same extra arguments allegro_launch.py passes (see docs/08_KNOWN_ISSUES.md).
            "JOINT_11_POSITION_DIRECTION:=%d" % int(h.get("joint_11_position_direction", 1)),
            "JOINT_11_MOTOR_DIRECTION:=%d" % int(h.get("joint_11_motor_direction", 1)),
            "JOINT_9_POSITION_OFFSET:=%s" % float(h.get("joint_9_position_offset", 0.0)),
            "JOINT_10_POSITION_OFFSET:=%s" % float(h.get("joint_10_position_offset", 0.0)),
            "JOINT_11_POSITION_OFFSET:=%s" % float(h.get("joint_11_position_offset", 0.0)),
            "JOINT_9_ZERO_ON_START:=%s" % str(bool(h.get("joint_9_zero_on_start", zero))).lower(),
            "JOINT_10_ZERO_ON_START:=%s" % str(bool(h.get("joint_10_zero_on_start", zero))).lower(),
            "JOINT_11_ZERO_ON_START:=%s" % str(bool(h.get("joint_11_zero_on_start", zero))).lower(),
        ]
        if int(h.get("num", 0)) != 0:
            args.insert(1, "NUM:=%d" % int(h["num"]))
        return args

    def hand(self, rviz=None):
        h = self.cfg.get("hand")
        if self.cfg.sim:
            cmd = "%s && exec python3 %s --side %s --num %d --state-dir %s" % (
                self.src1(), q(os.path.join(self.cfg.app_dir, "sim", "sim_hand.py")), q(h["side"]),
                int(h.get("num", 0)), q(self.cfg.sim_dir))
            return Unit("hand", "Allegro hand controller", cmd, self.env_ros1(), group="hand",
                        stop_timeout=6, sim=True,
                        description="Simulated hand: same topics and commands as the real controller, no motors.",
                        terminal=self._t_src1() + ["python3 %s --side %s" % (
                            tilde(os.path.join(self.cfg.app_dir, "sim", "sim_hand.py")), h["side"])])
        launch = "roslaunch allegro_hand_controllers allegro_hand.launch " + " ".join(self.hand_roslaunch_args(rviz))
        return Unit("hand", "Allegro hand controller", "%s && exec %s" % (self.src1(), launch), self.env_ros1(),
                    group="hand", stop_timeout=15,
                    description="allegro_node_%s for the %s hand on the PCAN-USB adapter. "
                                "Publishes joint_states, listens to joint_cmd and lib_cmd." % (h["controller"], h["side"]),
                    terminal=self._t_src1() + [launch])

    def rviz(self):
        launch = "roslaunch allegro_hand_controllers allegro_viz.launch NUM:=%d" % int(self.cfg.get("hand", "num", default=0))
        return Unit("rviz", "RViz", "%s && exec %s" % (self.src1(), launch), self.env_ros1(), group="hand",
                    stop_timeout=8, description="The RViz view of the hand (VISUALIZE:=true).",
                    terminal=self._t_src1() + [launch], sim=self.cfg.sim)

    # ------------------------------------------------------------ tactile
    def tactile_ip(self):
        """IP passed to xela_server / xela_service, and why."""
        t = self.cfg.get("tactile")
        ip = str(t.get("ip") or "").strip()
        mode = str(t.get("ip_mode", "auto")).lower()
        if self.cfg.sim:
            return "127.0.0.1", "simulation"
        if mode == "localhost" or not ip:
            return "localhost", "ip_mode: localhost"
        if mode == "config":
            return ip, "ip_mode: config"
        mine = [a for _, a in local_ipv4()]
        if ip in mine:
            return ip, "this PC owns %s" % ip
        return "localhost", "%s is not an address of this PC (it has %s)" % (ip, ", ".join(mine) or "none")

    def tactile(self, finger):
        s = self.cfg.sensor(finger)
        name = "tactile_" + finger
        ip, _ = self.tactile_ip()
        if self.cfg.sim:
            sim = os.path.join(self.cfg.app_dir, "sim", "sim_xela_server.py")
            cmd = (
                "%s\n"
                "trap 'kill -INT $(jobs -p) 2>/dev/null' INT TERM\n"
                "python3 %s -f %s --port %d --ip 127.0.0.1 --finger %s --state-dir %s &\n"
                "sleep 1\n"
                "ROS_NAMESPACE=%s rosrun xela_server_ros xela_service --port %d --ip 127.0.0.1 -d 0 &\n"
                "wait -n\n"
                "kill -INT $(jobs -p) 2>/dev/null\n"
                "wait\n"
            ) % (self.src1(), q(sim), q(s["config"]), s["port"], q(finger), q(self.cfg.sim_dir), q(s["ns"]), s["port"])
            return Unit(name, "Tactile: %s" % finger, cmd, self.env_ros1(), group="tactile",
                        stop_timeout=8, sim=True,
                        description="Simulated XELA server + the real xela_service ROS node -> /%s/xServTopic" % s["ns"],
                        terminal=self._t_src1() + [
                            "python3 %s -f %s --port %d --finger %s &" % (tilde(sim), tilde(s["config"]), s["port"], finger),
                            "ROS_NAMESPACE=%s rosrun xela_server_ros xela_service --port %d --ip 127.0.0.1 -d 0" % (
                                s["ns"], s["port"])])
        launch = "roslaunch xela_server_ros tactile_publisher.launch file:=%s port:=%d ip:=%s ns:=%s" % (
            s["config"], s["port"], ip, s["ns"])
        cmd = "%s && exec roslaunch xela_server_ros tactile_publisher.launch %s %s %s %s" % (
            self.src1(), q("file:=" + s["config"]), q("port:=%d" % s["port"]), q("ip:=" + ip), q("ns:=" + s["ns"]))
        return Unit(name, "Tactile: %s" % finger, cmd, self.env_ros1(), group="tactile", stop_timeout=20,
                    description="xela_server (%s, %s, port %d) + xela_service -> /%s/xServTopic" % (
                        os.path.basename(s["config"]), s["channel"], s["port"], s["ns"]),
                    terminal=self._t_src1() + [launch])

    def xela_viz(self, finger):
        s = self.cfg.sensor(finger)
        ip, _ = self.tactile_ip()
        exe = os.path.join(self.cfg.xela_suite_dir, "xela_viz")
        cmd = "exec %s -f %s -p %d -i %s" % (q(exe), q(s["config"]), s["port"], q(ip))
        return Unit("xela_viz_" + finger, "XELA visualizer: %s" % finger, cmd, clean_env(), group="tactile",
                    stop_timeout=6, description="The vendor's own viewer (xela_viz) connected to this finger's server.",
                    terminal=["cd %s" % tilde(self.cfg.xela_suite_dir),
                              "./xela_viz -f %s -p %d -i %s" % (s["config"], s["port"], ip)], sim=self.cfg.sim)

    def xela_conf(self, scan_channel, out_file, finger=None):
        """The sensor auto-configuration tool; interactive (asks to save)."""
        if self.cfg.sim:
            exe = os.path.join(self.cfg.app_dir, "sim", "sim_xela_conf.py")
            cmd = "exec python3 %s -d socketcan -c %s -f %s --state-dir %s" % (
                q(exe), q(scan_channel), q(out_file), q(self.cfg.sim_dir))
            term = ["python3 %s -d socketcan -c %s -f %s" % (tilde(exe), scan_channel, tilde(out_file))]
        else:
            exe = os.path.join(self.cfg.xela_suite_dir, "xela_conf")
            cmd = "exec %s -d socketcan -c %s -f %s" % (q(exe), q(scan_channel), q(out_file))
            term = ["cd %s" % tilde(self.cfg.xela_suite_dir),
                    "./xela_conf -d socketcan -c %s -f %s" % (scan_channel, out_file)]
        return Unit("xela_conf", "XELA sensor configuration" + (" (%s)" % finger if finger else ""), cmd, clean_env(),
                    group="tactile", stop_timeout=5, interactive=True, sim=self.cfg.sim,
                    description="xela_conf scans the CAN channel for a sensor and, after you answer y, "
                                "rewrites the config file.", terminal=term)

    # ------------------------------------------------------------ manus
    def manus_pub(self):
        m = self.cfg.get("manus")
        if self.cfg.sim:
            exe = os.path.join(self.cfg.app_dir, "sim", "sim_glove.py")
            side = str(m.get("side_filter") or "Left")
            cmd = "%s && exec python3 %s --side %s --state-dir %s" % (self.src2(), q(exe), q(side), q(self.cfg.sim_dir))
            return Unit("manus_pub", "Manus glove publisher", cmd, self.env_ros2(), group="manus",
                        stop_timeout=6, sim=True, ready_regex=r"[1-9]\d* glove\(s\)",
                        description="Simulated glove on /manus_glove_0 (same message as the real publisher).",
                        terminal=self._t_src2() + ["python3 %s --side %s" % (tilde(exe), side)])
        run = "ros2 run manus_ros2 manus_data_publisher"
        params = []
        mode = str(m.get("connection_mode", "integrated")).lower()
        if mode != "integrated":
            params.append("connection_mode:=%s" % mode)
        if str(m.get("host_ip") or "").strip():
            params.append("host_ip:=%s" % str(m["host_ip"]).strip())
        if int(m.get("host_discovery_seconds", 5)) != 5:
            params.append("host_discovery_seconds:=%d" % int(m["host_discovery_seconds"]))
        if not bool(m.get("auto_pair", True)):
            params.append("auto_pair:=false")
        if params:
            run += " --ros-args " + " ".join("-p " + q(p) for p in params)
        return Unit("manus_pub", "Manus glove publisher", "%s && exec %s" % (self.src2(), run), self.env_ros2(),
                    group="manus", stop_timeout=10, ready_regex=r"[1-9]\d* glove\(s\)",
                    description="manus_data_publisher (MANUS SDK, %s mode) -> /manus_glove_0. "
                                "Its log must report at least '1 glove(s)'." % mode,
                    terminal=self._t_src2() + [run])

    def bridge(self):
        uri = self.cfg.master_uri()
        cmd = "source %s && source %s && export ROS_MASTER_URI=%s && exec ros2 run ros1_bridge dynamic_bridge" % (
            NOETIC, FOXY, uri)
        term = ["source %s" % NOETIC, "source %s" % FOXY, "export ROS_MASTER_URI=%s" % uri]
        if self.cfg.sim:
            term.append("export ROS_DOMAIN_ID=%s ROS_LOCALHOST_ONLY=1" % self.cfg.ros_domain_id())
        term.append("ros2 run ros1_bridge dynamic_bridge")
        return Unit("bridge", "ROS 1 <-> ROS 2 bridge", cmd, self.env_ros2(), group="manus", stop_timeout=10,
                    description="ros1_bridge dynamic_bridge: carries /%s/joint_cmd from the Manus side (ROS 2) "
                                "to the hand controller (ROS 1)." % self.cfg.hand_topic_prefix(),
                    terminal=term, sim=self.cfg.sim)

    def teleop_scripts(self):
        d = self.cfg.lab_script_dir
        return sorted(os.path.basename(p) for p in glob.glob(os.path.join(d, "*manusallegro*.py")))

    def teleop(self, script=None, args=None):
        m = self.cfg.get("manus")
        script = script or m.get("teleop_script") or "manusallegro.py"
        if script not in self.teleop_scripts():
            raise ValueError("unknown teleoperation script %r" % script)
        args = m.get("teleop_args", "") if args is None else args
        argv = shlex.split(str(args or ""))
        for a in argv:
            if not all(ch.isalnum() or ch in "-_.=" for ch in a):
                raise ValueError("invalid teleoperation argument %r" % a)
        line = "python3 %s%s" % (script, (" " + " ".join(argv)) if argv else "")
        cmd = "%s && cd %s && exec python3 %s %s" % (self.src2(), q(self.cfg.lab_script_dir), q(script),
                                                     " ".join(q(a) for a in argv))
        return Unit("teleop", "Manus teleoperation (%s)" % script, cmd, self.env_ros2(), group="manus",
                    stop_timeout=8, stop_signal=signal.SIGINT,
                    description="%s: glove angles -> 16 Allegro joint targets on /%s/joint_cmd (40 Hz). "
                                "Sends the all-zero home pose when it starts and when it is stopped."
                                % (script, self.cfg.hand_topic_prefix()),
                    terminal=self._t_src2() + ["cd %s" % tilde(self.cfg.lab_script_dir), line], sim=self.cfg.sim)

    # ------------------------------------------------------------ lab scripts
    def scripts(self):
        out = []
        for s in LAB_SCRIPTS:
            path = os.path.join(self.cfg.lab_script_dir, s["file"])
            d = dict(s)
            d["exists"] = os.path.isfile(path)
            out.append(d)
        return out

    def script(self, filename, args=""):
        meta = next((s for s in LAB_SCRIPTS if s["file"] == filename), None)
        if meta is None:
            raise ValueError("unknown script %r" % filename)
        argv = shlex.split(str(args or ""))
        for a in argv:
            if not all(ch.isalnum() or ch in "-_./=:~" for ch in a):
                raise ValueError("invalid argument %r" % a)
        tail = " ".join(q(a) for a in argv)
        line = "python3 %s%s" % (filename, (" " + " ".join(argv)) if argv else "")
        if meta["env"] == "ros1":
            src, env, tsrc = self.src1(), self.env_ros1(), self._t_src1()
        elif meta["env"] == "both":
            src = "source %s && source %s" % (FOXY, q(self.ws1))
            env = self.env_both()
            tsrc = ["source %s" % FOXY, "source %s" % tilde(self.ws1)]
        else:
            src, env, tsrc = "true", clean_env(), []
        cmd = "%s && cd %s && exec python3 %s %s" % (src, q(self.cfg.lab_script_dir), q(filename), tail)
        return Unit("script", "Lab script: %s" % filename, cmd, env, group="scripts", stop_timeout=8,
                    interactive=True, description=meta["desc"], sim=self.cfg.sim,
                    terminal=tsrc + ["cd %s" % tilde(self.cfg.lab_script_dir), line])

    # ------------------------------------------------------------ catalogue
    def all_static(self, socket_path=""):
        """Units that always exist (for the process table of the GUI)."""
        units = [self.roscore(), self.hand()]
        units += [self.tactile(f) for f in FINGERS]
        units += [self.manus_pub(), self.bridge()]
        try:
            units.append(self.teleop())
        except ValueError:
            pass
        return units
