import type { ComponentChildren, JSX } from "preact";
import { createContext } from "preact";
import { useCallback, useContext, useEffect, useId, useRef, useState } from "preact/hooks";
import { ApiError } from "./api";

// ---------------------------------------------------------------- icons (drawn here, 16 px grid)
const I: Record<string, string> = {
  home: "M2 7.5 8 2.5l6 5M3.5 6.5v7h9v-7", avatar: "M8 8.2a2.8 2.8 0 1 0 0-5.6 2.8 2.8 0 0 0 0 5.6ZM2.8 13.8c.6-2.6 2.7-3.9 5.2-3.9s4.6 1.3 5.2 3.9", voice: "M8 2v12M5 5v6M11 5v6M2.3 7v2M13.7 7v2",
  book: "M8 4C6.6 2.9 4.6 2.6 2.3 2.8v9.4c2.3-.2 4.3.1 5.7 1.2 1.4-1.1 3.4-1.4 5.7-1.2V2.8C11.4 2.6 9.4 2.9 8 4Zm0 0v9.4", screen: "M2 3h12v8H2zM6 13.8h4M8 11v2.8", chat: "M2.3 3h11.4v8H7l-3 2.6V11H2.3z", gear: "M8 10.2a2.2 2.2 0 1 0 0-4.4 2.2 2.2 0 0 0 0 4.4ZM8 1.8v2M8 12.2v2M1.8 8h2M12.2 8h2M3.6 3.6 5 5M11 11l1.4 1.4M12.4 3.6 11 5M5 11l-1.4 1.4",
  engine: "M8 1.8 13.5 5v6L8 14.2 2.5 11V5zM8 8l5.5-3M8 8v6.2M8 8 2.5 5", play: "M4.5 2.8 13 8l-8.5 5.2z", stop: "M4 4h8v8H4z", mic: "M8 9.8A2.2 2.2 0 0 0 10.2 7.6V4a2.2 2.2 0 1 0-4.4 0v3.6A2.2 2.2 0 0 0 8 9.8ZM3.8 7.6a4.2 4.2 0 0 0 8.4 0M8 11.8v2.4",
  plus: "M8 3v10M3 8h10", trash: "M2.8 4.2h10.4M6 4V2.6h4V4M4.2 4.2l.6 9.2h6.4l.6-9.2", down: "M8 2.5v8M4.5 7.2 8 10.7l3.5-3.5M2.8 13.5h10.4", up: "M8 10.5v-8M4.5 5.8 8 2.3l3.5 3.5M2.8 13.5h10.4", check: "M3 8.5 6.4 12 13 4.5", warn: "M8 2.2 14.4 13.4H1.6zM8 6.4v3.2M8 11.4v.2", x: "M3.8 3.8l8.4 8.4M12.2 3.8l-8.4 8.4",
  copy: "M5.5 5.5h8v8h-8zM10.5 5.5v-3h-8v8h3", link: "M6.6 9.4 9.4 6.6M7 4.8l1.6-1.6a2.8 2.8 0 0 1 4 4L11 8.8M9 11.2l-1.6 1.6a2.8 2.8 0 0 1-4-4L5 7.2", folder: "M2 4h4.2l1.4 1.6H14V13H2z", pencil: "M3 13l.6-2.8L11 2.8l2.2 2.2-7.4 7.4z", search: "M7 11.4a4.4 4.4 0 1 0 0-8.8 4.4 4.4 0 0 0 0 8.8ZM10.2 10.2 14 14", back: "M9.5 3.5 5 8l4.5 4.5", more: "M3.5 8h.1M8 8h.1M12.5 8h.1",
};
export const Icon = ({ name, size = 16 }: { name: string; size?: number }) => <svg class="icon" width={size} height={size} viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d={I[name] ?? I.more} /></svg>;

// ---------------------------------------------------------------- messages
interface Note { id: number; text: string; bad: boolean }
const Notes = createContext<(text: string, bad?: boolean) => void>(() => {});
export const useNote = () => useContext(Notes);
export function NoteProvider({ children }: { children: ComponentChildren }) {
  const [list, set] = useState<Note[]>([]), n = useRef(0);
  const add = useCallback((text: string, bad = false) => { const id = ++n.current; set((l) => [...l.slice(-3), { id, text, bad }]); setTimeout(() => set((l) => l.filter((x) => x.id !== id)), bad ? 9000 : 4000); }, []);
  return <Notes.Provider value={add}>{children}<div class="notes" role="status" aria-live="polite">{list.map((x) => <div key={x.id} class={x.bad ? "bad" : ""}><Icon name={x.bad ? "warn" : "check"} />{x.text}<button aria-label="Close" onClick={() => set((l) => l.filter((y) => y.id !== x.id))}><Icon name="x" /></button></div>)}</div></Notes.Provider>;
}
/** Runs an action, shows its error, and tells whether it is still running. */
export function useRun(): [boolean, (f: () => Promise<unknown>, done?: string) => Promise<boolean>] {
  const [busy, set] = useState(false), note = useNote(), alive = useRef(true);
  useEffect(() => () => { alive.current = false; }, []);
  const run = useCallback(async (f: () => Promise<unknown>, done?: string) => {
    set(true);
    try { await f(); if (done) note(done); return true; } catch (e) { if (!(e instanceof ApiError && e.status === 401)) note(e instanceof Error ? e.message : String(e), true); return false; } finally { if (alive.current) set(false); }
  }, [note]);
  return [busy, run];
}
/** Loads something and keeps it fresh. */
export function useLoad<T>(f: () => Promise<T>, deps: unknown[], every = 0): [T | null, () => Promise<void>] {
  const [v, set] = useState<T | null>(null), fn = useRef(f), alive = useRef(0); fn.current = f;
  const load = useCallback(async () => { const turn = alive.current; try { const x = await fn.current(); if (turn === alive.current) set(x); } catch { /* shown elsewhere, tried again */ } }, []);
  useEffect(() => { alive.current++; void load(); const t = every ? setInterval(() => !document.hidden && void load(), every) : 0; return () => { alive.current++; clearInterval(t); }; }, deps);
  return [v, load];
}

// ---------------------------------------------------------------- controls
type Kids = { children?: ComponentChildren };
export function Button({ kind = "", icon, busy, children, ...p }: Kids & { kind?: "" | "main" | "danger" | "quiet"; icon?: string; busy?: boolean } & Omit<JSX.IntrinsicElements["button"], "icon">) {
  return <button type="button" {...p} class={`btn ${kind} ${children ? "" : "square"}`} disabled={p.disabled || busy}>{busy ? <i class="spin" /> : icon ? <Icon name={icon} /> : null}{children}</button>;
}
export function Field({ label, hint, children, wide }: Kids & { label: string; hint?: ComponentChildren; wide?: boolean }) { return <label class={`field ${wide ? "wide" : ""}`}><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>; }
export function Text({ value, set, area, ...p }: { value: string; set: (v: string) => void; area?: number } & Record<string, unknown>) {
  return area ? <textarea rows={area} value={value} onInput={(e) => set((e.target as HTMLTextAreaElement).value)} {...p} /> : <input value={value} onInput={(e) => set((e.target as HTMLInputElement).value)} {...p} />;
}
export function Select({ value, set, options, ...p }: { value: string; set: (v: string) => void; options: [string, string][] } & Record<string, unknown>) {
  return <select value={value} onChange={(e) => set((e.target as HTMLSelectElement).value)} {...p}>{options.map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select>;
}
export function Toggle({ on, set, label, hint, fixed }: { on: boolean; set: (v: boolean) => void; label: string; hint?: string; fixed?: boolean }) {
  return <label class={`toggle ${fixed ? "fixed" : ""}`}><input type="checkbox" role="switch" checked={on} disabled={fixed} onChange={(e) => set((e.target as HTMLInputElement).checked)} /><i /><span>{label}{hint && <small>{hint}</small>}</span></label>;
}
export function Slider({ label, value, set, min, max, step, show, hint }: { label: string; value: number; set: (v: number) => void; min: number; max: number; step: number; show?: (v: number) => string; hint?: string }) {
  return <label class="field"><span>{label}<b>{show ? show(value) : value}</b></span><input type="range" min={min} max={max} step={step} value={value} onInput={(e) => set(+(e.target as HTMLInputElement).value)} />{hint && <small>{hint}</small>}</label>;
}
export function Choice<T extends string>({ value, set, options, label }: { value: T; set: (v: T) => void; options: { id: T; title: string; text?: string; icon?: string }[]; label: string }) {
  const n = useId();
  return <fieldset class="choice"><legend>{label}</legend>{options.map((o) => <label key={o.id} class={value === o.id ? "on" : ""}><input type="radio" name={n} checked={value === o.id} onChange={() => set(o.id)} />{o.icon && <Icon name={o.icon} size={20} />}<span><b>{o.title}</b>{o.text && <small>{o.text}</small>}</span></label>)}</fieldset>;
}
export function Tabs<T extends string>({ value, set, tabs }: { value: T; set: (v: T) => void; tabs: [T, string][] }) {
  return <div class="tabs" role="tablist">{tabs.map(([id, t]) => <button key={id} role="tab" aria-selected={value === id} class={value === id ? "on" : ""} onClick={() => set(id)}>{t}</button>)}</div>;
}
export const Bar = ({ f, text }: { f: number; text?: string }) => <div class="progress" role="progressbar" aria-valuenow={Math.round(f * 100)} aria-valuemin={0} aria-valuemax={100}><i style={{ width: `${Math.max(1, f * 100)}%` }} />{text && <small>{text}</small>}</div>;
export const Tag = ({ tone = "", children }: Kids & { tone?: "" | "good" | "bad" | "warn" | "info" }) => <span class={`tag ${tone}`}>{children}</span>;
export function Card({ title, extra, children, id }: Kids & { title?: ComponentChildren; extra?: ComponentChildren; id?: string }) { return <section class="card" id={id}>{(title || extra) && <header><h2>{title}</h2><div class="row">{extra}</div></header>}{children}</section>; }
export const Empty = ({ icon, title, children }: Kids & { icon: string; title: string }) => <div class="empty"><Icon name={icon} size={30} /><h3>{title}</h3>{children}</div>;

/** What must stay in reach while a dialog is open: everything outside of a dialog cannot be clicked. */
export const Inside = createContext<ComponentChildren>(null);
export function Modal({ title, close, children, wide }: Kids & { title: string; close: () => void; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null), inside = useContext(Inside);
  useEffect(() => { const d = ref.current!; d.showModal(); return () => d.close(); }, []);
  return <dialog ref={ref} class={wide ? "wide" : ""} onCancel={(e) => { e.preventDefault(); close(); }} aria-label={title}><header><h2>{title}</h2><Button kind="quiet" icon="x" aria-label="Close" onClick={close} /></header>{children}{inside}</dialog>;
}
/** Asks before something is deleted for good. */
export function Sure({ title, text, action, close, run }: { title: string; text: string; action: string; close: () => void; run: () => Promise<unknown> }) {
  const [busy, go] = useRun();
  return <Modal title={title} close={close}><p>{text}</p><div class="actions"><Button onClick={close}>Keep it</Button><Button kind="danger" busy={busy} onClick={async () => { if (await go(run)) close(); }}>{action}</Button></div></Modal>;
}
export function DropZone({ accept, multiple, onFiles, children, busy }: Kids & { accept: string; multiple?: boolean; onFiles: (f: File[]) => void; busy?: boolean }) {
  const [over, set] = useState(false), input = useRef<HTMLInputElement>(null);
  return <div class={`drop ${over ? "over" : ""}`} onDragOver={(e) => { e.preventDefault(); set(true); }} onDragLeave={() => set(false)} onDrop={(e) => { e.preventDefault(); set(false); const f = [...(e.dataTransfer?.files ?? [])]; if (f.length) onFiles(multiple ? f : f.slice(0, 1)); }}>
    <input ref={input} type="file" accept={accept} multiple={multiple} hidden onChange={() => { const f = [...(input.current?.files ?? [])]; if (f.length) onFiles(f); input.current!.value = ""; }} />{children}<Button icon="up" busy={busy} onClick={() => input.current?.click()}>Choose {multiple ? "files" : "a file"}</Button></div>;
}
export async function copyText(t: string): Promise<void> {
  try { await navigator.clipboard.writeText(t); } catch { const a = document.createElement("textarea"); a.value = t; document.body.append(a); a.select(); document.execCommand("copy"); a.remove(); }
}
