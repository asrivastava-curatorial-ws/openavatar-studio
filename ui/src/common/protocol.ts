/** What the engine and the display say to each other. */

export type State = "idle" | "listening" | "hearing" | "thinking" | "speaking" | "resting" | "asleep";
export type Kind = "3d" | "vrm" | "bust" | "2d" | "photo" | "robot";
export type Lips = [number, number, number][]; // start in ms, mouth shape, strength
export interface Cue { t: number; do: string }

export interface Look {
  kind: Kind; model: string; gender: "F" | "M"; framing: "head" | "upper" | "mid" | "full"; background: string; tint: string;
  colours?: Record<string, string>; hair?: string; marks?: string;
}
export interface StageSettings {
  id: string; name: string; avatar: string; layout: "screen" | "hologram" | "pyramid" | "sides" | "fan" | "stereo" | "transparent"; flip: boolean; rotate: number;
  listen: "open" | "tap" | "hold"; interrupt: "voice" | "button" | "off"; pace: number; captions: "both" | "answer" | "question" | "off"; sources: boolean;
  language_buttons: boolean; type_box: boolean; ai_label: boolean; filler: boolean; reset_after: number; scale: number; offset: [number, number]; gap: number; accent: string; sleep_after: number;
  stereo: "sbs" | "sbs-full" | "tab" | "red-cyan"; depth: number; swap_eyes: boolean; corners: number[];
}
/** A microphone or speaker, recognised by its number, else by its name. */
export interface Device { id: string; label: string }
export interface Sound { mic: Device | null; speaker: Device | null; volume: number }
export interface LanguageInfo { code: string; native: string; name: string; phrases: Record<string, string>; quick: string[] }
export interface StageConfig {
  stage: StageSettings; avatar: { id: string; name: string; look: Look; energy: number; updated: number }; languages: LanguageInfo[]; language: string; version: string; sound: Sound | null; app: "studio" | "runner";
}
export interface SpeechHead { type: "speech"; turn: string; id: number; text: string; lang: string; ms: number; rate: number; lips: Lips; cues: Cue[]; filler?: boolean; joined?: boolean; voice?: string; made_ms?: number }
export interface Source { document: string; title: string; page: number; heading: string }
export interface Metrics { hear_ms?: number; sure?: number; wait_ms?: number; search_ms?: number; think_ms?: number; voice_ms?: number; delay_ms?: number; sound_ms?: number; model?: string }

export type ServerMessage =
  | ({ type: "ready" } & StageConfig)
  | { type: "state"; state: State }
  | { type: "partial"; text: string }
  | { type: "final"; turn: string; text: string; lang: string }
  | { type: "sources"; turn: string; items: Source[] }
  | { type: "done"; turn: string; outcome: string }
  | { type: "stop"; fade: number }
  | { type: "duck"; on: boolean }
  | { type: "lang"; lang: string }
  | { type: "reset" } | { type: "reload" } | { type: "wake" }
  | { type: "adjust"; stage: Partial<StageSettings> }
  | { type: "test"; on: boolean }
  | { type: "sound"; sound: Sound | null }
  | { type: "figure"; on: boolean; lead: number } // a physical figure follows: tell it every movement, and let speech start `lead` ms later
  | { type: "error"; code: string; message: string }
  | { type: "pong"; t: number }
  | ({ type: "metrics"; turn: string } & Metrics);

export const VISEMES = ["aa", "E", "I", "O", "U", "PP", "SS", "TH", "DD", "FF", "kk", "nn", "RR", "CH", "sil"] as const;

/** Splits a binary message into its header and the sound. */
export function unpack(buf: ArrayBuffer): { head: SpeechHead; pcm: Int16Array } {
  const n = new DataView(buf).getUint32(0, true);
  if (n > buf.byteLength - 4) throw new Error("damaged speech message");
  const head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n))) as SpeechHead;
  return { head, pcm: new Int16Array(buf, 4 + n, (buf.byteLength - 4 - n) >> 1) };
}

/** Where an avatar's files are: shipped with the app, or uploaded by the curator. */
export function fileUrl(model: string): string {
  if (model.startsWith("builtin:")) return `/avatars/${model.slice(8)}.glb`;
  if (model.startsWith("asset:")) return `/api/assets/${model.slice(6)}`;
  return model;
}
