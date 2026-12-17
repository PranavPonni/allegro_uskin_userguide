#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ROS 2 (Foxy) side of the GUI.

One rclpy node (``uskin_gui_manus_hub``) that
  * listens to /manus_glove_0 ... /manus_glove_3 (manus_ros2_msgs/ManusGlove,
    BEST_EFFORT like manusallegro.py) and forwards the ergonomics angles
  * can send a short test vibration (ManusVibrationCommand)
  * reports the ROS 2 graph (nodes, and who publishes the hand command topic)

It talks to the GUI backend through a Unix domain socket with one JSON object
per line.  It never commands the hand.
"""
import argparse
import collections
import json
import queue
import socket
import sys
import threading
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy

from manus_ros2_msgs.msg import ManusGlove, ManusVibrationCommand

N_GLOVES = 4


class RateMeter:
    def __init__(self, window=1.0):
        self.times = collections.deque(maxlen=2000)
        self.window = window

    def tick(self, t):
        self.times.append(t)

    def hz(self, now):
        ts = self.times
        while ts and now - ts[0] > self.window:
            ts.popleft()
        n = len(ts)
        if n < 2:
            return 0.0
        span = ts[-1] - ts[0]
        return (n - 1) / span if span > 0 else 0.0


class Link:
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
                if line:
                    try:
                        yield json.loads(line.decode("utf-8"))
                    except ValueError:
                        continue
        except OSError:
            pass
        self.dead = True


class ManusHub(Node):
    def __init__(self, args):
        super().__init__("uskin_gui_manus_hub")
        self.args = args
        self.link = Link(args.socket, "manus_hub")
        self.cmd_topic = args.cmd_topic
        self.gloves = {}
        self.cmds = queue.Queue()
        self.vib = None        # (glove index, intensities, until)
        self.vib_pubs = {}
        qos = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.VOLATILE,
                         history=HistoryPolicy.KEEP_LAST, depth=10)
        self.subs = []
        for i in range(N_GLOVES):
            self.subs.append(self.create_subscription(
                ManusGlove, "/manus_glove_%d" % i, lambda msg, i=i: self.on_glove(i, msg), qos))
        self.create_timer(1.0 / float(args.rate), self.tick)
        self.create_timer(2.0, self.graph)
        threading.Thread(target=self.command_loop, daemon=True).start()

    def on_glove(self, idx, msg):
        now = time.time()
        g = self.gloves.get(idx)
        if g is None:
            g = self.gloves[idx] = {"meter": RateMeter(), "seq": 0, "sent": 0}
        g["meter"].tick(now)
        g["seq"] += 1
        g["t"] = now
        g["glove_id"] = int(msg.glove_id)
        g["side"] = msg.side
        g["erg"] = {e.type: float(e.value) for e in msg.ergonomics}
        g["erg_count"] = int(msg.ergonomics_count)
        g["raw_node_count"] = int(msg.raw_node_count)

    def tick(self):
        now = time.time()
        # commands from the backend (handled on the executor thread)
        while True:
            try:
                m = self.cmds.get_nowait()
            except queue.Empty:
                break
            self.on_command(m)
        if self.vib is not None:
            idx, vals, until = self.vib
            pub = self.vib_pub(idx)
            msg = ManusVibrationCommand()
            if now < until:
                msg.intensities = [float(v) for v in vals]
            else:
                msg.intensities = [0.0] * 5
                self.vib = None
            pub.publish(msg)
        out = {}
        for idx, g in self.gloves.items():
            d = {"seq": g["seq"], "age": now - g["t"], "hz": round(g["meter"].hz(now), 1),
                 "glove_id": g["glove_id"], "side": g["side"], "erg_count": g["erg_count"],
                 "raw_node_count": g["raw_node_count"]}
            if g["seq"] != g["sent"]:
                d["erg"] = g["erg"]
                g["sent"] = g["seq"]
            out[str(idx)] = d
        if not self.link.send({"t": "manus", "now": now, "gloves": out}):
            raise SystemExit(3)

    def vib_pub(self, idx):
        if idx not in self.vib_pubs:
            self.vib_pubs[idx] = self.create_publisher(ManusVibrationCommand, "/manus_glove_%d/vibration_cmd" % idx, 10)
        return self.vib_pubs[idx]

    def graph(self):
        try:
            nodes = sorted(set(n for n in self.get_node_names()))
            topics = sorted(t for t, _ in self.get_topic_names_and_types())
            info = {
                "t": "graph2", "nodes": nodes, "topics": topics,
                "cmd_publishers": self.count_publishers(self.cmd_topic),
                "cmd_subscribers": self.count_subscribers(self.cmd_topic),
                "glove_publishers": {str(i): self.count_publishers("/manus_glove_%d" % i) for i in range(N_GLOVES)},
            }
            self.link.send(info)
        except Exception as e:  # noqa
            self.link.send({"t": "graph2", "error": str(e)})

    def on_command(self, m):
        op = m.get("op")
        ok, text = True, "ok"
        if op == "vibrate":
            try:
                idx = int(m.get("glove", 0))
                vals = [min(1.0, max(0.0, float(v))) for v in (m.get("intensities") or [0.5] * 5)][:5]
                vals += [0.0] * (5 - len(vals))
                dur = min(3.0, max(0.05, float(m.get("duration", 0.4))))
                self.vib_pub(idx)
                self.vib = (idx, vals, time.time() + dur)
                text = "vibration sent to glove %d" % idx
            except (TypeError, ValueError) as e:
                ok, text = False, "bad vibration request: %s" % e
        elif op == "ping":
            return
        else:
            ok, text = False, "unknown op %r" % op
        if m.get("id") is not None:
            self.link.send({"t": "ack", "id": m.get("id"), "ok": ok, "msg": text})

    def command_loop(self):
        for m in self.link.lines():
            self.cmds.put(m)
        # backend went away: end spin() (Foxy has no try_shutdown)
        try:
            if rclpy.ok():
                rclpy.shutdown()
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--socket", required=True)
    ap.add_argument("--cmd-topic", default="/allegroHand_0/joint_cmd")
    ap.add_argument("--rate", type=float, default=50.0)
    args, _ = ap.parse_known_args()
    rclpy.init()
    node = ManusHub(args)
    code = 0
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, SystemExit):
        code = 3 if node.link.dead else 0
    except Exception:
        code = 3 if node.link.dead else 1
    finally:
        try:
            node.destroy_node()
        except Exception:
            pass
        try:
            if rclpy.ok():
                rclpy.shutdown()
        except Exception:
            pass
    return code


if __name__ == "__main__":
    sys.exit(main())
