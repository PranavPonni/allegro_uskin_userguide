"""Camera capture: live preview (JPEG) and episode video (mp4v).

One thread owns the device, so preview and recording can run together.
In simulation a synthetic picture is generated instead of opening a camera.
"""
import math
import threading
import time

try:
    import cv2
    import numpy as np
except Exception:  # pragma: no cover - the GUI works without OpenCV, just without video
    cv2 = None
    np = None


class Camera:
    def __init__(self, title="SIMULATED CAMERA"):
        self.title = title           # written into the synthetic picture
        self.mjpg = False
        self._lock = threading.RLock()
        self._thread = None
        self._stop = threading.Event()
        self.device = None
        self.synthetic = False
        self.width, self.height, self.fps = 640, 480, 20.0
        self.error = ""
        self.opened = False
        self.frame = None
        self.frame_seq = 0
        self.frame_t = 0.0
        self.measured_fps = 0.0
        self._writer = None
        self._rec_path = None
        self._rec_t0 = 0.0
        self._rec_frames = 0
        self._jpeg = None
        self._jpeg_seq = -1
        self.overlay_fn = None       # optional callable returning text lines (simulation picture)

    @property
    def available(self):
        return cv2 is not None

    def status(self):
        with self._lock:
            return {"available": self.available, "opened": self.opened, "device": self.device,
                    "synthetic": self.synthetic, "error": self.error, "fps": round(self.measured_fps, 1),
                    "width": self.width, "height": self.height, "recording": self._writer is not None,
                    "rec_frames": self._rec_frames, "frame_seq": self.frame_seq}

    # ------------------------------------------------------------- open/close
    def open(self, device=0, width=640, height=480, fps=20.0, synthetic=False, mjpg=False):
        """``mjpg``: ask the camera for compressed pictures. Two cameras on one USB hub do not fit
        uncompressed: the second one then delivers about one picture per second."""
        if cv2 is None:
            self.error = "OpenCV (cv2) is not installed - video is disabled"
            return False, self.error
        with self._lock:
            if self._thread and self._thread.is_alive():
                if self.device == device and self.synthetic == synthetic:
                    return True, "camera already open"
                if self._writer is not None:
                    return False, "cannot switch camera while recording"
        self.close()
        with self._lock:
            self.device, self.synthetic, self.mjpg = device, bool(synthetic), bool(mjpg)
            self.width, self.height, self.fps = int(width), int(height), float(fps)
            self.error = ""
            self._stop = threading.Event()
            ready = threading.Event()
            self._thread = threading.Thread(target=self._loop, args=(self._stop, ready), name="camera", daemon=True)
            self._thread.start()
        ready.wait(8.0)
        with self._lock:
            if self.opened:
                return True, "camera open"
            return False, self.error or "camera did not open"

    def close(self):
        with self._lock:
            t = self._thread
            self._stop.set()
        if t and t.is_alive():
            t.join(3.0)
        with self._lock:
            self._thread = None
            self.opened = False
            self.frame = None

    # ------------------------------------------------------------- capture
    def _loop(self, stop, ready):
        cap = None
        if not self.synthetic:
            try:
                cap = cv2.VideoCapture(self.device)
                if self.mjpg:
                    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
                cap.set(cv2.CAP_PROP_FPS, self.fps)
                if not cap.isOpened():
                    raise RuntimeError("cannot open /dev/video%s (unplugged, or used by another program)" % self.device)
                ok, frame = cap.read()
                if not ok or frame is None:
                    raise RuntimeError("/dev/video%s opened but delivers no pictures" % self.device)
            except Exception as e:
                with self._lock:
                    self.error = str(e)
                    self.opened = False
                if cap is not None:
                    cap.release()
                ready.set()
                return
        with self._lock:
            self.opened = True
        ready.set()
        t_last = time.time()
        n = 0
        fails = 0
        t0 = time.time()
        while not stop.is_set():
            if self.synthetic:
                frame = self._synthetic_frame(time.time() - t0)
                stop.wait(1.0 / 30.0)
                ok = True
            else:
                ok, frame = cap.read()
            now = time.time()
            if not ok or frame is None:
                fails += 1
                if fails > 60:
                    with self._lock:
                        self.error = "the camera stopped delivering pictures"
                        self.opened = False
                    break
                time.sleep(0.02)
                continue
            fails = 0
            if frame.shape[1] != self.width or frame.shape[0] != self.height:
                frame = cv2.resize(frame, (self.width, self.height))
            n += 1
            if now - t_last >= 1.0:
                self.measured_fps = n / (now - t_last)
                n, t_last = 0, now
            with self._lock:
                self.frame = frame
                self.frame_seq += 1
                self.frame_t = now
                w = self._writer
                if w is not None:
                    # keep real time: write exactly `fps` frames per second of wall clock
                    due = int((now - self._rec_t0) * self.fps) + 1
                    while self._rec_frames < due:
                        w.write(frame)
                        self._rec_frames += 1
        if cap is not None:
            cap.release()
        with self._lock:
            self.opened = False
            if self._writer is not None:
                self._writer.release()
                self._writer = None

    def _synthetic_frame(self, t):
        img = np.zeros((self.height, self.width, 3), dtype=np.uint8)
        img[:] = (38, 28, 22)
        for k in range(6):
            x = int((0.5 + 0.38 * math.sin(t * 0.7 + k)) * self.width)
            y = int((0.5 + 0.3 * math.cos(t * 0.9 + k * 1.7)) * self.height)
            cv2.circle(img, (x, y), 26 + 6 * k, (70 + 25 * k, 120, 200 - 20 * k), 2, cv2.LINE_AA)
        cv2.putText(img, self.title, (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (120, 220, 255), 2, cv2.LINE_AA)
        cv2.putText(img, time.strftime("%H:%M:%S") + ".%02d" % (int(time.time() * 100) % 100), (20, 78),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (200, 200, 200), 1, cv2.LINE_AA)
        fn = self.overlay_fn
        if fn is not None:
            try:
                for i, line in enumerate(fn()[:8]):
                    cv2.putText(img, str(line), (20, 120 + 28 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (160, 255, 190), 1,
                                cv2.LINE_AA)
            except Exception:
                pass
        return img

    # ------------------------------------------------------------- outputs
    def jpeg(self, quality=75):
        if cv2 is None:
            return None
        with self._lock:
            frame, seq = self.frame, self.frame_seq
            if frame is None:
                return None
            if seq == self._jpeg_seq and self._jpeg is not None:
                return self._jpeg
        ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
        if not ok:
            return None
        data = buf.tobytes()
        with self._lock:
            self._jpeg, self._jpeg_seq = data, seq
        return data

    def start_recording(self, path):
        if cv2 is None:
            return False, "OpenCV is not installed"
        with self._lock:
            if not self.opened:
                return False, "camera is not open"
            if self._writer is not None:
                return False, "already recording"
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")           # same codec as the terminal collectors
            w = cv2.VideoWriter(path, fourcc, self.fps, (self.width, self.height))
            if not w.isOpened():
                return False, "cannot create %s" % path
            self._writer, self._rec_path = w, path
            self._rec_t0, self._rec_frames = time.time(), 0
        return True, "video recording started"

    def stop_recording(self):
        with self._lock:
            w, self._writer = self._writer, None
            n, path = self._rec_frames, self._rec_path
            self._rec_path = None
        if w is not None:
            w.release()
        return n, path
