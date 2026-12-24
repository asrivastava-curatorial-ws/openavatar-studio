/** What the Animator's engine and its pages tell each other. */
export interface SignalInfo { id: string; name: string; group: string; lo: number; hi: number; rest: number; low: string; high: string; unit: string }
export interface Servo { id: string; name: string; about: string; kind: string; deg: number; lo: number; hi: number; speed: number; torque: number; stall: number; volts: string; lag: number; direct: boolean }
export interface Board { id: string; kind: string; name: string; serial: string; port: string; host: string; net_port: number; universe: number; baud: number; expanders: number; hz: number; estop: "none" | "opens" | "closes"; relay: boolean }
export interface Motor {
  id: string; name: string; on: boolean; board: string; port: string; servo: string; follows: [string, number][]; points: [number, number][]; ends: [number, number];
  speed: number; ease: number; strength: number; lag: number; tested: boolean;
}
export interface Lamp { id: string; name: string; board: string; port: string; when: string; not: boolean; dark: number; bright: number; fade: number }
export interface Push { board: string; port: string; do: string }
export interface Figure {
  openavatar_figure: number; id: string; name: string; about: string; suits: string; boards: Board[]; motors: Motor[]; lamps: Lamp[]; buttons: Push[]; strength: number; early: number; rest_after: number; updated: number;
}
