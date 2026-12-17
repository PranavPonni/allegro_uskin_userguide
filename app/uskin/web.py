"""HTTP server of the GUI (standard library only).

* binds to 127.0.0.1 only
* every /api request needs the session key (cookie set by the start link)
* Host and Origin headers are checked, so another web page cannot drive the hand
* live data goes to the browser as server-sent events
"""
import hmac
import json
import mimetypes
import os
import re
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__, fonts, urdf
from .util import safe_dumps

COOKIE = "uskin_key"
MAX_BODY = 256 * 1024
DOC_RE = re.compile(r"^[A-Za-z0-9_.-]+\.md$")
IMG_RE = re.compile(r"^[A-Za-z0-9_.-]+\.(png|jpg|jpeg|svg|gif)$")

NO_KEY_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Allegro + uSkin GUI</title>
<style>body{font:15px/1.5 "Helvetica Neue",Helvetica,"Nimbus Sans","Liberation Sans",Arial,sans-serif;background:#070708;
color:#eeeeec;display:grid;place-items:center;min-height:100vh;margin:0;padding:16px;box-sizing:border-box}
div{max-width:560px;padding:28px;border:1px solid rgba(255,255,255,.16);border-radius:2px;background:#0b0b0d}
h2{margin:0 0 12px;font-size:20px;letter-spacing:-.01em}p{color:#a3a4a8;margin:0 0 10px}
code{font:13px "DejaVu Sans Mono",monospace;background:rgba(255,255,255,.08);padding:2px 6px;border-radius:2px;
color:#c8f53c;overflow-wrap:anywhere}</style></head><body><div>
<h2>This page needs its start link</h2>
<p>The GUI can move a real robot hand, so it only answers to the browser window it opened itself.</p>
<p>Start it (or open it again) with:</p><p><code>./start_gui.sh</code></p>
<p>or copy the complete link, including <code>?k=...</code>, that the terminal printed.</p></div></body></html>"""


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64

    def __init__(self, addr, app, token, web_dir):
        super().__init__(addr, Handler)
        self.app = app
        self.token = token
        self.web_dir = os.path.realpath(web_dir)
        port = self.server_address[1]
        self.hosts = {"127.0.0.1:%d" % port, "localhost:%d" % port}
        self.origins = {"http://" + h for h in self.hosts}
        self._model = {}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "uSkinGUI/" + __version__
    sys_version = ""

    def log_message(self, fmt, *args):  # keep the terminal quiet
        return

    # ------------------------------------------------------------ helpers
    def _send(self, code, body=b"", ctype="text/plain; charset=utf-8", extra=None, cache=False):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "max-age=3600" if cache else "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, obj if isinstance(obj, str) else safe_dumps(obj), "application/json; charset=utf-8")

    def _fail(self, code, msg):
        self._json({"ok": False, "msg": msg}, code)

    def _host_ok(self):
        return (self.headers.get("Host") or "") in self.server.hosts

    def _cookie_key(self):
        raw = self.headers.get("Cookie") or ""
        for part in raw.split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE:
                return v
        return ""

    def _authed(self):
        tok = self.server.token
        key = self._cookie_key() or (self.headers.get("X-Uskin-Key") or "")
        return bool(key) and hmac.compare_digest(key, tok)

    def _query(self):
        u = urllib.parse.urlsplit(self.path)
        q = {k: v[-1] for k, v in urllib.parse.parse_qs(u.query, keep_blank_values=True).items()}
        return u.path, q

    # ------------------------------------------------------------ GET
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            self._get()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except ValueError as e:
            try:
                self._fail(400, str(e))
            except OSError:
                pass
        except Exception as e:  # noqa
            try:
                self._fail(500, "internal error: %r" % e)
            except OSError:
                pass

    def _get(self):
        if not self._host_ok():
            return self._send(403, "forbidden host")
        path, q = self._query()
        app = self.server.app
        if path == "/":
            if "k" in q:
                if hmac.compare_digest(q["k"], self.server.token):
                    return self._send(302, b"", extra={
                        "Location": "/",
                        "Set-Cookie": "%s=%s; Path=/; HttpOnly; SameSite=Strict" % (COOKIE, self.server.token)})
                return self._send(403, NO_KEY_PAGE, "text/html; charset=utf-8")
            if not self._authed():
                return self._send(403, NO_KEY_PAGE, "text/html; charset=utf-8")
            return self._static("index.html", html=True)
        if path == "/static/fonts.css":
            # which typeface the page may use: written fresh, so a font file dropped into web/fonts works after a reload
            return self._send(200, fonts.stylesheet(os.path.join(self.server.web_dir, "fonts")),
                              "text/css; charset=utf-8")
        if path.startswith("/static/"):
            return self._static(path[len("/static/"):])
        if path == "/favicon.ico":
            return self._static("favicon.svg")
        if not path.startswith("/api/") and not path.startswith("/docs/img/"):
            return self._send(404, "not found")
        if not self._authed():
            return self._fail(401, "missing or wrong session key - open the GUI with ./start_gui.sh")

        if path == "/api/events":
            return self._events()
        if path == "/api/state":
            return self._json(app.state_json())
        if path == "/api/obs":
            return self._json(app.live_obs())
        if path == "/api/logs":
            rows = app.pm.tail(q.get("name", ""), after=int(q.get("after", 0)), limit=min(4000, int(q.get("limit", 1000))))
            return self._json({"ok": True, "rows": rows, "info": app.pm.info(q.get("name", ""))})
        if path == "/api/urdf":
            side = app.cfg.get("hand", "side", default="left")
            if side not in self.server._model:
                self.server._model[side] = safe_dumps(urdf.load(app.cfg.description_dir, side))
            return self._json(self.server._model[side])
        if path.startswith("/api/mesh/"):
            p = urdf.mesh_path(app.cfg.description_dir, urllib.parse.unquote(path[len("/api/mesh/"):]))
            if not p:
                return self._send(404, "no such mesh")
            with open(p, "rb") as f:
                return self._send(200, f.read(), "application/octet-stream", cache=True)
        if path == "/api/camera.jpg":
            data = self._camera(q).jpeg()
            if data is None:
                return self._send(503, "camera is not open")
            return self._send(200, data, "image/jpeg")
        if path == "/api/camera.mjpg":
            return self._mjpeg(self._camera(q))
        if path == "/api/datasets":
            return self._json({"ok": True, "roots": app.datasets.roots(),
                               "datasets": app.datasets.list(q.get("root", 0))})
        if path == "/api/episodes":
            return self._json({"ok": True, "data": app.datasets.episodes(q.get("root", 0), q.get("dataset", ""))})
        if path == "/api/episode":
            return self._json({"ok": True, "data": app.datasets.load(q.get("root", 0), q.get("dataset", ""),
                                                                     q.get("episode", ""))})
        if path == "/api/dataset_report":
            return self._json({"ok": True, "data": app.datasets.validate_dataset(q.get("root", 0), q.get("dataset", ""))})
        if path == "/api/timestep":
            return self._json({"ok": True, "data": app.datasets.timestep(q.get("root", 0), q.get("dataset", ""),
                                                                         q.get("episode", ""), int(q.get("k", 0)))})
        if path == "/api/frame":
            data = app.datasets.frame(q.get("root", 0), q.get("dataset", ""), q.get("episode", ""), int(q.get("i", 0)),
                                      cam=2 if q.get("cam") == "2" else 1)
            if data is None:
                return self._send(404, "no video frame")
            return self._send(200, data, "image/jpeg")
        if path == "/api/learn":
            return self._json({"ok": True, "data": app.learn.overview(fresh=q.get("fresh") == "1")})
        if path == "/api/learn/plot":
            p = app.learn.plot_path(q.get("run", ""), q.get("dir", ""), q.get("name", ""))
            if not p:
                return self._send(404, "no such picture")
            with open(p, "rb") as f:
                return self._send(200, f.read(), "image/png")
        if path == "/api/fonts":
            return self._json({"ok": True, "data": fonts.report(os.path.join(self.server.web_dir, "fonts"))})
        if path == "/api/docs":
            return self._json({"ok": True, "docs": self._doc_list()})
        if path == "/api/doc":
            name = q.get("name", "")
            p = self._doc_path(name)
            if not p:
                return self._fail(404, "no such document")
            with open(p, "r", errors="replace") as f:
                return self._json({"ok": True, "name": name, "text": f.read()})
        if path.startswith("/docs/img/"):
            name = urllib.parse.unquote(path[len("/docs/img/"):])
            p = os.path.join(app.cfg.docs_dir, "img", name)
            if not IMG_RE.match(name) or not os.path.isfile(p):
                return self._send(404, "no such image")
            with open(p, "rb") as f:
                return self._send(200, f.read(), mimetypes.guess_type(p)[0] or "application/octet-stream", cache=True)
        return self._fail(404, "unknown request")

    def _doc_list(self):
        app = self.server.app
        out = []
        readme = os.path.join(app.cfg.root, "README.md")
        if os.path.isfile(readme):
            out.append({"name": "README.md", "title": "Start here"})
        try:
            names = sorted(n for n in os.listdir(app.cfg.docs_dir) if DOC_RE.match(n))
        except OSError:
            names = []
        for n in names:
            title = n[:-3].replace("_", " ")
            try:
                with open(os.path.join(app.cfg.docs_dir, n), "r", errors="replace") as f:
                    for line in f:
                        if line.startswith("# "):
                            title = line[2:].strip()
                            break
            except OSError:
                pass
            out.append({"name": n, "title": title})
        return out

    def _doc_path(self, name):
        app = self.server.app
        if not DOC_RE.match(name or ""):
            return None
        p = os.path.join(app.cfg.root, "README.md") if name == "README.md" else os.path.join(app.cfg.docs_dir, name)
        return p if os.path.isfile(p) else None

    def _static(self, rel, html=False):
        base = self.server.web_dir
        p = os.path.realpath(os.path.join(base, rel))
        if not (p.startswith(base + os.sep)) or not os.path.isfile(p):
            return self._send(404, "not found")
        ctype = mimetypes.guess_type(p)[0] or "application/octet-stream"
        if p.endswith(".js"):
            ctype = "text/javascript"
        ext = os.path.splitext(p)[1].lower()
        if ext in fonts.FONT_TYPES:
            ctype = fonts.FONT_TYPES[ext][1]
        if ctype.startswith("text/") or ctype in ("application/javascript", "image/svg+xml"):
            ctype += "; charset=utf-8"
        extra = {}
        if html:
            extra["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data: blob:; "
                                                "style-src 'self' 'unsafe-inline'; script-src 'self'; "
                                                "connect-src 'self'; frame-ancestors 'none'")
            extra["Referrer-Policy"] = "no-referrer"
        with open(p, "rb") as f:
            return self._send(200, f.read(), ctype, extra=extra, cache=ext in fonts.FONT_TYPES)

    # ------------------------------------------------------------ streams
    def _events(self):
        app = self.server.app
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        self.close_connection = True
        client = app.add_client()
        try:
            self.wfile.write(b"retry: 1000\n\n")
            self.wfile.flush()
            while not client.closed:
                item = client.pop(10.0)
                if item is None:
                    self.wfile.write(b": keepalive\n\n")
                else:
                    self.wfile.write(("event: %s\ndata: %s\n\n" % item).encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            app.remove_client(client)

    def _camera(self, q):
        """?cam=2 is the second camera; everything else the first one."""
        app = self.server.app
        return app.camera2 if q.get("cam") == "2" else app.camera

    def _mjpeg(self, cam):
        app = self.server.app
        # Right after "Open the camera" the first picture may still be on its way: wait for it instead of failing.
        data = cam.jpeg()
        t_end = time.time() + 4.0
        while data is None and cam.status()["opened"] and time.time() < t_end:
            time.sleep(0.05)
            data = cam.jpeg()
        if data is None:
            return self._send(503, "camera is not open")
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        last = -1
        last_write = 0.0
        try:
            # The stream lives as long as the camera is open. Without new pictures the last one is repeated
            # once a second, which also tells us when the browser has gone away.
            while cam.status()["opened"] and not app._closing.is_set():
                seq = cam.frame_seq
                now = time.time()
                if seq == last and now - last_write < 1.0:
                    time.sleep(0.02)
                    continue
                data = cam.jpeg()
                if data is None:
                    break
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " +
                                 str(len(data)).encode() + b"\r\n\r\n" + data + b"\r\n")
                self.wfile.flush()
                last, last_write = seq, now
                time.sleep(0.05)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    # ------------------------------------------------------------ POST
    def do_POST(self):
        try:
            self._post()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:  # noqa
            try:
                self._fail(500, "internal error: %r" % e)
            except OSError:
                pass

    def _post(self):
        if not self._host_ok():
            return self._send(403, "forbidden host")
        origin = self.headers.get("Origin")
        if origin is not None and origin not in self.server.origins:
            return self._fail(403, "forbidden origin")
        if self.headers.get("X-Requested-With") != "uskin-gui":
            return self._fail(403, "forbidden")
        if not self._authed():
            return self._fail(401, "missing or wrong session key - open the GUI with ./start_gui.sh")
        path, _ = self._query()
        if path != "/api/action":
            return self._fail(404, "unknown request")
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > MAX_BODY:
            return self._fail(413, "request too large")
        try:
            body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            return self._fail(400, "the request is not valid JSON")
        res = self.server.app.act(body.get("action"), body.get("params") or {})
        return self._json(res)
