"""Things MakeHuman has no clothes for: a turban, spectacles, a moustache, a woven scarf, a hair bun and small jewellery.

Everything is modelled here from simple shapes that are fitted to the finished figure, in metres, z up, face towards -y.
Pictures of the cloth are drawn here as well. The result is CC0 like the rest of the character.
"""

import math
import os
import tempfile

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from PIL import Image

TMP = tempfile.mkdtemp(prefix="oa_extras_")
RNG = np.random.default_rng(7)


# ------------------------------------------------------------------ helpers
def points(o):
    c = np.empty(len(o.data.vertices) * 3)
    o.data.vertices.foreach_get("co", c)
    return c.reshape(-1, 3)


def tree(*objects):
    v, f = [], []
    for o in objects:
        n = len(v)
        v += [tuple(p) for p in points(o)]
        f += [tuple(i + n for i in p.vertices) for p in o.data.polygons]
    return BVHTree.FromPolygons(v, f)


def weights(o):
    """Bone weights of a mesh as a table."""
    w = np.zeros((len(o.data.vertices), len(o.vertex_groups)))
    for v in o.data.vertices:
        for g in v.groups:
            w[v.index, g.group] = g.weight
    return w, [g.name for g in o.vertex_groups]


def material(name, picture, roughness=0.8):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Roughness"].default_value = roughness
    t = m.node_tree.nodes.new("ShaderNodeTexImage")
    p = os.path.join(TMP, name + ".png")
    picture.save(p)
    t.image = bpy.data.images.load(p)
    m.node_tree.links.new(t.outputs["Color"], b.inputs["Base Color"])
    if picture.mode == "RGBA":
        m.node_tree.links.new(t.outputs["Alpha"], b.inputs["Alpha"])
    return m


def make(name, verts, faces, uvs, mat, arm, bone="Head"):
    """uvs: one pair for each corner of each face. bone: a name, or (table, names) with weights for every vertex."""
    d = bpy.data.meshes.new(name)
    d.from_pydata([tuple(map(float, v)) for v in verts], [], [tuple(f) for f in faces])
    layer = d.uv_layers.new(name="UVMap")
    layer.data.foreach_set("uv", np.asarray(uvs, np.float32).reshape(-1))
    d.materials.append(mat)
    for p in d.polygons:
        p.use_smooth = True
    o = bpy.data.objects.new(name, d)
    bpy.context.collection.objects.link(o)
    if isinstance(bone, str):
        o.vertex_groups.new(name=bone).add(list(range(len(verts))), 1.0, "REPLACE")
    else:
        table, names = bone
        for k, n in enumerate(names):
            used = np.flatnonzero(table[:, k] > 0.01)
            if used.size:
                g = o.vertex_groups.new(name=n)
                for i in used:
                    g.add([int(i)], float(table[i, k]), "REPLACE")
    o.parent = arm
    o.modifiers.new("Armature", "ARMATURE").object = arm
    d.validate()
    return o


def sheet(nu, nv, closed=False):
    """Faces of a grid with nu rows of nv points."""
    out = []
    for i in range(nu if closed else nu - 1):
        for j in range(nv - 1):
            a, b = i * nv + j, ((i + 1) % nu) * nv + j
            out.append((a, a + 1, b + 1, b))
    return out


def corner_uvs(faces, uv):
    return [uv[i] for f in faces for i in f]


def tube(path, radius, sides=10, closed=False, up=None):
    """A round wire along a path. `up`: a direction that is never along the path."""
    p = np.asarray(path, float)
    n = len(p)
    t = np.roll(p, -1, 0) - np.roll(p, 1, 0) if closed else np.gradient(p, axis=0)
    t /= np.linalg.norm(t, axis=1)[:, None]
    up = np.array(up, float) if up else np.array([0.0, 0.0, 1.0]) if abs(t[:, 2]).mean() < 0.8 else np.array([1.0, 0, 0])
    a = np.cross(t, up)
    a /= np.maximum(np.linalg.norm(a, axis=1), 1e-6)[:, None]
    b = np.cross(t, a)
    ang = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    v = (p[:, None] + radius * (np.cos(ang)[None, :, None] * a[:, None] + np.sin(ang)[None, :, None] * b[:, None])).reshape(-1, 3)
    f = []
    for i in range(n if closed else n - 1):
        for j in range(sides):
            k, m = (i + 1) % n, (j + 1) % sides
            f.append((i * sides + j, i * sides + m, k * sides + m, k * sides + j))
    return v, f


def merge(parts):
    v, f = [], []
    for a, b in parts:
        n = sum(len(x) for x in v)
        v.append(np.asarray(a))
        f += [tuple(i + n for i in q) for q in b]
    return np.concatenate(v), f


def noise(h, w, blur_x, blur_y):
    """Soft streaks for cloth; repeats at the left and right edge."""
    x = RNG.normal(size=(h, w))
    fy, fx = np.fft.fftfreq(h)[:, None], np.fft.fftfreq(w)[None]
    x = np.fft.ifft2(np.fft.fft2(x) * np.exp(-2 * (np.pi**2) * ((fx * blur_x) ** 2 + (fy * blur_y) ** 2))).real
    return x / np.abs(x).max()


def picture(x):
    return Image.fromarray((np.clip(x, 0, 1) * 255).astype(np.uint8))


class Head:
    """Where things are on this head."""

    def __init__(self, body, parts):
        p = points(body)
        w, names = weights(body)
        head = p[w[:, names.index("Head")] > 0.9]
        eyes = points(parts["Eyes"])
        self.eye = np.array([abs(eyes[:, 0]).mean(), eyes[:, 1].min(), eyes[:, 2].mean()])
        right = eyes[eyes[:, 0] > 0]
        self.eye[0] = (right[:, 0].min() + right[:, 0].max()) / 2
        self.eye[2] = (right[:, 2].min() + right[:, 2].max()) / 2
        self.top, self.width = head[:, 2].max(), head[:, 0].max()
        self.centre = np.array([0.0, (head[:, 1].min() + head[:, 1].max()) / 2 + 0.008, 0.0])
        near = head[(abs(head[:, 0]) < 0.02) & (abs(head[:, 2] - (self.eye[2] - 0.04)) < 0.02)]
        self.nose = near[near[:, 1].argmin()]
        ears = head[head[:, 0] > self.width - 0.012]
        self.ear = np.array([self.width, ears[:, 1].mean(), ears[:, 2].mean()])
        self.body, self.points, self.tree = body, p, tree(body)

    def radius(self, angle, z):
        """Distance of the skin from the vertical axis of the head. Angle 0 is the front, positive to the figure's left."""
        d = Vector((math.sin(angle), -math.cos(angle), 0))
        o = Vector((0, self.centre[1], z)) + d * 0.4
        hit = self.tree.ray_cast(o, -d, 0.4)
        return 0.4 - hit[3] if hit[0] else 0.0


# ------------------------------------------------------------------ the Mysore turban
def peta(arm, h, cloth=(0.94, 0.91, 0.83), gold=(0.78, 0.58, 0.20), rim=0.034, bands=5):
    """Silk wound in flat pleated bands that cross at the front, each with a border of gold lace, over a gathered crown."""
    n, nv = 144, 20
    ang = np.linspace(-np.pi, np.pi, n, endpoint=False)
    front = np.exp(-((ang / 0.55) ** 2))
    low = h.eye[2] + rim + 0.007 * front - 0.012 * (1 - np.cos(ang)) / 2  # the lower edge: a little peak in front, lower behind
    z0, height = h.eye[2] + rim, h.top + 0.010 - (h.eye[2] + rim)
    skin = np.array([max(h.radius(t, z0 + 0.004), h.radius(t, z0 - 0.006), 0.05) for t in ang])
    skin = np.convolve(np.pad(skin, 8, mode="wrap"), np.ones(17) / 17, "valid")

    def shell(f):  # outline of the turban: a little wider half way up, rounded towards the top
        return skin + 0.0075 + 0.0085 * math.sin(math.pi * min(1, f * 0.80 + 0.12)) - 0.013 * max(0, f - 0.70) / 0.30

    direction = np.stack([np.sin(ang), -np.cos(ang), np.zeros(n)], 1)
    centre = np.array([0, h.centre[1], 0])
    verts, faces, uv = [], [], []

    def surface(grid, us, vs, closed=True):  # grid: rows along the turban's height, columns around it
        base, rows = len(verts), len(grid)
        verts.extend(p for row in grid for p in row)
        for q in range(rows - 1):
            for i in range(n):
                j = (i + 1) % n
                faces.append((base + q * n + i, base + q * n + j, base + (q + 1) * n + j, base + (q + 1) * n + i))
                uv.extend([(us * i / n, vs[q]), (us * (i + 1) / n, vs[q]), (us * (i + 1) / n, vs[q + 1]), (us * i / n, vs[q + 1])])

    # what shows between the bands, and the gathered crown
    rows = []
    for f in np.linspace(0, 1, 12):
        rows.append(centre + direction * (shell(f) - 0.0085)[:, None] + np.array([0, 0, 1.0]) * (low + f * (height - 0.012) + 0.004)[:, None])
    edge, lift = shell(1.0) - 0.0085, low + height - 0.008
    for s in np.linspace(0, 1, 12)[1:]:
        pleat = 0.0011 * np.sin(ang * 22) * math.sin(math.pi * min(1, s * 1.1)) * (1 - 0.7 * s)
        rows.append(centre + direction * (edge * math.cos(s * math.pi / 2) ** 0.8)[:, None] + np.array([0, 0, 1.0]) * (lift * (1 - s) + (lift.mean() + 0.013) * s + 0.006 * math.sin(math.pi * s) + pleat)[:, None])
    surface(rows, 8, [0.02 + 0.40 * k / (len(rows) - 1) for k in range(len(rows))])
    # the bands, from the lowest and outermost to the highest
    t = np.linspace(0, 1, nv)
    for k in range(bands):
        f = k / (bands - 1)
        lean = (1 if k % 2 else -1) * (0.0115 - 0.004 * f) * np.sin(ang)
        bottom = low + f * (height - 0.030) + lean * (0.25 if k == 0 else 1.0)
        wide = 0.0270 - 0.003 * f
        rows = []
        for v in t:
            q = np.clip((bottom + v * wide - low) / height, 0, 1)
            r = np.array([shell(x)[i] for i, x in enumerate(q)])
            round_ = 0.0046 * min(1, math.sin(math.pi * (0.03 + 0.94 * v)) * 1.9) ** 0.7
            pleats = 0.0007 * np.cos(2 * np.pi * (3 * v + 0.05 * np.sin(ang * 3 + k)))
            tuck = 0.006 * (max(0, 0.06 - v) + max(0, v - 0.94)) / 0.06
            out = r + round_ + pleats - tuck - 0.0030 * k + 0.0005 * np.sin(ang * 11 + 2 * k) * math.sin(math.pi * v)
            rows.append(centre + direction * out[:, None] + np.array([0, 0, 1.0]) * (bottom + v * wide)[:, None])
        surface(rows, 5, 0.5 + 0.5 * t)
    # cloth: the lower half of the picture is plain silk, the upper half one band from edge to edge
    H, W = 1024, 768
    y = np.linspace(1, 0, H)[:, None]
    x = np.array(cloth)[None, None] * (1 + 0.07 * noise(H, W, 90, 4)[..., None] + 0.05 * noise(H, W, 40, 1.6)[..., None] + 0.02 * noise(H, W, 1, 1)[..., None])
    xx, yy = np.meshgrid(np.arange(W), np.arange(H))
    b = (y - 0.5) * 2  # place across the band
    dark = np.where(b < 0, 0.80, 0.60 + 0.40 * np.clip(np.minimum(b, 1 - b) / 0.10, 0, 1) ** 0.6) * np.where(b > 0, 1 - 0.13 * (0.5 - 0.5 * np.cos(2 * np.pi * 3 * b)), 1)
    x = x * dark[..., None]
    d = np.abs(b - 0.83)
    lace = (d < 0.085) * np.ones((1, W))
    weave = 0.80 + 0.20 * (((xx // 6 + yy // 6) % 2) == 0) + 0.12 * (np.abs(((xx % 48) - 24) / 24.0) + np.abs((b - 0.83) / 0.085) < 0.9)
    line = np.where((d > 0.060) & (d < 0.070), 0.72, 1.0)
    x = np.where(lace[..., None] > 0, np.array(gold)[None, None] * (weave * line * (1 + 0.10 * noise(H, W, 30, 2)))[..., None], x)
    return make("Clothes_peta", verts, faces, uv, material("oa_Clothes_peta", picture(x), 0.6), arm)


# ------------------------------------------------------------------ round spectacles
def spectacles(arm, h, colour=(0.075, 0.055, 0.042), size=0.0212):
    y, z, x = h.eye[1] - 0.0140, h.eye[2] - 0.003, h.eye[0] + 0.0005
    a = np.linspace(0, 2 * np.pi, 56, endpoint=False)
    parts = []

    def side_of_head(yy, zz):  # how far out the skin is here
        hit = h.tree.ray_cast(Vector((0.3, yy, zz)), Vector((-1, 0, 0)), 0.3)
        return hit[0][0] if hit[0] else 0.0

    for s in (-1, 1):
        ring = np.stack([s * x + size * np.cos(a), y + 0.0050 * (np.abs(s * x + size * np.cos(a)) / (x + size)) ** 2, z + size * np.sin(a)], 1)
        parts.append(tube(ring, 0.00105, 8, closed=True, up=(0, 1, 0)))
        hinge = np.array([x + size + 0.0004, y + 0.0050, z + 0.005])
        back = np.linspace(y + 0.012, h.ear[1] + 0.002, 14)
        zz = np.linspace(z + 0.005, h.ear[2] + 0.022, 14)
        out = np.array([side_of_head(q, w) for q, w in zip(back, zz)]) + 0.0025
        out = np.maximum.accumulate(np.maximum(out, x + size + 0.004))
        arm_ = np.stack([out, back, zz], 1)
        corner = np.array([[hinge[0] + (out[0] - hinge[0]) * q, y + 0.0050 + 0.0025 * q, z + 0.005] for q in (0, 0.5, 0.92)])
        hook = arm_[-1] + np.stack([np.zeros(6), np.linspace(0.003, 0.014, 6), -np.linspace(0.002, 0.024, 6)], 1)
        line = np.concatenate([corner, arm_, hook]) * np.array([s, 1, 1])
        parts.append(tube(line, 0.00095, 8))
    b = np.linspace(-1, 1, 13)
    parts.append(tube(np.stack([b * (x - size), np.full(13, y - 0.0005), z + 0.005 + 0.0040 * (1 - b**2)], 1), 0.0011, 8))
    v, f = merge(parts)
    img = Image.new("RGB", (8, 8), tuple(int(c * 255) for c in colour))
    return make("Clothes_spectacles", v, f, [(0.5, 0.5)] * sum(len(q) for q in f), material("oa_Clothes_spectacles", img, 0.3), arm)


# ------------------------------------------------------------------ a moustache that moves with the lip
def moustache(arm, h, light=(0.80, 0.79, 0.77), dark=(0.40, 0.39, 0.375), layers=4, thick=0.0032, half=0.0345):
    """Copies of the skin above the upper lip, a little further out each time, with a picture of short hair."""
    body = h.body
    p = h.points
    keys = body.data.shape_keys.key_blocks
    k = np.empty(p.size)
    keys["jawOpen"].data.foreach_get("co", k)
    drop = (p - k.reshape(-1, 3))[:, 2]  # the lower lip falls when the jaw opens, the upper lip stays
    x, z = np.abs(p[:, 0]), p[:, 2]
    front = (p[:, 1] < h.nose[1] + 0.045) & (x < half + 0.004)
    lip = front & (z < h.nose[2] - 0.008) & (z > h.nose[2] - 0.05) & (drop > 0.55 * drop[front & (x < 0.006)].max())
    seam = z[lip & (x < 0.006)].max()  # height of the closed mouth
    corner = x[lip & (z > seam - 0.004)].max()  # half the width of the mouth

    def upper(q):
        return h.nose[2] - 0.0128 - 0.0062 * (q / 0.028) ** 2

    def lower(q):
        return seam + 0.0042 - 0.0074 * (q / 0.030) ** 2

    pick = front & (z < upper(x) + 0.004) & (z > np.where(x < corner, np.maximum(seam + 0.0012, lower(x) - 0.004), lower(x) - 0.004)) & ~lip
    faces = [q for q in body.data.polygons if q.normal.y < -0.15 and all(pick[i] for i in q.vertices)]
    print("moustache: mouth at", round(float(seam), 4), "half width", round(float(corner), 4), len(faces), "faces")
    used = sorted({i for q in faces for i in q.vertices})
    index = {v: i for i, v in enumerate(used)}
    nrm = np.zeros_like(p)
    for q in body.data.polygons:
        for i in q.vertices:
            nrm[i] += np.array(q.normal)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1), 1e-9)[:, None]
    n = len(used)
    base, nn = p[used], nrm[used]
    bx = np.abs(base[:, 0])
    u = np.clip(0.5 + base[:, 0] / (2 * half), 0, 1)
    v = np.clip(((base[:, 2] - lower(bx)) / np.maximum(upper(bx) - lower(bx), 0.003) + 0.25) / 1.5, 0, 1)  # the picture has a clear margin
    verts, polys, uv = [], [], []
    for s in range(layers):
        f = (s + 0.5) / layers
        swell = np.clip(1.05 - (bx / half) ** 2, 0.12, 1)
        verts.append(base + nn * (thick * f * swell + 0.0002)[:, None] + np.array([0, 0, -0.0008 * f]))
        for q in faces:
            polys.append(tuple(index[i] + s * n for i in q.vertices))
            uv += [((u[index[i]] * 0.98 + 0.01 + s) / layers, v[index[i]]) for i in q.vertices]
    # hair: strands that run down and outwards; each layer is thinner than the one below
    H, W = 256, 640
    yy, xx = np.mgrid[0:H, 0:W]
    across, up = np.abs(xx / (W - 1) - 0.5) * 2, (1 - yy / (H - 1)) * 1.5 - 0.25
    taper = 0.5 * np.clip(1 - across**3.2, 0, 1) ** 0.75  # half height of the outline: full in the middle, pointed at the ends
    inside = (taper - np.abs(up - 0.5)) / 0.5
    strips = []
    for s in range(layers):
        img = np.zeros((H, W, 4))
        img[..., :3] = np.array(dark) * 0.9
        f = (s + 1) / layers
        for _ in range(int(3600 * (1 - 0.40 * f))):
            x0, y0 = RNG.uniform(-0.05, 1.05), RNG.uniform(0.02, 0.88)
            side = (x0 - 0.5) * 2
            length = RNG.uniform(0.14, 0.30)
            tone = RNG.uniform(0, 1) ** 0.9
            col = np.array(dark) + (np.array(light) - np.array(dark)) * tone
            for t in np.linspace(0, 1, 60):
                px, py = int((x0 + (0.10 * side + 0.05 * np.sign(side) * abs(side) ** 0.5) * t) * W), int((y0 + length * t * (1 - 0.35 * abs(side))) * H)
                if 0 <= px < W and 0 <= py < H:
                    img[py, px : px + (2 if t < 0.6 else 1), :3] = col * (0.80 + 0.20 * f)
                    img[py, px : px + (2 if t < 0.6 else 1), 3] = 1
        rough = noise(H, W, 1.0, 5) * 0.16 + noise(H, W, 5, 5) * 0.06
        if s == 0:
            img[..., 3] = np.maximum(img[..., 3], inside > 0.14)
        img[..., 3] *= inside + rough > 0.05 + 0.10 * f
        strips.append(img)
    mat = material("oa_Moustache", Image.fromarray((np.clip(np.concatenate(strips, 1), 0, 1) * 255).astype(np.uint8), "RGBA"), 0.7)
    w, names = weights(body)
    o = make("Moustache", np.concatenate(verts), polys, uv, mat, arm, (np.tile(w[used], (layers, 1)), names))
    o.shape_key_add(name="Basis")
    first = np.concatenate(verts)
    for key in list(keys)[1:]:
        key.data.foreach_get("co", k)
        move = (k.reshape(-1, 3) - p)[used]
        if np.abs(move).max() > 1e-5:
            made = o.shape_key_add(name=key.name)
            made.data.foreach_set("co", (first + np.tile(move, (layers, 1))).reshape(-1))
            made.value = 0.0
    return o


# ------------------------------------------------------------------ a gamosa: the woven cloth of Assam, laid around the shoulders
_FLOWER = """
......##.##......
.....#######.....
..##..#####..##..
.####..###..####.
..####.###.####..
....###.#.###....
.##...#.#.#...##.
####..#####..####
.####.#####.####.
...###.###.###...
.....##.#.##.....
..#....###....#..
.###..#.#.#..###.
..####..#..####..
....##..#..##....
.......###.......
.......###.......
""".split()
_STEPS = ["#...#...", ".#.#.#.#", "..#...#.", ".#.#.#.#"]


def _woven(length, width, red=(0.70, 0.03, 0.06), white=(0.95, 0.94, 0.91), end=0.17, dots=1500):
    """The picture of the cloth, drawn thread by thread: red borders along both sides, bands and flowers at both ends."""
    H, W = int(length * dots), int(width * dots)
    m = np.zeros((H, W), bool)
    side = int(W * 0.045)
    m[:, side : side * 2] = m[:, W - side * 2 : W - side] = True
    m[:, int(side * 2.5) : int(side * 2.9)] = m[:, W - int(side * 2.9) : W - int(side * 2.5)] = True
    inner = slice(int(side * 3.2), W - int(side * 3.2))
    wide = inner.stop - inner.start

    def stamp(rows, y, times, flip):
        art = np.array([[c == "#" for c in r] for r in rows])
        k = max(1, int(wide / times / (art.shape[1] + 2)))
        big = np.repeat(np.repeat(art[::-1] if flip else art, k, 0), k, 1)
        for i in range(times):
            x = inner.start + int((i + 0.5) * wide / times - big.shape[1] / 2)
            m[y : y + big.shape[0], x : x + big.shape[1]] |= big
        return big.shape[0]

    for flip in (False, True):
        band = np.zeros((int(end * dots), W), bool)
        keep, m_all = m.copy(), None
        m[:] = False
        y = int(0.010 * dots)
        for thick in (4, 2, 2):
            m[y : y + thick, inner] = True
            y += thick + 3
        y += stamp(_STEPS, y + 2, int(wide / 16 / 2) or 1, False) + 6
        for thick in (2, 7, 2):
            m[y : y + thick, inner] = True
            y += thick + 3
        y += stamp(_FLOWER, y + 5, 3, False) + 12
        for thick in (2, 7, 2):
            m[y : y + thick, inner] = True
            y += thick + 3
        y += stamp(_STEPS, y + 2, int(wide / 16 / 2) or 1, False) + 5
        m[y : y + 2, inner] = True
        band = m[: band.shape[0]].copy()
        m_all = keep
        m[:] = m_all
        if flip:
            m[-band.shape[0] :] |= band[::-1]
        else:
            m[: band.shape[0]] |= band
    yy, xx = np.mgrid[0:H, 0:W]
    thread = 0.93 + 0.07 * ((xx % 3 != 0) & (yy % 3 != 0)) + 0.03 * noise(H, W, 1, 1) + 0.04 * noise(H, W, 14, 40)
    x = np.where(m[..., None], np.array(red) * (0.90 + 0.16 * ((xx + yy) % 2))[..., None], np.array(white)) * thread[..., None]
    return picture(x)


def gamosa(arm, h, parts, reach=0.235, uneven=0.022, half=0.050, clear=0.0075):
    """Laid from the chest over one shoulder, behind the neck and down over the other shoulder."""
    cloth = [m for n, m in parts.items() if n.startswith("Clothes")]
    top = max(cloth, key=lambda m: points(m)[:, 2].max())
    both = tree(h.body, top)
    pb, pt = points(h.body), points(top)
    neck = pb[(np.abs(pb[:, 0]) < 0.02) & (pb[:, 1] > 0)]
    collar = pt[np.abs(pt[:, 0]) < 0.075][:, 2].max()  # where the garment meets the neck

    def cast(o, d):
        hit = both.ray_cast(Vector(o), Vector(d))
        return np.array(hit[0]) if hit[0] else None

    lane = 0.079  # how far from the middle the front parts hang
    line = []
    lift = collar - 0.012
    for z in np.linspace(lift - reach, lift - 0.045, 26):
        close = np.interp(z, [lift - reach, lift - 0.045], [lane * 1.02, lane * 0.98])
        q = cast((close, -1.0, z), (0, 1, 0))
        if q is not None:
            line.append(q)
    ys = np.linspace(line[-1][1] + 0.012, 0.055, 12)
    for i, y in enumerate(ys):
        q = cast((np.interp(i, [0, 11], [lane * 0.97, 0.066]), y, 2.5 if False else lift + 0.10), (0, 0, -1))
        if q is not None:
            line.append(q)
    back = line[-1]
    for t in np.linspace(0.15, 0.5, 8):
        a = t * np.pi
        q = cast((math.cos(a) * 0.30, h.centre[1] + 0.02 + math.sin(a) * 0.40, back[2] + 0.006 * math.sin(a)), (-math.cos(a), -math.sin(a), 0))
        if q is not None:
            line.append(q)
    line = np.array(line)
    line[-1, 0] = 0
    path = np.concatenate([line, (line * [-1, 1, 1])[::-1][1:]])
    for _ in range(14):  # smooth
        path[1:-1] = path[1:-1] * 0.5 + (path[:-2] + path[2:]) * 0.25
    path[0, 2] -= uneven
    step = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))])
    n, nv = 96, 15
    s = np.linspace(0, step[-1], n)
    path = np.stack([np.interp(s, step, path[:, i]) for i in range(3)], 1)
    along = np.gradient(path, axis=0)
    along /= np.linalg.norm(along, axis=1)[:, None]
    normal = np.array([np.array(both.find_nearest(Vector(p))[1]) for p in path])
    out = path - np.array([0, h.centre[1] + 0.02, 0])
    out[:, 2] = 0.05
    normal = np.where(((normal * out).sum(1) < 0)[:, None], -normal, normal)
    for _ in range(10):
        normal[1:-1] = normal[1:-1] * 0.4 + (normal[:-2] + normal[2:]) * 0.3
    across = np.cross(along, normal)
    across /= np.linalg.norm(across, axis=1)[:, None]
    normal = np.cross(across, along)
    t = np.linspace(-1, 1, nv)
    from_end = np.minimum(s, s[-1] - s)
    width = half * np.interp(from_end, [0, 0.10, 0.24, 0.34], [1.0, 0.98, 0.80, 0.62])
    grid = path[:, None] + across[:, None] * (t[None] * width[:, None])[..., None]

    def rest(g, gap):  # keep the cloth a little above the body everywhere
        for i in range(n):
            for j in range(nv):
                p, nn, _, _ = both.find_nearest(Vector(g[i, j]))
                p, nn = np.array(p), np.array(nn)
                if nn @ normal[i] < 0:
                    nn = -nn
                high = (g[i, j] - p) @ nn
                if high < gap[i, j] or high > gap[i, j] + 0.006:
                    g[i, j] = g[i, j] + nn * (gap[i, j] - high) * (1.0 if high < gap[i, j] else 0.6)
        return g

    folds = np.interp(from_end, [0, 0.12, 0.30], [0.0010, 0.0022, 0.0042])[:, None] * np.cos(t[None] * np.pi * 2.6 + 0.4)
    gap = clear + 0.0035 + folds
    for _ in range(5):
        grid = rest(grid, gap)
        soft = grid.copy()
        soft[1:-1] = soft[1:-1] * 0.5 + (grid[:-2] + grid[2:]) * 0.25
        soft[:, 1:-1] = soft[:, 1:-1] * 0.7 + (soft[:, :-2] + soft[:, 2:]) * 0.15
        grid = soft
    grid = rest(grid, gap)
    front = grid.reshape(-1, 3)
    nrm = np.repeat(normal, nv, 0)
    faces = sheet(n, nv)
    turned = [tuple(q + len(front) for q in f[::-1]) for f in faces]
    verts = np.concatenate([front, front - nrm * 0.0016])
    rim = []
    ring = [i * nv for i in range(n)] + [(n - 1) * nv + j for j in range(1, nv)] + [i * nv + nv - 1 for i in range(n - 2, -1, -1)] + [j for j in range(nv - 2, 0, -1)]
    for a, b in zip(ring, ring[1:] + ring[:1]):
        rim.append((a, b, b + len(front), a + len(front)))
    faces = faces + turned + rim
    uv = np.stack([np.tile((t + 1) / 2, n), np.repeat(s / s[-1], nv)], 1)
    uv = np.concatenate([uv, uv])
    # the cloth follows whatever lies below it
    wt, names_t = weights(top)
    wb, names_b = weights(h.body)
    names = sorted(set(names_t) | set(names_b))
    big = np.zeros((len(pt) + len(pb), len(names)))
    for k, name in enumerate(names):
        if name in names_t:
            big[: len(pt), k] = wt[:, names_t.index(name)]
        if name in names_b:
            big[len(pt) :, k] = wb[:, names_b.index(name)]
    pts = np.concatenate([pt, pb])
    table = np.zeros((len(front), len(names)))
    for i, p in enumerate(front):
        d = np.linalg.norm(pts - p, axis=1)
        near = np.argsort(d)[:10]
        w = 1 / (d[near] + 0.004) ** 2
        table[i] = (big[near] * w[:, None]).sum(0) / w.sum()
    g = table.reshape(n, nv, -1)
    for _ in range(3):
        g[1:-1] = g[1:-1] * 0.5 + (g[:-2] + g[2:]) * 0.25
    table = g.reshape(len(front), -1)
    table[:, [k for k, q in enumerate(names) if q.endswith("Arm")]] *= 0.25  # raised arms must not crumple it
    for i in range(len(table)):  # four bones at most
        table[i, np.argsort(table[i])[:-4]] = 0
    table /= np.maximum(table.sum(1), 1e-6)[:, None]
    return make("Clothes_gamosa", verts, faces, corner_uvs(faces, uv), material("oa_Clothes_gamosa", _woven(s[-1], half * 2), 0.9), arm, (np.concatenate([table, table]), names))


# ------------------------------------------------------------------ a mekhela: the long skirt of Assam
def _hull(p):
    """Convex outline of points in the plane, counter-clockwise."""
    p = sorted(map(tuple, p))

    def half(q):
        out = []
        for a in q:
            while len(out) > 1 and (out[-1][0] - out[-2][0]) * (a[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (a[0] - out[-2][0]) <= 0:
                out.pop()
            out.append(a)
        return out[:-1]

    return np.array(half(p) + half(p[::-1]))


def mekhela(arm, h, parts, waist=1.045, hem=0.070, clear=0.016, cloth=(0.78, 0.60, 0.30), red=(0.60, 0.05, 0.08)):
    """Wrapped around both legs from the waist to the ankles, with a few pleats in front and a woven border at the hem."""
    garment = max((m for n, m in parts.items() if n.startswith("Clothes")), key=lambda m: points(m)[:, 2].max())
    p = np.concatenate([points(garment), h.points])
    nz, na = 42, 120
    zs = np.linspace(waist, hem, nz)
    ang = np.linspace(-np.pi, np.pi, na, endpoint=False)
    out = np.stack([np.sin(ang), -np.cos(ang)], 1)
    middle = p[np.abs(p[:, 2] - 0.9) < 0.05][:, 1]
    cy = (middle.min() + middle.max()) / 2
    r = np.zeros((nz, na))
    for i, z in enumerate(zs):
        q = p[(np.abs(p[:, 2] - z) < 0.030) & (np.abs(p[:, 0]) < 0.30)][:, :2] - [0, cy]
        k = _hull(q)
        a, b = k, np.roll(k, -1, 0)
        for j, d in enumerate(out):  # where the outline lies in this direction
            e = b - a
            den = d[0] * e[:, 1] - d[1] * e[:, 0]
            with np.errstate(divide="ignore", invalid="ignore"):
                t = (a[:, 0] * e[:, 1] - a[:, 1] * e[:, 0]) / den
                u = (a[:, 0] * d[1] - a[:, 1] * d[0]) / den
            good = (t > 0) & (u >= -1e-6) & (u <= 1 + 1e-6) & np.isfinite(t)
            r[i, j] = t[good].max() if good.any() else 0.12
    for _ in range(6):
        r[1:-1] = r[1:-1] * 0.5 + (r[:-2] + r[2:]) * 0.25
        r = r * 0.5 + (np.roll(r, 1, 1) + np.roll(r, -1, 1)) * 0.25
    r += clear * np.interp(zs, [hem, waist - 0.10, waist], [1.0, 1.0, 0.35])[:, None]
    fall = np.linspace(0, 1, nz)[:, None]
    pleats = np.exp(-((ang + 0.12) / 0.30) ** 2)[None] * (0.0065 * np.cos(ang * 26))[None] * (0.35 + 0.65 * fall)
    waves = 0.0035 * np.sin(ang * 7 + 1.3)[None] * fall**1.5
    r += pleats + waves + 0.006 * np.exp(-((ang + 0.12) / 0.34) ** 2)[None]
    grid = np.stack([out[None, :, 0] * r, cy + out[None, :, 1] * r, np.repeat(zs[:, None], na, 1)], 2)
    verts = grid.reshape(-1, 3)
    faces, uv = [], []
    for i in range(nz - 1):
        for j in range(na):
            k = (j + 1) % na
            faces.append((i * na + j, (i + 1) * na + j, (i + 1) * na + k, i * na + k))
            u0, u1, v0, v1 = j / na * 2, (j + 1) / na * 2, 1 - i / (nz - 1), 1 - (i + 1) / (nz - 1)
            uv += [(u0, v0), (u0, v1), (u1, v1), (u1, v0)]
    # which leg carries it
    x, z = verts[:, 0], verts[:, 2]
    side = np.clip((x + 0.07) / 0.14, 0, 1)
    side = side * side * (3 - 2 * side)
    hip = np.clip((z - 0.80) / 0.17, 0, 1)
    knee = np.clip((0.60 - z) / 0.16, 0, 1)
    names = ["Hips", "LeftUpLeg", "RightUpLeg", "LeftLeg", "RightLeg"]
    leg = 1 - hip
    table = np.stack([hip, leg * side * (1 - knee), leg * (1 - side) * (1 - knee), leg * side * knee, leg * (1 - side) * knee], 1)
    # silk with small flowers, and a red border with larger ones
    H, W = 1536, 1024
    img = np.array(cloth)[None, None] * (1 + 0.06 * noise(H, W, 3, 40) + 0.03 * noise(H, W, 1, 1) + 0.03 * np.sin(np.arange(H) * 2.1)[:, None])[..., None]
    art = np.array([[c == "#" for c in q] for q in _FLOWER])

    def put(cx, cy_, k, colour):
        big = np.repeat(np.repeat(art, k, 0), k, 1)
        y0, x0 = cy_ - big.shape[0] // 2, cx - big.shape[1] // 2
        ys, xs = np.nonzero(big)
        ys, xs = ys + y0, (xs + x0) % W
        ok = (ys >= 0) & (ys < H)
        img[ys[ok], xs[ok]] = np.array(colour) * (0.92 + 0.10 * ((ys[ok] + xs[ok]) % 2))[:, None]

    for row in range(7):
        for col in range(5):
            put(int((col + 0.5 * (row % 2) + 0.25) * W / 5), 130 + row * 165, 2, red)
    top = H - 200
    img[top:] = np.array(red) * (0.95 + 0.07 * noise(H - top, W, 3, 30))[..., None]
    for y, t in ((top + 6, 5), (top + 18, 3), (H - 26, 3), (H - 16, 6)):
        img[y : y + t] = np.array([0.93, 0.78, 0.42])
    for col in range(8):
        put(int((col + 0.5) * W / 8), top + 100, 6, (0.93, 0.78, 0.42))
        put(int((col + 1.0) * W / 8), top + 100, 2, (0.95, 0.93, 0.88))
    bm = bmesh.new()  # the trousers below it are not needed
    bm.from_mesh(garment.data)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < waist - 0.13], context="VERTS")
    bm.to_mesh(garment.data)
    bm.free()
    return make("Clothes_mekhela", verts, faces, uv, material("oa_Clothes_mekhela", picture(img), 0.72), arm, (table, names))


# ------------------------------------------------------------------ a bun with an orchid, earrings, a bindi
def bun(arm, h, hair, colour=(0.075, 0.055, 0.048), size=0.036):
    """The tail of tied hair becomes a knot at the back of the head."""
    knot = np.array([0.0, 0.0, h.ear[2] + 0.004])
    back = np.array([h.radius(math.pi, z) for z in (knot[2], knot[2] + 0.02)]).max() + h.centre[1]
    knot[1] = back + size * 0.50
    # Long open hair is swept back: what hangs below the top of the ears is laid around the head instead, into the knot.
    p = points(hair)
    start = h.ear[2] + 0.034
    ang = np.linspace(0, np.pi, 91)
    skull = np.array([h.radius(a, start + 0.012) for a in ang])  # above the ears, so that these leave no dents
    skull = np.convolve(np.pad(skull, 5, mode="edge"), np.ones(11) / 11, "valid")
    side = np.where(p[:, 0] >= 0, 1.0, -1.0)
    around = np.abs(np.arctan2(p[:, 0], -(p[:, 1] - h.centre[1])))
    away = np.hypot(p[:, 0], p[:, 1] - h.centre[1])
    low = p[:, 2] < start
    long_ = start - p[low, 2]  # length still to be laid around
    a0 = np.clip(around[low], 0.75, np.pi)
    a1 = np.minimum(np.pi, a0 + long_ / 0.088)
    f = (a1 - a0) / np.maximum(np.pi - a0, 1e-3)
    loose = np.clip(away[low] - np.interp(a0, ang, skull), 0.002, 0.016)
    z = start - (start - knot[2]) * (f * f * (3 - 2 * f)) - 0.004 * np.sin(np.pi * f)
    r = np.interp(a1, ang, skull) + 0.0035 + loose * (1 - 0.6 * f)
    p[low] = np.stack([side[low] * r * np.sin(a1), h.centre[1] - r * np.cos(a1), z], 1)
    hair.data.vertices.foreach_set("co", p.reshape(-1))
    hair.data.update()
    nu, nv = 40, 20
    verts, uv = [], []
    for i in range(nu):
        a = i / nu * 2 * np.pi
        for j in range(nv):
            b = (j / (nv - 1) - 0.5) * np.pi
            swirl = a * 3 + b * 4.0
            r = 1 + 0.045 * math.cos(swirl) * math.cos(b)
            verts.append(knot + np.array([size * 1.12 * r * math.cos(b) * math.cos(a), size * 0.80 * math.sin(b), size * r * math.cos(b) * math.sin(a)]))
            uv.append((i / nu * 2, j / (nv - 1)))
    faces = []
    for i in range(nu):
        for j in range(nv - 1):
            q, k = i * nv + j, ((i + 1) % nu) * nv + j
            faces.append((q, q + 1, k + 1, k))
    H, W = 256, 256
    v = np.arange(H)[:, None] / H
    u = np.arange(W)[None] / W
    strands = 0.55 + 0.45 * noise(H, W, 1.2, 1.2)
    wave = 0.5 + 0.5 * np.cos(2 * np.pi * (u * 1.5 * 2 + v * 2 * 1.0) + 6 * noise(H, W, 30, 30))
    x = np.array(colour)[None, None] * (0.45 + 0.9 * wave * strands + 0.5 * noise(H, W, 0.8, 6))[..., None]
    return make("Clothes_bun", verts, faces, corner_uvs(faces, np.array(uv)), material("oa_Clothes_bun", picture(x), 0.45), arm), knot


def combed(arm, h, knot, colour=(0.085, 0.062, 0.054)):
    """Hair that lies close to the head, from the hairline behind the ears to the knot."""
    body, p = h.body, h.points
    cy, ez = h.centre[1], h.ear[2]
    ang = np.abs(np.arctan2(p[:, 0], -(p[:, 1] - cy)))
    r = np.hypot(p[:, 0], p[:, 1] - cy)
    grid = np.linspace(0, np.pi, 91)
    skull = np.array([h.radius(a, ez + 0.046) for a in grid])
    line = ez + np.interp(np.degrees(ang), [0, 46, 57, 68, 78, 88, 98, 106, 118, 140, 180], [0.060, 0.056, 0.030, 0.012, 0.012, 0.032, 0.018, -0.012, -0.036, -0.056, -0.060])
    above = p[:, 2] - line
    ear = (r > np.interp(ang, grid, skull) + 0.006) & (np.abs(p[:, 2] - ez) < 0.045) & (np.degrees(ang) > 60) & (np.degrees(ang) < 125) & (np.abs(p[:, 0]) > h.width * 0.80)
    w, names = weights(body)
    pick = (above > -0.012) & (w[:, names.index("Head")] + w[:, names.index("Neck")] > 0.9) & (np.degrees(ang) > 42) & ~ear & (r > np.interp(ang, grid, skull) * 0.62)
    faces = [q for q in body.data.polygons if all(pick[i] for i in q.vertices)]
    used = sorted({i for q in faces for i in q.vertices})
    index = {v: i for i, v in enumerate(used)}
    nrm = np.zeros_like(p)
    for q in faces:
        for i in q.vertices:
            nrm[i] += np.array(q.normal)
    nrm = nrm[used] / np.maximum(np.linalg.norm(nrm[used], axis=1), 1e-9)[:, None]
    base, far = p[used], above[used]
    mid = np.array([0, cy, ez + 0.02])
    pole = (knot - mid) / np.linalg.norm(knot - mid)
    e2 = np.cross(pole, [1.0, 0, 0])
    e2 /= np.linalg.norm(e2)
    n = (base - mid) / np.linalg.norm(base - mid, axis=1)[:, None]
    phi = np.arctan2(-(n @ e2) * np.sign(e2[2]), np.abs(n[:, 0])) / np.pi + 0.5
    verts = base + nrm * (0.0004 + 0.0034 * np.clip((far + 0.004) / 0.022, 0, 1) ** 0.7)[:, None]
    v = np.clip((far + 0.012) / 0.060, 0, 1)
    uv = [(phi[index[i]] * 2, v[index[i]]) for q in faces for i in q.vertices]
    H, W = 256, 1024
    strand = noise(H, W, 0.9, 60)
    x = np.array(colour)[None, None] * (0.62 + 0.75 * np.clip(strand * 1.6 + 0.25, 0, 1.3) + 0.22 * noise(H, W, 8, 90))[..., None]
    up = np.linspace(1, 0, H)[:, None]
    tips = 0.13 + 0.11 * np.clip(noise(4, W, 1.1, 1)[:1] * 1.4 + 0.5, 0, 1) + 0.04 * noise(4, W, 14, 1)[:1]
    img = np.dstack([x, np.broadcast_to((up > tips) * 1.0, (H, W))])
    mat = material("oa_Hair_combed", Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8), "RGBA"), 0.5)
    return make("Combed", verts, [tuple(index[i] for i in q.vertices) for q in faces], uv, mat, arm, (w[used], names))


def orchid(arm, h, knot, size=0.036, flowers=9):
    """A spray of the foxtail orchid that is worn in the hair at Bihu: small pink flowers around the knot, on one side."""
    parts, uv, cols = [], [], []
    a0, a1 = -0.35, 1.75
    for i in range(flowers * 3):
        f = i / (flowers * 3 - 1)
        a = a0 + (a1 - a0) * f
        ring = i % 3
        c = knot + np.array([size * 1.20 * math.cos(a), -size * (0.55 - 0.24 * ring), size * 1.10 * math.sin(a)]) + RNG.normal(0, 0.0012, 3)
        n = np.array([math.cos(a), -0.75 + 0.35 * ring, math.sin(a)])
        n /= np.linalg.norm(n)
        e1 = np.cross(n, [0, 0, 1.0])
        e1 /= np.linalg.norm(e1)
        e2 = np.cross(n, e1)
        r, turn = 0.0072 * RNG.uniform(0.85, 1.15), RNG.uniform(0, 6)
        v, fc = [c + n * 0.0016], []
        tex = [(0.5, 0.06)]
        for k in range(10):
            b = turn + k * np.pi / 5
            q = r if k % 2 == 0 else r * 0.50
            v.append(c + (e1 * math.cos(b) + e2 * math.sin(b)) * q + n * (0.0030 if k % 2 == 0 else 0.0004))
            tex.append((0.5, 0.94 if k % 2 == 0 else 0.55))
        for k in range(10):
            fc.append((0, 1 + k, 1 + (k + 1) % 10))
        parts.append((np.array(v), fc))
        uv += [tex[j] for q in fc for j in q]
    v, f = merge(parts)
    H = 64
    t = np.linspace(1, 0, H)[:, None, None]  # bottom of the picture: heart of the flower
    x = np.where(t < 0.16, np.array([0.55, 0.05, 0.35]), np.array([0.98, 0.93, 0.96]) * (1 - (t - 0.16)) + np.array([0.86, 0.42, 0.70]) * (t - 0.16)) * np.ones((H, 16, 1))
    return make("Clothes_orchid", v, f, uv, material("oa_Clothes_orchid", picture(x), 0.7), arm)


def earrings(arm, h, gold=(0.86, 0.62, 0.20), stone=(0.62, 0.03, 0.08)):
    """Small crescents, after the half moon of Assamese jewellery."""
    parts, uv = [], []
    p = h.points
    for s in (-1, 1):
        near = p[(p[:, 0] * s > h.width - 0.016) & (p[:, 2] < h.ear[2] - 0.012) & (p[:, 2] > h.ear[2] - 0.045) & (np.abs(p[:, 1] - h.ear[1]) < 0.03)]
        lobe = near[near[:, 2].argmin()] + np.array([s * 0.0012, -0.001, 0.004])
        a = np.linspace(np.pi * 1.12, np.pi * 1.88, 21)
        c = lobe + np.array([0, -0.001, -0.004])
        path = np.stack([np.full(21, c[0]) + s * 0.0006, c[1] + 0.0080 * np.cos(a), c[2] + 0.0080 * np.sin(a) + 0.0010], 1)
        v, f = tube(path, 1.0, 8, up=(1, 0, 0))
        fat = np.repeat(0.0004 + 0.0021 * np.sin(np.linspace(0, np.pi, 21)) ** 0.8, 8)[:, None]
        v = np.repeat(path, 8, 0) + (v - np.repeat(path, 8, 0)) * fat
        parts.append((v, f))
        uv += [(0.25, 0.5)] * sum(len(q) for q in f)
        for drop, r, u in ((np.array([s * 0.0010, 0, -0.0005]), 0.0021, 0.75), (np.array([s * 0.0006, -0.001, -0.0140]), 0.0017, 0.75)):
            m, k = 8, 6
            vv = [lobe + drop + r * np.array([math.cos(j / (k - 1) * np.pi - np.pi / 2) * math.cos(i / m * 2 * np.pi), math.cos(j / (k - 1) * np.pi - np.pi / 2) * math.sin(i / m * 2 * np.pi), math.sin(j / (k - 1) * np.pi - np.pi / 2)]) for i in range(m) for j in range(k)]
            ff = [(i * k + j, ((i + 1) % m) * k + j, ((i + 1) % m) * k + j + 1, i * k + j + 1) for i in range(m) for j in range(k - 1)]
            parts.append((np.array(vv), ff))
            uv += [(u, 0.5)] * sum(len(q) for q in ff)
    v, f = merge(parts)
    img = Image.new("RGB", (16, 8), tuple(int(c * 255) for c in gold))
    img.paste(tuple(int(c * 255) for c in stone), (8, 0, 16, 8))
    return make("Clothes_jewels", v, f, uv, material("oa_Clothes_jewels", img, 0.28), arm)


def bindi(arm, h, colour=(0.66, 0.02, 0.07), r=0.0036):
    z = h.eye[2] + 0.0185
    q = h.tree.ray_cast(Vector((0, -1, z)), Vector((0, 1, 0)))
    c, n = np.array(q[0]), np.array(q[1])
    n = -n if n[1] > 0 else n
    e1 = np.array([1.0, 0, 0])
    e2 = np.cross(n, e1)
    v = [c + n * 0.0016]
    for ring, up in ((0.55, 0.0014), (1.0, 0.0004)):
        v += [c + (e1 * math.cos(a) + e2 * math.sin(a)) * r * ring + n * up for a in np.linspace(0, 2 * np.pi, 16, endpoint=False)]
    f = [(0, 1 + i, 1 + (i + 1) % 16) for i in range(16)] + [(1 + i, 17 + i, 17 + (i + 1) % 16, 1 + (i + 1) % 16) for i in range(16)]
    img = Image.new("RGB", (8, 8), tuple(int(x * 255) for x in colour))
    return make("Clothes_bindi", v, f, [(0.5, 0.5)] * sum(len(q) for q in f), material("oa_Clothes_bindi", img, 0.6), arm)


def cut_hair(hair, h, rim=0.036):
    """Hair under the turban only pokes through it; the tufts at the temples look untidy beside it."""
    bm = bmesh.new()
    bm.from_mesh(hair.data)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z > h.eye[2] + rim or v.co.y < h.ear[1] + 0.004], context="VERTS")
    bm.to_mesh(hair.data)
    bm.free()


def add(look, body, meshes, arm):
    parts = {m.name.split(".")[0]: m for m in meshes}
    h = Head(body, parts)
    print("head: eyes", h.eye.round(3), "nose", h.nose.round(3), "top", round(h.top, 3), "width", round(h.width, 3), "ear", h.ear.round(3))
    out = []
    for e in look.get("extras", []):
        e = dict(e)
        kind = e.pop("what")
        if kind == "peta":
            cut_hair(parts["Hair"], h, e.get("rim", 0.034) + 0.006)
            out.append(peta(arm, h, **e))
        elif kind == "bun":
            flower = e.pop("orchid", False)
            o, knot = bun(arm, h, parts["Hair"], **e)
            out += [o, combed(arm, h, knot), *([orchid(arm, h, knot)] if flower else [])]
        elif kind in ("gamosa", "mekhela"):
            out.append({"gamosa": gamosa, "mekhela": mekhela}[kind](arm, h, parts, **e))
        else:
            out.append({"spectacles": spectacles, "moustache": moustache, "earrings": earrings, "bindi": bindi}[kind](arm, h, **e))
    for o in out:  # faces must look outwards
        if o.name.startswith("Clothes") and o.name not in ("Clothes_gamosa",):
            bm = bmesh.new()
            bm.from_mesh(o.data)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(o.data)
            bm.free()
    return out
