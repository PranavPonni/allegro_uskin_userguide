// Talking to the backend: one POST endpoint for actions, one event stream for live data.
import { toast } from "./ui.js";

export async function get(path) {
  const r = await fetch(path, { credentials: "same-origin", cache: "no-store" });
  let body = null;
  try { body = await r.json(); } catch (e) { /* not json */ }
  if (!r.ok) throw new Error((body && body.msg) || ("request failed (" + r.status + ")"));
  return body;
}

/**
 * Run a backend action. Resolves to {ok, msg, data}.
 * opts.quiet  : no toast on failure
 * opts.say    : toast the message on success too
 */
export async function act(action, params = {}, opts = {}) {
  let res;
  try {
    const r = await fetch("/api/action", {
      method: "POST", credentials: "same-origin", cache: "no-store",
      headers: { "Content-Type": "application/json", "X-Requested-With": "uskin-gui" },
      body: JSON.stringify({ action, params }),
    });
    res = await r.json();
  } catch (e) {
    res = { ok: false, msg: "The GUI backend did not answer.", net: true };
  }
  if (!res.ok && !opts.quiet) toast("error", res.msg || "failed");
  else if (res.ok && opts.say && res.msg) toast("ok", res.msg);
  return res;
}

/** Live stream with automatic reconnect. handlers: {state, tm, log, toast, tare, up, down} */
export function connect(handlers) {
  let es = null;
  let lastMsg = 0;
  let up = false;
  function open() {
    es = new EventSource("/api/events");
    const on = (name, fn) => es.addEventListener(name, ev => {
      lastMsg = performance.now();
      if (!up) { up = true; handlers.up && handlers.up(); }
      let data;
      try { data = JSON.parse(ev.data); } catch (e) { return; }
      fn && fn(data);
    });
    on("state", handlers.state);
    on("tm", handlers.tm);
    on("log", handlers.log);
    on("toast", handlers.toast);
    on("tare", handlers.tare);
    es.onerror = () => {
      // EventSource retries by itself; we only track the state for the overlay
    };
  }
  open();
  setInterval(() => {
    const silent = performance.now() - lastMsg;
    if (up && silent > 3000) { up = false; handlers.down && handlers.down(); }
    if (!up && es && es.readyState === 2) { try { es.close(); } catch (e) { /* ignore */ } open(); }
  }, 1000);
}
