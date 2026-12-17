"""The Learn page: recordings -> data set -> trained policy -> the policy drives the hand.

Nothing is learned inside the GUI process. Every step is a ``hu`` command of the training environment
that lives beside the GUI (``~/hu_env/hu``, with its own Python), started as a supervised program like
everything else the GUI starts: its output is shown line by line, Stop is Ctrl-C, and it ends when the
GUI ends. The commands report progress, results and questions as lines ``@hu {json}``; those are read
here and not shown.

A policy reaches the hand only through the joint control of this GUI (``hu run`` reads /api/obs and
sends jog_target), so the joint limits, the speed limit and E-STOP hold for it as they do for the sliders.
"""
import json
import os
import re
import shlex
import shutil
import signal
import threading
import time

from .procman import Unit
from .util import clean_env, run, tilde

UNIT = "learn"
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
PLOT_RE = re.compile(r"^episode_\d{1,6}\.png$")
EVAL_RE = re.compile(r"^\d{1,9}$")
POLICIES = {"act": "ACT", "diffusion": "Diffusion Policy", "smolvla": "SmolVLA"}
_SAFE_SHOWN = re.compile(r"^~?[A-Za-z0-9@%+=:,./_-]+$")
# An evaluation prints the word "error" in every line ("mean error 0.21 deg"): only real failures are marked red.
_ERR_LINE = re.compile(r"Traceback \(most recent call last\)|^\s*[\w.]*(Error|Exception)\b:|\b(ERROR|FATAL|CRITICAL)\b|"
                       r"CUDA out of memory|Segmentation fault|^Killed\b")


def _int(v, lo, hi, what):
    if v is None or v == "":
        return None
    try:
        n = int(v)
        if float(v) != n:
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        raise ValueError("%s must be a whole number." % what)
    if not lo <= n <= hi:
        raise ValueError("%s must be between %d and %d." % (what, lo, hi))
    return n


def _num(v, lo, hi, what):
    if v is None or v == "":
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ValueError("%s must be a number." % what)
    if x != x or not lo <= x <= hi:
        raise ValueError("%s must be between %g and %g." % (what, lo, hi))
    return x


def _text(v, limit=200):
    """One line of printable text."""
    s = " ".join(str(v or "").split())
    return "".join(ch for ch in s if ch.isprintable())[:limit]


def _shown(arg):
    """An argument as a person would type it."""
    t = tilde(arg)
    return t if _SAFE_SHOWN.match(t) else shlex.quote(arg)


class Learn:
    def __init__(self, cfg, app):
        self.cfg = cfg
        self.app = app
        self.pm = app.pm
        self.root = os.path.dirname(os.path.realpath(cfg.root))     # ~/hu_env when the GUI lives in ~/allegro_uskin_userguide
        self.hu = os.path.join(self.root, "hu")
        self._lock = threading.RLock()
        self._cache = None
        self._cache_t = 0.0
        self._seq = 0
        self.rev = 0          # counts up whenever the lists may have changed (a job ended, something was deleted)
        self.job = None       # the running job, or the last one

    # ================================================================ what is there
    def available(self):
        return (os.path.isfile(self.hu) and os.access(self.hu, os.X_OK)
                and os.path.isfile(os.path.join(self.root, "env", "bin", "python")))

    def _missing(self):
        if not os.path.isfile(self.hu):
            return ("The learning tools are not installed beside this GUI (%s is missing). They belong to the "
                    "hu_env folder." % tilde(self.hu))
        return ("The training environment is not built yet. Build it once, in a terminal:  %s"
                % tilde(os.path.join(self.root, "learning", "setup_env.sh")))

    def overview(self, fresh=False):
        """Recorded folders, converted data sets and training runs (GET /api/learn)."""
        with self._lock:
            if self._cache is not None and not fresh and time.time() - self._cache_t < 3.0:
                return self._cache
        if not self.available():
            return {"ok": False, "msg": self._missing()}
        rc, out, err = run([self.hu, "api", "overview"], timeout=30.0, env=clean_env())
        data = None
        if rc == 0:
            try:
                data = json.loads(out)
            except ValueError:
                data = None
        if not isinstance(data, dict):
            tail = [x for x in (err or out or "").strip().splitlines() if x.strip()]
            return {"ok": False, "msg": "The learning tools did not answer: %s" % (tail[-1][:300] if tail else "no output")}
        data["ok"] = True
        with self._lock:
            self._cache, self._cache_t = data, time.time()
        return data

    def _lists(self):
        ov = self.overview(fresh=True)
        if not ov.get("ok"):
            raise ValueError(ov.get("msg") or "The learning tools are not available.")
        return ov

    @staticmethod
    def _find(items, name, what):
        for it in items:
            if it.get("name") == name:
                return it
        raise ValueError("Choose a %s." % what if not name else "There is no %s called '%s'." % (what, name))

    def status(self):
        """The part of the live state the Learn page (and the menu badge) needs."""
        info = self.pm.info(UNIT)
        with self._lock:
            job = dict(self.job) if self.job else None
        if job:
            job["active"] = bool(job["state"] == "running" and info and info["state"] in ("starting", "running", "stopping"))
            job["stopping"] = bool(job["active"] and info["state"] == "stopping")
            job["terminal"] = info["terminal"] if info else []
        return {"available": self.available(), "rev": self.rev, "root": tilde(self.root), "job": job,
                "missing": "" if self.available() else self._missing()}

    def driving(self):
        """True while a policy started here may be sending joint targets."""
        with self._lock:
            job = self.job
            return bool(job and job["state"] == "running" and job["kind"] == "run" and not job.get("dry")
                        and job.get("phase") in ("starting", "running") and self.pm.is_active(UNIT))

    # ================================================================ the running job
    def _unit(self, title, argv, desc):
        cmd = "exec %s %s" % (shlex.quote(self.hu), " ".join(shlex.quote(a) for a in argv))
        u = Unit(UNIT, title, cmd, clean_env({"HU_GUI": "1"}), cwd=self.root, group="learn", description=desc,
                 terminal=["cd %s" % tilde(self.root), "./hu " + " ".join(_shown(a) for a in argv)],
                 stop_signal=signal.SIGINT, stop_timeout=45.0, sim=False)
        u.line_hook = self._on_line
        u.err_regex = _ERR_LINE
        return u

    def _start(self, kind, title, argv, desc, **extra):
        if not self.available():
            return False, self._missing()
        with self._lock:
            if self.pm.is_active(UNIT):
                return False, "%s is still running - wait for it, or stop it first." % (
                    self.job["title"] if self.job else "Another job")
            self._seq += 1
            job = {"id": self._seq, "kind": kind, "title": title, "t0": time.time(), "t1": None, "state": "running",
                   "phase": "", "progress": None, "confirm": None, "running": None, "result": None, "error": "",
                   "message": "", "returncode": None, "run": None, "dataset": None, "policy": None, "dry": False,
                   "log_from": self.pm.get(UNIT).log_seq}
            job.update(extra)
            self.job = job
        ok, msg = self.pm.start(self._unit(title, argv, desc))
        if not ok:
            with self._lock:
                job.update(state="failed", t1=time.time(), message=msg)
            self.app.dirty()
            return False, msg
        self.app.dirty()
        return True, "%s: started." % title

    def _on_line(self, text):
        """Called for every output line of the job; True = the line was a report for the GUI (not shown)."""
        if not text.startswith("@hu "):
            return False
        try:
            ev = json.loads(text[4:])
        except ValueError:
            return True
        if not isinstance(ev, dict):
            return True
        with self._lock:
            job = self.job
            if job is None or job["state"] != "running":
                return True
            if isinstance(ev.get("train"), dict):
                t = ev["train"]
                job["run"] = t.get("run") or job.get("run")
                job["phase"] = "train"
                job["progress"] = {"done": t.get("step"), "of": t.get("steps"), "loss": t.get("loss"),
                                   "eval_loss": t.get("eval_loss"), "rate": t.get("rate"), "eta_s": t.get("eta_s"),
                                   "t": time.time()}
            elif isinstance(ev.get("trained"), dict):
                job["phase"] = "evaluate"
                if job.get("progress") and job["progress"].get("of"):
                    job["progress"]["done"] = job["progress"]["of"]
            elif isinstance(ev.get("eval"), dict):
                job["result"] = dict(ev["eval"], kind="eval")
            elif isinstance(ev.get("converting"), dict):
                c = ev["converting"]
                job["phase"] = "write"
                job["progress"] = {"done": c.get("done"), "of": c.get("of"), "t": time.time()}
            elif isinstance(ev.get("converted"), dict):
                job["result"] = dict(ev["converted"], kind="converted")
            elif isinstance(ev.get("confirm"), dict):
                job["confirm"] = ev["confirm"]
                job["phase"] = "confirm"
            elif isinstance(ev.get("running"), dict):
                job["confirm"] = None
                job["phase"] = "running"
                job["running"] = dict(ev["running"], t=time.time())
            elif isinstance(ev.get("ran"), dict):
                job["result"] = dict(ev["ran"], kind="ran")
                job["running"] = None
            elif "error" in ev:
                job["error"] = str(ev["error"])[:2000]
        self.app.dirty()
        return True

    def on_unit_state(self):
        """The job's program changed state: when it has ended, work out how, and say so."""
        info = self.pm.info(UNIT)
        if not info or info["state"] in ("starting", "running", "stopping"):
            return
        with self._lock:
            job = self.job
            if job is None or job["state"] != "running":
                return
            rc = info.get("returncode")
            stopped = bool(self.pm.get(UNIT).stop_requested)
            res = job.get("result") or {}
            err = job.get("error") or ""
            kind, title = job["kind"], job["title"]
            level = "info"
            if rc == 0 or (kind == "run" and res.get("kind") == "ran"):
                state = "done"
                if kind == "convert":
                    text = "Data set %s is ready (%s episodes)." % (res.get("name", job.get("dataset")), res.get("episodes", "?"))
                elif kind == "train":
                    text = "Training finished: %s." % (job.get("run") or "")
                    if res.get("kind") == "eval":
                        text += " Error on unseen episodes: %.2f°." % res["mae_deg"] if res.get("unseen") \
                            else " Error on training episodes: %.2f°." % res["mae_deg"]
                elif kind == "eval":
                    text = "Evaluation of %s: %.2f° mean error." % (job.get("run"), res.get("mae_deg", float("nan")))
                else:
                    text = "%s ended: %s." % ("Dry run" if job.get("dry") else "Policy run", res.get("ended", "done"))
                    if res.get("code"):               # E-STOP, a sensor that fell silent, ...: ended, but not as planned
                        state, level = "stopped", "warn"
            elif stopped or rc == 130 or err == "Not started.":
                state = "stopped"
                text = err if (err and err != "Not started.") else (
                    "%s: not started." % title if err else "%s: stopped." % title)
            else:
                state, level = "failed", "error"
                if not err:
                    tail = [r["s"] for r in self.pm.tail(UNIT, limit=60) if r["l"] not in ("note", "cmd") and r["s"].strip()]
                    err = tail[-1] if tail else "exit code %s" % rc
                text = "%s did not finish: %s" % (title, err.strip().splitlines()[0][:400])
            job.update(state=state, t1=time.time(), confirm=None, running=None, returncode=rc, message=text,
                       error=err)
            self.rev += 1
            self._cache = None
        self.app.note(level, text)

    def stop(self):
        if not self.pm.is_active(UNIT):
            return True, "Nothing is running."
        ok, msg = self.pm.stop(UNIT)
        return ok, "Stopping ..." if ok else msg

    def answer(self, yes):
        """The answer to 'may the policy move the hand?' - asked by hu run, shown as a dialog by the Learn page."""
        with self._lock:
            job = self.job
            if not job or job["state"] != "running" or not job.get("confirm") or not self.pm.is_running(UNIT):
                return False, "Nothing is waiting for an answer."
            job["confirm"] = None
            job["phase"] = "starting" if yes else ""
        ok, msg = self.pm.send_input(UNIT, "yes\n" if yes else "no\n")
        self.app.dirty()
        if not ok:
            return False, msg
        return True, "The policy starts." if yes else "Not started."

    # ================================================================ the four steps
    def convert(self, p):
        ov = self._lists()
        src = str(p.get("source") or "")
        rec = next((r for r in ov["recorded"] if r["path"] == src), None)
        if rec is None:
            raise ValueError("Choose a recorded folder.")
        name = str(p.get("name") or "").strip() or rec["name"]
        if not NAME_RE.match(name):
            raise ValueError("The name of a data set may contain letters, digits, . _ - only.")
        exists = any(d["name"] == name for d in ov["datasets"])
        if exists and not p.get("overwrite"):
            return {"ok": False, "msg": "A data set called '%s' exists already." % name,
                    "data": {"exists": True, "name": name}}
        argv = ["convert", src, "--name", name]
        task = _text(p.get("task"))
        if task:
            argv += ["--task", task]
        fps = _int(p.get("fps"), 1, 200, "The rate")
        if fps:
            argv += ["--fps", str(fps)]
        if p.get("video") is False:
            argv.append("--no-video")
        if p.get("tactile") is False:
            argv.append("--no-tactile")
        if p.get("trim") is False:
            argv.append("--no-trim")
        if p.get("touch_state"):
            argv += ["--state", "pos+tacsum"]
        if p.get("skip_bad"):
            argv.append("--skip-bad")
        if exists:
            argv.append("--overwrite")
        return self._start("convert", "Convert %s" % rec["name"], argv,
                           "Reads the recorded episodes, checks them and writes a training data set.", dataset=name)

    def train(self, p):
        ov = self._lists()
        ds = self._find(ov["datasets"], str(p.get("dataset") or ""), "data set")
        if ds.get("foreign"):
            raise ValueError("This data set was not made here - convert the recordings first.")
        kind = str(p.get("policy") or "act")
        if kind not in POLICIES:
            raise ValueError("Choose ACT, Diffusion Policy or SmolVLA.")
        why = (ds.get("suits") or {}).get(kind)
        if why:
            raise ValueError(why)
        argv = ["train", ds["name"], "--policy", kind]
        name = str(p.get("name") or "").strip()
        if name:
            if not NAME_RE.match(name):
                raise ValueError("The name of a run may contain letters, digits, . _ - only.")
            if any(r["name"] == name for r in ov["runs"]):
                raise ValueError("A run called '%s' exists already." % name)
            argv += ["--name", name]
        steps = _int(p.get("steps"), 10, 2000000, "Steps")
        if steps:
            argv += ["--steps", str(steps)]
        batch = _int(p.get("batch_size"), 1, 512, "The batch size")
        if batch:
            argv += ["--batch-size", str(batch)]
        if p.get("augment"):
            argv.append("--augment")
        return self._start("train", "Train %s on %s" % (POLICIES[kind], ds["name"]), argv,
                           "Trains the policy, saves checkpoints, then measures the error on the set-aside episodes.",
                           dataset=ds["name"], policy=kind, run=name or None)

    def resume(self, p):
        ov = self._lists()
        r = self._find(ov["runs"], str(p.get("run") or ""), "run")
        if not r["checkpoints"]:
            raise ValueError("This run has no checkpoint to continue from.")
        steps = _int(p.get("steps"), 10, 2000000, "Steps")
        if steps is not None and steps <= r["step"]:
            raise ValueError("The run is already at step %d - give a larger number." % r["step"])
        if steps is None and r["finished"]:
            raise ValueError("This run is finished. To train it longer, give the new number of steps.")
        argv = ["train", "--resume", r["name"]] + (["--steps", str(steps)] if steps else [])
        return self._start("train", "Continue %s" % r["name"], argv,
                           "Continues the training from the last checkpoint of this run.",
                           run=r["name"], dataset=r.get("dataset"), policy=r.get("policy"))

    def _run_item(self, ov, p):
        r = self._find(ov["runs"], str(p.get("run") or ""), "run")
        if not r["checkpoints"]:
            raise ValueError("This run has no checkpoint yet.")
        step = _int(p.get("step"), 0, 10 ** 9, "The checkpoint")
        if step is not None and step not in r["checkpoints"]:
            raise ValueError("The run has no checkpoint %d." % step)
        return r, step

    def evaluate(self, p):
        r, step = self._run_item(self._lists(), p)
        argv = ["eval", r["name"]] + (["--step", str(step)] if step is not None else [])
        return self._start("eval", "Evaluate %s" % r["name"], argv,
                           "Replays recorded episodes through the policy and compares its commands with the recorded "
                           "ones. The hand is not involved.", run=r["name"], policy=r.get("policy"))

    def run_policy(self, p):
        r, step = self._run_item(self._lists(), p)
        dry = bool(p.get("dry"))
        app = self.app
        if not (app.health.get("hand") or {}).get("ok"):
            return False, "Start the system first (Home, Start): the hand sends no joint states."
        if not dry:
            owner = app.control.get("owner")
            if owner in ("teleop", "script"):
                return False, ("The %s is driving the hand - stop it first. (A dry run is possible: it sends nothing.)"
                               % {"teleop": "glove teleoperation", "script": "lab script"}[owner])
            if app.control.get("foreign"):
                return False, "Another program is sending joint commands - stop it first."
            if app.policy_driving():
                return False, ("A policy is already driving the hand - stop it first (Ctrl-C in its terminal), "
                               "or press E-STOP.")
            if not self.cfg.sim and r.get("practice"):
                return False, ("This policy was trained on practice recordings: it has never seen the real camera "
                               "and sensors. Train one on episodes recorded with the real hand.")
        argv = ["run", r["name"]] + (["--sim"] if self.cfg.sim else [])
        argv.append("--dry" if dry else "--confirm")
        if step is not None:
            argv += ["--step", str(step)]
        seconds = _num(p.get("seconds"), 0.5, 600.0, "The duration")
        if seconds is not None:
            argv += ["--seconds", "%g" % seconds]
        speed = _num(p.get("speed"), 0.05, 3.0, "The speed limit")
        if speed is not None:
            argv += ["--speed", "%g" % speed]
        replan = _int(p.get("replan"), 1, 200, "Re-plan")
        if replan is not None:
            argv += ["--replan", str(replan)]
        if p.get("smooth"):
            if r.get("policy") != "act":
                raise ValueError("Blending overlapping predictions is an ACT feature.")
            argv += ["--ensemble", "0.01"]
        if p.get("goto_start") and not dry:
            argv.append("--goto-start")
        if p.get("keep_zero"):
            argv.append("--keep-zero")
        task = _text(p.get("task"))
        if task:
            argv += ["--task", task]
        return self._start("run", ("Dry run of %s" if dry else "Run %s") % r["name"], argv,
                           "The policy reads the live hand, sensors and camera from this GUI and hands its joint "
                           "targets to the joint control." + (" Dry run: nothing is sent." if dry else ""),
                           run=r["name"], policy=r.get("policy"), dry=dry)

    # ================================================================ housekeeping
    def delete(self, p):
        what, name = str(p.get("what") or ""), str(p.get("name") or "")
        if what not in ("dataset", "run") or not NAME_RE.match(name):
            raise ValueError("unknown item")
        if self.pm.is_active(UNIT):
            return False, "Wait until the running job has ended."
        ov = self._lists()
        word = "data set" if what == "dataset" else "run"
        self._find(ov["datasets" if what == "dataset" else "runs"], name, word)
        base = os.path.realpath(os.path.join(self.root, "datasets" if what == "dataset" else "runs"))
        path = os.path.join(base, name)
        if os.path.islink(path) or not os.path.isdir(path) or os.path.dirname(os.path.realpath(path)) != base:
            raise ValueError("There is no %s called '%s'." % (word, name))
        if what == "dataset" and not os.path.isfile(os.path.join(path, "meta", "info.json")):
            return False, "This folder does not look like a data set - nothing was deleted."
        shutil.rmtree(path)
        with self._lock:
            self.rev += 1
            self._cache = None
            if self.job and self.job["state"] != "running" and name in (self.job.get("run"), self.job.get("dataset")):
                self.job = None                   # its report would point at something that is gone
        self.app.dirty()
        return True, "The %s %s was deleted." % (word, name)

    def plot_path(self, run_name, eval_dir, name):
        """An evaluation picture (runs/<run>/eval/<step>/episode_NNN.png), or None."""
        if not (NAME_RE.match(run_name or "") and EVAL_RE.match(eval_dir or "") and PLOT_RE.match(name or "")):
            return None
        base = os.path.realpath(os.path.join(self.root, "runs"))
        p = os.path.realpath(os.path.join(base, run_name, "eval", eval_dir, name))
        return p if p.startswith(base + os.sep) and os.path.isfile(p) else None
