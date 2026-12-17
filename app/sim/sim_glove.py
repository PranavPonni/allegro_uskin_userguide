#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Simulated Manus glove publisher (SIMULATION ONLY - no dongle, no MANUS Core).

Stands in for ``ros2 run manus_ros2 manus_data_publisher``: publishes
manus_ros2_msgs/ManusGlove on /manus_glove_0 with the same 20 ergonomics
entries (names and units as produced by ManusDataPublisher.cpp, degrees) and
listens to /manus_glove_0/vibration_cmd.

The virtual fingers either play an animation or follow the sliders of the GUI
(<state-dir>/glove_ctl.json).
"""
import argparse
import json
import math
import os
import sys
import time

import rclpy
from rclpy.node import Node

from manus_ros2_msgs.msg import ManusErgonomics, ManusGlove, ManusVibrationCommand

FINGERS = ("Thumb", "Index", "Middle", "Ring", "Pinky")
# The numbers below are NOT measurements of a real glove. They are chosen so that the teleoperation's mapping
# (terminal/script/manusallegro.py: offsets of +20 deg / +36 deg on the middle / ring spread, gains per joint)
# turns the practice glove into natural poses of the hand that stay inside its joint limits:
# a flat practice hand gives (almost) zero sideways angles, a slightly spread one opens the fingers a little.
SPREAD_REST = {"Index": 0.0, "Middle": -20.0, "Ring": -36.0, "Pinky": 0.0}     # reading of a flat hand, degrees
SPREAD_OPEN = {"Index": 6.0, "Middle": 0.0, "Ring": -5.0, "Pinky": -12.0}      # added when the fingers are spread


def ergonomics_from_curl(curl, spread=1.0):
    """curl: 5 values 0..1 (thumb..pinky) -> {type: degrees}"""
    ct = curl[0]
    erg = {
        "ThumbMCPSpread": 10.0 + 30.0 * ct,
        "ThumbMCPStretch": 10.0 + 35.0 * ct,
        "ThumbPIPStretch": 35.0 * ct,
        "ThumbDIPStretch": 5.0 + 50.0 * ct,
    }
    for name, c in zip(FINGERS[1:], curl[1:]):
        erg[name + "Spread"] = SPREAD_REST[name] + SPREAD_OPEN[name] * spread * (1.0 - c)
        erg[name + "MCPStretch"] = 70.0 * c
        erg[name + "PIPStretch"] = 80.0 * c
        erg[name + "DIPStretch"] = 60.0 * c
    return erg


# Same order as the ErgonomicsDataType enum is walked by the real publisher.
ERG_PUBLISH_ORDER = [
    "ThumbMCPSpread", "ThumbMCPStretch", "ThumbPIPStretch", "ThumbDIPStretch",
    "IndexSpread", "IndexMCPStretch", "IndexPIPStretch", "IndexDIPStretch",
    "MiddleSpread", "MiddleMCPStretch", "MiddlePIPStretch", "MiddleDIPStretch",
    "RingSpread", "RingMCPStretch", "RingPIPStretch", "RingDIPStretch",
    "PinkySpread", "PinkyMCPStretch", "PinkyPIPStretch", "PinkyDIPStretch",
]


class SimGlove(Node):
    def __init__(self, side, state_dir, rate):
        super().__init__("manus_data_publisher")
        self.side = side
        self.state_dir = state_dir
        self.pub = self.create_publisher(ManusGlove, "manus_glove_0", 10)
        self.sub = self.create_subscription(ManusVibrationCommand, "manus_glove_0/vibration_cmd", self.on_vib, 10)
        self.t0 = time.time()
        self.ctl = {"mode": "wave", "curl": [0.0] * 5, "spread": 1.0}
        self.curl = [0.0] * 5
        self._ctl_next = 0.0
        self._vib_logged = 0.0
        self.timer = self.create_timer(1.0 / rate, self.tick)
        print("MANUS devices: 1 dongle(s), 1 glove(s).   *** SIMULATED GLOVE (%s) ***" % side)
        sys.stdout.flush()

    def on_vib(self, msg):
        vals = [float(v) for v in msg.intensities]
        now = time.time()
        if max(vals) > 0.05 and now - self._vib_logged > 1.0:
            self._vib_logged = now
            self.get_logger().info("vibration_cmd [thumb,index,middle,ring,pinky] = %s"
                                   % [round(v, 2) for v in vals])

    def read_ctl(self, now):
        if now < self._ctl_next or not self.state_dir:
            return
        self._ctl_next = now + 0.1
        try:
            with open(os.path.join(self.state_dir, "glove_ctl.json")) as f:
                c = json.load(f)
            if isinstance(c, dict):
                self.ctl.update(c)
        except (OSError, ValueError):
            pass

    def target_curl(self, t):
        mode = self.ctl.get("mode", "wave")
        if mode == "manual":
            c = list(self.ctl.get("curl") or [0.0] * 5)[:5]
            return [min(1.0, max(0.0, float(v))) for v in c + [0.0] * (5 - len(c))]
        if mode == "open":
            return [0.0] * 5
        if mode == "fist":
            v = 0.5 - 0.5 * math.cos(t * 2 * math.pi / 5.0)
            return [0.8 * v, v, v, v, v]
        if mode == "pinch":
            v = 0.5 - 0.5 * math.cos(t * 2 * math.pi / 4.0)
            return [0.9 * v, 0.75 * v, 0.05, 0.05, 0.05]
        # wave: the fingers curl one after another
        out = []
        for i in range(5):
            ph = t * 2 * math.pi / 6.0 - i * 0.9
            out.append(max(0.0, math.sin(ph)) ** 2 * (0.75 if i == 0 else 0.95))
        return out

    def tick(self):
        now = time.time()
        self.read_ctl(now)
        tgt = self.target_curl(now - self.t0)
        for i in range(5):
            self.curl[i] += 0.2 * (tgt[i] - self.curl[i])
        erg = ergonomics_from_curl(self.curl, float(self.ctl.get("spread", 1.0)))
        msg = ManusGlove()
        msg.glove_id = 190000123
        msg.side = self.side
        msg.raw_node_count = 0
        msg.ergonomics_count = len(ERG_PUBLISH_ORDER)
        for name in ERG_PUBLISH_ORDER:
            e = ManusErgonomics()
            e.type = name
            e.value = float(erg[name] + 0.15 * math.sin(now * 7.0 + hash(name) % 7))
            msg.ergonomics.append(e)
        msg.raw_sensor_orientation.w = 1.0
        msg.raw_sensor_count = 0
        self.pub.publish(msg)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--side", default="Left")
    ap.add_argument("--state-dir", default="")
    ap.add_argument("--rate", type=float, default=60.0)
    args, _ = ap.parse_known_args()
    rclpy.init()
    node = SimGlove(args.side, args.state_dir, args.rate)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
