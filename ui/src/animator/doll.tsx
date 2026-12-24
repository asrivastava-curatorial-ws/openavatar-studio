/** The jointed doll as a part of a page: it shows where the motors are, or, while they are off, what the avatar wants. */
import { useEffect, useRef, useState } from "preact/hooks";
import type { Figure } from "./types";
import { live } from "./store";
import { View } from "./view";

export function Doll({ figure, chosen = [], pick, face, pose, wish }: { figure: Figure | null; chosen?: string[]; pick?: (joint: string) => void; face?: boolean; pose?: ArrayLike<number> | null; wish?: boolean }) {
  const node = useRef<HTMLDivElement>(null), view = useRef<View | null>(null), [bad, setBad] = useState(false), what = useRef({ pick, pose, wish }); what.current = { pick, pose, wish };
  useEffect(() => {
    let v: View; try { v = view.current = new View(node.current!); } catch { setBad(true); return; }
    v.onPick = (j) => what.current.pick?.(j);
    const show = () => { const m = live.now, w = what.current; if (w.pose) v.show(w.pose); else if (m) v.show(w.wish ? m.wanted : m.shown ?? m.wanted); }; show();
    const off = live.each(show); return () => { off(); v.dispose(); view.current = null; };
  }, []);
  const moving = figure?.motors.filter((m) => m.on).flatMap((m) => m.follows.map((f) => f[0])) ?? [];
  useEffect(() => { view.current?.doll.mark(moving, chosen); view.current?.face(!!face); view.current?.touch(); }, [moving.join(), chosen.join(), face]);
  useEffect(() => { if (pose) view.current?.show(pose); }, [pose]);
  return <div class="doll" ref={node} role="img" aria-label="Picture of the figure">{bad && <p class="dim">This browser cannot show 3D pictures. Everything else works.</p>}</div>;
}
