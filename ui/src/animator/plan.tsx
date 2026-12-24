/** The wiring plan and the parts list of a figure, drawn from its own data, for printing. */
import type { ComponentChildren } from "preact";
import "./plan.css";
import type { Figure, Motor, Servo, SignalInfo } from "./types";

const RED = "#cf222e", BLACK = "#1f2328", ORANGE = "#d4700a", GREEN = "#1a7f37", BLUE = "#0969da", GREY = "#57606a", PCB = "#0b6e75", VIOLET = "#6639ba";
type P = [number, number];
const path = (...p: P[]) => "M" + p.map((q) => q.join(" ")).join(" L");
const Wire = ({ at, c, w = 2, dash }: { at: P[]; c: string; w?: number; dash?: string }) => <path d={path(...at)} fill="none" stroke={c} stroke-width={w} stroke-linejoin="round" stroke-linecap="round" stroke-dasharray={dash} />;
const Dot = ({ at: [x, y], c }: { at: P; c: string }) => <circle cx={x} cy={y} r={3.4} fill={c} />;
const T = ({ x, y, s = 11, b, c, end, mid, children }: { x: number; y: number; s?: number; b?: boolean; c?: string; end?: boolean; mid?: boolean; children?: ComponentChildren }) => <text x={x} y={y} font-size={s} font-weight={b ? 700 : 400} style={c ? { fill: c } : {}} text-anchor={end ? "end" : mid ? "middle" : "start"}>{children}</text>;
/** Text on a small white ground, so that wires do not run through it. */
const Tab = ({ x, y, text, c, s = 9.5 }: { x: number; y: number; text: string; c: string; s?: number }) => <g><rect x={x - (text.length * s * 0.6) / 2 - 4} y={y - s * 0.8} width={text.length * s * 0.6 + 8} height={s * 1.6} rx={3} fill="#fff" stroke={c} stroke-width={1} /><T x={x} y={y + s * 0.36} s={s} mid c={c}>{text}</T></g>;

const CONTROLLER: Record<string, { name: string; ground: string; sda: string; scl: string; five: string; stop: string }> = {
  arduino: { name: "Arduino Uno or Nano", ground: "GND", sda: "A4", scl: "A5", five: "5V", stop: "D2" }, mega: { name: "Arduino Mega 2560", ground: "GND", sda: "D20", scl: "D21", five: "5V", stop: "D2" },
  pico: { name: "Raspberry Pi Pico", ground: "GND", sda: "GP4", scl: "GP5", five: "3V3", stop: "GP2" }, esp32: { name: "ESP32 DevKit", ground: "GND", sda: "IO21", scl: "IO22", five: "3V3", stop: "IO33" },
};
export const supplyFor = (motors: Motor[], servos: Record<string, Servo>) => {
  const s = motors.map((m) => servos[m.servo]), sum = s.reduce((a, x) => a + x.stall, 0), want = Math.max(0.4 * sum, 1.3 * Math.max(0, ...s.map((x) => x.stall)));
  return { sum: Math.round(sum * 10) / 10, amps: [3, 5, 10, 15, 20, 30, 40, 60, 80, 100].find((a) => a >= want) ?? Math.ceil(want), volts: s.some((x) => x.id !== "sg90" && x.id !== "mg90s") ? 6 : 5 };
};
/** How far a movement goes, in words for the workshop. */
function range(m: Motor, signals: Record<string, SignalInfo>): string {
  const s = signals[m.follows[0]?.[0] ?? ""], a = m.points[0][0], b = m.points[m.points.length - 1][0];
  return !s ? "" : a < 0 && !s.unit ? "both ways" : s.unit ? `${Math.round(a)}° to ${b > 0 ? "+" : ""}${Math.round(b)}°` : "0 to 100 %";
}
const travel = (m: Motor, s: Servo) => Math.round(Math.abs(m.ends[1] - m.ends[0]) / ((s.hi - s.lo) / s.deg));

function ServoRow({ m, y, from, plus, minus, x, servos, signals, cable, pitch }: { m: Motor; y: number; from: number; plus: number; minus: number; x: number; servos: Record<string, Servo>; signals: Record<string, SignalInfo>; cable: boolean; pitch: number }) {
  const s = servos[m.servo], big = s.stall > 2, w = big ? 40 : 32, h = big ? 24 : 19;
  return <g>
    <Wire at={[[from, y - 6], [x, y - 6]]} c={ORANGE} />
    {cable ? <><Wire at={[[from, y], [x, y]]} c={RED} w={1.6} /><Wire at={[[from, y + 6], [x, y + 6]]} c={BLACK} w={1.6} /></>
      : <><Dot at={[plus, y]} c={RED} /><Wire at={[[plus, y], [x, y]]} c={RED} /><Dot at={[minus, y + 6]} c={BLACK} /><Wire at={[[minus, y + 6], [x, y + 6]]} c={BLACK} /></>}
    <rect x={x} y={y - 10} width={8} height={20} rx={1.5} fill={BLACK} />
    <rect x={x + 10} y={y - h / 2} width={w} height={h} rx={3} fill={big ? "#d0d7de" : "#ddf4ff"} stroke={BLACK} stroke-width={1.3} /><circle cx={x + 10 + w * 0.7} cy={y} r={h * 0.3} fill="#fff" stroke={BLACK} stroke-width={1.3} /><path d={`M${x + 10 + w * 0.7} ${y} l${h * 0.55} ${-h * 0.6}`} stroke={BLACK} stroke-width={2.4} stroke-linecap="round" />
    <T x={x + 60} y={y - (pitch > 41 ? 3 : 2)} s={11} b>{m.name}</T><T x={x + 60} y={y + 11} s={9} c={GREY}>{s.name.replace(/ \(.*| or .*|,.*/, "")}, {range(m, signals)}</T>
  </g>;
}
/** A resistor and a light. */
const LampRow = ({ y, from, x, minus, name }: { y: number; from: number; x: number; minus: number; name: string }) => <g>
  <Wire at={[[from, y], [x - 34, y]]} c={VIOLET} /><path d={`M${x - 34} ${y} l4 -6 l6 12 l6 -12 l6 12 l6 -12 l4 6`} fill="none" stroke={VIOLET} stroke-width={1.8} stroke-linejoin="round" /><T x={x - 18} y={y - 11} s={8.5} mid c={GREY}>330 Ω</T>
  <Wire at={[[x - 2, y], [x + 10, y]]} c={VIOLET} /><circle cx={x + 21} cy={y} r={11} fill="#fff8c5" stroke={BLACK} stroke-width={1.3} /><path d={`M${x + 16} ${y - 6} v12 l10 -6 z M${x + 27} ${y - 6} v12`} fill="#fff" stroke={BLACK} stroke-width={1.3} />
  <Wire at={[[x + 32, y], [x + 42, y], [x + 42, y + 17], [minus, y + 17]]} c={BLACK} w={1.6} /><Dot at={[minus, y + 17]} c={BLACK} />
  <T x={x + 60} y={y - 1} s={11} b>{name}</T><T x={x + 60} y={y + 11} s={9} c={GREY}>LED with resistor; may be left out</T>
</g>;

function Controller({ kind, x, y, w, h, pins }: { kind: string; x: number; y: number; w: number; h: number; pins: { y: number; name: string; left?: boolean }[] }) {
  const c = CONTROLLER[kind] ?? CONTROLLER.arduino;
  return <g>
    <rect x={x} y={y} width={w} height={h} rx={9} fill={PCB} /><rect x={x + w * 0.3} y={y - 7} width={36} height={24} rx={2} fill="#c9d1d9" stroke={BLACK} stroke-width={1.2} />
    <g style={{ writingMode: "vertical-rl" }}><text x={x + w / 2 - (pins.some((p) => p.left) ? 0 : 12)} y={y + h / 2} font-size={13} font-weight={700} text-anchor="middle" style={{ fill: "#fff" }}>{c.name}</text></g>
    {pins.map((p) => <g key={`${p.name}${p.y}`}><circle cx={p.left ? x : x + w} cy={p.y} r={4.6} fill="#ffd33d" stroke={BLACK} stroke-width={1.1} /><T x={p.left ? x + 9 : x + w - 9} y={p.y + 4} s={11} b end={!p.left} c="#ffffff">{p.name}</T></g>)}
  </g>;
}
function Supply({ x, y, volts, amps, stop }: { x: number; y: number; volts: number; amps: number; stop: boolean }) {
  return <g>
    <rect x={x} y={y} width={136} height={76} rx={6} fill="#f6f8fa" stroke={BLACK} stroke-width={1.6} /><T x={x + 60} y={y + 20} s={11} b mid>Motor supply</T><T x={x + 60} y={y + 39} s={15} b mid>{volts} V, {amps} A</T><T x={x + 60} y={y + 54} s={9} mid c={GREY}>{stop ? "or stronger" : "5 V plug-in supply"}</T>
    <circle cx={x + 136} cy={y + 22} r={5.5} fill={RED} stroke={BLACK} /><circle cx={x + 136} cy={y + 56} r={5.5} fill={BLACK} /><T x={x + 126} y={y + 26} s={13} b end c={RED}>+</T><T x={x + 126} y={y + 60} s={13} b end>−</T>
  </g>;
}
const Computer = ({ x, y }: { x: number; y: number }) => <g><rect x={x} y={y} width={132} height={60} rx={6} fill="#fff" stroke={BLACK} stroke-width={1.6} /><path d={`M${x + 34} ${y + 60} h64 l8 11 h-80 z`} fill="#d0d7de" stroke={BLACK} stroke-width={1.4} /><T x={x + 66} y={y + 26} s={11} b mid>PC</T><T x={x + 66} y={y + 42} s={9} mid c={GREY}>OpenAvatar Animator</T></g>;
const Capacitor = ({ x, y, h, text }: { x: number; y: number; h: number; text: string }) => <g><Wire at={[[x, y], [x, y + h / 2 - 4]]} c={RED} w={1.6} /><Wire at={[[x, y + h / 2 + 4], [x, y + h]]} c={BLACK} w={1.6} /><Wire at={[[x - 12, y + h / 2 - 4], [x + 12, y + h / 2 - 4]]} c={BLACK} w={2.6} /><path d={`M${x - 12} ${y + h / 2 + 7} q12 -6 24 0`} fill="none" stroke={BLACK} stroke-width={2.6} /><T x={x + 17} y={y + h / 2 + 4} s={9}>{text}</T></g>;

interface Data { figure: Figure; servos: Record<string, Servo>; signals: Record<string, SignalInfo> }

/** Motors straight on the pins of the controller. */
function Direct({ figure: f, servos, signals }: Data) {
  const b = f.boards[0], c = CONTROLLER[b.kind] ?? CONTROLLER.arduino, list = f.motors.filter((m) => m.on), lamps = f.lamps, n = list.length + lamps.length, pitch = Math.min(56, 470 / Math.max(6, n)), top = 58, y = (i: number) => top + i * pitch, power = supplyFor(list, servos);
  const X = 230, W = 130, right = X + W, plus = 520, minus = 548, x = 690, floor = 640, rail = 586;
  const high = y(n - 1) + 46;
  return <svg viewBox="0 0 1080 660" preserveAspectRatio="xMidYMid meet">
    <Computer x={26} y={40} /><Wire at={[[158, 70], [X + 57, 70 - 45], [X + 57, 34]].slice(0, 1).concat([[194, 70], [194, 14], [X + 57, 14], [X + 57, 34]]) as P[]} c={GREY} w={4} /><T x={98} y={134} s={9} mid c={GREY}>USB cable, also feeds the Arduino</T>
    <Wire at={[[plus, y(0)], [plus, rail]]} c={RED} w={3.4} /><Wire at={[[minus, y(0) + 6], [minus, floor - 20]]} c={BLACK} w={3.4} />
    <T x={plus} y={y(0) - 20} s={11} b mid c={RED}>+{power.volts} V</T><T x={minus + 14} y={y(0) - 20} s={11} b mid>GND</T>
    {list.map((m, i) => <ServoRow key={m.id} m={m} y={y(i)} from={right} plus={plus} minus={minus} x={x} servos={servos} signals={signals} cable={false} pitch={pitch} />)}
    {lamps.map((l, i) => <LampRow key={l.id} y={y(list.length + i)} from={right} x={x} minus={minus} name={l.name} />)}
    <Controller kind={b.kind} x={X} y={top - 26} w={W} h={high - top + 30} pins={[...list.map((m, i) => ({ y: y(i) - 6, name: m.port })), ...lamps.map((l, i) => ({ y: y(list.length + i), name: l.port })), { y: high - 14, name: c.ground }]} />
    <Wire at={[[right, high - 14], [minus, high - 14]]} c={BLACK} w={3} /><Dot at={[minus, high - 14]} c={BLACK} /><Tab x={440} y={high - 14} text="must be joined" c={BLACK} />
    <Supply x={150} y={rail - 22} volts={power.volts} amps={power.amps} stop={false} />
    <Wire at={[[286, rail], [330, rail]]} c={RED} w={3.4} /><g><circle cx={334} cy={rail} r={3.6} fill={RED} /><circle cx={372} cy={rail} r={3.6} fill={RED} /><Wire at={[[334, rail], [368, rail - 17]]} c={RED} w={3.4} /><path d={`M352 ${rail - 12} v-15 m-13 0 h26`} stroke={RED} stroke-width={3.4} stroke-linecap="round" /><T x={352} y={rail - 34} s={10} b mid c={RED}>Switch = stop</T></g>
    <Wire at={[[372, rail], [plus, rail]]} c={RED} w={3.4} /><Wire at={[[286, floor - 20], [minus, floor - 20]]} c={BLACK} w={3.4} />
    <Capacitor x={436} y={rail} h={floor - 20 - rail} text="1000 µF, 10 V" /><Dot at={[436, rail]} c={RED} /><Dot at={[436, floor - 20]} c={BLACK} />
    <path d={`M94 ${rail + 6} v20 h-16 v-20 z M94 ${rail + 16} H150 M78 ${rail + 11} h-9 M78 ${rail + 21} h-9`} fill="#fff" stroke={BLACK} stroke-width={2} /><T x={122} y={rail + 8} s={9} mid>230 V</T>
    <g transform={`translate(${x}, ${rail - 4})`}><T x={0} y={0} s={9.5} b>Servo plug:</T><rect x={86} y={-10} width={9} height={9} fill={ORANGE} /><T x={99} y={-2} s={9.5}>signal (orange, yellow or white)</T><rect x={86} y={5} width={9} height={9} fill={RED} /><T x={99} y={13} s={9.5}>+ (red, in the middle)</T><rect x={86} y={20} width={9} height={9} fill={BLACK} /><T x={99} y={28} s={9.5}>GND (brown or black)</T></g>
  </svg>;
}

/** Motors on one or more servo boards (PCA9685). Strong motors get their supply from fused terminals, not through the board. */
function Expanded({ figure: f, servos, signals }: Data) {
  const b = f.boards[0], c = CONTROLLER[b.kind] ?? CONTROLLER.arduino, on = f.motors.filter((m) => m.on), power = supplyFor(on, servos), stop = b.estop !== "none", lamp = f.lamps.find((l) => /^(D|GP|IO)/.test(l.port)), push = f.buttons[0];
  const cols = [1, 2, 3, 4].map((e) => on.filter((m) => m.port.startsWith(`${e}.`)).sort((p, q) => +p.port.split(".")[1] - +q.port.split(".")[1])).filter((l) => l.length);
  const most = Math.max(...cols.map((l) => l.length)), top = 46, foot = 584, pitch = Math.min(46, (foot - 62 - top) / (most - 0.4)), y = (i: number) => top + i * pitch, wide = (1080 - 262) / cols.length, main = 676, floor = 704, X = 100, W = 100, cy = 128, H = 236;
  const x0 = (i: number) => 262 + i * wide, BW = 58, rails = (i: number): P => [x0(i) + BW + 40, x0(i) + BW + 60], end = cols.length - 1;
  const right: [string, string, string][] = [[c.five, RED, "VCC"], [c.sda, GREEN, "SDA"], [c.scl, BLUE, "SCL"], [c.ground, BLACK, "GND"]], py = (k: number) => cy + 34 + k * 26, bus = (k: number) => 602 + k * 12, bx = (k: number) => 212 + k * 9, tap = (i: number, k: number) => x0(i) + 8 + k * 14;
  const pad = (x: number, yy: number, name: string, dx: number, dy: number, anchor: "start" | "middle" | "end") => <g key={name + x + yy}><circle cx={x} cy={yy} r={4.6} fill="#ffd33d" stroke={BLACK} stroke-width={1.1} /><text x={x + dx} y={yy + dy} font-size={11} font-weight={700} text-anchor={anchor} style={{ fill: "#fff" }}>{name}</text></g>;
  return <svg viewBox={`0 0 ${cols.length > 1 ? 1080 : 700} 736`} preserveAspectRatio="xMidYMid meet">
    <Computer x={84} y={8} /><Wire at={[[150, 80], [150, cy - 6]]} c={GREY} w={4} /><T x={161} y={105} s={9} c={GREY}>USB cable</T>

    {right.map(([, colour, name], k) => <g key={name}>
      <Wire at={[[X + W, py(k)], [bx(k), py(k)], [bx(k), bus(k)], [tap(end, k), bus(k)], [tap(end, k), foot]]} c={colour} w={1.9} />
      {cols.slice(0, -1).map((_, i) => <g key={i}><Wire at={[[tap(i, k), bus(k)], [tap(i, k), foot]]} c={colour} w={1.9} /><Dot at={[tap(i, k), bus(k)]} c={colour} /></g>)}
    </g>)}
    {cols.map((list, i) => {
      const [plus, minus] = rails(i), x = minus + 34, from = x0(i) + BW, e = +list[0].port.split(".")[0], first = list.findIndex((m) => servos[m.servo].direct), begin = first < 0 ? foot - 40 : y(first), amps = supplyFor(list, servos).amps;
      return <g key={i}>
        <Wire at={[[plus, begin], [plus, main]]} c={RED} w={3.2} /><Wire at={[[minus, begin + 6], [minus, floor]]} c={BLACK} w={3.2} /><Dot at={[plus, main]} c={RED} /><Dot at={[minus, floor]} c={BLACK} />
        <Wire at={[[from, foot - 34], [plus, foot - 34]]} c={RED} w={2.6} /><Dot at={[plus, foot - 34]} c={RED} /><Wire at={[[from, foot - 16], [minus, foot - 16]]} c={BLACK} w={2.6} /><Dot at={[minus, foot - 16]} c={BLACK} />
        {list.map((m, k) => <ServoRow key={m.id} m={m} y={y(k)} from={from} plus={plus} minus={minus} x={x} servos={servos} signals={signals} cable={!servos[m.servo].direct} pitch={pitch} />)}
        <rect x={x0(i)} y={top - 24} width={BW} height={foot - top + 24} rx={6} fill="#23548a" /><g style={{ writingMode: "vertical-rl" }}><text x={x0(i) + 16} y={(top + foot) / 2 - 20} font-size={11.5} font-weight={700} text-anchor="middle" style={{ fill: "#fff" }}>Servo board {e}: PCA9685, address 0x{(63 + e).toString(16)}</text></g>
        {list.map((m, k) => <g key={m.id}><rect x={from - 5} y={y(k) - 11} width={10} height={22} rx={1.5} fill="#ffd33d" stroke={BLACK} stroke-width={1} /><T x={from - 9} y={y(k) + 4} s={11} b end c="#ffffff">{m.port.split(".")[1]}</T></g>)}
        <T x={from - 5} y={foot - 30} s={9} b end c="#ffffff">V+</T><T x={from - 5} y={foot - 12} s={9} b end c="#ffffff">GND</T>
        <rect x={plus - 6} y={main - 32} width={12} height={24} rx={2} fill="#fff" stroke={BLACK} stroke-width={1.4} /><Wire at={[[plus, main - 32], [plus, main - 8]]} c={RED} /><T x={plus - 11} y={main - 16} s={10} end b>{amps} A</T>
        {e > 1 && <T x={x0(i) - 6} y={top - 30} s={9} c={GREY}>solder bridge {e === 2 ? "A0" : e === 3 ? "A1" : "A0 and A1"} closed</T>}
      </g>;
    })}

    <rect x={X} y={cy} width={W} height={H} rx={9} fill={PCB} /><rect x={132} y={cy - 7} width={36} height={24} rx={2} fill="#c9d1d9" stroke={BLACK} stroke-width={1.2} />
    <g style={{ writingMode: "vertical-rl" }}><text x={X + 50} y={cy + H / 2 + 6} font-size={12} font-weight={700} text-anchor="middle" style={{ fill: "#fff" }}>{c.name}</text></g>
    {right.map(([pin], k) => pad(X + W, py(k), pin, -9, 4, "end"))}
    {right.map(([, colour, name], k) => <g key={name}><rect x={bx(3) + 6} y={bus(k) - 5} width={19} height={10} fill="#fff" /><T x={bx(3) + 8} y={bus(k) + 3} s={8.5} c={colour}>{name}</T></g>)}

    {(lamp || push) && <Wire at={[[X, cy + 196], [30, cy + 196], [30, lamp ? cy + 74 : cy + 132]]} c={BLACK} w={1.8} />}
    {lamp && <g><Wire at={[[X, cy + 60], [78, cy + 60]]} c={VIOLET} /><path d={`M78 ${cy + 60} l-3 -6 l-5 12 l-5 -12 l-5 12 l-5 -12 l-3 6`} fill="none" stroke={VIOLET} stroke-width={1.8} stroke-linejoin="round" /><Wire at={[[52, cy + 60], [41, cy + 60]]} c={VIOLET} /><circle cx={30} cy={cy + 60} r={11} fill="#fff8c5" stroke={BLACK} stroke-width={1.3} /><path d={`M35 ${cy + 54} v12 l-10 -6 z M24 ${cy + 54} v12`} fill="#fff" stroke={BLACK} stroke-width={1.3} /><T x={16} y={cy + 42} s={9} b>{lamp.name}</T><T x={52} y={cy + 80} s={8.5} c={GREY}>330 Ω</T></g>}
    {push && <g><Wire at={[[X, cy + 132], [72, cy + 132]]} c={VIOLET} /><Wire at={[[50, cy + 132], [30, cy + 132]]} c={BLACK} w={1.8} /><Dot at={[30, cy + 132]} c={BLACK} /><circle cx={72} cy={cy + 132} r={2.8} fill={BLACK} /><circle cx={50} cy={cy + 132} r={2.8} fill={BLACK} /><path d={`M46 ${cy + 125} h30 M61 ${cy + 125} v-7 m-6 0 h12`} stroke={BLACK} stroke-width={2.2} stroke-linecap="round" /><T x={36} y={cy + 151} s={9} b>Push: {push.do === "greet" ? "greet" : push.do.startsWith("show") ? "show" : push.do}</T></g>}
    {lamp && pad(X, cy + 60, lamp.port, 9, 4, "start")}{push && pad(X, cy + 132, push.port, 9, 4, "start")}{(lamp || push) && pad(X, cy + 196, c.ground, 9, 4, "start")}

    {stop ? <g>
      <Wire at={[[124, cy + H], [124, 500]]} c={GREEN} w={1.9} /><Wire at={[[164, cy + H], [164, 500]]} c={BLACK} w={1.9} />{pad(124, cy + H, c.stop, 0, -9, "middle")}{pad(164, cy + H, c.ground, 0, -9, "middle")}
      <rect x={34} y={500} width={150} height={58} rx={6} fill="#fff5f5" stroke={RED} stroke-width={1.6} /><circle cx={78} cy={529} r={18} fill={RED} stroke={BLACK} stroke-width={1.3} /><T x={104} y={526} s={11} b>Emergency</T><T x={104} y={541} s={11} b>stop</T>
      <T x={112} y={486} s={8.5} end c={GREY}>contact 2</T><T x={80} y={574} s={8.5} c={GREY}>contact 1:</T><T x={80} y={586} s={8.5} c={GREY}>by an electrician</T>
      <Wire at={[[48, 606], [48, 558]]} c={BLACK} w={2.2} /><Wire at={[[72, 558], [72, main - 24]]} c={BLACK} w={2.2} />
    </g> : <Wire at={[[48, 606], [72, 606], [72, main - 24]]} c={BLACK} w={2.2} />}
    <path d="M38 622 v-16 h20 v16 z M43 622 v9 M53 622 v9" fill="#fff" stroke={BLACK} stroke-width={2} /><T x={26} y={616} s={9} end>230 V</T>
    <Supply x={40} y={main - 24} volts={power.volts} amps={power.amps} stop />
    <Wire at={[[176, main], [rails(end)[0], main]]} c={RED} w={3.4} /><Wire at={[[176, main + 34], [176, floor], [rails(end)[1], floor]]} c={BLACK} w={3.4} />
  </svg>;
}

export function Schematic(d: Data) { return d.figure.boards[0] && d.figure.motors.some((m) => /^\d\.\d/.test(m.port)) ? <Expanded {...d} /> : <Direct {...d} />; }

// ---------------------------------------------------------------- the second sheet: tables, parts, care
const own = (kind: string) => kind in CONTROLLER;
export function parts({ figure: f, servos }: Data): [string, string][] {
  const on = f.motors.filter((m) => m.on), power = supplyFor(on, servos), count = new Map<string, number>(), out: [string, string][] = [], strong = on.some((m) => servos[m.servo].direct), boards = f.boards.filter((b) => own(b.kind)), big = power.amps > 10;
  for (const m of on) count.set(m.servo, (count.get(m.servo) ?? 0) + 1);
  for (const b of f.boards) if (b.kind !== "simulated") out.push(["1", own(b.kind) ? `${CONTROLLER[b.kind].name} with USB cable` : b.name]);
  const e = boards.reduce((a, b) => a + b.expanders, 0); if (e) out.push([`${e}`, "servo board PCA9685, 16 sockets"]);
  for (const s of Object.values(servos)) if (count.has(s.id)) out.push([`${count.get(s.id)}`, `servo ${s.name.replace(" (micro, plastic gears)", " or MG90S (micro)")}${s.torque && s.direct && !s.name.includes("kg·cm") ? `, ${s.torque} kg·cm` : ""}`]);
  if (!boards.length) return out;
  out.push(["1", big ? `motor supply ${power.volts} V, ${power.amps} A or stronger, for example Mean Well RSP-320-7.5 set to 6.0 V` : `motor supply ${power.volts} V, ${power.amps} A or stronger`]);
  out.push([`${Math.max(1, e)}`, `capacitor 1000 µF, 10 V, between ${e ? "V+ and GND of each servo board" : "+ and GND"}`]);
  if (e) out.push([`${e}`, "blade fuse with holder, sizes as in the drawing"]);
  if (boards.some((b) => b.estop !== "none")) out.push(["1", "emergency stop button with two contacts that open"]); else out.push(["1", "switch in the + wire of the motor supply"]);
  if (f.lamps.length) out.push([`${f.lamps.length}`, "LED with resistor 330 Ω, may be left out"]); if (f.buttons.length) out.push([`${f.buttons.length}`, "push button, may be left out"]);
  out.push(["", strong ? "terminal strips; cable 2.5 mm² for the rails, 0.75 mm² to the servos" : "breadboard or terminal strips, jumper wires"]);
  return out;
}
export function Tables(d: Data) {
  const { figure: f, servos, signals } = d, on = f.motors.filter((m) => m.on), power = supplyFor(on, servos), b = f.boards[0], expanded = on.some((m) => /^\d\.\d/.test(m.port)), strong = on.some((m) => servos[m.servo].direct), arms = on.some((m) => /shoulder|forward[LR]/i.test(m.name + m.follows.map((x) => x[0]).join()));
  const socket = (m: Motor) => (expanded && /^\d\./.test(m.port) ? `board ${m.port.split(".")[0]}, ${m.port.split(".")[1]}` : m.port);
  return <div class={`two ${on.length > 16 ? "dense" : ""}`}>
    <div class="tight"><h2>Motors</h2><table><thead><tr><th>Socket</th><th>Motor</th><th>Servo</th><th>Movement</th><th>Servo turns</th><th>Middle</th></tr></thead><tbody>
      {on.map((m) => { const s = servos[m.servo], mid = m.points.length > 2 ? m.points[1][1] : (m.points[0][1] + m.points[m.points.length - 1][1]) / 2; return <tr key={m.id}><td class="k">{socket(m)}</td><td class="k">{m.name}</td><td>{s.name.replace(/ \(.*|, .*/, "")}</td><td>{range(m, signals)}</td><td>{travel(m, s)}°{m.points[0][1] > m.points[m.points.length - 1][1] ? ", mirrored" : ""}</td><td>{Math.round(mid)} {s.kind === "pwm" ? "µs" : "°"}</td></tr>; })}
      {f.lamps.map((l) => <tr key={l.id}><td class="k">{l.port}</td><td class="k">{l.name}</td><td colSpan={4}>lights up while the avatar listens</td></tr>)}
      {f.buttons.map((x) => <tr key={x.port}><td class="k">{x.port}</td><td class="k">Push button</td><td colSpan={4}>{x.do === "greet" ? "the avatar greets" : "starts a show"}</td></tr>)}
    </tbody></table><p class="note">Left and right are the figure's own. Every range can be changed in the Animator; the ends set there are never passed. All servos blocked at once would take {power.sum} A; in use about two fifths of that is enough.</p></div>
    <div>
      <div><h2>Parts</h2><table><tbody>{parts(d).map(([n, t]) => <tr key={t}><td class="k">{n && `${n} ×`}</td><td>{t}</td></tr>)}</tbody></table></div>
      <div class="care"><h2>Before you switch on</h2><ul>
        {expanded && <li>The 230 V side, with contact 1 of the emergency stop, is work for an electrician.</li>}
        {expanded && <li>Set the motor supply to {power.volts}.0 V with a meter before the first servo is connected.</li>}
        <li>Never feed servos from the {CONTROLLER[b?.kind]?.five ?? "5V"} pin of the {b?.kind === "pico" ? "Pico" : b?.kind === "esp32" ? "ESP32" : "Arduino"}. They need their own supply.</li>
        <li>Join the GND of the motor supply with the GND of the {b?.kind === "pico" ? "Pico" : b?.kind === "esp32" ? "ESP32" : "Arduino"}.</li>
        <li>Mount the servo horns only when the Animator holds all servos in the middle.</li>
        {!expanded && <li>Fewer servos? Connect the ones you have, in any number.</li>}
        {strong && arms && <li>Shoulders: weight of the whole arm in kg × distance of its centre from the shoulder in cm × 2 must stay below the kg·cm of the servo.</li>}
        {strong && <li>Keep visitors out of reach of the figure while it moves.</li>}
      </ul></div>
    </div>
  </div>;
}
/** Everything about one figure, ready to print. */
export function Plan(d: Data & { note?: string }) {
  const f = d.figure, head = (what: string) => <header><h1>{f.name}</h1><span>{what}</span></header>, foot = (n: number) => <footer><span>OpenAvatar Animator{d.note ? `, ${d.note}` : ""}</span><span>{n} / 2</span></footer>;
  return <><section class="sheet">{head("Wiring plan")}<Schematic {...d} />{foot(1)}</section><section class="sheet">{head("Motors and parts")}<Tables {...d} />{foot(2)}</section></>;
}
