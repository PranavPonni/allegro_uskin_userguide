#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ROS 1 (Noetic) side of the GUI.

One rospy node (``/uskin_gui_hub``) that
  * listens to the hand   : /allegroHand_N/joint_states, joint_cmd, lib_cmd
  * listens to the sensors: /<finger>_tip/xServTopic  (xela_server_ros/SensStream)
  * can command the hand  : lib_cmd strings, envelop_torque, and a rate-limited
                            "jog" stream on joint_cmd (always exactly 16 values,
                            which allegro_node_grasp requires)
  * reports the ROS graph (which nodes / publishers / subscribers exist)

It talks to the GUI backend through a Unix domain socket with one JSON object
per line.  It never starts or stops other programs.
"""
import argparse
import collections
import json
import socket
import sys
import threading
import time

import rosgraph
import rospy
from sensor_msgs.msg import JointState
from std_msgs.msg import Float32, String
from xela_server_ros.msg import SensStream

DOF = 16
# URDF limits (allegro_hand_description_{left,right}.urdf), rad
LIMITS = [
    (-0.47, 0.47), (-0.196, 1.61), (-0.174, 1.709), (-0.227, 1.618),
    (-0.47, 0.47), (-0.196, 1.61), (-0.174, 1.709), (-0.227, 1.618),
    (-0.47, 0.47), (-0.196, 1.61), (-0.174, 1.709), (-0.227, 1.618),
    (0.263, 1.396), (-0.105, 1.163), (-0.189, 1.644), (-0.162, 1.719),
]
JOINT_NAMES = ["joint_%d.0" % i for i in range(DOF)]


class RateMeter:
    """Message rate over the last second."""

    def __init__(self, window=1.0):
        self.times = collections.deque(maxlen=4000)
        self.window = window

    def tick(self, t):
        self.times.append(t)

    def hz(self, now):
        ts = self.times
        try:
            while ts and now - ts[0] > self.window:
                ts.popleft()
            n = len(ts)
            if n < 2:
                return 0.0
            span = ts[-1] - ts[0]
            return (n - 1) / span if span > 0 else 0.0
        except IndexError:
            return 0.0


class Link:
    """JSON-lines connection to the backend."""

    def __init__(self, path, name):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(path)
        self.wlock = threading.Lock()
        self.dead = False
        self.send({"hello": name})

    def send(self, obj):
        if self.dead:
            return False
        data = (json.dumps(obj, separators=(",", ":")) + "\n").encode("utf-8")
        with self.wlock:
            try:
                self.sock.sendall(data)
                return True
            except OSError:
                self.dead = True
                return False

    def lines(self):
        f = self.sock.makefile("rb")
        try:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield json.loads(line.decode("utf-8"))
                except ValueError:
                    continue
        except OSError:
            pass
        self.dead = True


class Hub:
    def __init__(self, args):
        self.args = args
        self.lock = threading.Lock()
        self.link = Link(args.socket, "ros1_hub")
        prefix = args.prefix.strip("/")
        self.prefix = prefix

        # ---- hand state
        self.hand_seq = 0
        self.hand_t = 0.0
        self.hand_pos = None
        self.hand_vel = None
        self.hand_eff = None
        self.hand_names = None
        self.hand_meter = RateMeter()
        # ---- commands seen on the wire (from anybody: teleop, jog, scripts)
        self.cmd_seq = 0
        self.cmd_t = 0.0
        self.cmd_pos = None
        self.cmd_len = 0
        self.cmd_meter = RateMeter()
        self.lib_last = ""
        self.lib_t = 0.0
        self.lib_seq = 0
        # ---- tactile
        self.sensors = {}
        for item in args.sensors.split(","):
            if not item.strip():
                continue
            finger, ns = item.split("=")
            self.sensors[finger.strip()] = {
                "ns": ns.strip().strip("/"), "seq": 0, "t": 0.0, "raw": None, "model": "", "n": 0,
                "n_sensors": 0, "meter": RateMeter(), "sent": 0,
            }
        # ---- jog
        self.jog_enabled = False
        self.jog_target = [0.0] * DOF
        self.jog_out = [0.0] * DOF
        self.jog_speed = float(args.jog_speed)
        self.last_ping = time.time()
        self._sent_hand = 0
        self._sent_cmd = 0

        self.pub_cmd = rospy.Publisher("/%s/joint_cmd" % prefix, JointState, queue_size=1)
        self.pub_lib = rospy.Publisher("/%s/lib_cmd" % prefix, String, queue_size=1)
        self.pub_env = rospy.Publisher("/%s/envelop_torque" % prefix, Float32, queue_size=1)
        rospy.Subscriber("/%s/joint_states" % prefix, JointState, self.on_joint_states, queue_size=1,
                         tcp_nodelay=True)
        rospy.Subscriber("/%s/joint_cmd" % prefix, JointState, self.on_joint_cmd, queue_size=1, tcp_nodelay=True)
        rospy.Subscriber("/%s/lib_cmd" % prefix, String, self.on_lib_cmd, queue_size=5)
        for finger, s in self.sensors.items():
            rospy.Subscriber("/%s/xServTopic" % s["ns"], SensStream, self.on_tactile, callback_args=finger,
                             queue_size=1, tcp_nodelay=True)

    # ------------------------------------------------------------ callbacks
    def on_joint_states(self, msg):
        now = time.time()
        with self.lock:
            self.hand_pos = list(msg.position)
            self.hand_vel = list(msg.velocity)
            self.hand_eff = list(msg.effort)
            if self.hand_names is None:
                self.hand_names = list(msg.name)
            self.hand_seq += 1
            self.hand_t = now
        self.hand_meter.tick(now)

    def on_joint_cmd(self, msg):
        now = time.time()
        with self.lock:
            self.cmd_pos = list(msg.position)
            self.cmd_len = len(msg.position)
            self.cmd_seq += 1
            self.cmd_t = now
        self.cmd_meter.tick(now)

    def on_lib_cmd(self, msg):
        with self.lock:
            self.lib_last = msg.data
            self.lib_t = time.time()
            self.lib_seq += 1

    def on_tactile(self, msg, finger):
        now = time.time()
        s = self.sensors[finger]
        if not msg.sensors:
            with self.lock:
                s["n_sensors"] = 0
            return
        first = msg.sensors[0]
        raw = [[t.x, t.y, t.z] for t in first.taxels]
        with self.lock:
            s["raw"] = raw
            s["model"] = first.model
            s["n"] = len(raw)
            s["n_sensors"] = len(msg.sensors)
            s["seq"] += 1
            s["t"] = now
        s["meter"].tick(now)

    # ------------------------------------------------------------ telemetry
    def telemetry_loop(self):
        period = 1.0 / float(self.args.rate)
        nxt = time.monotonic()
        while not rospy.is_shutdown() and not self.link.dead:
            now = time.time()
            frame = {"t": "tm", "now": now}
            with self.lock:
                if self.hand_seq:
                    h = {"seq": self.hand_seq, "age": now - self.hand_t, "hz": round(self.hand_meter.hz(now), 1)}
                    if self.hand_seq != self._sent_hand:
                        h["pos"], h["vel"], h["eff"] = self.hand_pos, self.hand_vel, self.hand_eff
                        self._sent_hand = self.hand_seq
                    frame["hand"] = h
                else:
                    frame["hand"] = None
                if self.cmd_seq:
                    c = {"seq": self.cmd_seq, "age": now - self.cmd_t, "hz": round(self.cmd_meter.hz(now), 1),
                         "len": self.cmd_len}
                    if self.cmd_seq != self._sent_cmd:
                        c["pos"] = self.cmd_pos
                        self._sent_cmd = self.cmd_seq
                    frame["cmd"] = c
                else:
                    frame["cmd"] = None
                frame["lib"] = {"last": self.lib_last, "age": (now - self.lib_t) if self.lib_seq else None,
                                "seq": self.lib_seq}
                tac = {}
                for finger, s in self.sensors.items():
                    if not s["seq"]:
                        tac[finger] = None
                        continue
                    d = {"seq": s["seq"], "age": now - s["t"], "hz": round(s["meter"].hz(now), 1),
                         "model": s["model"], "n": s["n"], "n_sensors": s["n_sensors"]}
                    if s["seq"] != s["sent"]:
                        d["raw"] = s["raw"]
                        s["sent"] = s["seq"]
                    tac[finger] = d
                frame["tac"] = tac
                frame["jog"] = {"enabled": self.jog_enabled, "target": list(self.jog_target),
                                "out": list(self.jog_out), "speed": self.jog_speed}
            frame["conn"] = {"lib": self.pub_lib.get_num_connections(), "cmd": self.pub_cmd.get_num_connections()}
            self.link.send(frame)
            nxt += period
            delay = nxt - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                nxt = time.monotonic()
        rospy.signal_shutdown("backend connection closed")

    # ------------------------------------------------------------ jog
    def jog_loop(self):
        period = 1.0 / float(self.args.jog_rate)
        nxt = time.monotonic()
        while not rospy.is_shutdown() and not self.link.dead:
            msg = None
            reason = None
            with self.lock:
                if self.jog_enabled:
                    now = time.time()
                    if now - self.last_ping > 2.0:
                        reason = "the GUI backend stopped responding"
                    elif not self.hand_seq or now - self.hand_t > 0.5:
                        reason = "joint_states stopped arriving from the hand"
                    if reason:
                        self.jog_enabled = False
                    else:
                        step = self.jog_speed * period
                        for i in range(DOF):
                            d = self.jog_target[i] - self.jog_out[i]
                            if d > step:
                                d = step
                            elif d < -step:
                                d = -step
                            self.jog_out[i] += d
                        msg = JointState()
                        msg.name = JOINT_NAMES
                        msg.position = list(self.jog_out)
            if reason:
                self.link.send({"t": "event", "kind": "jog_disabled", "reason": reason})
            if msg is not None:
                msg.header.stamp = rospy.Time.now()
                self.pub_cmd.publish(msg)
            nxt += period
            delay = nxt - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            else:
                nxt = time.monotonic()

    def jog_enable(self, speed=None):
        with self.lock:
            now = time.time()
            if not self.hand_seq or now - self.hand_t > 0.5 or self.hand_pos is None or len(self.hand_pos) < DOF:
                return False, "no fresh joint_states from the hand - is the controller running?"
            if speed is not None:
                self.jog_speed = min(3.0, max(0.05, float(speed)))
            # Start exactly where the hand is: enabling never moves a joint.
            self.jog_out = [float(v) for v in self.hand_pos[:DOF]]
            self.jog_target = list(self.jog_out)
            self.jog_enabled = True
            self.last_ping = now
        return True, "jog enabled (holding the current pose)"

    def jog_disable(self):
        with self.lock:
            self.jog_enabled = False
        return True, "jog disabled"

    def jog_set_target(self, q, speed=None):
        if not isinstance(q, list) or len(q) != DOF:
            return False, "target must have exactly 16 values"
        try:
            vals = [float(v) for v in q]
        except (TypeError, ValueError):
            return False, "target must be numeric"
        if any(v != v or abs(v) > 10 for v in vals):
            return False, "target contains invalid numbers"
        with self.lock:
            if not self.jog_enabled:
                return False, "jog is not enabled"
            if speed is not None:
                self.jog_speed = min(3.0, max(0.05, float(speed)))
            self.jog_target = [min(LIMITS[i][1], max(LIMITS[i][0], vals[i])) for i in range(DOF)]
        return True, "ok"

    # ------------------------------------------------------------ commands
    def publish_lib(self, cmd, repeat=1, gap=0.05):
        n = self.pub_lib.get_num_connections()
        for k in range(repeat):
            self.pub_lib.publish(String(data=cmd))
            if k + 1 < repeat:
                time.sleep(gap)
        return n

    def handle(self, m):
        op = m.get("op")
        rid = m.get("id")
        ok, text = True, "ok"
        if op == "ping":
            with self.lock:
                self.last_ping = time.time()
            return
        elif op == "lib":
            cmd = str(m.get("cmd", ""))
            if cmd != "save":
                self.jog_disable()        # a grasp command must not be overridden by the jog stream
            n = self.publish_lib(cmd)
            ok = n > 0
            text = ("sent '%s'" % cmd) if ok else "nobody is listening on lib_cmd - the hand controller is not running"
        elif op == "hold":
            # "save" stores the current angles as PD target, "pdControl" holds them.
            self.jog_disable()
            n = self.publish_lib("save")
            time.sleep(0.08)
            self.publish_lib("pdControl")
            ok = n > 0
            text = "holding the current pose (save + pdControl)" if ok else "the hand controller is not running"
        elif op == "estop":
            self.jog_disable()
            n = self.publish_lib("off", repeat=10, gap=0.05)
            ok = n > 0
            text = "motors OFF sent" if ok else "motors OFF published, but no hand controller is listening"
        elif op == "envelop_torque":
            try:
                v = float(m.get("value"))
            except (TypeError, ValueError):
                v = None
            if v is None or not (0.0 <= v <= 20.0):
                ok, text = False, "envelop torque must be a number between 0 and 20"
            else:
                self.pub_env.publish(Float32(data=v))
                text = "envelop torque %.2f sent" % v
        elif op == "jog_enable":
            ok, text = self.jog_enable(m.get("speed"))
        elif op == "jog_disable":
            ok, text = self.jog_disable()
        elif op == "jog_target":
            ok, text = self.jog_set_target(m.get("q"), m.get("speed"))
        elif op == "jog_speed":
            with self.lock:
                self.jog_speed = min(3.0, max(0.05, float(m.get("speed", self.jog_speed))))
        else:
            ok, text = False, "unknown op %r" % op
        if rid is not None:
            self.link.send({"t": "ack", "id": rid, "ok": ok, "msg": text})

    def command_loop(self):
        for m in self.link.lines():
            try:
                self.handle(m)
            except Exception as e:  # noqa - never let one bad command kill the hub
                if m.get("id") is not None:
                    self.link.send({"t": "ack", "id": m.get("id"), "ok": False, "msg": "hub error: %s" % e})
        rospy.signal_shutdown("backend connection closed")

    # ------------------------------------------------------------ graph
    def graph_loop(self):
        master = rosgraph.Master("/uskin_gui_hub")
        fails = 0
        try:
            first_pid = master.getPid()
        except Exception:
            first_pid = None
        while not rospy.is_shutdown() and not self.link.dead:
            try:
                pubs, subs, srvs = master.getSystemState()
                pid = master.getPid()
                fails = 0
            except Exception:
                fails += 1
                if fails >= 3:
                    self.link.send({"t": "event", "kind": "master_lost"})
                    rospy.signal_shutdown("ROS master lost")
                    return
                time.sleep(1.0)
                continue
            if first_pid is not None and pid != first_pid:
                self.link.send({"t": "event", "kind": "master_restarted"})
                rospy.signal_shutdown("ROS master restarted")
                return
            nodes = set()
            for _, lst in pubs + subs + srvs:
                nodes.update(lst)
            self.link.send({"t": "graph", "nodes": sorted(nodes),
                            "pubs": {t: sorted(n) for t, n in pubs}, "subs": {t: sorted(n) for t, n in subs}})
            for _ in range(20):
                if rospy.is_shutdown() or self.link.dead:
                    return
                time.sleep(0.1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--socket", required=True)
    ap.add_argument("--prefix", default="allegroHand_0")
    ap.add_argument("--sensors", default="thumb=thumb_tip,index=index_tip,middle=middle_tip,ring=ring_tip")
    ap.add_argument("--rate", type=float, default=100.0)
    ap.add_argument("--jog-rate", type=float, default=100.0)
    ap.add_argument("--jog-speed", type=float, default=0.8)
    args = ap.parse_args(rospy.myargv()[1:])
    rospy.init_node("uskin_gui_hub", anonymous=False)
    hub = Hub(args)
    for fn in (hub.telemetry_loop, hub.jog_loop, hub.command_loop, hub.graph_loop):
        threading.Thread(target=fn, daemon=True).start()
    rospy.loginfo("uskin_gui_hub ready (prefix %s, sensors %s)", hub.prefix, ",".join(hub.sensors))
    rospy.spin()
    return 3 if hub.link.dead else 0


if __name__ == "__main__":
    sys.exit(main())
