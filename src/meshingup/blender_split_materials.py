"""Split the fused body mesh of a rigged GLB into named material regions (skin / hair / suit / gloves / boots).

The result looks identical (every region keeps the original texture and UVs); only the material slots change, so a
region can later be replaced. The classification is a heuristic (texture colour at each triangle's UV centroid plus the
dominant bone group), not a confirmed semantic segmentation, and the report says so.
"""
import bpy
import collections
import colorsys
import json
import sys

import numpy as np

source_path, output_path, report_path = sys.argv[sys.argv.index("--") + 1:]

bpy.ops.object.select_all(action='SELECT'); bpy.ops.object.delete(use_global=False)
bpy.ops.import_scene.gltf(filepath=source_path)
sc = bpy.context.scene
meshes = [o for o in sc.objects if o.type == 'MESH' and any(m.type == 'ARMATURE' for m in o.modifiers)]
body = max([o for o in meshes if not o.data.shape_keys], key=lambda o: len(o.data.vertices)); m = body.data
if len(m.materials) != 1:
    print("MESHINGUP_SPLIT_ERROR: la malla principal ya tiene %d materiales; solo separo una malla con un material." % len(m.materials), file=sys.stderr)
    raise RuntimeError("la malla principal ya tiene varios materiales")
mat0 = m.materials[0]
img = next(n.image for n in mat0.node_tree.nodes if n.type == 'TEX_IMAGE'); W, H = img.size
px = np.empty(W * H * 4, dtype=np.float32); img.pixels.foreach_get(px); px = px.reshape(H, W, 4)[:, :, :3]
CAT = {}
for b in ('head', 'neck', 'hairBack', 'hairBackLeft', 'hairBackRight', 'hairLeft', 'hairRight'): CAT[b] = 'head'
for s in ('left', 'right'):
    for b in ('Hand', 'IndexProximal', 'IndexIntermediate', 'IndexDistal', 'MiddleProximal', 'MiddleIntermediate', 'MiddleDistal', 'RingProximal', 'RingIntermediate', 'RingDistal', 'LittleProximal', 'LittleIntermediate', 'LittleDistal', 'ThumbMetacarpal', 'ThumbProximal', 'ThumbDistal'): CAT[s + b] = 'hand'
    for b in ('Shoulder', 'UpperArm', 'LowerArm'): CAT[s + b] = 'arm'
    for b in ('UpperLeg', 'LowerLeg'): CAT[s + b] = 'leg'
    CAT[s + 'Foot'] = 'foot'
for b in ('hips', 'spine', 'chest'): CAT[b] = 'torso'
cats = ['head', 'hand', 'arm', 'leg', 'foot', 'torso']
groups = {g.index: CAT.get(g.name) for g in body.vertex_groups}
vw = np.zeros((len(m.vertices), len(cats)), dtype=np.float32)
for v in m.vertices:
    for g in v.groups:
        c = groups.get(g.group)
        if c: vw[v.index, cats.index(c)] += g.weight
uv = m.uv_layers.active.data
labels = []; stats = collections.Counter()
for p in m.polygons:
    u = np.mean([uv[l].uv[:] for l in p.loop_indices], axis=0)
    col = px[min(H - 1, max(0, int(u[1] * H))), min(W - 1, max(0, int(u[0] * W)))]
    h, s, v = colorsys.rgb_to_hsv(*[float(x) for x in col])
    region = cats[int(np.argmax(vw[list(p.vertices)].mean(0)))] if vw[list(p.vertices)].sum() > 0 else 'torso'
    warm = col[0] > col[2] + 0.04
    if warm and v > 0.55 and s < 0.55 and (col[0] - col[2]) > 0.07: cls = 'skin'          # peach tones
    elif warm and region == 'head' and v <= 0.55: cls = 'hair'                           # dark brown around the head
    elif region == 'hand': cls = 'gloves'
    elif region == 'foot': cls = 'boots'
    else: cls = 'suit'
    labels.append(cls); stats[(cls, region)] += 1
order = ['skin', 'hair', 'suit', 'gloves', 'boots']
names = {c: 'Meido · ' + {'skin': 'piel', 'hair': 'pelo', 'suit': 'traje', 'gloves': 'guantes', 'boots': 'botas'}[c] for c in order}
def make(debug):
    base = mat0.copy() if debug else None
    out = []
    for c in order:
        mt = mat0.copy(); mt.name = names[c] + (' (debug)' if debug else '')
        if debug:
            col = {'skin': (1, .7, .55, 1), 'hair': (.45, .2, .05, 1), 'suit': (.1, .3, .9, 1), 'gloves': (.1, .9, .2, 1), 'boots': (.95, .1, .1, 1)}[c]
            bs = next(n for n in mt.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
            for l in list(mt.node_tree.links):
                if l.to_node == bs and l.to_socket.name == 'Base Color': mt.node_tree.links.remove(l)
            bs.inputs['Base Color'].default_value = col
        out.append(mt)
    return out
def apply(mats):
    m.materials.clear()
    for mt in mats: m.materials.append(mt)
    idx = {c: i for i, c in enumerate(order)}
    for p, c in zip(m.polygons, labels): p.material_index = idx[c]
def export(path):
    bpy.ops.object.select_all(action='SELECT')
    res = bpy.ops.export_scene.gltf(filepath=path, export_format='GLB', export_skins=True, export_animations=bool(bpy.data.actions),
                                    export_animation_mode='ACTIONS', export_frame_range=True, export_morph=True, export_morph_normal=False)
    assert 'FINISHED' in res
apply(make(False)); export(output_path)
tri = collections.Counter(labels)
rep = {'reconstruction': False, 'method': 'texture_colour_and_bone_region_v1', 'confidence': 'low: heuristic, review before using for clothing swaps', 'triangles': dict(tri), 'by_region': {f'{c}/{r}': n for (c, r), n in stats.items()}, 'materials': [names[c] for c in order]}
json.dump(rep, open(report_path, 'w'), indent=1, ensure_ascii=False); print('MESHINGUP_SPLIT_COMPLETE: ' + json.dumps(rep, ensure_ascii=False))
