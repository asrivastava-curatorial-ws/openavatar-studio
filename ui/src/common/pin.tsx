/** Signing in with the PIN. With large keys, because many kiosks and tablets have no keyboard. */
import type { ComponentChildren } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";
import { api } from "./api";
import { Icon, useLoad } from "./ui";

export const local = ["127.0.0.1", "localhost", "[::1]"].includes(location.hostname);

export function Pin({ title, where, done, children }: { title: string; where: ComponentChildren; done: () => void; children?: ComponentChildren }) {
  const [pin, show] = useState(""), [wrong, setWrong] = useState(""), [busy, setBusy] = useState(false), typed = useRef(""), [me] = useLoad(() => api.get<{ has_pin: boolean }>("/api/me"), []);
  const set = (p: string) => { typed.current = p.slice(0, 20); show(typed.current); }, press = (k: string) => { setWrong(""); set(typed.current + k); }, back = () => set(typed.current.slice(0, -1)); // kept beside the state, because fast fingers are ahead of the picture
  const enter = async () => { const p = typed.current; if (!p) return; set(""); setBusy(true); try { await api.post("/api/login", { pin: p }); done(); } catch (e) { setWrong(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); } };
  useEffect(() => { const f = (e: KeyboardEvent) => { if (/^\d$/.test(e.key)) press(e.key); else if (e.key === "Backspace") back(); else if (e.key === "Enter") { e.preventDefault(); void enter(); } }; addEventListener("keydown", f); return () => removeEventListener("keydown", f); }, []);
  if (me && !me.has_pin) return <div class="center"><div class="card">{where}</div></div>;
  return <div class="pin"><div class="brand"><img src="/icon.svg" alt="" />{title}</div><h1>Enter the PIN</h1><p class="dots" aria-label={`${pin.length} digits`}>{Array.from({ length: Math.max(6, pin.length) }, (_, i) => <i key={i} class={i < pin.length ? "on" : ""} />)}</p>
    <p role="alert" class="wrong">{wrong}</p>
    <div class="keys">{["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((k) => <button key={k} onClick={() => press(k)}>{k}</button>)}<button aria-label="Delete" onClick={back}><Icon name="back" size={24} /></button><button onClick={() => press("0")}>0</button><button class="go" aria-label="Enter" disabled={!pin || busy} onClick={() => void enter()}><Icon name="check" size={26} /></button></div>
    {children}</div>;
}
/** Is somebody signed in? A key in the address is used once and then taken out of it. */
export function useAdmin(first: string, without: () => Promise<boolean> = async () => false): [boolean | null, (v: boolean) => void] {
  const [admin, set] = useState<boolean | null>(null);
  useEffect(() => {
    const out = () => set(false); addEventListener("signed-out", out);
    void (async () => {
      const said = new URLSearchParams(location.hash.slice(1)), key = said.get("key");
      if (key) { history.replaceState(null, "", `${location.pathname}#${said.get("go") ?? first}`); await api.post("/api/login", { key }).catch(() => {}); }
      for (let i = 0; i < 90; i++) { try { const me = await api.get<{ admin: boolean; has_pin: boolean }>("/api/me"); set(me.admin || (!me.has_pin && (await without()))); return; } catch { await new Promise((r) => setTimeout(r, 1000)); } }
    })();
    return () => removeEventListener("signed-out", out);
  }, []);
  return [admin, set];
}
export function useRoute(): string[] {
  const read = () => location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent), [r, set] = useState(read);
  useEffect(() => { const f = () => { set(read()); document.querySelector("main")?.scrollTo(0, 0); }; addEventListener("hashchange", f); return () => removeEventListener("hashchange", f); }, []);
  return r;
}
