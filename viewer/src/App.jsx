import { useEffect, useMemo, useRef, useState } from "react";
import Yard from "./Yard.jsx";
import {
  awardsAt, buildTimeline, hours, kg, loadStats, loadedCounts, m3, money, pct, stopColor, truckCode,
} from "./plan.js";
import Inputs from "./Inputs.jsx";
import RouteMap from "./RouteMap.jsx";

// Milliseconds per step: auction rounds are read, boxes are watched.
const AUCTION_MS = 900;
const BOX_MS = 70;

export default function App() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    fetch("./scenario.json")
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then(setData)
      .catch((e) => setError(e.message));
  }, []);
  if (error) return <Notice title="No plan to show" body={`scenario.json could not be loaded (${error}). Run python scripts/export_scenario.py, then reload.`} />;
  if (!data) return <Notice title="Loading plan" body="Reading scenario.json" />;
  // a new plan remounts the replay, so it starts again from step 0
  return <Replay key={data.meta.seconds + ":" + data.meta.seed} data={data} onPlanned={setData} />;
}

function Notice({ title, body }) {
  return (
    <main className="notice"><h1>{title}</h1><p>{body}</p></main>
  );
}

function Replay({ data, onPlanned }) {
  const [editing, setEditing] = useState(false);
  const timeline = useMemo(() => buildTimeline(data), [data]);
  const last = timeline.steps.length;
  const [t, setT] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [speed, setSpeed] = useState(1);
  const [selected, setSelected] = useState(0);
  usePlayback(playing, speed, timeline, last, setT, setPlaying);

  const loaded = loadedCounts(data, timeline, t);
  // follow the truck that is loading, until the user picks one
  const [pinned, setPinned] = useState(false);
  const loadingTruck = timeline.steps[Math.min(Math.floor(t), last - 1)]?.truck;
  const focus = !pinned && loadingTruck != null ? loadingTruck : selected;
  const select = (i) => { setSelected(i); setPinned(true); };

  return (
    <div className="shell">
      <TopBar data={data} onEdit={() => setEditing(true)} />
      {editing && <Inputs data={data} onClose={() => setEditing(false)}
        onPlanned={(d) => { setEditing(false); onPlanned(d); }} />}
      <FleetRail data={data} timeline={timeline} t={t} loaded={loaded} focus={focus} onSelect={select} />
      <section className="yard" aria-label="3D view of the trucks">
        <Yard data={data} loaded={loaded} selected={focus} onSelect={select} />
        <Legend stops={data.meta.stops} />
      </section>
      <aside className="side">
        <Plate data={data} truck={data.trucks[focus]} n={Math.floor(loaded[focus])} />
        <Auction data={data} timeline={timeline} t={t} />
      </aside>
      <Timeline timeline={timeline} t={t} last={last} playing={playing} speed={speed}
        onSeek={(v) => { setT(v); setPlaying(false); }} onToggle={() => {
          if (t >= last) setT(0);
          setPlaying((p) => !p);
        }} onSpeed={setSpeed} />
    </div>
  );
}

function usePlayback(playing, speed, timeline, last, setT, setPlaying) {
  const prev = useRef(null);
  useEffect(() => {
    if (!playing) { prev.current = null; return; }
    let raf;
    const tick = (now) => {
      if (prev.current != null) {
        const dt = (now - prev.current) * speed;
        setT((t) => {
          const ms = t < timeline.auctionEnd ? AUCTION_MS : BOX_MS;
          const next = t + dt / ms;
          if (next >= last) { setPlaying(false); return last; }
          return next;
        });
      }
      prev.current = now;
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, speed, timeline, last, setT, setPlaying]);
}

function TopBar({ data, onEdit }) {
  const m = data.meta;
  const boxes = data.trucks.reduce((s, t) => s + t.boxes.length, 0);
  return (
    <header className="top">
      <div className="brand">loadwise</div>
      <div className="top-meta">
        <span>Day <b>#{m.seed}</b></span>
        <span><b>{data.trucks.length}</b> trucks</span>
        <span><b>{data.orders.length}</b> orders</span>
        <span><b>{m.stops}</b> stops</span>
        <span><b>{boxes}</b> boxes loaded</span>
        <span>plan solved in <b>{m.seconds}s</b></span>
      </div>
      <div className="synthetic">{m.company || "Synthetic demo data"}, orders generated with seed {m.seed}</div>
      <button className="btn" onClick={onEdit}>Edit inputs</button>
    </header>
  );
}

function Bar({ value, limit = 1, warn = 0.9, label }) {
  const f = limit ? value / limit : 0;
  const tone = f > 1 ? "over" : f >= warn ? "warn" : "ok";
  return (
    <div className={`bar bar-${tone}`} role="meter" aria-label={label}
      aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(f * 100)}>
      <i style={{ width: `${Math.min(100, f * 100)}%` }} />
    </div>
  );
}

function FleetRail({ data, timeline, t, loaded, focus, onSelect }) {
  const held = awardsAt(data, timeline, t);
  const left = data.orders.filter((o) => !o.truck);
  const cmp = data.compare;
  return (
    <nav className="rail" aria-label="Fleet">
      <h2>Fleet</h2>
      <ul>
        {data.trucks.map((truck, i) => {
          const s = loadStats(truck, Math.floor(loaded[i]));
          const v = truck.vehicle;
          return (
            <li key={truck.name}>
              <button className={"truck-row" + (focus === i ? " is-active" : "")} onClick={() => onSelect(i)}
                aria-pressed={focus === i}>
                <span className="code">{truckCode(truck.name)}</span>
                <span className="dims">{(v.L / 100).toFixed(1)} × {(v.W / 100).toFixed(2)} × {(v.H / 100).toFixed(2)} m</span>
                <span className="kv"><span>Cube</span><b>{pct(s.volume / s.cube)}</b></span>
                <Bar value={s.volume} limit={s.cube} warn={2} label="cube used" />
                <span className="kv"><span>Payload</span><b>{kg(s.weight)}</b></span>
                <Bar value={s.weight} limit={v.max_weight} label="payload used" />
                <span className="kv sub"><span>Orders won</span><b>{held[truck.name].length}</b></span>
              </button>
            </li>
          );
        })}
      </ul>
      <div className="stay">
        <h3>Left at the depot</h3>
        <p><b>{left.length}</b> of {data.orders.length} orders, {m3(left.reduce((s, o) => s + o.volume, 0))}</p>
      </div>
      <div className="compare">
        <h3>Same day, three planners{data.config?.objective === "volume" ? ", most volume first" : ", most customers first"}</h3>
        <table>
          <thead><tr><th scope="col">Method</th><th scope="col">Orders</th><th scope="col">Volume</th><th scope="col">km</th></tr></thead>
          <tbody>
            {Object.entries(cmp).map(([k, v]) => (
              <tr key={k} className={k === "contract-net" ? "is-ours" : ""}>
                <th scope="row">{k}</th>
                <td>{v.orders}/{data.orders.length}</td>
                <td>{pct(v.volume)}</td>
                <td>{Math.round(v.km)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </nav>
  );
}

function Plate({ data, truck, n }) {
  const v = truck.vehicle;
  const s = loadStats(truck, n);
  const r = truck.route;
  const rows = [
    ["Payload", s.weight, v.max_weight, kg],
    ["Front axle", s.front, v.front_axle_max, kg],
    ["Rear axle", s.rear, v.rear_axle_max, kg],
    ["Cube", s.volume, s.cube, m3],
  ];
  return (
    <section className="plate" aria-label={`Data plate, ${truckCode(truck.name)}`}>
      <header>
        <span className="code">{truckCode(truck.name)}</span>
        <span className="plate-sub">{s.boxes}/{truck.boxes.length} boxes · {s.stops} stops</span>
      </header>
      <table>
        <thead>
          <tr><th scope="col">Limit</th><th scope="col">Now</th><th scope="col">Max</th><th scope="col"><span className="sr">Share</span></th></tr>
        </thead>
        <tbody>
          {rows.map(([name, now, max, fmt]) => (
            <tr key={name}>
              <th scope="row">{name}</th>
              <td>{fmt(now)}</td>
              <td className="dim">{fmt(max)}</td>
              <td className="share">
                <Bar value={now} limit={max} label={`${name} share of limit`} />
                <span>{pct(now / max)}</span>
              </td>
            </tr>
          ))}
          <tr>
            <th scope="row">Shift</th>
            <td>{hours(r.drive_h + r.work_h)}</td>
            <td className="dim">{hours(v.max_shift_h)}</td>
            <td className="share">
              <Bar value={r.drive_h + r.work_h} limit={v.max_shift_h} label="shift share of limit" />
              <span>{pct((r.drive_h + r.work_h) / v.max_shift_h)}</span>
            </td>
          </tr>
          <tr>
            <th scope="row">{v.powertrain === "electric" ? "Battery" : "Fuel"}</th>
            <td>{r.energy.toFixed(1)} {truck.unit}</td>
            <td className="dim">{v.energy_capacity} {truck.unit}</td>
            <td className="share">
              <Bar value={r.energy} limit={v.energy_capacity} label="energy share of capacity" />
              <span>{pct(r.energy / v.energy_capacity)}</span>
            </td>
          </tr>
          <tr>
            <th scope="row">Route</th>
            <td colSpan={3}>{r.stops.length} stops, {r.km.toFixed(1)} km, {money(r.cost, data.meta.currency)} energy and driver</td>
          </tr>
          <tr>
            <th scope="row">Centre of gravity</th>
            <td colSpan={3}>{s.cog == null ? "no load yet" : `${(s.cog / 100).toFixed(2)} m from cab wall, axles at ${(v.front_axle_x / 100).toFixed(1)} / ${(v.rear_axle_x / 100).toFixed(1)} m`}</td>
          </tr>
        </tbody>
      </table>
      <RouteMap data={data} active={truck.name} />
    </section>
  );
}

function Auction({ data, timeline, t }) {
  const i = Math.min(Math.floor(t), timeline.auctionEnd) - 1;
  const step = i >= 0 ? timeline.steps[i] : null;
  const history = timeline.steps.slice(0, Math.max(0, i + 1)).reverse();
  const closed = t >= timeline.auctionEnd;
  return (
    <section className="auction" aria-label="Auction">
      <h2>Auction <span className="count">{Math.max(0, i + 1)}/{timeline.auctionEnd}</span></h2>
      {!step && <p className="empty">The dispatcher announces orders biggest first. Press play.</p>}
      {closed && <Closed data={data} />}
      {!closed && (step?.kind === "announce" || step?.kind === "retry") && <Round e={step.event} data={data} retry={step.kind === "retry"} />}
      {step?.kind === "swap" && (
        <div className="swap">
          <b>Swap.</b> {truckCode(step.event.taker)} takes {step.event.order} and hands{" "}
          {step.event.gives_up} to {truckCode(step.event.to)}.
        </div>
      )}
      <ol className="history" aria-label="Awards so far">
        {history.slice(closed ? 0 : 1, 60).map((s, k) => {
          const e = s.event;
          return (
            <li key={k}>
              <span className="oid">{e.order}</span>
              {s.kind === "swap"
                ? <span>swapped onto {truckCode(e.taker)}</span>
                : e.winner ? <span>to {truckCode(e.winner)}{s.kind === "retry" ? " (repair)" : ""}</span> : <span className="miss">no bid yet</span>}
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function Closed({ data }) {
  const won = data.orders.filter((o) => o.truck).length;
  const swaps = data.events.filter((e) => e.type === "swap" && e.taker).length;
  return (
    <div className="closed">
      <b>Auction closed.</b> {won} of {data.orders.length} orders awarded
      {swaps ? `, ${swaps} by swap` : ""}. The trucks now load their own plans.
    </div>
  );
}

function Round({ e, data, retry }) {
  const place = data.places.find((p) => p.id === e.stop);
  // rows keep their identity and slide to their rank, so a re-rank reads as movement
  const ranked = [...e.bids].sort((a, b) =>
    (a.cost == null) - (b.cost == null) || (a.cost ?? 0) - (b.cost ?? 0));
  const ROW = 34;
  return (
    <div className="round">
      <div className="order-line">
        <span className="stop-chip">{place ? place.name : e.stop}</span>
        <b>{e.order}</b>
        <span>{m3(e.volume)}</span>
        <span>{kg(e.weight)}</span>
      </div>
      <div className="bids" style={{ height: ROW * e.bids.length }} role="table" aria-label={`Bids for ${e.order}`}>
        {e.bids.map((b) => {
          const rank = ranked.indexOf(b);
          const won = e.winner === b.truck;
          return (
            <div key={b.truck} role="row" className={"bid" + (won ? " is-won" : "") + (b.cost == null ? " is-declined" : "")}
              style={{ transform: `translateY(${rank * ROW}px)` }}>
              <span role="cell" className="code">{truckCode(b.truck)}</span>
              <span role="cell" className="price">{b.cost == null ? "declines" : money(b.cost, data.meta.currency)}</span>
              <span role="cell" className="why">{b.reason}</span>
              <span role="cell" className="won">{won ? "awarded" : ""}</span>
            </div>
          );
        })}
      </div>
      {retry && <p className="note">Repair round: deeper packing (12 passes) for an order nobody took.</p>}
      {!e.winner && <p className="miss">No truck can take it. It waits for the repair round.</p>}
    </div>
  );
}

function Timeline({ timeline, t, last, playing, speed, onSeek, onToggle, onSpeed }) {
  const step = Math.min(Math.floor(t), last);
  const phase = step < timeline.auctionEnd ? "Auction" : "Loading";
  return (
    <footer className="timeline">
      <button className="play" onClick={onToggle} aria-label={playing ? "Pause" : "Play"}>
        <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
          {playing
            ? <path d="M4 2h3v12H4zM9 2h3v12H9z" fill="currentColor" />
            : <path d="M4 2l10 6-10 6z" fill="currentColor" />}
        </svg>
      </button>
      <div className="track">
        <div className="segments" aria-hidden="true">
          {timeline.segments.map((s) => (
            <span key={s.label} style={{ left: `${(s.from / last) * 100}%`, width: `${((s.to - s.from) / last) * 100}%` }}
              className={t >= s.from && t < s.to ? "is-now" : ""}>{s.label}</span>
          ))}
        </div>
        <input type="range" min={0} max={last} step={1} value={step}
          onChange={(e) => onSeek(Number(e.target.value))} aria-label="Replay position"
          style={{ "--p": `${(t / last) * 100}%` }} />
      </div>
      <div className="step"><b>{phase}</b> step {step}/{last}</div>
      <label className="speed">
        <span>Speed</span>
        <select value={speed} onChange={(e) => onSpeed(Number(e.target.value))}>
          {[0.5, 1, 2, 4].map((s) => <option key={s} value={s}>{s}×</option>)}
        </select>
      </label>
    </footer>
  );
}

function Legend({ stops }) {
  return (
    <div className="legend" aria-label="Box colour is the delivery stop">
      <span>Stop 1, off first</span>
      <div className="ramp">
        {Array.from({ length: stops }, (_, i) => (
          <i key={i} style={{ background: stopColor(i + 1, stops) }} title={`stop ${i + 1}`} />
        ))}
      </div>
      <span>Stop {stops}</span>
      <span className="fragile-key"><i /> fragile, nothing on top</span>
    </div>
  );
}
