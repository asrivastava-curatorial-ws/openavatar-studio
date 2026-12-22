/** The settings of a display, used by the Studio and by the Runner on site. */
import { useRef } from "preact/hooks";
import type { StageSettings } from "./protocol";
import { Button, Card, Choice, Field, Icon, Select, Slider, Toggle } from "./ui";
import { straight } from "../stage/warp";

type Set = (p: Partial<StageSettings>) => void;
export const LAYOUTS: { id: StageSettings["layout"]; title: string; text: string; icon: string }[] = [
  { id: "screen", title: "Screen or projector", text: "Avatar, captions and buttons. Also for tablets and headsets.", icon: "screen" }, { id: "stereo", title: "3D screen or projector", text: "A picture for each eye, seen through 3D glasses", icon: "copy" },
  { id: "hologram", title: "Hologram, one pane", text: "Reflected in one tilted sheet of glass or acrylic", icon: "avatar" }, { id: "pyramid", title: "Hologram pyramid", text: "Four pictures, the same face on every side", icon: "engine" },
  { id: "sides", title: "Pyramid, true sides", text: "Visitors walk around and see the back", icon: "engine" }, { id: "fan", title: "LED fan", text: "Round picture on black", icon: "gear" }, { id: "transparent", title: "Transparent", text: "No background, to lay over other pictures", icon: "copy" }];
export const layoutName = (id: string) => LAYOUTS.find((l) => l.id === id)?.title ?? id;
const isPlain = (s: StageSettings) => s.layout !== "screen" && s.layout !== "transparent", isFour = (s: StageSettings) => s.layout === "pyramid" || s.layout === "sides";
const kind = (id: StageSettings["layout"]): Partial<StageSettings> => ({ layout: id, flip: id === "pyramid" || id === "sides" || id === "hologram", gap: id === "pyramid" || id === "sides" ? 0.1 : 0 });

export function KindOfDisplay({ s, up }: { s: StageSettings; up: Set }) {
  return <><Choice label="Kind of display" value={s.layout} set={(id) => up(kind(id))} options={LAYOUTS} />
    {s.layout === "stereo" && <><Field label="How the display takes 3D" hint={{ sbs: "What most 3D televisions and projectors call “Side by Side”.", "sbs-full": "Two full pictures next to each other: two projectors with polarising filters, or one screen of double width.", tab: "What 3D televisions call “Top and Bottom” or “Over-Under”.", "red-cyan": "Works on every screen with cheap paper glasses. Colours are weaker." }[s.stereo]}><Select value={s.stereo} set={(v) => up({ stereo: v as StageSettings["stereo"] })} options={[["sbs", "Side by side, half width"], ["sbs-full", "Side by side, full width"], ["tab", "Top and bottom, half height"], ["red-cyan", "Red and cyan glasses"]]} /></Field>
      <div class="form"><Slider label="Depth" value={s.depth} set={(depth) => up({ depth })} min={0} max={3} step={0.1} show={(v) => (v < 0.05 ? "flat" : `${Math.round(v * 100)} %`)} hint="100 % is natural for a life-size picture seen from about 3 metres" /><Toggle label="Swap the eyes" hint="If near things look far away" on={s.swap_eyes} set={(swap_eyes) => up({ swap_eyes })} /></div></>}</>;
}

export function Picture({ s, up }: { s: StageSettings; up: Set }) {
  const four = isFour(s), pc = (v: number) => `${Math.round(v * 100)}`;
  return <Card title="Picture"><div class="form"><Slider label="Size" value={s.scale} set={(scale) => up({ scale })} min={0.4} max={2.2} step={0.05} show={(v) => `${pc(v)} %`} /><Slider label="Left, right" value={s.offset[0]} set={(x) => up({ offset: [x, s.offset[1]] })} min={-0.6} max={0.6} step={0.02} show={pc} /><Slider label="Down, up" value={s.offset[1]} set={(y) => up({ offset: [s.offset[0], y] })} min={-0.6} max={0.6} step={0.02} show={pc} />
    {four && <Slider label="Gap in the middle" value={s.gap} set={(gap) => up({ gap })} min={0} max={0.4} step={0.01} show={(v) => `${pc(v)} %`} hint="As wide as the small end of the pyramid" />}
    <Field label={four ? "Heads point" : "Turn picture"}><Select value={String(s.rotate)} set={(r) => up({ rotate: +r })} options={four ? [["0", "outwards (screen lies flat below)"], ["180", "inwards (screen hangs above)"]] : [["0", "Upright"], ["90", "Quarter turn right"], ["180", "Upside down"], ["270", "Quarter turn left"]]} /></Field>{!isPlain(s) && <Field label="Highlight colour"><input type="color" value={s.accent} onInput={(e) => up({ accent: (e.target as HTMLInputElement).value })} /></Field>}
    <div class="full"><Toggle label="Mirror the picture" hint="Needed for most holograms, because glass shows everything reversed. Also for projection from behind." on={s.flip} set={(flip) => up({ flip })} /></div></div>
    <details open={!straight(s.corners)}><summary>Corners, for a projector that stands at an angle</summary><Corners c={s.corners} set={(corners) => up({ corners })} /></details></Card>;
}

/** Drag each corner to where the picture should end. */
function Corners({ c, set }: { c: number[]; set: (c: number[]) => void }) {
  const W = 320, H = 180, M = 60, svg = useRef<SVGSVGElement>(null), grip = useRef(-1), base = [[0, 0], [1, 0], [1, 1], [0, 1]], at = base.map(([x, y], i) => [M + (x + c[i * 2]) * W, M + (y + c[i * 2 + 1]) * H]);
  const put = (i: number, x: number, y: number) => set(c.map((v, k) => (k === i * 2 ? clip(x) : k === i * 2 + 1 ? clip(y) : v))), clip = (v: number) => Math.round(Math.min(0.45, Math.max(-0.45, v)) * 1000) / 1000;
  const move = (e: PointerEvent) => { const i = grip.current; if (i < 0) return; const r = svg.current!.getBoundingClientRect(), k = (W + 2 * M) / r.width; put(i, ((e.clientX - r.left) * k - M) / W - base[i][0], ((e.clientY - r.top) * k - M) / H - base[i][1]); };
  const keys = (i: number) => (e: KeyboardEvent) => { const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key]; if (!d) return; e.preventDefault(); const q = e.shiftKey ? 0.01 : 0.001; put(i, c[i * 2] + d[0] * q, c[i * 2 + 1] + d[1] * q); };
  return <div class="corners"><svg ref={svg} viewBox={`0 0 ${W + 2 * M} ${H + 2 * M}`} onPointerMove={move} onPointerUp={() => { grip.current = -1; }}><rect x={M} y={M} width={W} height={H} fill="none" stroke="#484f58" stroke-dasharray="5 5" /><polygon points={at.map((p) => p.join(",")).join(" ")} fill="#58a6ff22" stroke="#58a6ff" stroke-width="2" />
    {at.map(([x, y], i) => <circle key={i} cx={x} cy={y} r="13" tabIndex={0} role="slider" aria-label={["Top left", "Top right", "Bottom right", "Bottom left"][i]} aria-valuetext={`${c[i * 2]}, ${c[i * 2 + 1]}`} onKeyDown={keys(i)} onPointerDown={(e) => { grip.current = i; svg.current!.setPointerCapture(e.pointerId); }} />)}</svg>
    <div class="row"><small class="grow">Drag, or choose a corner and use the arrow keys; with Shift they move ten times as far.</small><Button disabled={straight(c)} onClick={() => set(Array(8).fill(0))}>Straight again</Button></div></div>;
}

/** `who` is the real person this avatar portrays, if any: visitors are always told. */
export function OnTheScreen({ s, up, who }: { s: StageSettings; up: Set; who?: string }) {
  const sign = who && isPlain(s) && <div class="alert info"><Icon name="avatar" /><div>Holograms and 3D pictures have no label. Put a sign beside this one: “AI portrayal of {who}”.</div></div>;
  if (s.layout === "stereo") return <Card title="On the screen"><Toggle label="Captions" hint="They float in front of the avatar" on={s.captions !== "off"} set={(on) => up({ captions: on ? "both" : "off" })} />{sign}</Card>;
  if (isPlain(s)) return sign ? <Card title="Beside the display">{sign}</Card> : null;
  return <Card title="On the screen"><div class="form"><Field label="Captions"><Select value={s.captions} set={(v) => up({ captions: v as StageSettings["captions"] })} options={[["both", "Question and answer"], ["answer", "Answer only"], ["question", "Question only"], ["off", "None"]]} /></Field><div class="full" style={{ display: "grid", gap: "12px" }}><Toggle label="Language buttons" on={s.language_buttons} set={(v) => up({ language_buttons: v })} /><Toggle label="Page the answer came from" on={s.sources} set={(v) => up({ sources: v })} /><Toggle label="Box for typing questions" hint="Helps visitors who cannot or do not want to speak" on={s.type_box} set={(v) => up({ type_box: v })} />{who ? <Toggle label="“AI portrayal” label" hint={`Always shown, because this avatar portrays ${who}`} on fixed set={() => {}} /> : <Toggle label="“AI guide” label" hint="Visitors should know that they are talking to a computer" on={s.ai_label} set={(v) => up({ ai_label: v })} />}</div></div></Card>;
}

export function Conversation({ s, up }: { s: StageSettings; up: Set }) {
  return <Card title="Conversation"><Choice label="Listening" value={s.listen} set={(listen) => up({ listen })} options={[{ id: "open", title: "Always", text: "Visitors just speak. For quiet places." }, { id: "tap", title: "After a tap", text: "One tap starts the conversation" }, { id: "hold", title: "While held", text: "Like a walkie-talkie. Best for noisy halls, and quickest." }]} />
    <Choice label="Interrupting" value={s.interrupt} set={(interrupt) => up({ interrupt })} options={[{ id: "voice", title: "By speaking", text: "The avatar stops when a visitor talks" }, { id: "button", title: "By tapping", text: "Ignores voices while it speaks" }, { id: "off", title: "Not at all", text: "Always finishes its sentence" }]} />
    <div class="form"><Slider label="Patience" value={s.pace} set={(pace) => up({ pace })} min={0.7} max={1.8} step={0.05} show={(v) => (v < 0.9 ? "quick" : v < 1.2 ? "normal" : "patient")} hint="How long it waits when a visitor pauses" /><Slider label="Start afresh after" value={s.reset_after} set={(v) => up({ reset_after: v })} min={15} max={240} step={5} show={(v) => `${v} s`} hint="Silence that means the visitor has left" /></div><Toggle label="Say “Let me think” when an answer takes long" on={s.filler} set={(filler) => up({ filler })} /></Card>;
}
