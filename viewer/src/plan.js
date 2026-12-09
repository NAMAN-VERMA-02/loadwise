// Turns scenario.json into one timeline: auction steps first, then every
// box landing, truck by truck. Everything the panels show is derived from
// the step index, so scrubbing backwards is as cheap as playing forwards.

export function buildTimeline(data) {
  const steps = [];
  for (const e of data.events) {
    if (e.type === "announce" || e.type === "retry" || (e.type === "swap" && e.taker)) {
      steps.push({ kind: e.type, event: e });
    }
  }
  const auctionEnd = steps.length;
  const segments = [{ label: "Auction", from: 0, to: auctionEnd }];
  data.trucks.forEach((truck, ti) => {
    const from = steps.length;
    truck.boxes.forEach((_, bi) => steps.push({ kind: "load", truck: ti, box: bi }));
    segments.push({ label: truckCode(truck.name), from, to: steps.length });
  });
  return { steps, auctionEnd, segments };
}

// How many boxes of each truck have landed at (fractional) step t.
export function loadedCounts(data, timeline, t) {
  return data.trucks.map((truck, ti) => {
    const seg = timeline.segments[ti + 1];
    return Math.max(0, Math.min(truck.boxes.length, t - seg.from));
  });
}

// Orders each truck holds after the auction steps up to t.
export function awardsAt(data, timeline, t) {
  const held = Object.fromEntries(data.trucks.map((tr) => [tr.name, []]));
  const upto = Math.min(Math.floor(t), timeline.auctionEnd);
  for (let i = 0; i < upto; i++) {
    const e = timeline.steps[i].event;
    if ((e.type === "announce" || e.type === "retry") && e.winner) held[e.winner].push(e.order);
    if (e.type === "swap") {
      held[e.taker] = held[e.taker].filter((o) => o !== e.gives_up);
      held[e.taker].push(e.order);
      held[e.to].push(e.gives_up);
    }
  }
  return held;
}

// Weight, centre of gravity and axle split of the first n boxes.
export function loadStats(truck, n) {
  const v = truck.vehicle;
  let weight = 0, moment = 0, volume = 0;
  const stops = new Set();
  for (let i = 0; i < n; i++) {
    const b = truck.boxes[i];
    weight += b.weight;
    moment += b.weight * (b.x + b.l / 2);
    volume += b.l * b.w * b.h;
    stops.add(b.stop);
  }
  const cog = weight ? moment / weight : null;
  let front = 0, rear = 0;
  if (weight) {
    rear = (weight * (cog - v.front_axle_x)) / (v.rear_axle_x - v.front_axle_x);
    front = weight - rear;
  }
  return { weight, cog, front, rear, volume, cube: v.L * v.W * v.H, stops: stops.size, boxes: n };
}

export function truckCode(name) {
  return name.toUpperCase();
}

// Delivery-stop colours: a sequential ramp in OKLCH from coral (stop 1,
// unloaded first, by the door) round through oxide red and plum to deep
// steel blue (last stop, against the cab wall).
export function stopColor(stop, stops) {
  const f = stops > 1 ? (stop - 1) / (stops - 1) : 0;
  const L = 0.8 - 0.3 * f;
  const C = 0.15 - 0.03 * f;
  const h = 55 - 200 * f;
  return oklchToHex(L, C, h);
}

function oklchToHex(L, C, hDeg) {
  const h = (hDeg * Math.PI) / 180;
  const a = C * Math.cos(h), b = C * Math.sin(h);
  const l_ = L + 0.3963377774 * a + 0.2158037573 * b;
  const m_ = L - 0.1055613458 * a - 0.0638541728 * b;
  const s_ = L - 0.0894841775 * a - 1.291485548 * b;
  const l = l_ ** 3, m = m_ ** 3, s = s_ ** 3;
  const rgb = [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ].map((c) => {
    const v = c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055;
    return Math.round(Math.min(1, Math.max(0, v)) * 255);
  });
  return "#" + rgb.map((c) => c.toString(16).padStart(2, "0")).join("");
}

export const kg = (x) => `${Math.round(x).toLocaleString("en-GB")} kg`;
export const m3 = (cm3) => `${(cm3 / 1e6).toFixed(1)} m³`;
export const pct = (x) => `${Math.round(x * 100)}%`;

export const money = (x, cur) => `${cur === "INR" ? "₹" : ""}${Math.round(x).toLocaleString("en-IN")}${cur && cur !== "INR" ? " " + cur : ""}`;
export const hours = (h) => {
  const m = Math.round(h * 60);
  return `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}`;
};
