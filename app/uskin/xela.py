"""XELA uSkin sensor configuration ("calibration") workflow.

What the lab does in a terminal (manual PDF + daily practice):

    sudo ip link set up can0 type can bitrate 1000000 ; sudo ip link set up can0
    ./xela_conf                 # scans the CAN bus (~13 s) and prints the sensor
    y <Enter>                   # -> the tool REWRITES the .ini file in /etc/xela
    (edit the file: model = uSCu, channel = canN, keep it as <finger>.ini)

The file being rewritten is the proof that the sensor was really detected.
This module runs the very same tool, lets the operator answer its question
from the GUI, verifies that the file was rewritten, applies the two manual
corrections, and keeps a backup of every previous file.
"""
import os
import re
import shutil
import threading
import time

from .config import FINGERS
from .sysinfo import parse_ini
from .util import atomic_write, stamp, tilde

PROMPT_RE = re.compile(r"(?i)\bsave:\s*$|to save the configuration")
EXIT_PROMPT_RE = re.compile(r"(?i)press .{0,40}enter.{0,40}to exit")
FOUND_RE = re.compile(r"(?i)we found\s+(\d+)\s+sensor")
NONE_RE = re.compile(r"(?i)no sensors? (recognised|recognized|found|detected)")
ID_RE = re.compile(r"\bID:\s*(\d+)")
MODEL_RE = re.compile(r"\bModel:\s*([A-Za-z0-9_]+)")
SIZE_RE = re.compile(r"\bSize:\s*(\d+)\s*x\s*(\d+)")
UNSAVED_RE = re.compile(r"(?i)couldn'?t save the config")
# what xela_conf 1.7.7 prints when it cannot open the channel (interface down, or in use)
CANFAIL_RE = re.compile(r"(?i)unable to use can bus")


def apply_corrections(text, channel, model):
    """Set [CAN] channel and every [sensor] model. Returns (new_text, changes)."""
    out, changes = [], []
    section = ""
    for raw in text.splitlines():
        line = raw.strip()
        m = re.match(r"^\[(.+?)\]$", line)
        if m:
            section = m.group(1).strip().lower()
            out.append(raw)
            continue
        if "=" in line:
            key, val = [x.strip() for x in line.split("=", 1)]
            if section == "can" and key == "channel" and channel and val != channel:
                changes.append({"section": "[CAN]", "key": "channel", "old": val, "new": channel})
                out.append("channel = %s" % channel)
                continue
            if section.startswith("sensor") and key == "model" and model and val != model:
                changes.append({"section": "[sensor]", "key": "model", "old": val, "new": model})
                out.append("model = %s" % model)
                continue
        out.append(raw)
    return "\n".join(out) + "\n", changes


class XelaConfigurator:
    def __init__(self, cfg, procman, units, on_change=None, on_files=None):
        self.cfg = cfg
        self.pm = procman
        self.units = units
        self.on_change = on_change or (lambda: None)
        self.on_files = on_files or (lambda: None)     # a sensor file was (possibly) written: read the files again now
        self._lock = threading.RLock()
        self.job = None
        self.history = []

    # --------------------------------------------------------------- paths
    def backup_dir(self):
        if self.cfg.sim:
            return os.path.join(self.cfg.sim_dir, "xela_backups")
        return self.cfg.xela_backup_dir

    def reference_path(self, finger):
        return os.path.join(self.cfg.root, "config", "xela_reference", "%s.ini" % finger)

    def ensure_sim_files(self):
        """Simulation starts with a working set of configs (copies of the lab's
        reference files with simulated channels)."""
        if not self.cfg.sim:
            return
        for i, f in enumerate(FINGERS):
            path = self.cfg.sensor(f)["config"]
            if os.path.exists(path):
                continue
            try:
                with open(self.reference_path(f), "r") as fh:
                    text = fh.read()
            except OSError:
                text = ("[CAN]\nbustype = socketcan\nchannel = can%d\n[viz]\nmax_offset = 100\nmax_size = 100\n"
                        "grid = on\norigins = off\narrows = off\ntransparency = off\n[debug]\nsens_print = full\n"
                        "[sensor]\nnum_brd = 1\nctr_ver = 3\nctrl_id = 0\nmodel = uSCu\nchannel = 0\n" % i)
            text, _ = apply_corrections(text, "sim%d" % i, self.cfg.get("tactile", "expected_model", default="uSCu"))
            atomic_write(path, text)

    def backups(self, finger):
        d = self.backup_dir()
        out = []
        try:
            names = sorted(os.listdir(d), reverse=True)
        except OSError:
            names = []
        for n in names:
            if n.startswith(finger + "_") and n.endswith(".ini"):
                p = os.path.join(d, n)
                info = parse_ini(p)
                out.append({"name": n, "mtime": info["mtime"], "channel": info["can"].get("channel"),
                            "sensors": info["sensors"]})
        return out[:30]

    def _backup(self, finger, path):
        if not os.path.exists(path):
            return None
        d = self.backup_dir()
        os.makedirs(d, exist_ok=True)
        dst = os.path.join(d, "%s_%s.ini" % (finger, stamp()))
        k = 1
        while os.path.exists(dst):
            dst = os.path.join(d, "%s_%s_%d.ini" % (finger, stamp(), k))
            k += 1
        shutil.copy2(path, dst)
        return dst

    # --------------------------------------------------------------- status
    def status(self):
        with self._lock:
            j = dict(self.job) if self.job else None
        if j:
            j.pop("_before_ns", None)
        return {"job": j, "history": self.history[-12:]}

    def busy(self):
        with self._lock:
            return bool(self.job and self.job["phase"] in ("scanning", "prompt", "saving"))

    # --------------------------------------------------------------- start
    def start(self, finger, scan_channel=None, store_channel=None, dry_run=False, can_state=None):
        if finger not in FINGERS:
            return False, "unknown finger"
        s = self.cfg.sensor(finger)
        scan_channel = str(scan_channel or s["channel"])
        store_channel = str(store_channel or s["channel"])
        if not re.match(r"^(can|sim|vcan|slcan)\d+$", scan_channel) or not re.match(r"^(can|sim|vcan|slcan)\d+$", store_channel):
            return False, "invalid CAN channel name"
        with self._lock:
            if self.busy():
                return False, "a sensor configuration is already running"
            if self.pm.is_active("xela_conf"):
                return False, "the previous xela_conf run is still closing"
        if self.pm.is_active("tactile_" + finger):
            return False, ("Stop the tactile publisher of the %s finger first: xela_conf and xela_server "
                           "cannot use the same CAN channel at the same time." % finger)
        for f in FINGERS:
            if f != finger and self.pm.is_active("tactile_" + f) and self.cfg.sensor(f)["channel"] == scan_channel:
                return False, "Channel %s is in use by the %s tactile publisher - stop it first." % (scan_channel, f)
        if can_state is not None:
            st = next((c for c in can_state if c["name"] == scan_channel), None)
            if st is None:
                return False, "CAN interface %s does not exist - is the sensor's USB adapter plugged in?" % scan_channel
            if not st["up"]:
                return False, "CAN interface %s is DOWN - bring the CAN bus up first (step 'CAN bus')." % scan_channel
        target = s["config"]
        if dry_run:
            out_file = os.path.join(self.pm.log_dir, "detect_%s_%s.ini" % (scan_channel, stamp()))
        else:
            out_file = target
            d = os.path.dirname(target)
            if not os.path.isdir(d):
                if self.cfg.sim:
                    os.makedirs(d, exist_ok=True)
                else:
                    return False, "%s does not exist (the XELA software creates it with 777 permissions)" % d
            if not os.access(d, os.W_OK) or (os.path.exists(target) and not os.access(target, os.W_OK)):
                return False, "%s is not writable by this user" % target
        before = parse_ini(out_file)
        try:
            before_ns = os.stat(out_file).st_mtime_ns
        except OSError:
            before_ns = None
        backup = None if dry_run else self._backup(finger, target)
        unit = self.units.xela_conf(scan_channel, out_file, finger)
        job = {
            "finger": finger, "scan_channel": scan_channel, "store_channel": store_channel, "dry_run": bool(dry_run),
            "file": out_file, "target": target, "backup": backup, "phase": "scanning", "started": time.time(),
            "ended": None, "answer": None, "found": None, "detected": {}, "result": None, "message": "",
            "before": {"exists": before["exists"], "mtime": before["mtime"], "can": before["can"],
                       "sensors": before["sensors"], "text": before["text"]},
            "after": None, "tool_text": None, "corrections": [], "rewritten": False, "can_failed": False,
            "command": unit.terminal, "_before_ns": before_ns, "log_from": self.pm.get("xela_conf").log_seq,
            "expected_model": self.cfg.get("tactile", "expected_model", default="uSCu"),
        }
        with self._lock:
            self.job = job
        ok, msg = self.pm.start(unit)
        if not ok:
            with self._lock:
                job["phase"] = "done"
                job["result"] = "error"
                job["message"] = msg
                job["ended"] = time.time()
            return False, msg
        threading.Thread(target=self._watch, args=(job,), name="xela-conf-watch", daemon=True).start()
        self.on_change()
        return True, "xela_conf started on %s - the scan takes about %d seconds" % (scan_channel, 5 if self.cfg.sim else 13)

    # --------------------------------------------------------------- answer
    def answer(self, text):
        with self._lock:
            j = self.job
            if not j or j["phase"] not in ("scanning", "prompt"):
                return False, "xela_conf is not waiting for an answer"
            ans = str(text).strip().lower()
            if j["dry_run"] and ans in ("y", "yes"):
                return False, "this run is detect-only - nothing is written"
        ok, msg = self.pm.send_input("xela_conf", str(text).strip() + "\n")
        if ok:
            with self._lock:
                j["answer"] = ans
                j["phase"] = "saving"
            self.on_change()
        return ok, msg

    def cancel(self):
        with self._lock:
            j = self.job
            if not j or j["phase"] == "done":
                return True, "nothing to cancel"
            j["answer"] = j["answer"] or "cancelled"
        self.pm.stop("xela_conf")
        return True, "stopping xela_conf"

    # --------------------------------------------------------------- watch
    def _watch(self, job):
        seen = job["log_from"]
        text_all = []
        exit_sent = False
        deadline = time.time() + 240.0
        while True:
            rows = self.pm.tail("xela_conf", after=seen, limit=2000)
            for r in rows:
                seen = r["i"]
                if r["l"] in ("cmd", "note"):
                    continue
                line = r["s"]
                text_all.append(line)
                m = FOUND_RE.search(line)
                if m:
                    job["found"] = int(m.group(1))
                if NONE_RE.search(line) and job["found"] is None:
                    job["found"] = 0
                m = ID_RE.search(line)
                if m:
                    job["detected"]["ctrl_id"] = m.group(1)
                m = MODEL_RE.search(line)
                if m:
                    job["detected"]["model"] = m.group(1)
                m = SIZE_RE.search(line)
                if m:
                    job["detected"]["size"] = "%sx%s" % (m.group(1), m.group(2))
                if UNSAVED_RE.search(line):
                    job["message"] = line
                if CANFAIL_RE.search(line):
                    job["can_failed"] = True
                    job["message"] = ("xela_conf could not use the CAN channel %s (it says 'Unable to use CAN bus'). "
                                      "The interface is down or does not exist, or another program is using it - "
                                      "the file was left unchanged." % job["scan_channel"])
                if PROMPT_RE.search(line) and job["phase"] == "scanning":
                    if job["dry_run"]:
                        self.pm.send_input("xela_conf", "n\n")
                        job["answer"] = "n (detect only)"
                        job["phase"] = "saving"
                    else:
                        job["phase"] = "prompt"
                    self.on_change()
                if EXIT_PROMPT_RE.search(line) and not exit_sent:
                    exit_sent = True
                    self.pm.send_input("xela_conf", "\n")
            if rows:
                self.on_change()
            if not self.pm.is_active("xela_conf"):
                # collect the last lines that arrived together with the exit
                for r in self.pm.tail("xela_conf", after=seen, limit=2000):
                    seen = r["i"]
                    if r["l"] not in ("cmd", "note"):
                        text_all.append(r["s"])
                        m = FOUND_RE.search(r["s"])
                        if m:
                            job["found"] = int(m.group(1))
                break
            if time.time() > deadline:
                self.pm.log("xela_conf", "[GUI] no result after 4 minutes - stopping xela_conf", "err")
                self.pm.stop("xela_conf", wait=True)
                job["message"] = "xela_conf did not finish within 4 minutes"
                break
            time.sleep(0.1)
        self._finish(job)

    def _finish(self, job):
        path = job["file"]
        after = parse_ini(path)
        try:
            after_ns = os.stat(path).st_mtime_ns
        except OSError:
            after_ns = None
        rewritten = bool(after["exists"] and (after_ns != job["_before_ns"] or after["text"] != job["before"]["text"]))
        job["rewritten"] = rewritten
        job["tool_text"] = after["text"] if rewritten else None
        exp_model = job["expected_model"]
        if job["dry_run"]:
            if job["found"]:
                job["result"] = "detected"
                job["message"] = "Sensor detected on %s (ctrl_id %s). Nothing was written (detect only)." % (
                    job["scan_channel"], job["detected"].get("ctrl_id", "?"))
            else:
                job["result"] = "not_found"
                job["message"] = job["message"] or ("No sensor answered on %s. Check the sensor cable, its power "
                                                    "and that the CAN interface is up." % job["scan_channel"])
            try:
                if os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass
        elif rewritten and after["sensors"] and not after["error"]:
            new_text, changes = apply_corrections(after["text"], job["store_channel"], exp_model)
            if changes:
                try:
                    atomic_write(path, new_text)
                except OSError as e:
                    job["message"] = "The file was rewritten by xela_conf but the corrections failed: %s" % e
            job["corrections"] = changes
            final = parse_ini(path)
            job["after"] = {"exists": final["exists"], "mtime": final["mtime"], "can": final["can"],
                            "sensors": final["sensors"], "text": final["text"]}
            ids_new = [x.get("ctrl_id") for x in final["sensors"]]
            ids_old = [x.get("ctrl_id") for x in job["before"]["sensors"]]
            job["ctrl_id_changed"] = bool(job["before"]["exists"] and ids_old and ids_old != ids_new)
            job["result"] = "ok"
            job["message"] = ("xela_conf detected the sensor and rewrote %s (ctrl_id %s). The sensor is alive."
                              % (tilde(path), ", ".join(str(i) for i in ids_new)))
        elif rewritten:
            # the tool produced something unusable: put the previous file back
            restored = False
            if job["backup"] and os.path.exists(job["backup"]):
                try:
                    shutil.copy2(job["backup"], path)
                    restored = True
                except OSError:
                    pass
            job["result"] = "error"
            job["message"] = "xela_conf wrote an invalid file%s." % (" - the previous file was restored" if restored else "")
            job["after"] = None
        else:
            if job.get("can_failed"):
                job["result"] = "error"
            elif job["found"] == 0:
                job["result"] = "not_found"
                job["message"] = ("No sensor was detected on %s, so the file was NOT rewritten. Check the sensor "
                                  "cable, its power and that the CAN interface is up, then try again."
                                  % job["scan_channel"])
            elif job["answer"] in ("n", "no"):
                job["result"] = "declined"
                job["message"] = "You answered no - the file was left unchanged."
            elif job["answer"] == "cancelled":
                job["result"] = "cancelled"
                job["message"] = "Cancelled - the file was left unchanged."
            else:
                job["result"] = "error"
                job["message"] = job["message"] or ("xela_conf ended without rewriting the file. Read its output "
                                                    "below; the sensor was not confirmed.")
            # an untouched file needs no backup copy
            if job["backup"] and os.path.exists(job["backup"]):
                try:
                    os.remove(job["backup"])
                    job["backup"] = None
                except OSError:
                    pass
        self.on_files()        # before "done" is shown, so that the pages already have the final file
        job["ended"] = time.time()
        job["phase"] = "done"
        job.pop("_before_ns", None)
        self.history.append({k: job.get(k) for k in ("finger", "scan_channel", "result", "message", "ended",
                                                      "dry_run", "rewritten")})
        self.on_change()

    # --------------------------------------------------------------- restore
    def restore(self, finger, name):
        if finger not in FINGERS:
            return False, "unknown finger"
        if self.pm.is_active("tactile_" + finger):
            return False, "Stop the tactile publisher of the %s finger first." % finger
        if name == "reference":
            src = self.reference_path(finger)
        else:
            if not re.match(r"^[A-Za-z0-9_.-]+\.ini$", name) or not name.startswith(finger + "_"):
                return False, "invalid backup name"
            src = os.path.join(self.backup_dir(), name)
        if not os.path.isfile(src):
            return False, "backup not found"
        target = self.cfg.sensor(finger)["config"]
        try:
            self._backup(finger, target)
            with open(src, "r") as f:
                text = f.read()
            if self.cfg.sim:
                text, _ = apply_corrections(text, self.cfg.sensor(finger)["channel"], None)
            atomic_write(target, text)
        except OSError as e:
            return False, "could not restore: %s" % e
        self.on_files()
        self.on_change()
        return True, "%s restored from %s" % (target, name)

    def fix(self, finger):
        """Apply only the two manual corrections (channel / model) to the current file."""
        if finger not in FINGERS:
            return False, "unknown finger"
        if self.pm.is_active("tactile_" + finger):
            return False, "Stop the tactile publisher of the %s finger first." % finger
        s = self.cfg.sensor(finger)
        info = parse_ini(s["config"])
        if not info["exists"]:
            return False, "%s does not exist - run the sensor configuration first" % s["config"]
        text, changes = apply_corrections(info["text"], s["channel"], self.cfg.get("tactile", "expected_model", default="uSCu"))
        if not changes:
            return True, "nothing to correct"
        try:
            self._backup(finger, s["config"])
            atomic_write(s["config"], text)
        except OSError as e:
            return False, "could not write: %s" % e
        self.on_files()
        self.on_change()
        return True, "corrected: " + ", ".join("%s %s -> %s" % (c["key"], c["old"], c["new"]) for c in changes)
