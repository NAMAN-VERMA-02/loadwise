// The 3D yard: every truck side by side, boxes landing in load order.
// Plan coordinates are cm with z up; three.js is metres with y up, so a
// plan point (x, y, z) sits at (x, z, y) / 100.
import { useMemo, useRef } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { Edges, Html, OrbitControls } from "@react-three/drei";
import * as THREE from "three";
import { loadStats, stopColor, truckCode, kg } from "./plan.js";

const S = 0.01;
const GAP = 1.6; // metres between trucks
const DROP = 0.9; // metres a box falls as it lands

export function truckOffsets(trucks) {
  let z = 0;
  return trucks.map((t) => {
    const off = z;
    z += t.vehicle.W * S + GAP;
    return off;
  });
}

export default function Yard({ data, loaded, selected, onSelect }) {
  const offsets = useMemo(() => truckOffsets(data.trucks), [data]);
  const span = offsets.at(-1) + data.trucks.at(-1).vehicle.W * S;
  const center = new THREE.Vector3(2.6, 0.4, span / 2);
  // looking in through the doors, so the first-stop boxes face the camera
  return (
    <Canvas camera={{ position: [15.5, 10, span + 10.5], fov: 34 }} dpr={[1, 2]} shadows>
      <color attach="background" args={["#0b0f13"]} />
      <fog attach="fog" args={["#0b0f13", 18, 34]} />
      <hemisphereLight args={["#cfd8e3", "#1a1f26", 0.55]} />
      <directionalLight position={[6, 12, 4]} intensity={1.6} castShadow
        shadow-mapSize={[2048, 2048]} shadow-camera-left={-12} shadow-camera-right={12}
        shadow-camera-top={12} shadow-camera-bottom={-12} />
      <Dock span={span} />
      {data.trucks.map((truck, i) => (
        <group key={truck.name} position={[0, 0, offsets[i]]}>
          <Truck truck={truck} stops={data.meta.stops} count={loaded[i]}
            active={selected === i} onSelect={() => onSelect(i)} />
        </group>
      ))}
      <CameraRig target={center} />
    </Canvas>
  );
}

function CameraRig({ target }) {
  const ref = useRef();
  return <OrbitControls ref={ref} target={target} makeDefault enableDamping
    minDistance={4} maxDistance={26} maxPolarAngle={Math.PI * 0.47} />;
}

function Dock({ span }) {
  return (
    <group>
      <mesh rotation-x={-Math.PI / 2} position={[3.5, -0.62, span / 2]} receiveShadow>
        <planeGeometry args={[34, 30]} />
        <meshStandardMaterial color="#12171c" roughness={0.95} />
      </mesh>
      {/* bay lines painted on the yard floor */}
      <gridHelper args={[34, 34, "#1d252d", "#171d23"]} position={[3.5, -0.615, span / 2]} />
    </group>
  );
}

function Truck({ truck, stops, count, active, onSelect }) {
  const v = truck.vehicle;
  const L = v.L * S, W = v.W * S, H = v.H * S;
  const full = Math.floor(count);
  const stats = loadStats(truck, full);
  const wheelY = -0.62 + 0.42;
  return (
    <group>
      {/* cargo floor (a deck at y=0) and the open box outline */}
      <mesh position={[L / 2, -0.06, W / 2]} receiveShadow castShadow
        onClick={(e) => { e.stopPropagation(); onSelect(); }}>
        <boxGeometry args={[L, 0.12, W]} />
        <meshStandardMaterial color={active ? "#2a333c" : "#20272e"} roughness={0.8} />
      </mesh>
      <lineSegments position={[L / 2, H / 2, W / 2]}>
        <edgesGeometry args={[new THREE.BoxGeometry(L, H, W)]} />
        <lineBasicMaterial color={active ? "#ffd23f" : "#4b5763"} transparent opacity={active ? 0.9 : 0.6} />
      </lineSegments>
      {/* cab wall and cab */}
      <mesh position={[-0.02, H / 2, W / 2]}>
        <boxGeometry args={[0.04, H, W]} />
        <meshStandardMaterial color="#2c353e" transparent opacity={0.55} />
      </mesh>
      <mesh position={[-0.95, 0.55, W / 2]} castShadow onClick={(e) => { e.stopPropagation(); onSelect(); }}>
        <boxGeometry args={[1.6, 1.9, W * 0.96]} />
        <meshStandardMaterial color={active ? "#3a4652" : "#2b333b"} roughness={0.6} metalness={0.2} />
      </mesh>
      <Wheels x={v.front_axle_x * S} W={W} y={wheelY} />
      <Wheels x={v.rear_axle_x * S} W={W} y={wheelY} />
      <Html position={[-0.95, 1.75, W / 2]} center transform={false} zIndexRange={[10, 0]}>
        <button className={"yard-tag" + (active ? " is-active" : "")} onClick={onSelect}>
          {truckCode(truck.name)}
        </button>
      </Html>
      {truck.boxes.slice(0, Math.ceil(count)).map((b, i) => (
        <Box key={i} b={b} color={stopColor(b.stop, stops)}
          fall={i === full ? 1 - (count - full) : 0} />
      ))}
      {active && stats.cog != null && <CogMarker truck={truck} stats={stats} />}
    </group>
  );
}

function Wheels({ x, W, y }) {
  return [0.12, W - 0.12].map((z) => (
    <mesh key={z} position={[x, y, z]} rotation-x={Math.PI / 2} castShadow>
      <cylinderGeometry args={[0.42, 0.42, 0.26, 24]} />
      <meshStandardMaterial color="#0f1317" roughness={0.9} />
    </mesh>
  ));
}

const hatch = (() => {
  // diagonal hatching marks fragile boxes, like the handling stripes on cartons
  const c = document.createElement("canvas");
  c.width = c.height = 64;
  const g = c.getContext("2d");
  g.fillStyle = "#ffffff";
  g.fillRect(0, 0, 64, 64);
  g.strokeStyle = "rgba(10,14,18,0.55)";
  g.lineWidth = 7;
  for (let i = -64; i < 128; i += 22) {
    g.beginPath(); g.moveTo(i, 0); g.lineTo(i + 64, 64); g.stroke();
  }
  const tex = new THREE.CanvasTexture(c);
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(2, 2);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
})();

function Box({ b, color, fall }) {
  const ref = useRef();
  const size = [b.l * S, b.h * S, b.w * S];
  const home = [(b.x + b.l / 2) * S, (b.z + b.h / 2) * S, (b.y + b.w / 2) * S];
  useFrame(() => {
    if (ref.current) ref.current.position.y = home[1] + DROP * fall * fall;
  });
  return (
    <mesh ref={ref} position={home} castShadow receiveShadow>
      <boxGeometry args={size} />
      <meshStandardMaterial color={color} roughness={0.72} map={b.fragile ? hatch : null}
        transparent={fall > 0} opacity={fall > 0 ? 1 - fall * 0.6 : 1} />
      <Edges color="#0b0f13" threshold={15} />
    </mesh>
  );
}

function CogMarker({ truck, stats }) {
  const v = truck.vehicle;
  const x = stats.cog * S, W = v.W * S, H = v.H * S;
  return (
    <group position={[x, 0, W / 2]}>
      <mesh position={[0, H / 2 + 0.3, 0]}>
        <cylinderGeometry args={[0.012, 0.012, H + 0.6, 8]} />
        <meshBasicMaterial color="#ffd23f" />
      </mesh>
      <mesh position={[0, H + 0.62, 0]}>
        <sphereGeometry args={[0.07, 16, 16]} />
        <meshBasicMaterial color="#ffd23f" />
      </mesh>
      <Html position={[0, H + 0.95, 0]} center zIndexRange={[10, 0]}>
        <div className="cog-tag">CG {(stats.cog / 100).toFixed(2)} m · {kg(stats.weight)}</div>
      </Html>
    </group>
  );
}
