/** "Add your own": a curator's 3D model becomes a character that stands beside the built-in ones. */
import { useEffect, useRef, useState } from "preact/hooks";
import type { Prepared } from "../avatars/own";
import { api } from "../common/api";
import { unpack, type Look, type StageSettings } from "../common/protocol";
import { Button, Card, DropZone, Field, Icon, Modal, Select, Slider, Sure, Text, Toggle, useNote, useRun } from "../common/ui";
import { Speaker } from "../stage/audio";
import { Show } from "../stage/show";

export interface Character { id: string; name: string; gender: "F" | "M"; about: string; picture: string; model: string; kind: "3d" | "vrm" | "bust"; own: boolean; used?: string[]; speaks?: boolean; portrays?: { name: string; until: string } }
export const ACCEPTED = ".glb,.vrm,.gltf,.fbx,.obj,.ply,.stl,.mtl,.bin,.png,.jpg,.jpeg,.webp,.tga,.bmp";
const SET = { layout: "screen", flip: false, rotate: 0, scale: 1, offset: [0, 0], gap: 0, accent: "#58a6ff" } as unknown as StageSettings;
const TEST: [string, string][] = [["wave", "Wave"], ["namaste", "Namaste"], ["index", "Point up"], ["thumbs", "Thumbs up"], ["nod", "Nod"], ["face:happy", "Smile"]];
interface Adjust { turn: [number, number, number]; stone?: boolean; still: boolean; lips: number }

export function AddCharacter({ first, done, close }: { first?: File[]; done: (c: Character) => void; close: () => void }) {
  const node = useRef<HTMLDivElement>(null), it = useRef<{ show: Show; speaker: Speaker } | null>(null), round = useRef(0), url = useRef("");
  const [files, setFiles] = useState<File[]>(first ?? []), [adj, setAdj] = useState<Adjust>({ turn: [0, 0, 0], still: false, lips: 0 }), [step, setStep] = useState(""), [bad, setBad] = useState(""), [r, setR] = useState<Prepared | null>(null), [name, setName] = useState(""), [gender, setGender] = useState<"F" | "M">("F"), [busy, run] = useRun(), note = useNote();
  useEffect(() => { const speaker = new Speaker(), show = new Show(node.current!, SET, speaker); speaker.onCue = (c) => show.avatar?.cue(c.do); speaker.onStart = () => show.setState("speaking"); speaker.onEnd = () => { if (!speaker.talking) show.setState("idle"); }; it.current = { show, speaker }; return () => { round.current++; speaker.stop(0); show.dispose(); void speaker.ctx.close(); URL.revokeObjectURL(url.current); it.current = null; }; }, []);
  const look = (p: Prepared): Look => ({ kind: p.report.kind, model: url.current, gender, framing: "upper", background: "studio", tint: "#0d1117" });
  useEffect(() => {
    if (!files.length) return; const me = ++round.current, t = setTimeout(async () => {
      setBad(""); setR(null); setStep("Opening the model");
      try {
        const { prepare } = await import("../avatars/own"), turned = adj.turn.some((v) => v), p = await prepare(files, { turn: turned ? adj.turn : undefined, stone: adj.stone, still: adj.still, lips: adj.lips }, (s) => me === round.current && setStep(s)); if (me !== round.current) return;
        setStep("Showing it"); URL.revokeObjectURL(url.current); url.current = URL.createObjectURL(p.blob);
        await it.current!.show.load(look(p), 0.8); if (me !== round.current) return;
        setR(p); setStep(""); (window as unknown as { ownReady: unknown }).ownReady = p.report;
      } catch (e) { if (me === round.current) { setStep(""); setBad(e instanceof Error ? e.message : String(e)); } }
    }, 60); return () => clearTimeout(t);
  }, [files, JSON.stringify(adj)]);
  const choose = (f: File[]) => { setFiles(f); setAdj({ turn: [0, 0, 0], still: false, lips: 0 }); const m = f.find((x) => /\.(glb|vrm|gltf|fbx|obj|ply|stl)$/i.test(x.name)); if (m && !name) setName(m.name.replace(/\.\w+$/, "").replace(/[_-]+/g, " ").trim().replace(/^./, (c) => c.toUpperCase()).slice(0, 40)); };
  useEffect(() => { if (first?.length) choose(first); }, []);
  const speak = async () => { const { speaker } = it.current!; await speaker.unlock(); speaker.stop(60); const { head, pcm } = unpack(await api.bytes("/api/speak", { text: "Hello! Welcome to our museum. Ask me anything you like.", lang: "en", gender, energy: 0.8 })); speaker.play(head, pcm); };
  const save = () => run(async () => {
    const pic = await it.current!.show.picture(480, 600), c = await api.upload<Character>("/api/characters", new File([r!.blob], `model.${r!.ext}`), { name: name.trim() || "My character", gender, about: "" }, undefined, { picture: pic });
    done(c); note(`${c.name} is in your character list now.`);
  });
  const m = r?.report.made, k = r?.report.kind, turn = (i: number, d: number) => setAdj((a) => ({ ...a, turn: a.turn.map((v, j) => (j === i ? (v + d + 4) % 4 : v)) as [number, number, number] }));
  const facts: [boolean, string][] = !r ? [] : [
    [k !== "bust", k === "bust" ? "No skeleton: head and neck move, hands and body stay still" : r.report.hands ? "Skeleton found: gestures with arms and fingers" : "Skeleton found: gestures with arms, without fingers"],
    [k === "vrm" || !!m, k === "vrm" ? "Mouth, eyes and expressions come from the VRM file" : !m ? "Lips cannot move" : m.shapes === "own" ? "Lips move with the shapes of the model" : m.shapes === "completed" ? "Lips move: missing mouth shapes were added" : m.cut ? `Lips move: the closed mouth was opened${m.teeth ? " and got teeth" : ""}` : "Lips move: mouth shapes were made"],
    ...(m?.blink ? [[true, "Eyes blink"] as [boolean, string]] : []), [true, `${r.report.triangles.toLocaleString("en-IN")} triangles, ${(r.report.size / 1e6).toFixed(1)} MB`]];
  return <Modal title="Add your own 3D character" wide close={close}>
    <div class="own"><div class="preview"><div class="view" style={{ background: "radial-gradient(120% 90% at 50% 34%, color-mix(in oklab, #0d1117 62%, #6b83a6) 0%, #0d1117 62%)" }}><div ref={node} style={{ position: "absolute", inset: 0 }} />{(step || bad || !files.length) && <div class="msg">{step || bad || "Your model appears here"}</div>}</div>
      {r && <><div class="row"><Button kind="main" icon="play" busy={busy} onClick={() => void run(speak)}>Speak</Button>{TEST.filter(([g]) => k !== "bust" || g === "nod" || g.startsWith("face:")).map(([g, t]) => <Button key={g} kind="quiet" onClick={() => it.current?.show.avatar?.cue(g)}>{t}</Button>)}</div></>}</div>
      <div class="own-side">
        <DropZone accept={ACCEPTED} multiple onFiles={choose} busy={!!step}><p>{files.length ? `${files[0].name}${files.length > 1 ? ` and ${files.length - 1} more` : ""}. Drop another model to replace it.` : "Drop a 3D model here: GLB, VRM, FBX, OBJ, PLY or STL"}</p><small>If its pictures are separate files, choose them together with the model.</small></DropZone>
        {bad && <p class="warn-text">{bad}</p>}
        {r && <ul class="facts">{facts.map(([ok, t]) => <li key={t}><Icon name={ok ? "check" : "warn"} />{t}</li>)}{r.report.notes.map((n) => <li key={n}><Icon name="warn" />{n}</li>)}</ul>}
        {(r || bad) && k !== "vrm" && files.length > 0 && <details open={!!bad}><summary>Adjust</summary><div class="form">
          <div class="full row"><Button onClick={() => turn(1, 1)}>Turn left</Button><Button onClick={() => turn(1, 3)}>Turn right</Button><Button onClick={() => turn(0, 1)}>Tip forwards</Button><Button onClick={() => turn(0, 3)}>Tip back</Button><Button onClick={() => turn(2, 1)}>Roll</Button></div><p class="full small">For scans that lie down or look away. A turned model is treated as a scan.</p>
          {m && m.shapes === "made" && <div class="full"><Slider label="Height of the lips" value={adj.lips} set={(lips) => setAdj((a) => ({ ...a, lips }))} min={-0.1} max={0.1} step={0.01} show={(v) => (v === 0 ? "as found" : v > 0 ? `${Math.round(v * 185)} mm higher` : `${Math.round(-v * 185)} mm lower`)} hint="If the mouth opens above or below the real one." /></div>}
          {m && m.cut && <div class="full"><Toggle label="Statue: no teeth" hint="For stone, bronze and plaster" on={adj.stone ?? m.stone} set={(stone) => setAdj((a) => ({ ...a, stone }))} /></div>}
          {k === "3d" && <div class="full"><Toggle label="Keep the body still" hint="Only head and face move, as with a bust" on={adj.still} set={(still) => setAdj((a) => ({ ...a, still }))} /></div>}
        </div></details>}
        {r && <Card><div class="form"><Field label="Name"><Text value={name} set={setName} maxLength={60} /></Field><Field label="Speaks as"><Select value={gender} set={(g) => setGender(g as "F" | "M")} options={[["F", "a woman"], ["M", "a man"]]} /></Field></div><p class="small">Add only models you may use. For a real person, ask them or their family first.</p></Card>}
      </div></div>
    <div class="actions"><Button onClick={close}>Cancel</Button><Button kind="main" icon="check" busy={busy} disabled={!r || !!step} onClick={() => void save()}>Add to my characters</Button></div></Modal>;
}

/** The character list: built-in ones, own ones, and a tile to add more. */
export function Characters({ all, look, choose, reload }: { all: Character[]; look: Look; choose: (c: Character) => void; reload: () => Promise<void> }) {
  const [add, setAdd] = useState<File[] | null>(null), [del, setDel] = useState<Character | null>(null);
  return <Card title="Character"><div class="tiles people">{all.map((b) => <div key={b.id} class={`tile ${look.model === b.model ? "on" : ""}`}><button class="face" onClick={() => choose(b)} title={b.about || b.name}><div class="pic">{b.picture ? <img src={b.picture} alt="" /> : <Icon name="avatar" size={40} />}</div><div><b>{b.name}</b></div></button>{b.own && look.model !== b.model && <span class="corner"><Button kind="quiet" icon="trash" title="Remove from my characters" aria-label={`Remove ${b.name}`} onClick={() => setDel(b)} /></span>}</div>)}
      <button class="tile new" onClick={() => setAdd([])}><div class="pic"><Icon name="plus" size={40} /></div><div><b>Add your own</b></div></button></div>
    <DropZone accept={ACCEPTED} multiple onFiles={(f) => setAdd(f)}><p>Or drop your own 3D model here: GLB, VRM, FBX, OBJ, PLY or STL</p></DropZone>
    {add && <AddCharacter first={add} close={() => setAdd(null)} done={(c) => { setAdd(null); void reload(); choose(c); }} />}
    {del && <Sure title={`Remove ${del.name}?`} text="The 3D model is deleted from your projects folder. Your original file is not touched." action="Remove" close={() => setDel(null)} run={async () => { await api.del(`/api/characters/${del.id}`); await reload(); }} />}</Card>;
}
