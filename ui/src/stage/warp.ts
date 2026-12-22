/** Moves the four corners of the picture, for a projector that stands at an angle to its screen. */
export const straight = (c: number[] | undefined) => !c || c.length !== 8 || c.every((x) => !x);

/** `c`: how far each corner is moved, as a part of the width and height: top left, top right, bottom right, bottom left. */
export function warp(c: number[], w: number, h: number): string {
  const x0 = c[0] * w, y0 = c[1] * h, x1 = w + c[2] * w, y1 = c[3] * h, x2 = w + c[4] * w, y2 = h + c[5] * h, x3 = c[6] * w, y3 = h + c[7] * h;
  const ax = x1 - x2, bx = x3 - x2, sx = x0 - x1 + x2 - x3, ay = y1 - y2, by = y3 - y2, sy = y0 - y1 + y2 - y3, det = ax * by - bx * ay || 1e-9;
  const g = (sx * by - bx * sy) / det, k = (ax * sy - sx * ay) / det, n = (v: number) => +v.toFixed(9);
  return `matrix3d(${[(x1 - x0 + g * x1) / w, (y1 - y0 + g * y1) / w, 0, g / w, (x3 - x0 + k * x3) / h, (y3 - y0 + k * y3) / h, 0, k / h, 0, 0, 1, 0, x0, y0, 0, 1].map(n).join(",")})`;
}
