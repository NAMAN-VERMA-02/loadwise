// Planning inputs a company changes day to day: how many of each truck,
// their size, payload, powertrain, battery or tank and shift, the cost
// rates, and the day's order volume. "Re-plan" sends them to the local
// planner (python -m loadwise.server) and replays the answer.
import { useEffect, useState } from "react";

const TRUCK_FIELDS = [
  ["count", "Count", 1],
  ["L", "Length cm", 10],
  ["W", "Width cm", 1],
  ["H", "Height cm", 1],
  ["max_weight", "Payload kg", 50],
  ["energy_capacity", "Battery kWh / tank L", 5],
  ["max_shift_h", "Shift h", 0.5],
];
const COSTS = [
  ["diesel_per_l", "Diesel per litre"],
  ["electricity_per_kwh", "Electricity per kWh"],
  ["driver_per_h", "Driver per hour"],
];

export default function Inputs({ data, onClose, onPlanned }) {
  const [cfg, setCfg] = useState(() => structuredClone(data.config));
  const [seed, setSeed] = useState(data.meta.seed);
  const [fill, setFill] = useState(Math.round(data.meta.fill * 100));
  const [busy, setBusy] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState(null);
  const [inBrowser, setInBrowser] = useState(false);

  useEffect(() => {
    if (!busy) return;
    const t0 = Date.now();
    const id = setInterval(() => setElapsed(Math.round((Date.now() - t0) / 1000)), 500);
    return () => clearInterval(id);
  }, [busy]);
  useEffect(() => {
    const esc = (e) => e.key === "Escape" && !busy && onClose();
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [busy, onClose]);

  if (!cfg) {
    return (
      <aside className="inputs" aria-label="Planning inputs">
        <p>This plan file has no config attached. Re-export it with scripts/export_scenario.py.</p>
        <button className="btn" onClick={onClose}>Close</button>
      </aside>
    );
  }

  const setTruck = (i, k, v) => setCfg((c) => {
    const next = structuredClone(c);
    next.vehicle_types[i][k] = v;
    return next;
  });
  const setSku = (name, k, v) => setCfg((c) => ({
    ...c, catalogue: { ...c.catalogue, [name]: { ...c.catalogue[name], [k]: v } },
  }));
  const setDim = (name, i, v) => setSku(name, "dims", cfg.catalogue[name].dims.map((d, j) => (j === i ? v : d)));
  const removeSku = (name) => setCfg((c) => {
    const { [name]: _, ...rest } = c.catalogue;
    return { ...c, catalogue: rest };
  });
  const addSku = () => setCfg((c) => {
    let n = 1;
    while (c.catalogue[`box-${n}`]) n++;
    return { ...c, catalogue: { ...c.catalogue, [`box-${n}`]: { dims: [50, 40, 40], kg: 10, fragile: false, may_tip: true } } };
  });
  const skus = Object.keys(cfg.catalogue);
  const setCost = (k, v) => setCfg((c) => ({ ...c, costs: { ...c.costs, [k]: v } }));
  const trucks = cfg.vehicle_types.reduce((s, t) => s + Number(t.count || 0), 0);

  async function replan(e) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const req = { config: cfg, seed: Number(seed), fill: Number(fill) / 100 };
    try {
      let plan;
      try {
        plan = await planOnServer(req);
      } catch (err) {
        if (!err.noServer) throw err;
        setInBrowser(true); // the static demo has no server: run the same Python here
        plan = await planInBrowser(req);
      }
      onPlanned(plan);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <aside className="inputs" aria-label="Planning inputs">
      <form onSubmit={replan}>
        <header>
          <h2>Planning inputs</h2>
          <button type="button" className="btn ghost" onClick={onClose} disabled={busy}>Close</button>
        </header>

        <fieldset disabled={busy}>
          <legend>Goal</legend>
          <div className="goal" role="radiogroup" aria-label="What the plan maximises first">
            {[
              ["orders", "Serve the most customers", "Small orders are planned first, so more customers get their delivery."],
              ["volume", "Ship the most volume", "Big orders are planned first, so the trucks carry the most cubic metres."],
            ].map(([value, label, help]) => (
              <label key={value} className={"goal-opt" + ((cfg.objective || "orders") === value ? " is-on" : "")}>
                <input type="radio" name="objective" value={value} checked={(cfg.objective || "orders") === value}
                  onChange={() => setCfg((c) => ({ ...c, objective: value }))} />
                <span><b>{label}</b><small>{help}</small></span>
              </label>
            ))}
          </div>
        </fieldset>

        <fieldset disabled={busy}>
          <legend>Fleet</legend>
          <div className="truck-grid">
            {cfg.vehicle_types.map((t, i) => (
              <div className="truck-edit" key={t.name}>
                <div className="truck-edit-head">
                  <span className="code">{t.name.toUpperCase()}</span>
                  <select value={t.powertrain} onChange={(e) => setTruck(i, "powertrain", e.target.value)}
                    aria-label={`${t.name} powertrain`}>
                    <option value="diesel">Diesel</option>
                    <option value="electric">Electric</option>
                  </select>
                </div>
                {TRUCK_FIELDS.map(([k, label, step]) => (
                  <label key={k}>
                    <span>{label}</span>
                    <input type="number" min={k === "count" ? 0 : step} step={step} required
                      value={t[k]} onChange={(e) => setTruck(i, k, e.target.valueAsNumber)} />
                  </label>
                ))}
              </div>
            ))}
          </div>
        </fieldset>

        <fieldset disabled={busy}>
          <legend>Box shapes</legend>
          <table className="sku-table">
            <thead>
              <tr>
                <th scope="col">SKU</th><th scope="col">L cm</th><th scope="col">W cm</th><th scope="col">H cm</th>
                <th scope="col">kg</th><th scope="col">Fragile</th><th scope="col">May tip</th>
                <th scope="col"><span className="sr">Remove</span></th>
              </tr>
            </thead>
            <tbody>
              {skus.map((name) => {
                const b = cfg.catalogue[name];
                return (
                  <tr key={name}>
                    <th scope="row">{name}</th>
                    {[0, 1, 2].map((i) => (
                      <td key={i}>
                        <input type="number" min={1} step={1} required value={b.dims[i]}
                          aria-label={`${name} ${"LWH"[i]} cm`} onChange={(e) => setDim(name, i, e.target.valueAsNumber)} />
                      </td>
                    ))}
                    <td>
                      <input type="number" min={0} step={0.5} required value={b.kg}
                        aria-label={`${name} kg`} onChange={(e) => setSku(name, "kg", e.target.valueAsNumber)} />
                    </td>
                    <td><input type="checkbox" checked={!!b.fragile} aria-label={`${name} fragile`}
                      onChange={(e) => setSku(name, "fragile", e.target.checked)} /></td>
                    <td><input type="checkbox" checked={b.may_tip !== false} aria-label={`${name} may be tipped`}
                      onChange={(e) => setSku(name, "may_tip", e.target.checked)} /></td>
                    <td><button type="button" className="btn ghost small" disabled={skus.length === 1}
                      onClick={() => removeSku(name)} aria-label={`Remove ${name}`}>Remove</button></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <button type="button" className="btn small" onClick={addSku}>Add box shape</button>
          <p className="hint">"May tip" lets the packer turn a box onto its side. Generated orders pick from these shapes.</p>
        </fieldset>

        <fieldset disabled={busy}>
          <legend>Costs ({cfg.currency})</legend>
          <div className="row3">
            {COSTS.map(([k, label]) => (
              <label key={k}>
                <span>{label}</span>
                <input type="number" min={0} step={0.5} required value={cfg.costs[k]}
                  onChange={(e) => setCost(k, e.target.valueAsNumber)} />
              </label>
            ))}
          </div>
        </fieldset>

        <fieldset disabled={busy}>
          <legend>The day's orders</legend>
          <div className="row3">
            <label>
              <span>Order volume, % of fleet</span>
              <input type="number" min={10} max={150} step={1} required value={fill}
                onChange={(e) => setFill(e.target.valueAsNumber)} />
            </label>
            <label>
              <span>Order seed</span>
              <input type="number" min={1} step={1} required value={seed}
                onChange={(e) => setSeed(e.target.valueAsNumber)} />
            </label>
          </div>
          <p className="hint">{cfg.stops.length} customer stops from the company config. Orders are generated (synthetic).</p>
        </fieldset>

        {error && <p className="error" role="alert">{error}</p>}
        <footer>
          <button type="submit" className="btn primary" disabled={busy || trucks === 0}>
            {busy ? `Planning ${trucks} trucks… ${elapsed} s` : "Re-plan"}
          </button>
          {trucks === 0 && <span className="hint">Add at least one truck.</span>}
          {busy && <span className="hint">{inBrowser
            ? "Running the Python planner in your browser. The first run downloads it (about 10 MB); every bid is a real packing, so a day takes a few minutes."
            : "Every bid is a real packing, so a day takes a few minutes."}</span>}
        </footer>
      </form>
    </aside>
  );
}

async function planOnServer(req) {
  let r;
  try {
    r = await fetch("/api/plan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req),
    });
  } catch {
    throw Object.assign(new Error("no server"), { noServer: true });
  }
  const body = await r.json().catch(() => null);
  if (!body) throw Object.assign(new Error("no server"), { noServer: true }); // e.g. GitHub Pages answers 405 HTML
  if (!r.ok) throw new Error(body.error || `planner answered HTTP ${r.status}`);
  return body;
}

let worker;
function planInBrowser(req) {
  worker ??= new Worker(`${import.meta.env.BASE_URL}plan-worker.js`);
  return new Promise((resolve, reject) => {
    worker.onmessage = ({ data }) => (data.ok ? resolve(data.plan) : reject(new Error(data.error)));
    worker.onerror = (e) => reject(new Error(e.message || "the in-browser planner failed to start"));
    worker.postMessage(req);
  });
}
