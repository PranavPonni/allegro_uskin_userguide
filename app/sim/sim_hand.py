#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Simulated Allegro Hand controller node (SIMULATION ONLY - no CAN, no motors).

Offers the same ROS interface as ``allegro_node_grasp`` from the
workspace so that every other program can be exercised without hardware:

  publishes   /allegroHand_<n>/joint_states   sensor_msgs/JointState  (~333 Hz)
              position / velocity / effort(desired torque), names joint_0.0 ...
  subscribes  /allegroHand_<n>/joint_cmd      sensor_msgs/JointState  -> joint PD
              /allegroHand_<n>/lib_cmd        std_msgs/String         -> grasp library
              /allegroHand_<n>/envelop_torque std_msgs/Float32

Command semantics follow allegro_node_grasp.cpp (home, ready, grasp_3, grasp_4,
pinch_it, pinch_mt, envelop, off, gravcomp, pdControl, save; the controller
starts with motors OFF).  The grasp poses are plausible approximations, not
the BHand library trajectories.
"""
import argparse
import json
import math
import os
import sys
import threading
import time

import rospy
from sensor_msgs.msg import JointState
from std_msgs.msg import Float32, String

DOF = 16
LIMITS = [
    (-0.47, 0.47), (-0.196, 1.61), (-0.174, 1.709), (-0.227, 1.618),
    (-0.47, 0.47), (-0.196, 1.61), (-0.174, 1.709), (-0.227, 1.618),
    (-0.47, 0.47), (-0.196, 1.61), (-0.174, 1.709), (-0.227, 1.618),
    (0.263, 1.396), (-0.105, 1.163), (-0.189, 1.644), (-0.162, 1.719),
]
D = math.pi / 180.0
HOME = [0, -10 * D, 45 * D, 45 * D, 0, -10 * D, 45 * D, 45 * D, 5 * D, -5 * D, 50 * D, 45 * D,
        60 * D, 25 * D, 15 * D, 45 * D]
POSES = {
    "home": HOME,
    "ready": [0.0, -0.05, 0.35, 0.35, 0.0, -0.05, 0.35, 0.35, 0.05, -0.05, 0.40, 0.35, 1.20, 0.40, 0.20, 0.30],
    "grasp_3": [0.05, 1.00, 0.90, 0.70, 0.0, 1.00, 0.90, 0.70] + HOME[8:12] + [1.30, 0.70, 0.60, 0.70],
    "grasp_4": [0.05, 1.00, 0.90, 0.70, 0.0, 1.00, 0.90, 0.70, -0.05, 1.00, 0.90, 0.70, 1.30, 0.70, 0.60, 0.70],
    "pinch_it": [0.10, 0.95, 0.85, 0.70] + HOME[4:12] + [1.35, 0.20, 0.75, 0.90],
    "pinch_mt": HOME[0:4] + [0.0, 0.95, 0.85, 0.70] + HOME[8:12] + [1.38, 0.55, 0.75, 0.90],
    "envelop": [0.0, 1.40, 1.30, 1.00, 0.0, 1.40, 1.30, 1.00, 0.0, 1.40, 1.30, 1.00, 1.39, 0.90, 0.90, 1.00],
}
LIMP = [0.0, 0.25, 0.55, 0.40, 0.0, 0.25, 0.55, 0.40, 0.0, 0.25, 0.55, 0.40, 0.75, 0.25, 0.35, 0.30]
MOTION_ID = {"home": 1, "ready": 2, "grasp_3": 5, "grasp_4": 6, "pinch_it": 7, "pinch_mt": 8, "envelop": 9,
             "off": 0, "gravcomp": 3}


class SimHand:
    def __init__(self, side, num, state_dir):
        self.side = side
        self.state_dir = state_dir
        self.lock = threading.Lock()
        self.q = list(LIMP)
        self.qd = [0.0] * DOF
        self.eff = [0.0] * DOF
        self.desired = [0.0] * DOF           # real node: desired_position starts at zero
        self.target = list(LIMP)
        self.mode = "off"                    # eMotionType_NONE at start
        self.envelop_torque = 1.0
        prefix = "allegroHand_%d" % num
        self.pub = rospy.Publisher("/%s/joint_states" % prefix, JointState, queue_size=3)
        rospy.Subscriber("/%s/joint_cmd" % prefix, JointState, self.on_joint_cmd, queue_size=3)
        rospy.Subscriber("/%s/lib_cmd" % prefix, String, self.on_lib_cmd, queue_size=1)
        rospy.Subscriber("/%s/envelop_torque" % prefix, Float32, self.on_envelop_torque, queue_size=1)
        self.names = ["joint_%d.0" % i for i in range(DOF)]
        rospy.logwarn("CTRL: %s Allegro Hand controller initialized.  *** SIMULATION ***" % side.capitalize())
        print("*************************************")
        print("         Grasp (BHand) Method        ")
        print("-------------------------------------")
        print("     SIMULATED HAND - no hardware    ")
        print("*************************************")
        sys.stdout.flush()

    # ---- callbacks (same decisions as allegro_node_grasp.cpp) -------------
    def on_lib_cmd(self, msg):
        cmd = msg.data
        rospy.loginfo("CTRL: Heard: [%s]", cmd)
        with self.lock:
            if cmd in MOTION_ID:
                self.mode = cmd
                if cmd in POSES:
                    self.target = list(POSES[cmd])
                rospy.loginfo("motion type = %d", MOTION_ID[cmd])
            elif cmd == "pdControl":
                self.mode = "pd"
                self.target = list(self.desired)
            elif cmd == "save":
                self.desired = list(self.q)
            else:
                rospy.logwarn("Unknown commanded grasp: %s.", cmd)

    def on_joint_cmd(self, msg):
        if len(msg.position) < DOF:
            rospy.logerr_throttle(1.0, "joint_cmd with %d positions ignored - the real controller needs exactly 16"
                                  % len(msg.position))
            return
        with self.lock:
            self.desired = [float(v) for v in msg.position[:DOF]]
            self.target = list(self.desired)
            self.mode = "pd"

    def on_envelop_torque(self, msg):
        rospy.loginfo("Setting envelop torque to %.3f.", msg.data)
        with self.lock:
            self.envelop_torque = float(msg.data)

    # ---- dynamics --------------------------------------------------------
    def step(self, dt):
        with self.lock:
            mode = self.mode
            target = list(self.target)
            for i in range(DOF):
                lo, hi = LIMITS[i]
                if mode == "off":
                    # no torque: fingers relax slowly towards a limp pose
                    acc = 6.0 * (LIMP[i] - self.q[i]) - 5.0 * self.qd[i]
                    eff = 0.0
                elif mode == "gravcomp":
                    acc = -12.0 * self.qd[i]
                    eff = 0.02 * math.sin(self.q[i])
                else:
                    err = target[i] - self.q[i]
                    acc = 400.0 * err - 40.0 * self.qd[i]
                    eff = max(-0.7, min(0.7, 1.6 * err - 0.05 * self.qd[i]))
                    if mode == "envelop":
                        eff = max(-0.7, min(0.7, eff * self.envelop_torque))
                self.qd[i] = max(-8.0, min(8.0, self.qd[i] + acc * dt))
                q = self.q[i] + self.qd[i] * dt
                if q < lo:
                    q, self.qd[i] = lo, 0.0
                elif q > hi:
                    q, self.qd[i] = hi, 0.0
                self.q[i] = q
                self.eff[i] = eff

    def publish(self):
        msg = JointState()
        msg.header.stamp = rospy.Time.now()
        msg.name = self.names
        with self.lock:
            msg.position = list(self.q)
            msg.velocity = list(self.qd)
            msg.effort = list(self.eff)
        self.pub.publish(msg)

    def write_state(self):
        if not self.state_dir:
            return
        with self.lock:
            payload = {"t": time.time(), "q": [round(v, 5) for v in self.q], "mode": self.mode}
        path = os.path.join(self.state_dir, "hand_state.json")
        tmp = path + ".tmp%d" % os.getpid()
        try:
            with open(tmp, "w") as f:
                json.dump(payload, f)
            os.replace(tmp, path)
        except OSError:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--side", default="left")
    ap.add_argument("--num", type=int, default=0)
    ap.add_argument("--state-dir", default="")
    ap.add_argument("--rate", type=float, default=333.0)
    args, _ = ap.parse_known_args(rospy.myargv()[1:])
    rospy.init_node("allegroHand_%s_%d" % (args.side, args.num))
    if args.state_dir:
        os.makedirs(args.state_dir, exist_ok=True)
    hand = SimHand(args.side, args.num, args.state_dir)
    rospy.loginfo("Start controller with polling = 1 (simulated, %.0f Hz)", args.rate)
    dt = 1.0 / args.rate
    rate = rospy.Rate(args.rate)
    k = 0
    while not rospy.is_shutdown():
        hand.step(dt)
        hand.publish()
        k += 1
        if k % max(1, int(args.rate / 20)) == 0:
            hand.write_state()
        try:
            rate.sleep()
        except rospy.ROSInterruptException:
            break


if __name__ == "__main__":
    main()
