/** What an avatar can move, in numbers that motors can follow. The same list, in the same order, is in engine/openavatar/animator/signals.py. */
export const SIGNALS = ("jaw wide round upper lower press smile lidL lidR browL browR eyeX eyeY turn nod tilt bodyTurn bodyLean bodyTilt breath "
  + "forwardL outL twistL elbowL foreL wristL sideL thumbL indexL middleL ringL littleL forwardR outR twistR elbowR foreR wristR sideR thumbR indexR middleR ringR littleR "
  + "voice listening thinking speaking awake visitor").split(" ");
export const AT: Record<string, number> = Object.fromEntries(SIGNALS.map((s, i) => [s, i]));
/** How a figure looks when nothing happens. */
export const REST: Float32Array = (() => { const v = new Float32Array(SIGNALS.length); v[AT.breath] = 0.3; v[AT.awake] = 1; for (const s of "LR") { v[AT[`forward${s}`]] = 2; v[AT[`out${s}`]] = 8; v[AT[`twist${s}`]] = 10; v[AT[`elbow${s}`]] = 18; for (const f of ["thumb", "index", "middle", "ring", "little"]) v[AT[f + s]] = 0.2; } return v; })();
