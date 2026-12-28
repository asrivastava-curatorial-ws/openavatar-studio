/** Talking to the engine from the Studio. */
export class ApiError extends Error { constructor(message: string, readonly status: number) { super(message); } }

async function answer<T>(r: Response): Promise<T> {
  if (r.ok) return (r.headers.get("content-type")?.includes("json") ? r.json() : r.text()) as Promise<T>;
  let detail = "";
  try { const d = await r.json(); detail = typeof d.detail === "string" ? d.detail : ""; } catch { /* no details */ }
  if (r.status === 401) dispatchEvent(new Event("signed-out"));
  throw new ApiError(detail || `The engine answered with error ${r.status}.`, r.status);
}
async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  let r: Response;
  try { r = await fetch(path, { method, headers: body === undefined ? {} : { "content-type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) }); }
  catch { throw new ApiError("The engine is not reachable. It may be restarting.", 0); }
  return answer<T>(r);
}
export const api = {
  get: <T>(p: string) => call<T>("GET", p),
  post: <T = unknown>(p: string, b: unknown = {}) => call<T>("POST", p, b),
  put: <T = unknown>(p: string, b: unknown) => call<T>("PUT", p, b),
  del: <T = unknown>(p: string) => call<T>("DELETE", p),
  async bytes(p: string, b: unknown): Promise<ArrayBuffer> { const r = await fetch(p, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(b) }); if (!r.ok) await answer(r); return r.arrayBuffer(); },
  async form<T = unknown>(p: string, fields: Record<string, string>): Promise<T> { const f = new FormData(); for (const k in fields) f.append(k, fields[k]); return answer<T>(await fetch(p, { method: "POST", body: f })); },
  /** Sends a file and reports how much has been sent (0..1). */
  upload<T = unknown>(path: string, file: File | Blob, fields: Record<string, string> | "raw" = {}, progress: (f: number) => void = () => {}, more: Record<string, Blob> = {}): Promise<T> {
    return new Promise((ok, no) => {
      const x = new XMLHttpRequest(); x.open("POST", path); x.upload.onprogress = (e) => e.lengthComputable && progress(e.loaded / e.total);
      x.onload = () => { let d: { detail?: string } = {}; try { d = JSON.parse(x.responseText); } catch { /* empty */ } if (x.status < 300) ok(d as T); else no(new ApiError(d.detail || `The engine answered with error ${x.status}.`, x.status)); };
      x.onerror = () => no(new ApiError("The upload was interrupted.", 0));
      if (fields === "raw") { x.setRequestHeader("x-file-name", encodeURIComponent((file as File).name ?? "file")); x.send(file); }
      else { const f = new FormData(); for (const k in fields) f.append(k, fields[k]); for (const k in more) f.append(k, more[k], k); f.append("file", file, (file as File).name ?? "recording.wav"); x.send(f); }
    });
  },
};

export interface Voice { id: string; name: string; gender: string; languages: string[]; engine: string }
export interface CloneInfo { id: string; name: string; language: string; quality: { seconds: number; problems: string[] }; consent: { speaker: string; date: string; purpose: string; given_by?: string; reference?: string }; speaks: string[] }
export interface Avatar {
  id: string; name: string; names?: Record<string, string>; look: import("./protocol").Look; voice: Record<string, unknown> & { speed: number; pronounce: [string, string][] };
  persona: { role: string; place: string; audience: string; style: string; instructions: string }; answers: { mode: string; max_sentences: number; temperature: number; knowledge: string[]; show_sources: boolean };
  languages: string[]; default_language: string; greetings: Record<string, string>; energy: number; vocabulary: string[]; blocked: string[]; updated: number;
  guard: import("../studio/person").Topics; portrays: import("../studio/person").Portrays; desk: import("../studio/desk").Desk; quick: Record<string, string[]>;
}
export type Stage = import("./protocol").StageSettings & { token: string };
export interface Status {
  version: string; hardware: { cpu: string; cores: number; ram_gb: number; ram_free_gb: number; gpu_gb: number; gpus: { name: string; vram_gb: number; used_gb: number }[] };
  languages: Record<string, { name: string; native: string; hear: string | null; speak: string[]; clone: string | null }>;
  answering: { ready: boolean; model: string; local: boolean; kind: string }; meaning: string; semantic: boolean; busy: string; problems: Record<string, { message: string; at: number }>;
  displays: { stage: string; state: string; lang: string }[]; figures: string[]; storage: Storage; programs: Record<string, { state: string; detail: string }>;
  existing_ollama: { running: boolean; models: string[] }; ollama_mode: string; ollama_installed: boolean; counts: Record<string, number>; services: Record<string, string>; languages_all: Record<string, string>;
}
export interface Storage { projects: string; models: string; projects_free_gb: number; models_free_gb: number; chosen: boolean; job: Job | null; projects_bytes?: number; models_bytes?: number; suggestions?: { folder: string; free_gb: number }[] }
export interface Job { state: string; fraction: number; text: string; error: string }
export interface Item { id: string; kind: string; title: string; about: string; languages: string[]; license: string; source: string; bytes: number; gpu_gb: number; ram_gb: number; note: string; ollama: string; urls: string[]; installed: boolean; job: Job | null }
export interface Collection { id: string; name: string; description: string; documents: number; faqs: number }
export interface Doc { id: string; title: string; filename: string; kind: string; size: number; pages: number; status: string; detail: string; progress: { fraction: number; text: string } | null }
export interface Faq { id: string; lang: string; question: string; variants: string[]; answer: string }
export interface Turn { id: number; at: number; lang: string; heard: string; question: string; answer: string; outcome: string; sources: { title: string; page: number }[]; metrics: Record<string, number | string>; reviewed: number }

/** What the desktop app adds when the Studio runs inside it. */
export interface Desktop {
  pickFolder(start?: string): Promise<string | null>; saveAs(name: string, what: string, ending: string): Promise<string | null>; screens(): Promise<{ id: number; label: string; primary: boolean }[]>;
  openStage(url: string, screen: number | null, kiosk: boolean): Promise<void>; startup(): Promise<{ autostart: boolean; stages: { url: string; screen: number | null }[] }>;
  setStartup(s: { autostart: boolean; stages: { url: string; screen: number | null }[] }): Promise<void>; openExternal(url: string): void;
}
export const desktop = (window as unknown as { openavatar?: Desktop }).openavatar;

export const gb = (b: number) => (b >= 1e9 ? `${(b / 1e9).toFixed(1)} GB` : b >= 1e6 ? `${Math.round(b / 1e6)} MB` : `${Math.max(1, Math.round(b / 1e3))} KB`);
/** A folder inside another one, written as the engine's system writes it. */
export const inside = (folder: string, ...names: string[]) => { const s = /^([A-Za-z]:|\\\\)/.test(folder) ? "\\" : "/"; return [folder.replace(/[\\/]+$/, ""), ...names].join(s); };
export const LANG: Record<string, string> = { en: "English", hi: "Hindi", kn: "Kannada", as: "Assamese" };
export const when = (t: number) => new Date(t * 1000).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
export const stageUrl = (s: Stage, base = location.origin) => `${base}/stage/${s.id}#t=${s.token}`;
