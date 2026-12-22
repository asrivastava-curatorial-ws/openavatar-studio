/** What the Runner's engine tells its set-up page. */
import type { Desk } from "../studio/desk";
import type { Avatar, Status } from "../common/api";
import type { Look, Sound, StageSettings } from "../common/protocol";

export interface Monitor { id: number; label: string; x: number; y: number; width: number; height: number; primary: boolean; number: number }
export interface Use { display: string; monitor: Omit<Monitor, "primary" | "number"> | null; area: null | "all" | number[] }
export interface Lack { id: string; title: string; bytes: number; kind: string; carried: boolean }
export interface About {
  id: string; name: string; own_name: string; version: string; project: { id: string; name: string; version: number; made: number } | null; missing: Lack[]; wanted: string[];
  kiosk: boolean; autostart: boolean; screens: Use[]; sound: Record<string, Sound>; hours: { on: boolean; days: Record<string, string[]> }; asleep: boolean;
  links: { id: string; name: string; from: string }[]; pairs: { id: string; name: string; since: number; seen: number }[]; pairing: { code: string; left: number } | null;
  addresses: string[]; ports: { http: number; https: number }; lan: boolean; monitors: Monitor[]; window: boolean; has_pin: boolean;
}
export type Display = StageSettings & { token: string; changed: string[]; testing: boolean; open: boolean };
export type Person = Pick<Avatar, "id" | "name" | "languages" | "look" | "quick"> & { desk: Desk; desk_changed: boolean; portrays: string };
export interface Kept { key: string; id: string; name: string; version: number; made: number; opened: number; newest: boolean; playing: boolean; avatars: { name: string; languages: string[]; look: Look }[]; displays: { id: string; name: string; layout: string }[] }

export interface Props {
  about: About; status: Status; displays: Display[]; people: Person[]; path: string[];
  reload: () => Promise<void>;
  /** Saves something about this PC; shows errors itself. */
  change: (p: Partial<About>, done?: string) => Promise<boolean>;
}
export const local = ["127.0.0.1", "localhost", "[::1]"].includes(location.hostname);
export const same = (a: Use["monitor"], b: Monitor) => !!a && (a.id === b.id || (a.label === b.label && a.width === b.width && a.height === b.height));
export const nameOf = (p: Props, use: Use) => (use.display.startsWith("link:") ? p.about.links.find((l) => `link:${l.id}` === use.display)?.name : p.displays.find((d) => d.id === use.display)?.name) ?? "a display that is no longer in the project";
