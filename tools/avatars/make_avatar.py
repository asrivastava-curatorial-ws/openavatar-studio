"""Builds one talking character as a GLB file with Blender's Python module.

Ingredients: MakeHuman's body, clothes and hair (the exported result is CC0), MPFB (GPL, used as a tool) and the skeleton
and face shapes from TalkingHead (MIT). Colours are changed here, so that no two museums need to look the same.

    python make_avatar.py looks/asha.json out/asha.glb --mpfb DIR --makehuman DIR --talkinghead DIR
"""

import argparse
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

import bpy
import numpy as np
from PIL import Image

ap = argparse.ArgumentParser()
ap.add_argument("look")
ap.add_argument("out")
ap.add_argument("--mpfb", required=True)
ap.add_argument("--makehuman", required=True)
ap.add_argument("--talkinghead", required=True)
a = ap.parse_args()
look = json.loads(Path(a.look).read_text())
MH, TH, MPFB = a.makehuman, a.talkinghead + "/blender/MPFB", a.mpfb + "/src/mpfb"

ext = bpy.utils.user_resource("EXTENSIONS", path="user_default", create=True)
if not os.path.isdir(os.path.join(ext, "mpfb")):
    shutil.copytree(MPFB, os.path.join(ext, "mpfb"))
bpy.ops.preferences.addon_enable(module="bl_ext.user_default.mpfb")
mpfb = sys.modules["bl_ext.user_default.mpfb"]
from bl_ext.user_default.mpfb.entities.rig import Rig  # noqa: E402
from bl_ext.user_default.mpfb.services.exportservice import ExportService  # noqa: E402
from bl_ext.user_default.mpfb.services.humanservice import HumanService  # noqa: E402
from bl_ext.user_default.mpfb.services.locationservice import LocationService  # noqa: E402
from bl_ext.user_default.mpfb.services.objectservice import ObjectService  # noqa: E402
from bl_ext.user_default.mpfb.services.rigservice import RigService  # noqa: E402
from bl_ext.user_default.mpfb.services.targetservice import TargetService  # noqa: E402

user = Path(LocationService.get_user_data())
for d in ("clothes", "hair", "skins", "eyes", "eyebrows", "eyelashes", "teeth", "tongue"):  # fresh copies: their pictures get new colours
    shutil.rmtree(user / d, ignore_errors=True)
    shutil.copytree(f"{MH}/{d}", user / d)


# ------------------------------------------------------------------ colours
def load(p):
    return np.asarray(Image.open(p).convert("RGBA"), np.float32) / 255


def save(p, x):
    Image.fromarray((np.clip(x, 0, 1) * 255).astype(np.uint8)).save(p)


def picture(folder, word="diffuse"):
    files = sorted(p for p in Path(folder).glob("*.png") if not any(w in p.name for w in ("normal", "_ao", "bump", "spec")))
    return next((p for p in files if word in p.name), files[0])


def skin():
    s = look["skin"]
    t = user / "skins" / "textures"
    x, y = load(t / s["from"]), load(t / s["to"])
    if y.shape != x.shape:
        y = np.asarray(Image.open(t / s["to"]).convert("RGBA").resize((x.shape[1], x.shape[0]), Image.LANCZOS), np.float32) / 255
    m = x * (1 - s["mix"]) + y * s["mix"]
    m[..., :3] = np.clip(m[..., :3] * np.array(s.get("tint", [1, 1, 1])), 0, 1)
    m[..., 3] = 1
    name = "oa_skin.png"
    save(t / name, m)
    d = user / "skins" / "oa"
    d.mkdir(exist_ok=True)
    src = (user / "skins" / "young_asian_female" / "young_asian_female.mhmat").read_text()
    (d / "oa.mhmat").write_text("\n".join(f"diffuseTexture ../textures/{name}" if ln.startswith("diffuseTexture") else ln for ln in src.splitlines()))
    return "oa/oa.mhmat"


def tint_hair(folder, spec):
    p = picture(folder)
    x = load(p)
    g = x[..., :3] @ np.array([0.3, 0.59, 0.11])
    g = (g - np.percentile(g, 1)) / max(1e-3, np.percentile(g, 99) - np.percentile(g, 1))
    lo, hi = np.array(spec["dark"]), np.array(spec["light"])
    x[..., :3] = lo + np.clip(g, 0, 1)[..., None] ** spec.get("gamma", 1.0) * (hi - lo)
    save(p, x)


def recolour(x, near, to, spread=0.22, keep_shade=True, least=0.06):
    """Replace a colour family (by hue) with another, keeping folds and weave."""
    rgb = x[..., :3]
    mx, mn = rgb.max(-1), rgb.min(-1)
    c = mx - mn
    h = np.zeros_like(mx)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    ok = c > least
    h = np.where(ok & (mx == r), ((g - b) / np.maximum(c, 1e-6)) % 6, h)
    h = np.where(ok & (mx == g), (b - r) / np.maximum(c, 1e-6) + 2, h)
    h = np.where(ok & (mx == b), (r - g) / np.maximum(c, 1e-6) + 4, h) / 6
    d = np.abs(h - near)
    w = np.clip(1.4 - np.minimum(d, 1 - d) / spread, 0, 1) * ok
    shade = rgb.mean(-1) / max(1e-3, float(rgb.mean(-1)[w > 0.8].mean()) if (w > 0.8).any() else 1)
    new = np.array(to)[None, None] * (shade[..., None] if keep_shade else 1)
    x[..., :3] = rgb * (1 - w[..., None]) + new * w[..., None]
    return x


def kurti(folder, s):
    """Plain top with a woven border; the printed emblem is covered with cloth from the back of the garment."""
    p = picture(folder)
    x = load(p)
    k = x.shape[0] / 490
    y0, y1, x0, x1 = (int(v * k) for v in (70, 156, 342, 432))
    back = int(248 * k)
    x[y0:y1, x0:x1] = x[y0:y1, x0 - back : x1 - back]
    top = np.ones(x.shape[:2], bool)
    top[int(212 * k) :, : int(372 * k)] = False  # not the jeans
    top[int(314 * k) : int(408 * k), int(356 * k) :] = True  # but the corners of the sleeves beside them
    if s.get("whole"):  # worn with a skirt: everything is cloth
        top[:] = True
    y = x.copy()
    rgb = x[..., :3]
    dark = (rgb[..., 2] - rgb[..., 0] > 0.2) & (rgb.mean(-1) < 0.86 * np.median(rgb.mean(-1)[top & (rgb[..., 2] - rgb[..., 0] > 0.2)]))  # the band around the neck
    y = recolour(y, 0.075, s["border"], 0.07, least=s.get("clean", 0.06))  # first the orange border, because the new cloth may be golden itself
    y = recolour(y, 0.61, s["cloth"], 0.17)
    if s.get("collar"):
        y[dark, :3] = np.array(s["collar"]) * (rgb[dark].mean(-1) / rgb[dark].mean())[:, None]
    x[top] = y[top]
    if s.get("trousers"):
        j = recolour(x.copy(), 0.58, s["trousers"], 0.2)
        x[~top] = j[~top]
    save(p, x)


def shirt(folder, s):
    p = picture(folder)
    x = load(p)
    for near, to, spread in s["swap"]:
        x = recolour(x, near, to, spread)
    if "lift" in s:
        x[..., :3] = np.clip(x[..., :3] * s["lift"], 0, 1)
    save(p, x)


EDITS = {"kurti": kurti, "shirt": shirt}
for item in look["clothes"]:
    if item.get("edit"):
        EDITS[item["edit"]["how"]](user / "clothes" / item["asset"], item["edit"])
tint_hair(user / "hair" / look["hair"]["asset"], look["hair"])
for f in (user / "eyes" / "materials").glob("*_eye.png"):  # every eye asset ends up with the chosen colour
    if f.name != f"{look.get('eye_colour', 'brown')}_eye.png":
        shutil.copy(user / "eyes" / "materials" / f"{look.get('eye_colour', 'brown')}_eye.png", f)
for f in (user / "eyes" / "materials").glob("*_eye.png"):  # MakeHuman's brown is rather red
    e = load(f)
    grey = e[..., :3].mean(-1, keepdims=True)
    white = np.clip((e[..., :3].min(-1, keepdims=True) - 0.35) * 4, 0, 1)
    e[..., :3] = e[..., :3] * white + (1 - white) * (grey + (e[..., :3] - grey) * 0.55) * np.array([0.80, 0.70, 0.62])
    save(f, e)
if "brows" in look:
    tint_hair(user / "eyebrows" / look["eyebrows"], look["brows"])

# ------------------------------------------------------------------ body
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o, do_unlink=True)
s = importlib.util.spec_from_file_location("thaddon", f"{TH}/talkinghead-addon.py")
th = importlib.util.module_from_spec(s)
s.loader.exec_module(th)

macro = TargetService.get_default_macro_info_dict()
macro.update(look["macro"])
body = HumanService.create_human(macro_detail_dict=macro)
for t, w in look.get("targets", {}).items():
    f = [os.path.join(r, x) for r, _, fs in os.walk(f"{MPFB}/data/targets") for x in fs if x.startswith(t + ".target")]
    if not f:
        raise SystemExit(f"unknown target {t}")
    TargetService.load_target(body, f[0], weight=w, name=t)
rig = Rig.from_json_file_and_basemesh(f"{TH}/talkinghead.mpfbskel", body)
arm = rig.create_armature_and_fit_to_basemesh()
RigService.normalize_rotation_mode(arm)
body.parent = arm
RigService.load_weights(arm, body, f"{TH}/talkinghead.mhw")
RigService.ensure_armature_modifier(body, arm)
HumanService.set_character_skin(str(user / "skins" / skin()), body, skin_type="GAMEENGINE", material_instances=False)

parts = [("Eyes", "eyes", look.get("eyes", "high-poly")), ("Eyebrows", "eyebrows", look["eyebrows"]), ("Eyelashes", "eyelashes", look["eyelashes"]),
         ("Teeth", "teeth", "teeth_base"), ("Tongue", "tongue", "tongue01"), ("Hair", "hair", look["hair"]["asset"])] + [("Clothes", "clothes", c["asset"]) for c in look["clothes"]]
for kind, sub, name in parts:
    f = next(x for x in sorted(os.listdir(user / sub / name)) if x.endswith(".mhclo"))
    obj = HumanService.add_mhclo_asset(str(user / sub / name / f), body, asset_type=kind, material_type="GAMEENGINE", subdiv_levels=0)
    obj["oa_kind"], obj["oa_asset"] = kind, name

copy = ExportService.create_character_copy(body, name_suffix="_x")
nb = ObjectService.find_object_of_type_amongst_nearest_relatives(copy, "Basemesh")
TargetService.bake_targets(nb)
meshes = [nb] + [c for c in ObjectService.get_list_of_children(copy) if c.type == "MESH" and c is not nb]
face = [m for m in meshes if m is nb or m.get("oa_kind") in ("Eyes", "Eyebrows", "Eyelashes", "Teeth", "Tongue")]
th.build_targets(mpfb, face, f"{TH}/talkinghead-targets.zip")
ExportService.bake_modifiers_remove_helpers(nb, bake_masks=True, bake_subdiv=True, remove_helpers=True, also_proxy=True)

xarm = copy if copy.type == "ARMATURE" else nb.parent
for o in list(bpy.data.objects):
    if o is not xarm and o not in meshes:
        bpy.data.objects.remove(o, do_unlink=True)
xarm.name = "Armature"
if look.get("hide_socks", True):  # the socks of MakeHuman's shoes poke through trousers
    import bmesh

    for m in meshes:
        if m.get("oa_asset", "").startswith("shoes"):
            top = min((m.matrix_world @ v.co).z for v in m.data.vertices) + look.get("sock_line", 0.085)
            bm = bmesh.new()
            bm.from_mesh(m.data)
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if (m.matrix_world @ v.co).z > top], context="VERTS")
            bm.to_mesh(m.data)
            bm.free()
for m in meshes:  # the finishing step sets transparency by these names
    kind = "Body" if m is nb else m.get("oa_kind", "Clothes")
    m.name = m.data.name = kind if kind != "Clothes" else f"Clothes_{meshes.index(m)}"
    for i, slot in enumerate(m.material_slots):
        slot.material.name = f"oa_{kind}_{i}" if kind != "Clothes" else f"oa_{m.name}_{i}"
sel = [xarm] + meshes
for o in sel:
    o.select_set(True)
bpy.context.view_layer.objects.active = xarm
th.scale_character([xarm])
th.fix_bone_axes([xarm])
bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.object.select_all(action="DESELECT")
for o in sel:
    o.select_set(True)
bpy.context.view_layer.objects.active = xarm
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
if look.get("extras"):
    sys.path.insert(0, str(Path(__file__).parent))
    import extras

    more = extras.add(look, nb, meshes, xarm)
    meshes += more
    for o in more:
        o.select_set(True)
for m in meshes:
    keys = m.data.shape_keys
    print(m.name, len(m.data.vertices), "vertices", len(keys.key_blocks) if keys else 0, "shapes")
os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
bpy.ops.export_scene.gltf(filepath=a.out, export_format="GLB", use_selection=True, export_animations=False, export_morph=True, export_morph_normal=False,
                          export_skins=True, export_all_influences=False, export_yup=True)
print("saved", a.out, os.path.getsize(a.out) // 1024, "KB")
