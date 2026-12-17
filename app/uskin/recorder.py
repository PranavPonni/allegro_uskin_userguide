"""Episode recorder - writes exactly the dataset layout of the terminal collectors.

    <data root>/<dataset>/episode<N>/timestep<K>.pkl     K = 0 .. T-1
                                    /episode_video.mp4   mp4v 640x480 20 fps
                                    /episode_video2.mp4  the second camera (extra, only if it is on)
                                    /meta.json           (extra, ignored by the training code)

Every timestep pickle is one flat dict, the same keys the terminal collectors write:

    tactile_<finger>_tip   int64 (30, 3)   raw reading minus the resting offset, or None
    hand_jnt_pos / hand_jnt_vel / hand_jnt_trq / hand_jnt_cmd_pos    float64 (16,)
    manus_received, manus_glove_id, manus_side, manus_jnt_names, manus_jnt_pos,
    manus_ergonomics_<Type>..., manus_ergonomics_count               (mode "manus")
    hand_jnt_cmd_pos_source, hand_jnt_cmd_pos_external_age_s, timestamp
                                   (same extra keys as direct_teaching_datacollection.py)

Work flow = the key bindings of the terminal collectors:   s start   y keep   n discard.
Differences to manus_datacollection.py, on purpose:
  * hand_jnt_cmd_pos is the command that is really on /allegroHand_0/joint_cmd
    at that instant (the terminal Manus collector stores a constant there)
  * the video is written in real time (20 frames per second of wall clock)
"""
import glob
import json
import os
import pickle
import re
import shutil
import threading
import time

import numpy as np

from .config import FINGERS
from .sysinfo import camera_name
from .util import stamp

MANUS_ERG_ORDER = [
    "ThumbMCPSpread", "ThumbMCPStretch", "ThumbPIPStretch", "ThumbDIPStretch",
    "IndexSpread", "IndexMCPStretch", "IndexPIPStretch", "IndexDIPStretch",
    "MiddleSpread", "MiddleMCPStretch", "MiddlePIPStretch", "MiddleDIPStretch",
    "RingSpread", "RingMCPStretch", "RingPIPStretch", "RingDIPStretch",
    "PinkySpread", "PinkyMCPStretch", "PinkyPIPStretch", "PinkyDIPStretch",
]
DATASET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.+-]*(/[A-Za-z0-9][A-Za-z0-9_.+-]*){0,3}$")


def tactile_valid(raw):
    """Same rule as xela_py.TactileSubscriber.get_obs(): a reading where
    half or more of the values are <= 1 is a dead sensor."""
    if raw is None:
        return False
    arr = np.asarray(raw)
    if arr.ndim != 2 or arr.shape[1] != 3 or arr.size == 0:
        return False
    return int(np.sum(arr <= 1)) < arr.size / 2.0


def next_episode_index(dataset_dir):
    mx = -1
    for d in glob.glob(os.path.join(dataset_dir, "episode[0-9]*")):
        try:
            mx = max(mx, int(os.path.basename(d).replace("episode", "")))
        except ValueError:
            continue
    return mx + 1


class Recorder:
    def __init__(self, cfg, source, camera, on_change=None, camera2=None):
        """``source`` provides the live data:
              source.hand()          -> {"pos","vel","eff","age"} | None
              source.command()       -> {"pos","age"} | None
              source.tactile(finger) -> {"raw","age","n","model","seq"} | None
              source.manus()         -> {"glove_id","side","erg","erg_count","age"} | None
              source.context()       -> dict stored in meta.json
        """
        self.cfg = cfg
        self.src = source
        self.camera = camera
        self.camera2 = camera2
        self.on_change = on_change or (lambda: None)
        self._lock = threading.RLock()
        self.state = "idle"            # idle | armed | recording
        self.offsets = {}              # finger -> int64 (n,3) | None
        self.offset_time = None
        self.offset_spread = {}
        self.episode_dir = None
        self.episode_index = None
        self.timestep = 0
        self.session_episodes = []     # results of this session (newest last)
        self.last_message = ""
        self.last_result = None
        self._thread = None
        self._stop_reason = None
        self._t_start = 0.0
        self.overruns = 0
        self.warnings = []
        self.settings = {}
        self.reload_settings()

    # ------------------------------------------------------------ settings
    def reload_settings(self):
        r = self.cfg.get("recorder")
        self.settings = {
            "dataset": str(r.get("dataset") or "my_first_task"),
            "mode": str(r.get("mode") or "manus"),
            "max_timestep": int(r.get("max_timestep", 200)),
            "ctrl_freq": float(r.get("ctrl_freq", 10.0)),
            "camera_enabled": bool(r.get("camera_enabled", True)),
            "camera2_enabled": bool(r.get("camera2_enabled", True)),
            "command_timeout": float(r.get("command_timeout", 0.5)),
            "require_all_sensors": bool(r.get("require_all_sensors", True)),
        }

    def set_settings(self, patch):
        with self._lock:
            if self.state == "recording":
                return False, "cannot change the settings while an episode is being recorded"
            s = dict(self.settings)
            if "dataset" in patch:
                name = str(patch["dataset"]).strip().strip("/")
                if not DATASET_RE.match(name) or ".." in name:
                    return False, ("Dataset name: letters, digits, _ . + - and up to 3 sub-folders "
                                   "(for example tasks/newbolt)")
                s["dataset"] = name
            if "mode" in patch:
                if patch["mode"] not in ("manus", "jog", "direct"):
                    return False, "mode must be manus, jog or direct"
                s["mode"] = patch["mode"]
            if "max_timestep" in patch:
                v = int(patch["max_timestep"])
                if not 1 <= v <= 100000:
                    return False, "max timesteps must be between 1 and 100000"
                s["max_timestep"] = v
            if "ctrl_freq" in patch:
                v = float(patch["ctrl_freq"])
                if not 1.0 <= v <= 100.0:
                    return False, "the recording frequency must be between 1 and 100 Hz"
                s["ctrl_freq"] = v
            for k in ("camera_enabled", "camera2_enabled", "require_all_sensors"):
                if k in patch:
                    s[k] = bool(patch[k])
            if "command_timeout" in patch:
                s["command_timeout"] = min(5.0, max(0.05, float(patch["command_timeout"])))
            self.settings = s
        self.cfg.update({"recorder": {k: s[k] for k in ("dataset", "mode", "max_timestep", "ctrl_freq",
                                                         "camera_enabled", "camera2_enabled", "command_timeout",
                                                         "require_all_sensors")}})
        self.on_change()
        return True, "settings saved"

    def dataset_dir(self):
        return os.path.join(self.cfg.data_root(), self.settings["dataset"])

    # ------------------------------------------------------------ checks
    def preflight(self):
        """What is (not) ready for recording: [{"key","ok","level","text"}]."""
        s = self.settings
        out = []
        h = self.src.hand()
        ok = bool(h and h["age"] < 0.5 and len(h["pos"]) >= 16)
        out.append({"key": "hand", "ok": ok, "level": "error",
                    "text": "Hand joint states are arriving" if ok else "No joint states from the hand controller"})
        sensors = self.cfg.sensors()
        for f in FINGERS:
            if not sensors[f]["enable"]:
                out.append({"key": "tac_" + f, "ok": True, "level": "info", "text": "%s sensor disabled in the settings" % f})
                continue
            t = self.src.tactile(f)
            fresh = bool(t and t["age"] < 0.5)
            valid = fresh and tactile_valid(t["raw"]) and t["n"] == int(self.cfg.get("tactile", "expected_taxels", default=30))
            if valid:
                text = "%s sensor: %d taxels, data valid" % (f, t["n"])
            elif not fresh:
                text = "%s sensor: no data" % f
            elif t["n"] != int(self.cfg.get("tactile", "expected_taxels", default=30)):
                text = "%s sensor: %d taxels instead of %d (wrong model in the .ini?)" % (
                    f, t["n"], int(self.cfg.get("tactile", "expected_taxels", default=30)))
            else:
                text = "%s sensor: readings are all zero (sensor not answering)" % f
            out.append({"key": "tac_" + f, "ok": valid, "level": "error" if s["require_all_sensors"] else "warn",
                        "text": text})
        if s["mode"] == "manus":
            m = self.src.manus()
            ok = bool(m and m["age"] < 1.0)
            out.append({"key": "manus", "ok": ok, "level": "warn",
                        "text": "Manus glove angles are arriving" if ok else
                        "No Manus glove data - manus_received would be saved as False"})
        if s["mode"] in ("manus", "jog"):
            c = self.src.command()
            ok = bool(c and c["age"] < s["command_timeout"] and len(c["pos"]) >= 16)
            out.append({"key": "cmd", "ok": ok, "level": "error",
                        "text": "Joint commands are arriving on joint_cmd" if ok else (
                            "No fresh command on joint_cmd - start the Manus teleoperation first" if s["mode"] == "manus"
                            else "No fresh command on joint_cmd - enable the joint sliders (jog) first")})
        if s["camera_enabled"]:
            cs = self.camera.status()
            ok = bool(cs["opened"])
            out.append({"key": "camera", "ok": ok, "level": "warn",
                        "text": "Camera is open" if ok else "Camera is not open - the episode would have no video"})
            if s["camera2_enabled"] and self.camera2 is not None:
                ok = bool(self.camera2.status()["opened"])
                out.append({"key": "camera2", "ok": ok, "level": "warn",
                            "text": "Camera 2 is open" if ok else
                            "Camera 2 is not open - the episode would have no second video"})
        try:
            where = self.dataset_dir()
            while where != os.sep and not os.path.isdir(where):       # the folder is created with the first episode
                where = os.path.dirname(where)
            st = os.statvfs(where)
            free = st.f_bavail * st.f_frsize
        except OSError:
            free = 0
        out.append({"key": "disk", "ok": free > 2 * 1024 ** 3, "level": "error",
                    "text": "Disk space is sufficient" if free > 2 * 1024 ** 3 else "Less than 2 GB of free disk space"})
        return out

    def _blocking(self, checks):
        return [c["text"] for c in checks if not c["ok"] and c["level"] == "error"]

    # ------------------------------------------------------------ arm / tare
    def capture_offsets(self, seconds=0.5):
        """Average the resting readings: this is the tactile zero (terminal collectors: tactile_offset)."""
        acc = {f: [] for f in FINGERS}
        last = {f: -1 for f in FINGERS}
        end = time.time() + seconds
        while time.time() < end:
            for f in FINGERS:
                t = self.src.tactile(f)
                if t and t["age"] < 0.3 and t["seq"] != last[f] and tactile_valid(t["raw"]):
                    acc[f].append(np.asarray(t["raw"], dtype=np.int64))
                    last[f] = t["seq"]
            time.sleep(0.005)
        offsets, spread = {}, {}
        for f in FINGERS:
            if acc[f]:
                stack = np.stack(acc[f])
                offsets[f] = np.rint(stack.mean(axis=0)).astype(np.int64)
                spread[f] = {"samples": int(stack.shape[0]), "noise": round(float(stack.std(axis=0).mean()), 2)}
            else:
                offsets[f] = None
                spread[f] = {"samples": 0, "noise": None}
        with self._lock:
            self.offsets = offsets
            self.offset_spread = spread
            self.offset_time = time.time()
        return offsets

    def arm(self):
        with self._lock:
            if self.state == "recording":
                return False, "an episode is being recorded"
        checks = self.preflight()
        blocking = [c["text"] for c in checks if not c["ok"] and c["level"] == "error" and c["key"] != "cmd"]
        if blocking:
            return False, "Not ready: " + "; ".join(blocking)
        self.capture_offsets()
        missing = [f for f in FINGERS if self.cfg.sensors()[f]["enable"] and self.offsets.get(f) is None]
        with self._lock:
            self.state = "armed"
            self.last_message = "Armed. Tactile zero captured" + (
                " (no data from: %s)" % ", ".join(missing) if missing else " for all sensors") + \
                ". Press S to start an episode."
        self.on_change()
        return True, self.last_message

    def disarm(self):
        with self._lock:
            if self.state == "recording":
                return False, "finish the episode first (Y keep / N discard)"
            self.state = "idle"
            self.last_message = "Recorder disarmed."
        self.on_change()
        return True, "disarmed"

    def retare(self):
        with self._lock:
            if self.state == "recording":
                return False, "cannot re-zero during an episode"
        self.capture_offsets()
        self.on_change()
        return True, "tactile zero captured again"

    # ------------------------------------------------------------ episode
    def start_episode(self):
        with self._lock:
            if self.state == "recording":
                return False, "already recording"
            if self.state != "armed":
                return False, "arm the recorder first"
        blocking = self._blocking(self.preflight())
        if blocking:
            return False, "Cannot start: " + "; ".join(blocking)
        s = dict(self.settings)
        base = self.dataset_dir()
        try:
            os.makedirs(base, exist_ok=True)
            idx = next_episode_index(base)
            ep = os.path.join(base, "episode%d" % idx)
            os.makedirs(ep, exist_ok=False)
        except OSError as e:
            return False, "cannot create the episode folder: %s" % e
        video = False
        if s["camera_enabled"] and self.camera.status()["opened"]:
            video, _ = self.camera.start_recording(os.path.join(ep, "episode_video.mp4"))
        video2 = False
        if s["camera_enabled"] and s["camera2_enabled"] and self.camera2 is not None and self.camera2.status()["opened"]:
            video2, _ = self.camera2.start_recording(os.path.join(ep, "episode_video2.mp4"))
        with self._lock:
            self.episode_dir, self.episode_index = ep, idx
            self.timestep = 0
            self.overruns = 0
            self.warnings = []
            self._stop_reason = None
            self._t_start = time.time()
            self.state = "recording"
            self.last_message = "Recording episode%d ..." % idx
            self._thread = threading.Thread(target=self._loop, args=(ep, idx, s, video, video2), name="recorder", daemon=True)
            self._thread.start()
        self.on_change()
        return True, "episode%d started" % idx

    def finish(self, keep):
        """y (keep=True) / n (keep=False) while recording."""
        with self._lock:
            if self.state != "recording":
                return False, "no episode is being recorded"
            self._stop_reason = "success" if keep else "discard"
            t = self._thread
        if t:
            t.join(5.0)
        return True, "episode kept" if keep else "episode discarded"

    def _build_obs(self, s):
        """One timestep. Returns (flat dict, error text or None)."""
        now = time.time()
        obs = {}
        sensors = self.cfg.sensors()
        for f in FINGERS:
            key = "tactile_%s" % sensors[f]["ns"]
            t = self.src.tactile(f)
            if t is None or t["age"] > 0.5 or not tactile_valid(t["raw"]):
                obs[key] = None
                continue
            arr = np.asarray(t["raw"], dtype=np.int64)
            off = self.offsets.get(f)
            obs[key] = (arr - off) if (off is not None and off.shape == arr.shape) else arr
        h = self.src.hand()
        if h is None or h["age"] > 0.5 or len(h["pos"]) < 16:
            return None, "joint states from the hand stopped arriving"
        pos = np.asarray(h["pos"], dtype=float)
        obs["hand_jnt_pos"] = pos
        obs["hand_jnt_vel"] = np.asarray(h["vel"], dtype=float)
        obs["hand_jnt_trq"] = np.asarray(h["eff"], dtype=float)
        if s["mode"] == "direct":
            obs["hand_jnt_cmd_pos"] = pos.copy()
            obs["hand_jnt_cmd_pos_source"] = "direct_teaching_measured_pose"
            obs["hand_jnt_cmd_pos_external_age_s"] = None
        else:
            c = self.src.command()
            topic = "/%s/joint_cmd" % self.cfg.hand_topic_prefix()
            if c is None or len(c["pos"]) < 16:
                return None, "no command has been received on %s" % topic
            if c["age"] > s["command_timeout"]:
                return None, "the command on %s is stale (%.2f s old; limit %.2f s)" % (topic, c["age"], s["command_timeout"])
            obs["hand_jnt_cmd_pos"] = np.asarray(c["pos"][:16], dtype=float)
            obs["hand_jnt_cmd_pos_source"] = "external_topic:%s" % topic
            obs["hand_jnt_cmd_pos_external_age_s"] = float(c["age"])
        if s["mode"] == "manus":
            m = self.src.manus()
            if m is None or m["age"] > 1.0:
                obs["manus_received"] = False
                obs["manus_glove_id"] = None
                obs["manus_side"] = ""
                obs["manus_jnt_names"] = list(MANUS_ERG_ORDER)
                obs["manus_jnt_pos"] = None
                obs["manus_ergonomics_count"] = 0
            else:
                erg = {k: float(v) for k, v in m["erg"].items()}
                obs["manus_received"] = True
                obs["manus_glove_id"] = int(m["glove_id"])
                obs["manus_side"] = m["side"]
                obs["manus_jnt_names"] = list(MANUS_ERG_ORDER)
                obs["manus_jnt_pos"] = np.array([erg.get(n, 0.0) for n in MANUS_ERG_ORDER], dtype=float)
                for k, v in erg.items():
                    obs["manus_ergonomics_%s" % k] = v
                obs["manus_ergonomics_count"] = int(m["erg_count"])
        obs["timestamp"] = now
        return obs, None

    def live_obs(self):
        """The timestep that would be recorded right now, as plain JSON data.

        For a program that drives the hand from live data (a learned policy): it is built by the
        same code as a recorded timestep, so the tactile zero and every unit match the data sets.
        """
        obs, err = self._build_obs({"mode": "direct"})
        if obs is None:
            return {"ok": False, "msg": err}
        sensors = self.cfg.sensors()
        tactile = {}
        for f in FINGERS:
            v = obs["tactile_%s" % sensors[f]["ns"]]
            tactile[sensors[f]["ns"]] = None if v is None else np.asarray(v).tolist()
        c = self.src.command()
        with self._lock:
            zero = {sensors[f]["ns"]: self.offsets.get(f) is not None for f in FINGERS}
            zero_t, state = self.offset_time, self.state
        return {
            "ok": True, "t": obs["timestamp"],
            "pos": [float(v) for v in obs["hand_jnt_pos"][:16]],
            "vel": [float(v) for v in obs["hand_jnt_vel"][:16]],
            "trq": [float(v) for v in obs["hand_jnt_trq"][:16]],
            "tactile": tactile, "tactile_zero": zero, "tactile_zero_t": zero_t,
            "cmd": ({"pos": [float(v) for v in c["pos"][:16]], "age": float(c["age"])}
                    if c is not None and len(c["pos"]) >= 16 else None),
            "recorder": state,
        }

    def _video_meta(self, cam, name, frames):
        out = {"file": name, "frames": frames, "fps": cam.fps}
        if not cam.synthetic:          # /dev/videoN can change after a reboot: the name tells which camera it was
            out.update(device=cam.device, camera=camera_name(cam.device))
        return out

    def _loop(self, ep, idx, s, video, video2=False):
        period = 1.0 / s["ctrl_freq"]
        t0 = time.monotonic()
        nxt = t0 + period
        k = 0
        times = []
        result, error = None, None
        manus_missing = 0
        tactile_missing = {f: 0 for f in FINGERS}
        sensors = self.cfg.sensors()
        while True:
            # sleep until the next tick, but react quickly to y / n
            while True:
                reason = self._stop_reason
                if reason:
                    break
                d = nxt - time.monotonic()
                if d <= 0:
                    break
                time.sleep(min(d, 0.01))
            if reason:
                result = reason
                break
            obs, err = self._build_obs(s)
            if err:
                result, error = "failed", err
                break
            try:
                with open(os.path.join(ep, "timestep%d.pkl" % k), "wb") as f:
                    pickle.dump(obs, f)
            except OSError as e:
                result, error = "failed", "could not write timestep %d: %s" % (k, e)
                break
            times.append(time.monotonic())
            if s["mode"] == "manus" and not obs.get("manus_received"):
                manus_missing += 1
            for fgr in FINGERS:
                if sensors[fgr]["enable"] and obs.get("tactile_%s" % sensors[fgr]["ns"]) is None:
                    tactile_missing[fgr] += 1
            k += 1
            with self._lock:
                self.timestep = k
            if k % 5 == 0:
                self.on_change()
            if k >= s["max_timestep"]:
                result = "auto_success"        # terminal collectors: "MAX_TIMESTEP exceeded. Auto-success."
                break
            nxt += period
            if time.monotonic() - nxt > period:
                self.overruns += 1
                nxt = time.monotonic() + period
        frames = 0
        if video:
            frames, _ = self.camera.stop_recording()
        frames2 = 0
        if video2:
            frames2, _ = self.camera2.stop_recording()
        duration = (times[-1] - t0) if times else 0.0
        keep = result in ("success", "auto_success") and k > 0
        summary = {"index": idx, "dir": ep, "timesteps": k, "result": result, "error": error, "kept": keep,
                   "duration": round(duration, 3), "video_frames": frames, "video2_frames": frames2, "time": time.time(),
                   "dataset": s["dataset"], "manus_missing": manus_missing,
                   "tactile_missing": {f: n for f, n in tactile_missing.items() if n}}
        if keep:
            periods = np.diff(np.asarray(times)) if len(times) > 1 else np.zeros(0)
            meta = {
                "format": "episode: timestep<K>.pkl (flat dict) + episode_video.mp4",
                "written_by": "allegro_uskin_userguide GUI recorder",
                "created": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(self._t_start)),
                "result": result, "timesteps": k, "max_timestep": s["max_timestep"], "ctrl_freq": s["ctrl_freq"],
                "mode": s["mode"], "duration_s": round(duration, 3), "overruns": self.overruns,
                "period_mean_s": round(float(periods.mean()), 5) if periods.size else None,
                "period_max_s": round(float(periods.max()), 5) if periods.size else None,
                "video": self._video_meta(self.camera, "episode_video.mp4", frames) if video else None,
                "video2": self._video_meta(self.camera2, "episode_video2.mp4", frames2) if video2 else None,
                "tactile_offset": {sensors[f]["ns"]: (self.offsets[f].tolist() if self.offsets.get(f) is not None else None)
                                   for f in FINGERS},
                "tactile_offset_time": self.offset_time,
                "manus_missing_timesteps": manus_missing,
                "tactile_missing_timesteps": {f: n for f, n in tactile_missing.items() if n},
                "simulation": bool(self.cfg.sim),
                "context": self.src.context(),
            }
            try:
                with open(os.path.join(ep, "meta.json"), "w") as f:
                    json.dump(meta, f, indent=1)
            except OSError:
                pass
            if result == "auto_success":
                msg = "episode%d: MAX_TIMESTEP (%d) reached - kept automatically." % (idx, s["max_timestep"])
            else:
                msg = "episode%d kept (%d timesteps)." % (idx, k)
            if manus_missing:
                msg += " WARNING: %d timesteps without Manus data." % manus_missing
            if any(tactile_missing.values()):
                msg += " WARNING: tactile data missing (%s)." % ", ".join(
                    "%s x%d" % (f, n) for f, n in tactile_missing.items() if n)
        else:
            try:
                shutil.rmtree(ep)
            except OSError:
                pass
            if result == "discard":
                msg = "episode%d discarded (folder deleted)." % idx
            elif k == 0 and result in ("success", "auto_success"):
                msg = "episode%d had no timesteps - nothing kept." % idx
            else:
                msg = "episode%d FAILED and was deleted: %s" % (idx, error)
        with self._lock:
            self.session_episodes.append(summary)
            self.session_episodes = self.session_episodes[-200:]
            self.last_result = summary
            self.last_message = msg
            self.state = "armed"
            self.episode_dir = None
        self.on_change()

    # ------------------------------------------------------------ undo
    def trash_last(self):
        """Move the most recent kept episode of this session to <dataset>/.trash."""
        with self._lock:
            if self.state == "recording":
                return False, "finish the current episode first"
            kept = [e for e in self.session_episodes if e["kept"] and not e.get("trashed")]
            if not kept:
                return False, "no kept episode in this session"
            last = kept[-1]
        if not os.path.isdir(last["dir"]):
            last["trashed"] = True
            return False, "that episode folder no longer exists"
        trash = os.path.join(os.path.dirname(last["dir"]), ".trash")
        try:
            os.makedirs(trash, exist_ok=True)
            dst = os.path.join(trash, "%s_%s" % (os.path.basename(last["dir"]), stamp()))
            shutil.move(last["dir"], dst)
        except OSError as e:
            return False, "could not move the episode: %s" % e
        last["trashed"] = True
        with self._lock:
            self.last_message = "episode%d moved to %s" % (last["index"], dst)
        self.on_change()
        return True, self.last_message

    # ------------------------------------------------------------ status
    def status(self):
        with self._lock:
            s = dict(self.settings)
            base = self.dataset_dir()
            try:
                existing = len(glob.glob(os.path.join(base, "episode[0-9]*")))
                nxt = next_episode_index(base)
            except OSError:
                existing, nxt = 0, 0
            return {
                "state": self.state, "settings": s, "dataset_dir": base, "data_root": self.cfg.data_root(),
                "existing_episodes": existing,
                "next_index": nxt, "episode_index": self.episode_index if self.state == "recording" else None,
                "timestep": self.timestep if self.state == "recording" else 0,
                "elapsed": (time.time() - self._t_start) if self.state == "recording" else 0.0,
                "message": self.last_message, "last": self.last_result,
                "session": [{k: e.get(k) for k in ("index", "timesteps", "result", "kept", "duration", "error",
                                                   "trashed", "manus_missing", "dataset", "time")}
                            for e in self.session_episodes[-30:]],
                "offset_time": self.offset_time, "offset_info": self.offset_spread,
                "offsets_ok": {f: self.offsets.get(f) is not None for f in FINGERS},
                "overruns": self.overruns,
            }
