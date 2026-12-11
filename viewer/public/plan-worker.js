// Runs the loadwise planner in the browser (Pyodide) when no local server is up.
importScripts("https://cdn.jsdelivr.net/pyodide/v0.29.5/full/pyodide.js");

const PLAN = `
import json
from loadwise.fleet import ConfigError, load_config
from loadwise.export import plan_payload
b = json.loads(req)
cfg = load_config(b["config"])
fill = float(b.get("fill", 0.85))
if not 0.1 <= fill <= 1.5:
    raise ConfigError("fill must be between 0.1 and 1.5")
if len(cfg.vehicles) > 12:
    raise ConfigError("at most 12 trucks per plan")
d = plan_payload(cfg, int(b.get("seed", 1)), fill)
d["config"] = b["config"]
json.dumps(d)
`;

let ready;
async function boot() {
  const py = await loadPyodide();
  const files = await (await fetch("py/files.json")).json();
  py.FS.mkdirTree("/home/pyodide/loadwise");
  for (const f of files) {
    py.FS.writeFile(`/home/pyodide/loadwise/${f}`, await (await fetch(`py/loadwise/${f}`)).text());
  }
  py.runPython("import sys; sys.path.insert(0, '/home/pyodide')");
  return py;
}

onmessage = async ({ data }) => {
  try {
    ready ??= boot().catch((err) => { ready = undefined; throw err; }); // a failed boot retries next time
    const py = await ready;
    py.globals.set("req", JSON.stringify(data));
    postMessage({ ok: true, plan: JSON.parse(py.runPython(PLAN)) });
  } catch (err) {
    const msg = String(err.message || err).trim().split("\n").pop(); // last line: "ConfigError: ..."
    postMessage({ ok: false, error: msg.replace(/^\w+Error: /, "") });
  }
};
