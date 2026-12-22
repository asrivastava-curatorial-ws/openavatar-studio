/** Face shapes have many names. Here they all become the names of the built-in characters (Oculus mouth shapes and Apple's ARKit list). */
import { VISEMES } from "../../common/protocol";

export const ARKIT = ("browDownLeft browDownRight browInnerUp browOuterUpLeft browOuterUpRight cheekPuff cheekSquintLeft cheekSquintRight eyeBlinkLeft eyeBlinkRight eyeLookDownLeft eyeLookDownRight eyeLookInLeft eyeLookInRight eyeLookOutLeft eyeLookOutRight "
  + "eyeLookUpLeft eyeLookUpRight eyeSquintLeft eyeSquintRight eyeWideLeft eyeWideRight jawForward jawLeft jawOpen jawRight mouthClose mouthDimpleLeft mouthDimpleRight mouthFrownLeft mouthFrownRight mouthFunnel mouthLeft mouthLowerDownLeft mouthLowerDownRight "
  + "mouthPressLeft mouthPressRight mouthPucker mouthRight mouthRollLower mouthRollUpper mouthShrugLower mouthShrugUpper mouthSmileLeft mouthSmileRight mouthStretchLeft mouthStretchRight mouthUpperUpLeft mouthUpperUpRight noseSneerLeft noseSneerRight tongueOut").split(" ");
const flat = (s: string) => s.toLowerCase().replace(/[^a-z\u3040-\u30ff\u4e00-\u9fff]/g, "");
const TABLE = new Map<string, string>();
for (const v of VISEMES) { TABLE.set(flat(`viseme_${v}`), `viseme_${v}`); TABLE.set(`vrcv${v.toLowerCase()}`, `viseme_${v}`); }
for (const a of ARKIT) { TABLE.set(a.toLowerCase(), a); const m = /^(.*)(Left|Right)$/.exec(a); if (m) { TABLE.set(m[1].toLowerCase() + m[2][0].toLowerCase(), a); TABLE.set(m[2][0].toLowerCase() + m[1].toLowerCase(), a); TABLE.set(m[2].toLowerCase() + m[1].toLowerCase(), a); } }
const OTHER: [string, string][] = [ // VRoid, MikuMikuDance, Character Creator, simple avatars. "*" means both halves of the face, split later.
  ["fclmtha a aa aah mthdefa mouthopena あ vaa vah", "viseme_aa"], ["fclmthi i ih mthdefi い", "viseme_I"], ["fclmthu u ou mthdefu う voo", "viseme_U"], ["fclmthe e eh ee mthdefe え", "viseme_E"], ["fclmtho o oh mthdefo お voh", "viseme_O"],
  ["vexplosive vbmp vm", "viseme_PP"], ["vdentallip vfv vf", "viseme_FF"], ["vaffricate vch vsh", "viseme_CH"], ["mouthopen open openmouth jawdrop mouthopening", "jawOpen"],
  ["blink blinkboth eyesclosed eyeclosed eyesclose eyeclose fcleyeclose まばたき blinkeyes closeeyes", "eyeBlink*"], ["fcleyeclosel blinkl blinkleft leftblink eyeclosel eyeclosedl eyeblinkl", "eyeBlinkLeft"], ["fcleyecloser blinkr blinkright rightblink eyecloser eyeclosedr eyeblinkr", "eyeBlinkRight"],
  ["smile mouthsmile happy fclmthfun fclallfun 笑い にっこり mouthsmileopen", "mouthSmile*"], ["mouthfrown sad", "mouthFrown*"], ["pucker kiss mouthkiss", "mouthPucker"], ["browsup browup browraise browinnerupl", "browInnerUp"],
];
for (const [names, to] of OTHER) for (const n of names.split(" ")) if (!TABLE.has(n)) TABLE.set(n, to);

export function standard(name: string): string | null {
  const vrc = /vrc\.?v_?([a-z]+)$/i.exec(name); if (vrc) return TABLE.get(`vrcv${vrc[1].toLowerCase()}`) ?? null;
  return TABLE.get(flat(name)) ?? TABLE.get(flat(name.replace(/^.*[.:|]/, ""))) ?? TABLE.get(flat(name.replace(/^.*?__/, ""))) ?? null;
}

const both = (n: string, v: number): Record<string, number> => ({ [`${n}Left`]: v, [`${n}Right`]: v });
/** Mouth shapes for speech, mixed from the shapes of a face capture system. */
export const MIX: Record<string, Record<string, number>> = {
  viseme_aa: { jawOpen: 0.62, ...both("mouthLowerDown", 0.12), ...both("mouthUpperUp", 0.12) },
  viseme_E: { jawOpen: 0.3, ...both("mouthStretch", 0.38), ...both("mouthLowerDown", 0.25), ...both("mouthUpperUp", 0.18) },
  viseme_I: { jawOpen: 0.17, ...both("mouthStretch", 0.42), ...both("mouthSmile", 0.22), ...both("mouthLowerDown", 0.25), ...both("mouthUpperUp", 0.2) },
  viseme_O: { jawOpen: 0.4, mouthFunnel: 0.62 },
  viseme_U: { jawOpen: 0.15, mouthPucker: 0.8, mouthFunnel: 0.18 },
  viseme_PP: { ...both("mouthPress", 0.5), mouthRollLower: 0.22 },
  viseme_SS: { jawOpen: 0.07, ...both("mouthStretch", 0.32), ...both("mouthLowerDown", 0.3), ...both("mouthUpperUp", 0.2) },
  viseme_TH: { jawOpen: 0.18, ...both("mouthLowerDown", 0.2), ...both("mouthUpperUp", 0.12), tongueOut: 0.25 },
  viseme_DD: { jawOpen: 0.17, ...both("mouthLowerDown", 0.22), ...both("mouthUpperUp", 0.14) },
  viseme_FF: { jawOpen: 0.06, mouthRollLower: 0.55, ...both("mouthUpperUp", 0.3) },
  viseme_kk: { jawOpen: 0.26, ...both("mouthLowerDown", 0.15), ...both("mouthUpperUp", 0.1) },
  viseme_nn: { jawOpen: 0.15, ...both("mouthLowerDown", 0.18), ...both("mouthUpperUp", 0.12) },
  viseme_RR: { jawOpen: 0.16, mouthPucker: 0.3, mouthFunnel: 0.2 },
  viseme_CH: { jawOpen: 0.12, mouthFunnel: 0.6, mouthPucker: 0.12 },
};
