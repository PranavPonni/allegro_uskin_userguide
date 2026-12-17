#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Stand-in for the XELA ``xela_conf`` AppImage (SIMULATION ONLY).

Follows the same dialogue as xela_conf 1.7.7:

    Connecting to socketcan via can0
    Status: Running   Can take a while
    We found 1 sensor
    Sensor 1  Model: uSPa44 (XR2244)  ID: 0  Size: 4x4 ...
    If all sensor data is correct, please enter y and press Enter to save
    the configuration. Save: _

and - exactly like the real tool - writes the config file only after the
operator answers ``y``; the file it writes says ``model = uSPa44`` because the
auto-detection does not know the curved fingertip (uSCu).
"""
import argparse
import json
import os
import sys
import time

VERSION = "1.7.7_161703-sim"
# ctrl_id of the lab's four fingertips, by simulated channel
SIM_SENSORS = {"sim0": ("thumb", 0), "sim1": ("index", 11), "sim2": ("middle", 7), "sim3": ("ring", 11)}


def out(text="", end="\n"):
    sys.stdout.write(text + end)
    sys.stdout.flush()


def main():
    ap = argparse.ArgumentParser(prog="xela_conf", add_help=True)
    ap.add_argument("-f", "--file", default="/etc/xela/xServ.ini", help="Path to config file")
    ap.add_argument("-l", "--log", default="", help="Path to log file")
    ap.add_argument("-d", "--device", default="socketcan", help="Default device")
    ap.add_argument("-c", "--channel", default="can0", help="Default channel")
    ap.add_argument("--auto_accept", action="store_true")
    ap.add_argument("--auto_reject", action="store_true")
    ap.add_argument("--state-dir", default="")
    ap.add_argument("--scan-seconds", type=float, default=5.0)
    a = ap.parse_args()

    out("   XELA Sensor Configurator (autoDetect) | %s   *** SIMULATION ***" % VERSION)
    out("[SYSCHK]\tChecking system...")
    out("[SYSCHK]\tCheck Complete: Success")
    out("Connecting to %s via %s" % (a.device, a.channel))
    out("Status: Running\tCan take a while")
    end = time.time() + max(0.5, a.scan_seconds)
    while time.time() < end:
        time.sleep(0.25)

    finger, ctrl_id = SIM_SENSORS.get(a.channel, (None, None))
    fault = {}
    if a.state_dir:
        try:
            with open(os.path.join(a.state_dir, "fault.json")) as f:
                fault = json.load(f)
        except (OSError, ValueError):
            fault = {}
    if finger is not None and fault.get(finger) == "bus":
        # what the real tool prints when the interface is down or in use
        out("Unable to use CAN bus")
        out("Finished")
        return 0
    if finger is None or fault.get(finger):
        out("Caught IDs: [IDs][][/IDs]")
        out("We found 0 sensors")
        out("No sensors recognised, please check connections and power")
        out("Finished")
        return 0

    ids = [ctrl_id + 256 * k + 16 * j for j in range(5) for k in range(5)][:30]
    out("Caught IDs: [IDs]%s[/IDs]" % ids)
    out("We found 1 sensor")
    out("Sensor 1")
    out("\tModel: uSPa44 (XR2244)")
    out("\tID: %d" % ctrl_id)
    out("\tSize: 4x4")
    out("\tStarting SDA: 0")
    if a.auto_reject:
        answer = "n"
    elif a.auto_accept:
        answer = "y"
    else:
        out("If all sensor data is correct, please enter y and press Enter to save the configuration. Save: ", end="")
        try:
            answer = sys.stdin.readline().strip().lower()
        except KeyboardInterrupt:
            answer = ""
        out()
    if answer in ("y", "yes"):
        lines = [
            "[CAN]", "bustype = %s" % a.device, "channel = %s" % a.channel,
            "[viz]", "max_offset = 100", "max_size = 100", "grid = on", "origins = off", "arrows = off",
            "transparency = off", "[debug]", "sens_print = full",
            "[sensor]", "num_brd = 1", "ctr_ver = 3", "ctrl_id = %d" % ctrl_id, "model = uSPa44", "channel = 0",
        ]
        try:
            os.makedirs(os.path.dirname(os.path.abspath(a.file)), exist_ok=True)
            with open(a.file, "w") as f:
                f.write("\n".join(lines) + "\n")
            out("Final Config [[[%s]]]" % lines)
        except OSError as e:
            out("Couldn't save the config (%s). Please copy following to the %s file manually:" % (e, a.file))
            out("\n".join(lines))
    else:
        out("Configuration NOT saved.")
    out("Finished")
    return 0


if __name__ == "__main__":
    sys.exit(main())
