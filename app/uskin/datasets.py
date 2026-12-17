"""Read-only access to recorded datasets for the Data page.

Understands the layout  <root>/<dataset>/episode<N>/timestep<K>.pkl
(+ episode_video.mp4) whoever wrote it: the terminal collectors or the GUI
recorder.  Pickles are opened with a restricted unpickler that only accepts
plain Python containers and numpy arrays - a data file can never run code.
"""
import collections
import io
import json
import os
import pickle
import re
import shutil
import threading

import numpy as np

from .util import human_size, stamp

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None

EP_RE = re.compile(r"^episode(\d+)$")
TS_RE = re.compile(r"^timestep(\d+)\.pkl$")

_SAFE_GLOBALS = {
    ("numpy.core.multiarray", "_reconstruct"), ("numpy.core.multiarray", "scalar"),
    ("numpy._core.multiarray", "_reconstruct"), ("numpy._core.multiarray", "scalar"),
    ("numpy", "ndarray"), ("numpy", "dtype"), ("numpy.core.numeric", "_frombuffer"),
    ("numpy._core.numeric", "_frombuffer"), ("numpy", "float64"), ("numpy", "float32"), ("numpy", "int64"),
    ("numpy", "int32"), ("numpy", "uint16"), ("numpy", "bool_"),
    ("collections", "OrderedDict"), ("builtins", "set"), ("builtins", "frozenset"), ("builtins", "complex"),
    ("builtins", "slice"), ("builtins", "range"), ("builtins", "bytearray"),
}


class SafeUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        if (module, name) in _SAFE_GLOBALS:
            return super().find_class(module, name)
        raise pickle.UnpicklingError("blocked: %s.%s is not a plain data type" % (module, name))


def safe_load(path):
    with open(path, "rb") as f:
        return SafeUnpickler(f).load()


def flatten(d, prefix=""):
    """Old recordings may contain nested dicts: flatten them like the terminal collectors do."""
    out = {}
    for k, v in d.items():
        key = "%s_%s" % (prefix, k) if prefix else str(k)
        if isinstance(v, dict):
            out.update(flatten(v, key))
        else:
            out[key] = v
    return out


def _natural(s):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", s)]


VIDEO_FILES = {1: "episode_video.mp4", 2: "episode_video2.mp4"}      # first and second camera


def describe(v):
    """Short type description of one value of a timestep dict."""
    if v is None:
        return {"type": "None"}
    if isinstance(v, np.ndarray):
        return {"type": "ndarray", "dtype": str(v.dtype), "shape": list(v.shape)}
    if isinstance(v, (bool, np.bool_)):
        return {"type": "bool", "value": bool(v)}
    if isinstance(v, (int, np.integer)):
        return {"type": "int", "value": int(v)}
    if isinstance(v, (float, np.floating)):
        return {"type": "float", "value": float(v)}
    if isinstance(v, str):
        return {"type": "str", "value": v[:120]}
    if isinstance(v, (list, tuple)):
        return {"type": type(v).__name__, "len": len(v)}
    return {"type": type(v).__name__}


class Datasets:
    def __init__(self, cfg):
        self.cfg = cfg
        self._lock = threading.RLock()
        self._cache = collections.OrderedDict()      # (path, mtime) -> loaded episode
        self._caps = collections.OrderedDict()       # video path -> [capture, lock, frames, fps]
        self._list_cache = {}

    # ------------------------------------------------------------ roots
    def roots(self):
        out = []
        for i, (label, path, writable) in enumerate(self.cfg.data_roots()):
            out.append({"id": i, "label": label, "path": path, "writable": bool(writable),
                        "exists": os.path.isdir(path)})
        return out

    def _root(self, root_id):
        roots = self.cfg.data_roots()
        try:
            label, path, writable = roots[int(root_id)]
        except (IndexError, ValueError, TypeError):
            raise ValueError("unknown data folder")
        return os.path.realpath(path), bool(writable)

    def _resolve(self, root_id, dataset, episode=None):
        root, writable = self._root(root_id)
        dataset = str(dataset or "").strip("/")
        if not dataset or dataset.startswith(".") or "\\" in dataset:
            raise ValueError("invalid dataset name")
        p = os.path.realpath(os.path.join(root, dataset))
        if not (p == root or p.startswith(root + os.sep)) or p == root:
            raise ValueError("dataset is outside the data folder")
        if episode is not None:
            if not EP_RE.match(str(episode)):
                raise ValueError("invalid episode name")
            p = os.path.join(p, str(episode))
        return p, writable

    # ------------------------------------------------------------ listing
    def list(self, root_id):
        """Datasets (folders that contain episode<N> folders) below a root, up to 4 levels deep.

        Level by level: the datasets near the top are found first, also in a very wide folder.
        """
        root, writable = self._root(root_id)
        out = []
        level, seen = [(root, "")], 0
        for depth in range(5):                        # 0 = the root itself; datasets sit 1 ... 4 levels below it
            below = []
            for cur, rel in level:
                seen += 1
                if seen > 5000:                       # a very wide folder: stop looking, stay responsive
                    break
                dirs, links = [], set()
                try:
                    with os.scandir(cur) as it:
                        for e in it:
                            if e.name.startswith(".") or e.name == "_simulation" or not e.is_dir():
                                continue
                            dirs.append(e.name)
                            if e.is_symlink():
                                links.add(e.name)
                except OSError:
                    continue
                dirs.sort()
                eps = [d for d in dirs if EP_RE.match(d)]
                if eps and rel:
                    try:
                        mtime = max(os.path.getmtime(os.path.join(cur, e)) for e in eps)
                    except OSError:
                        mtime = None
                    out.append({"name": rel, "episodes": len(eps), "mtime": mtime})
                if depth < 4:
                    below.extend((os.path.join(cur, d), rel + "/" + d if rel else d)
                                 for d in dirs if d not in links and not EP_RE.match(d))
            if seen > 5000:
                break
            level = below
        if str(root_id) == "0":                       # the folder being recorded into is always in the list
            cur = str(self.cfg.get("recorder", "dataset") or "").strip("/")
            if cur and all(d["name"] != cur for d in out):
                try:
                    eps = [n for n in os.listdir(os.path.join(root, cur))
                           if EP_RE.match(n) and os.path.isdir(os.path.join(root, cur, n))]
                    if eps:
                        out.append({"name": cur, "episodes": len(eps),
                                    "mtime": max(os.path.getmtime(os.path.join(root, cur, e)) for e in eps)})
                except OSError:
                    pass
        out.sort(key=lambda d: _natural(d["name"]))
        return out

    def episodes(self, root_id, dataset):
        d, writable = self._resolve(root_id, dataset)
        out = []
        try:
            names = os.listdir(d)
        except OSError:
            raise ValueError("dataset not found")
        for n in names:
            m = EP_RE.match(n)
            p = os.path.join(d, n)
            if not m or not os.path.isdir(p):
                continue
            try:
                files = os.listdir(p)
            except OSError:
                files = []
            ts = [int(TS_RE.match(f).group(1)) for f in files if TS_RE.match(f)]
            meta = None
            if "meta.json" in files:
                try:
                    with open(os.path.join(p, "meta.json")) as fh:
                        mj = json.load(fh)
                    meta = {k: mj.get(k) for k in ("mode", "result", "ctrl_freq", "duration_s", "created",
                                                   "simulation", "manus_missing_timesteps")}
                except (OSError, ValueError):
                    meta = None
            video = os.path.join(p, "episode_video.mp4")
            contiguous = bool(ts) and sorted(ts) == list(range(len(ts)))
            out.append({
                "name": n, "index": int(m.group(1)), "timesteps": len(ts), "contiguous": contiguous,
                "video": os.path.isfile(video),
                "video_size": human_size(os.path.getsize(video)) if os.path.isfile(video) else None,
                "mtime": os.path.getmtime(p), "meta": meta,
            })
        out.sort(key=lambda e: e["index"])
        return {"dataset": dataset, "path": d, "writable": writable, "episodes": out}

    # ------------------------------------------------------------ loading
    def _load(self, ep_dir):
        try:
            mtime = os.path.getmtime(ep_dir)
        except OSError:
            raise ValueError("episode not found")
        key = (ep_dir, mtime)
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
        files = {}
        for f in os.listdir(ep_dir):
            m = TS_RE.match(f)
            if m:
                files[int(m.group(1))] = os.path.join(ep_dir, f)
        if not files:
            raise ValueError("this episode has no timestep files")
        order = sorted(files)
        steps, errors = [], []
        for k in order:
            try:
                d = safe_load(files[k])
                if not isinstance(d, dict):
                    raise ValueError("not a dict")
                steps.append(flatten(d))
            except Exception as e:  # noqa - report, keep going
                errors.append("timestep%d.pkl: %s" % (k, e))
                steps.append(None)
        meta = None
        try:
            with open(os.path.join(ep_dir, "meta.json")) as fh:
                meta = json.load(fh)
        except (OSError, ValueError):
            pass
        ep = {"dir": ep_dir, "order": order, "steps": steps, "errors": errors, "meta": meta}
        with self._lock:
            self._cache[key] = ep
            while len(self._cache) > 4:
                self._cache.popitem(last=False)
        return ep

    def load(self, root_id, dataset, episode):
        """Everything the Data page plots, as plain lists."""
        ep_dir, _ = self._resolve(root_id, dataset, episode)
        ep = self._load(ep_dir)
        steps = ep["steps"]
        T = len(steps)
        first = next((s for s in steps if s is not None), {})
        keys = []
        for k in first:
            d = describe(first[k])
            d["key"] = k
            keys.append(d)
        all_keys = set()
        for s in steps:
            if s is not None:
                all_keys.update(s.keys())

        def series(name, width):
            rows, missing = [], 0
            for s in steps:
                v = None if s is None else s.get(name)
                if v is None:
                    rows.append(None)
                    missing += 1
                    continue
                a = np.asarray(v, dtype=float).reshape(-1)
                if a.size != width:
                    rows.append(None)
                    missing += 1
                    continue
                rows.append([None if not np.isfinite(x) else round(float(x), 5) for x in a])
            return rows, missing

        hand = {}
        for short, name in (("pos", "hand_jnt_pos"), ("vel", "hand_jnt_vel"), ("trq", "hand_jnt_trq"),
                            ("cmd", "hand_jnt_cmd_pos")):
            if name in all_keys:
                rows, missing = series(name, 16)
                hand[short] = rows
                hand[short + "_missing"] = missing
        tactile = {}
        for name in sorted(k for k in all_keys if k.startswith("tactile_")):
            rows, missing, n = [], 0, 0
            for s in steps:
                v = None if s is None else s.get(name)
                if v is None:
                    rows.append(None)
                    missing += 1
                    continue
                a = np.asarray(v)
                if a.ndim != 2 or a.shape[1] != 3:
                    rows.append(None)
                    missing += 1
                    continue
                n = max(n, a.shape[0])
                rows.append(a.astype(np.int64).tolist())
            tactile[name[len("tactile_"):]] = {"key": name, "taxels": n, "missing": missing, "data": rows}
        manus = None
        if "manus_jnt_pos" in all_keys or "manus_received" in all_keys:
            names = None
            for s in steps:
                if s is not None and s.get("manus_jnt_names"):
                    names = [str(x) for x in s["manus_jnt_names"]]
                    break
            width = len(names) if names else 20
            rows, missing = series("manus_jnt_pos", width)
            received = [bool(s.get("manus_received")) if s is not None else False for s in steps]
            manus = {"names": names or [], "pos": rows, "received": received,
                     "received_count": int(sum(received)),
                     "side": next((s.get("manus_side") for s in steps if s is not None and s.get("manus_side")), "")}
        stamps = [(float(s["timestamp"]) if (s is not None and isinstance(s.get("timestamp"), (int, float, np.floating)))
                   else None) for s in steps]
        source = next((s.get("hand_jnt_cmd_pos_source") for s in steps
                       if s is not None and s.get("hand_jnt_cmd_pos_source")), None)
        video = self.video_info(ep_dir)
        video2 = self.video_info(ep_dir, cam=2)
        report = self.validate_loaded(ep, video, video2)
        freq = None
        if ep["meta"] and ep["meta"].get("ctrl_freq"):
            freq = float(ep["meta"]["ctrl_freq"])
        elif sum(1 for x in stamps if x is not None) > 2:
            ts = [x for x in stamps if x is not None]
            dt = float(np.median(np.diff(ts)))
            freq = round(1.0 / dt, 2) if dt > 0 else None
        return {"dataset": dataset, "episode": episode, "path": ep_dir, "timesteps": T, "order": ep["order"],
                "keys": keys, "hand": hand, "tactile": tactile, "manus": manus, "timestamps": stamps,
                "cmd_source": source, "video": video, "video2": video2, "meta": ep["meta"], "report": report, "freq": freq,
                "errors": ep["errors"][:20]}

    # ------------------------------------------------------------ validation
    def validate_loaded(self, ep, video, video2=None):
        """Does this episode look like a training episode? -> list of checks."""
        steps, order = ep["steps"], ep["order"]
        T = len(steps)
        checks = []

        def add(ok, text, level="error"):
            checks.append({"ok": bool(ok), "level": "ok" if ok else level, "text": text})

        add(not ep["errors"], "all timestep files can be read" if not ep["errors"]
            else "%d timestep files could not be read (%s)" % (len(ep["errors"]), ep["errors"][0]))
        add(order == list(range(T)), "timestep0 ... timestep%d without gaps" % (T - 1) if order == list(range(T))
            else "timestep numbering has gaps or does not start at 0")
        good = [s for s in steps if s is not None]
        if not good:
            return checks
        for name in ("hand_jnt_pos", "hand_jnt_vel", "hand_jnt_trq", "hand_jnt_cmd_pos"):
            bad = 0
            for s in good:
                v = s.get(name)
                if not isinstance(v, np.ndarray) or v.shape != (16,) or not np.all(np.isfinite(v.astype(float))):
                    bad += 1
            add(bad == 0, "%s: float array (16,) in every timestep" % name if bad == 0
                else "%s: missing or wrong shape in %d of %d timesteps" % (name, bad, len(good)))
        tkeys = sorted(set(k for s in good for k in s if k.startswith("tactile_")))
        add(bool(tkeys), "tactile keys: %s" % ", ".join(tkeys) if tkeys else "no tactile_* keys at all")
        for name in tkeys:
            none = sum(1 for s in good if s.get(name) is None)
            shapes = set(tuple(np.asarray(s[name]).shape) for s in good if s.get(name) is not None)
            if none == len(good):
                add(False, "%s: no data in the whole episode" % name)
            elif none:
                add(False, "%s: no data in %d of %d timesteps" % (name, none, len(good)), "warn")
            elif len(shapes) != 1 or len(next(iter(shapes))) != 2 or next(iter(shapes))[1] != 3:
                add(False, "%s: inconsistent shapes %s" % (name, sorted(shapes)))
            else:
                add(True, "%s: %s in every timestep" % (name, "x".join(str(x) for x in next(iter(shapes)))))
        if any("manus_received" in s for s in good):
            rec = sum(1 for s in good if s.get("manus_received"))
            add(rec == len(good), "Manus glove data in every timestep" if rec == len(good)
                else "Manus glove data in only %d of %d timesteps (manus_received is False elsewhere)" % (rec, len(good)),
                "warn")
        cmd = [np.asarray(s["hand_jnt_cmd_pos"], dtype=float) for s in good
               if isinstance(s.get("hand_jnt_cmd_pos"), np.ndarray) and s["hand_jnt_cmd_pos"].shape == (16,)]
        if len(cmd) > 5:
            spread = float(np.max(np.ptp(np.stack(cmd), axis=0)))
            add(spread > 1e-6, "hand_jnt_cmd_pos changes over the episode (it is a real command)" if spread > 1e-6
                else "hand_jnt_cmd_pos is identical in every timestep - it holds no real command "
                     "(see docs/08_KNOWN_ISSUES.md)", "warn")
        if video["exists"]:
            add(video["frames"] > 0, "episode_video.mp4: %d frames, %.0f fps, %dx%d" % (
                video["frames"], video["fps"], video["width"], video["height"]) if video["frames"] > 0
                else "episode_video.mp4 exists but cannot be decoded", "warn")
        else:
            add(False, "no episode_video.mp4 (video is optional for training)", "info")
        if video2 and video2["exists"]:
            add(video2["frames"] > 0, "episode_video2.mp4: %d frames, %.0f fps, %dx%d" % (
                video2["frames"], video2["fps"], video2["width"], video2["height"]) if video2["frames"] > 0
                else "episode_video2.mp4 exists but cannot be decoded", "warn")
        return checks

    def validate_dataset(self, root_id, dataset):
        """Quick whole-dataset report without loading every pickle."""
        info = self.episodes(root_id, dataset)
        eps = info["episodes"]
        counts = collections.Counter(e["timesteps"] for e in eps)
        issues = []
        idx = [e["index"] for e in eps]
        if idx != list(range(len(idx))):
            issues.append("episode numbers are not 0 ... %d without gaps (training code does not need "
                          "contiguous numbers, this is only a hint)" % (len(idx) - 1))
        for e in eps:
            if e["timesteps"] == 0:
                issues.append("%s has no timestep files" % e["name"])
            elif not e["contiguous"]:
                issues.append("%s: timestep numbering has gaps" % e["name"])
        return {"dataset": dataset, "episodes": len(eps), "timestep_counts": sorted(counts.items()),
                "total_timesteps": sum(e["timesteps"] for e in eps),
                "with_video": sum(1 for e in eps if e["video"]), "issues": issues[:50]}

    # ------------------------------------------------------------ video
    def video_info(self, ep_dir, cam=1):
        path = os.path.join(ep_dir, VIDEO_FILES[cam])
        info = {"exists": os.path.isfile(path), "frames": 0, "fps": 0.0, "width": 0, "height": 0}
        if not info["exists"] or cv2 is None:
            return info
        ent = self._cap(path)
        if ent is not None:
            info.update(frames=ent[2], fps=ent[3], width=ent[4], height=ent[5])
        return info

    def _cap(self, path):
        with self._lock:
            ent = self._caps.get(path)
            if ent is not None:
                try:
                    if os.path.getmtime(path) == ent[6]:
                        self._caps.move_to_end(path)
                        return ent
                except OSError:
                    pass
                ent[0].release()
                del self._caps[path]
            cap = cv2.VideoCapture(path)
            if not cap.isOpened():
                return None
            n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            ent = [cap, threading.Lock(), n, fps, w, h, os.path.getmtime(path), -1]
            self._caps[path] = ent
            while len(self._caps) > 6:
                _, old = self._caps.popitem(last=False)
                old[0].release()
            return ent

    def frame(self, root_id, dataset, episode, index, max_width=640, cam=1):
        """JPEG bytes of one video frame (None if there is no video)."""
        if cv2 is None:
            return None
        ep_dir, _ = self._resolve(root_id, dataset, episode)
        path = os.path.join(ep_dir, VIDEO_FILES[cam])
        if not os.path.isfile(path):
            return None
        ent = self._cap(path)
        if ent is None or ent[2] <= 0:
            return None
        i = min(max(0, int(index)), ent[2] - 1)
        with ent[1]:
            cap = ent[0]
            if ent[7] + 1 != i:
                cap.set(cv2.CAP_PROP_POS_FRAMES, i)
            ok, img = cap.read()
            ent[7] = i if ok else -1
        if not ok or img is None:
            return None
        if img.shape[1] > max_width:
            h = int(img.shape[0] * max_width / float(img.shape[1]))
            img = cv2.resize(img, (max_width, h))
        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
        return buf.tobytes() if ok else None

    def release_videos(self):
        with self._lock:
            for ent in self._caps.values():
                ent[0].release()
            self._caps.clear()

    # ------------------------------------------------------------ inspect
    def timestep(self, root_id, dataset, episode, k):
        """Full content of one timestep (like data_inspect.py)."""
        ep_dir, _ = self._resolve(root_id, dataset, episode)
        ep = self._load(ep_dir)
        try:
            pos = ep["order"].index(int(k))
        except ValueError:
            raise ValueError("timestep not found")
        s = ep["steps"][pos]
        if s is None:
            raise ValueError("this timestep file could not be read")
        out = []
        for key in s:
            d = describe(s[key])
            d["key"] = key
            v = s[key]
            if isinstance(v, np.ndarray):
                buf = io.StringIO()
                with np.printoptions(precision=4, suppress=True, linewidth=110, threshold=400):
                    buf.write(repr(v))
                d["repr"] = buf.getvalue()[:6000]
            elif isinstance(v, (list, tuple)):
                d["repr"] = repr(v)[:2000]
            out.append(d)
        return {"file": "timestep%d.pkl" % int(k), "keys": out}

    # ------------------------------------------------------------ delete
    def trash_episode(self, root_id, dataset, episode):
        ep_dir, writable = self._resolve(root_id, dataset, episode)
        if not writable:
            return False, "this data folder is read-only in the GUI (it is listed under extra_data_roots)"
        if not os.path.isdir(ep_dir):
            return False, "episode not found"
        self.release_videos()
        trash = os.path.join(os.path.dirname(ep_dir), ".trash")
        try:
            os.makedirs(trash, exist_ok=True)
            dst = os.path.join(trash, "%s_%s" % (os.path.basename(ep_dir), stamp()))
            shutil.move(ep_dir, dst)
        except OSError as e:
            return False, "could not move the episode: %s" % e
        with self._lock:
            for key in [k for k in self._cache if k[0] == ep_dir]:
                del self._cache[key]
        return True, "moved to %s" % dst
