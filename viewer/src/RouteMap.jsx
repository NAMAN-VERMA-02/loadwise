// Every truck's route on one small map: the selected truck's route drawn in
// signal yellow with its stops numbered in delivery order (the same order
// and colours as the boxes in the 3D yard), the others faint.
import { stopColor, truckCode } from "./plan.js";

const W = 344, H = 176, PAD = 14;

export default function RouteMap({ data, active }) {
  const pts = [data.depot, ...data.places];
  const meanLat = pts.reduce((s, p) => s + p.lat, 0) / pts.length;
  const kx = Math.cos((meanLat * Math.PI) / 180); // squash longitude to keep km square
  const xs = pts.map((p) => p.lon * kx), ys = pts.map((p) => p.lat);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const scale = Math.min((W - 2 * PAD) / (x1 - x0 || 1), (H - 2 * PAD) / (y1 - y0 || 1));
  const at = (p) => [PAD + (p.lon * kx - x0) * scale, H - PAD - (p.lat - y0) * scale];
  const byId = Object.fromEntries(data.places.map((p) => [p.id, p]));
  const path = (stops) => [data.depot, ...stops.map((s) => byId[s]), data.depot].map(at).map((q) => q.join(",")).join(" ");
  const mine = data.trucks.find((t) => t.name === active);
  const rank = Object.fromEntries(mine.route.stops.map((s, i) => [s, i + 1]));
  const [dx, dy] = at(data.depot);

  return (
    <figure className="routemap">
      <figcaption>Route, {truckCode(active)}: {mine.route.km.toFixed(1)} km, depot and back</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} role="img"
        aria-label={`Map of all routes; ${truckCode(active)} visits ${mine.route.stops.length} stops`}>
        {data.trucks.filter((t) => t.name !== active && t.route.stops.length).map((t) => (
          <polyline key={t.name} points={path(t.route.stops)} className="route-other" />
        ))}
        {mine.route.stops.length > 0 && <polyline points={path(mine.route.stops)} className="route-mine" />}
        {data.places.map((p) => {
          const [x, y] = at(p);
          const r = rank[p.id];
          return r ? (
            <g key={p.id}>
              <circle cx={x} cy={y} r={7.5} fill={stopColor(r, data.meta.stops)} className="stop-mine" />
              <text x={x} y={y + 3.5} textAnchor="middle" className="stop-num">{r}</text>
              <title>{`${r}. ${p.name}`}</title>
            </g>
          ) : (
            <circle key={p.id} cx={x} cy={y} r={3} className="stop-other"><title>{p.name}</title></circle>
          );
        })}
        <rect x={dx - 6} y={dy - 6} width={12} height={12} className="depot"><title>{data.depot.name}</title></rect>
      </svg>
    </figure>
  );
}
