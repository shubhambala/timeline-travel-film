"""Step 7, runs inside Blender. Renders one shot.

blender -b --factory-startup -P film.py -- <shot> <frames: a,b,c or a-b or all> <out folder> [samples] [resolution %]
Reads build/edit.json. 1 unit = 1 km. Saves each frame as half-float RGB .npy (HDR), and skips frames that already exist.
"""
import warnings
warnings.filterwarnings('ignore')
import OpenImageIO as oiio
import bpy, sys, json, math, time, numpy as np
from pathlib import Path
from mathutils import Vector, Matrix
sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import CACHE as C, read
from sun import sun
A = sys.argv[sys.argv.index('--') + 1:]
SHOT = A[0]
OUT = Path(A[2])
SPP = int(A[3]) if len(A) > 3 else 64
RES = int(A[4]) if len(A) > 4 else 100
E = read('edit.json')
S = next((s for s in E['shots'] if s['id'] == SHOT))
S = {**E['defaults'], **S}
DW = sum(S['dist']) / 2 if isinstance(S['dist'], list) else S['dist']
BPF = 60 / E['bpm'] * E['fps']
F0, F1 = (round(S['b0'] * BPF), round(S['b1'] * BPF))
if A[1] == 'all':
    FR = list(range(F0, F1))
elif '-' in A[1]:
    FR = list(range(int(A[1].split('-')[0]), int(A[1].split('-')[1]) + 1))
else:
    FR = [int(x) for x in A[1].split(',')]
sc = bpy.context.scene
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
G = np.load(C / f"geo/{S['geo']}.npz")
COL = [c ** 2.2 for c in S['color']]
HERE = E['boxes'][S['geo']]
el, az = sun(S['sun'], HERE[0], HERE[1], E['utc_offset'])
SD = Vector((math.sin(math.radians(az)) * math.cos(math.radians(el)), math.cos(math.radians(az)) * math.cos(math.radians(el)), math.sin(math.radians(el))))
print('SUN', S['sun'], round(el, 1), round(az, 1))

# nodes helpers

class N:

    def __init__(s, t):
        s.t = t

    def __call__(s, k, inp={}, **p):
        n = s.t.nodes.new(k)
        for a, v in p.items():
            setattr(n, a, v)
        for a, v in inp.items():
            i = n.inputs[a]
            if isinstance(v, bpy.types.NodeSocket):
                s.t.links.new(v, i)
            else:
                i.default_value = v
        return n

    def math(s, op, a, b=None, c=None, clamp=False):
        n = s.t.nodes.new('ShaderNodeMath')
        n.operation = op
        n.use_clamp = clamp
        for i, v in enumerate((a, b, c)):
            if v is None:
                continue
            if isinstance(v, bpy.types.NodeSocket):
                s.t.links.new(v, n.inputs[i])
            else:
                n.inputs[i].default_value = v
        return n.outputs[0]

    def vec(s, op, a, b=None):
        n = s.t.nodes.new('ShaderNodeVectorMath')
        n.operation = op
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, bpy.types.NodeSocket):
                s.t.links.new(v, n.inputs[i])
            else:
                n.inputs[i].default_value = v
        return n.outputs['Value'] if op in ('DOT_PRODUCT', 'LENGTH', 'DISTANCE') else n.outputs[0]
HZ = S['haze_km']
FCOL = S['fog_color']
FSUN = S['fog_sun']
CAMH = []

def fog(n, shader):
    """Aerial perspective: optical path through an exponential atmosphere (8 km scale height) between camera and point, brighter toward the sun. Camera rays only."""
    geo = n('ShaderNodeNewGeometry')
    cam = n('ShaderNodeCameraData')
    lp = n('ShaderNodeLightPath')
    h2 = n.math('MAXIMUM', n.math('SUBTRACT', n.vec('LENGTH', n.vec('ADD', geo.outputs['Position'], (0, 0, 6371))), 6371), 0)
    v = n('ShaderNodeValue')
    v.name = 'CAMH'
    CAMH.append(v)
    h1 = v.outputs[0]
    ex = lambda h: n.math('EXPONENT', n.math('DIVIDE', h, -S['scale_h']))
    dh = n.math('MAXIMUM', n.math('SUBTRACT', h1, h2), 0.05)
    dens = n.math('DIVIDE', n.math('MULTIPLY', n.math('SUBTRACT', ex(h2), ex(h1)), S['scale_h']), dh)
    tau = n.math('DIVIDE', n.math('MULTIPLY', cam.outputs['View Distance'], dens), HZ)
    f = n.math('SUBTRACT', 1, n.math('EXPONENT', n.math('MULTIPLY', tau, -1)))
    f = n.math('MULTIPLY', f, lp.outputs['Is Camera Ray'])
    mu = n.math('MAXIMUM', n.math('MULTIPLY', n.vec('DOT_PRODUCT', geo.outputs['Incoming'], tuple(SD)), -1), 0)
    g = n.math('POWER', mu, 5)
    mx = n('ShaderNodeMix', data_type='RGBA')
    mx.inputs['A'].default_value = (*FCOL, 1)
    mx.inputs['B'].default_value = (*FSUN, 1)
    n.t.links.new(g, mx.inputs['Factor'])
    e = n('ShaderNodeEmission', {'Color': mx.outputs['Result'] if 'Result' in mx.outputs else mx.outputs[2], 'Strength': S['fog_gain']})
    return n('ShaderNodeMixShader', {0: f, 1: shader, 2: e.outputs[0]}).outputs[0]

def terrain_mat(k):
    mt = bpy.data.materials.new(f't{k}')
    mt.use_nodes = True
    t = mt.node_tree
    t.nodes.clear()
    n = N(t)
    im = bpy.data.images.load(str(C / ('tex/globe.png' if k == 3 else f"tex/{S['geo']}_{k}.png")))
    im.alpha_mode = 'CHANNEL_PACKED'
    tx = n('ShaderNodeTexImage', interpolation='Cubic', extension='EXTEND', image=im)
    hs = n('ShaderNodeHueSaturation', {'Saturation': S['sat'], 'Value': S['albedo'], 'Color': tx.outputs[0]})
    gm = n('ShaderNodeGamma', {'Color': hs.outputs[0], 'Gamma': S['tex_gamma']})
    tn = n('ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY')
    tn.inputs['Factor'].default_value = 1
    t.links.new(gm.outputs[0], tn.inputs['A'])
    tn.inputs['B'].default_value = (*S['tint'], 1)
    d = n('ShaderNodeBsdfPrincipled', {'Base Color': tn.outputs['Result'] if 'Result' in tn.outputs else tn.outputs[2], 'Roughness': 0.95, 'Specular IOR Level': 0.12})
    ns = n('ShaderNodeTexNoise', {'Vector': n('ShaderNodeNewGeometry').outputs['Position'], 'Scale': 9.0, 'Detail': 4.0, 'Roughness': 0.65})
    bp = n('ShaderNodeBump', {'Height': ns.outputs[0], 'Strength': 0.35, 'Distance': 0.012})
    wm = n('ShaderNodeMix', data_type='RGBA')
    wm.inputs['Factor'].default_value = S['water_tex']
    wm.inputs['A'].default_value = (*S['water'], 1)
    t.links.new(gm.outputs[0], wm.inputs['B'])
    w = n('ShaderNodeBsdfPrincipled', {'Base Color': wm.outputs['Result'] if 'Result' in wm.outputs else wm.outputs[2], 'Roughness': 0.42 if k == 3 or S['geo'] == 'final' else S['water_rough'], 'IOR': 1.33, 'Normal': bp.outputs[0]})
    sh = n('ShaderNodeMixShader', {0: tx.outputs[1], 1: d.outputs[0], 2: w.outputs[0]}).outputs[0]
    t.links.new(fog(n, sh), n('ShaderNodeOutputMaterial').inputs[0])
    mt.cycles.emission_sampling = 'NONE'
    return mt

def grid(name, V, M, mat, vr=(0, 1)):
    nv = V.shape[0]
    me = bpy.data.meshes.new(name)
    v = V
    me.vertices.add(nv * nv)
    me.vertices.foreach_set('co', v.reshape(-1).astype(np.float32))
    j, i = np.nonzero(M)
    a = j * nv + i
    q = np.stack([a, a + nv, a + nv + 1, a + 1], 1).astype(np.int32)
    me.loops.add(q.size)
    me.loops.foreach_set('vertex_index', q.reshape(-1))
    me.polygons.add(len(q))
    me.polygons.foreach_set('loop_start', np.arange(0, q.size, 4, dtype=np.int32))
    me.update(calc_edges=True)
    u = np.stack([q % nv / (nv - 1), 1 - (vr[0] + q // nv / (nv - 1) * (vr[1] - vr[0]))], -1).astype(np.float32)
    l = me.uv_layers.new(name='uv')
    l.uv.foreach_set('vector', u.reshape(-1))
    me.polygons.foreach_set('use_smooth', np.ones(len(q), bool))
    me.materials.append(mat)
    o = bpy.data.objects.new(name, me)
    sc.collection.objects.link(o)
    return o
t0 = time.time()
for k in range(4):
    if f'v{k}' in G:
        grid(f'g{k}', G[f'v{k}'], G[f'm{k}'], terrain_mat(k), (0.06, 0.94) if k == 3 else (0, 1))
FIN = S['geo'] == 'final'
DIVE = S['id'] == 'dive'

# route
Rt = (G['r0'] if FIN else G['route']).astype(np.float64)
lift = S['lift'] * DW / 20
Rt = Rt + np.array([0, 0, lift])

# flight: lift to a cruise height
if S.get('arc'):
    Rt[:, 2] += S['arc']

def emis(name, strength, col):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    t = m.node_tree
    t.nodes.clear()
    n = N(t)
    e = n('ShaderNodeEmission', {'Color': (*col, 1), 'Strength': strength})
    t.links.new(e.outputs[0], n('ShaderNodeOutputMaterial').inputs[0])
    return (m, e)
mt, EM = emis('route', S['glow'], COL)
mh, EH = emis('head', S['glow'] * 3, [0.6 + 0.4 * c for c in COL])
cu = bpy.data.curves.new('route', 'CURVE')
cu.dimensions = '3D'
sp = cu.splines.new('POLY')
st = max(1, len(Rt) // 1500)
Rs = Rt[::st]
sp.points.add(len(Rs) - 1)
sp.points.foreach_set('co', np.c_[Rs, np.ones(len(Rs))].reshape(-1))
cu.bevel_depth = S['width'] * DW / 20
cu.bevel_resolution = 3
cu.use_fill_caps = True
cu.materials.append(mt)
ro = bpy.data.objects.new('route', cu)
sc.collection.objects.link(ro)
bpy.ops.mesh.primitive_uv_sphere_add(radius=S['width'] * DW / 20 * 2.6, segments=24, ring_count=12)
hd = bpy.context.object
hd.data.materials.append(mh)
seg = np.r_[0, np.cumsum(np.linalg.norm(np.diff(Rt, axis=0), axis=1))]
L = seg[-1]

def smooth(P, km):
    sg = km / (L / len(P))
    r = int(3 * sg) + 1
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sg) ** 2)
    k /= k.sum()
    Q = np.pad(P, ((r, r), (0, 0)), mode='reflect', reflect_type='odd')
    return np.stack([np.convolve(Q[:, i], k, 'valid') for i in range(3)], 1)
SM = smooth(Rt, min(S['smooth_km'], L / 7))
S['u'] = [S['u0'], S['u0'] + S['km'] / L] if S.get('km') is not None else S['u']

# keep the camera track above local ridges
if S['ridge']:
    from collections import deque
    w_ = max(1, int(4 / (L / len(Rt))))
    z_ = np.pad(Rt[:, 2], w_, mode='edge')
    SM[:, 2] = np.convolve(np.pad(np.array([z_[i:i + 2 * w_ + 1].max() for i in range(len(Rt))]), w_, mode='edge'), np.ones(2 * w_ + 1) / (2 * w_ + 1), 'valid')
at = lambda P, u: np.array([np.interp(u * L, seg, P[:, i]) for i in range(3)])

# clouds
for c in S['clouds']:
    v = bpy.data.volumes.new('c')
    v.filepath = str(C / f"cloud_{c['v']}.vdb")
    o = bpy.data.objects.new('c', v)
    sc.collection.objects.link(o)
    x, y = c['at']
    b = at(SM, c.get('u', 0.5))
    o.location = (b[0] + x, b[1] + y, c['z'])
    o.rotation_euler = (0, 0, math.radians(c.get('rot', 0)))
    s = c.get('s', 1)
    o.scale = (s, s, s * c.get('zs', 0.62))
    m = bpy.data.materials.new('c')
    m.use_nodes = True
    t = m.node_tree
    t.nodes.clear()
    n = N(t)
    at_ = n('ShaderNodeAttribute', attribute_name='density')
    dn = n.math('MULTIPLY', at_.outputs['Fac'], c.get('d', 26) / s)
    vs = n('ShaderNodeVolumeScatter', {'Color': (0.9995, 0.9995, 0.9995, 1), 'Density': dn, 'Anisotropy': 0.5})
    ve = n('ShaderNodeEmission', {'Color': (*S['cloud_amb'], 1), 'Strength': n.math('MULTIPLY', dn, S['cloud_glow'])})
    t.links.new(n('ShaderNodeAddShader', {0: vs.outputs[0], 1: ve.outputs[0]}).outputs[0], n('ShaderNodeOutputMaterial').inputs[1])
    v.materials.append(m)

# sky + sun
w = bpy.data.worlds.new('w')
sc.world = w
w.use_nodes = True
t = w.node_tree
t.nodes.clear()
n = N(t)
sk = n('ShaderNodeTexSky', sky_type='MULTIPLE_SCATTERING', sun_disc=False, sun_elevation=math.radians(max(el, 0.5)), sun_rotation=math.radians(az), altitude=min(S['sky_alt'], 60000), air_density=1, aerosol_density=S['aerosol'], ozone_density=1)
SPC = lambda P, ch: []
if not S.get('orbit'):
    lpc = n('ShaderNodeLightPath')
    bg = n('ShaderNodeBackground', {'Color': sk.outputs[0], 'Strength': n.math('ADD', n.math('MULTIPLY', lpc.outputs['Is Camera Ray'], S['sky_cam'] - S['sky_gain']), S['sky_gain'])})
    t.links.new(bg.outputs[0], n('ShaderNodeOutputWorld').inputs[0])
else:
    px, py, pz, mixv = [n('ShaderNodeValue') for _ in range(4)]
    P_ = n('ShaderNodeCombineXYZ', {0: px.outputs[0], 1: py.outputs[0], 2: pz.outputs[0]}).outputs[0]
    Dr = n('ShaderNodeTexCoord').outputs['Generated']
    pd = n.vec('DOT_PRODUCT', P_, Dr)
    pp = n.vec('DOT_PRODUCT', P_, P_)
    ht = n.math('SUBTRACT', n.math('SQRT', n.math('MAXIMUM', n.math('SUBTRACT', pp, n.math('MULTIPLY', pd, pd)), 0)), 6371)
    gl = n.math('MULTIPLY', n.math('EXPONENT', n.math('DIVIDE', n.math('MAXIMUM', ht, 0), -22)), n.math('LESS_THAN', pd, 0))
    sp_ = n('ShaderNodeBackground', {'Color': (0.16, 0.4, 1.0, 1), 'Strength': n.math('MULTIPLY', gl, S['limb'])})
    lpc = n('ShaderNodeLightPath')
    sky = n('ShaderNodeBackground', {'Color': sk.outputs[0], 'Strength': n.math('ADD', n.math('MULTIPLY', lpc.outputs['Is Camera Ray'], S['sky_cam'] - S['sky_gain']), S['sky_gain'])})
    dim = n('ShaderNodeBackground', {'Color': sk.outputs[0], 'Strength': S['sky_gain'] * S['space_amb']})
    lp_ = n('ShaderNodeLightPath')
    hi = n('ShaderNodeMixShader', {0: lp_.outputs['Is Camera Ray'], 1: dim.outputs[0], 2: sp_.outputs[0]})
    ou = n('ShaderNodeMixShader', {0: mixv.outputs[0], 1: sky.outputs[0], 2: hi.outputs[0]})
    t.links.new(ou.outputs[0], n('ShaderNodeOutputWorld').inputs[0])
    ss = lambda a, b, x: (lambda q: q * q * (3 - 2 * q))(min(max((x - a) / (b - a), 0), 1))
    SPC = lambda P, ch: [(px.outputs[0], float(P[0])), (py.outputs[0], float(P[1])), (pz.outputs[0], float(P[2]) + 6371), (mixv.outputs[0], ss(12, 110, ch))] + ([(SHELL.outputs[0], ss(110, 700, ch))] if SHELL else [])
SHELL = None

# real VIIRS cloud cover of the day as a thin shell that fades before the camera reaches it
if DIVE:
    V = G['v3'].astype(np.float64)
    V = (V + [0, 0, 6371]) * ((6371 + 9) / np.linalg.norm(V + [0, 0, 6371], axis=-1, keepdims=True)) - [0, 0, 6371]
    m = bpy.data.materials.new('shell')
    m.use_nodes = True
    tt = m.node_tree
    tt.nodes.clear()
    q = N(tt)
    im = bpy.data.images.load(str(C / 'tex/cloudmask.png'))
    im.colorspace_settings.name = 'Non-Color'
    tx = q('ShaderNodeTexImage', image=im, interpolation='Cubic')
    SHELL = q('ShaderNodeValue')
    al = q.math('MULTIPLY', tx.outputs[0], SHELL.outputs[0], clamp=True)
    df = q('ShaderNodeBsdfDiffuse', {'Color': (0.9, 0.9, 0.92, 1)})
    ms = q('ShaderNodeMixShader', {0: al, 1: q('ShaderNodeBsdfTransparent').outputs[0], 2: df.outputs[0]})
    tt.links.new(ms.outputs[0], q('ShaderNodeOutputMaterial').inputs[0])
    grid('shell', V, np.ones_like(G['m3']), m, (0.06, 0.94))

# every route of the year, each in its own colour, drawn in trip order
if FIN:
    ro.hide_render = True
    hd.hide_render = True
    TR = read('final.json')['routes']
    order = [x['id'] for x in E['shots'] if x['id'] in {q[1] for q in TR}]
    cof = {x['id']: [c ** 2.2 for c in x['color']] for x in E['shots']}
    TUB = []
    for i, tid, mode in TR:
        P = G[f'r{i}'] + np.array([0, 0, 1.6 * order.index(tid)])
        c = bpy.data.curves.new(f'r{i}', 'CURVE')
        c.dimensions = '3D'
        sp = c.splines.new('POLY')
        sp.points.add(len(P) - 1)
        sp.points.foreach_set('co', np.c_[P, np.ones(len(P))].reshape(-1))
        c.bevel_depth = S['width'] * (0.8 if mode == 'air' else 1)
        c.bevel_resolution = 2
        c.materials.append(emis(f'r{i}', S['glow'] * (0.7 if mode == 'air' else 1), cof[tid])[0])
        o = bpy.data.objects.new(f'r{i}', c)
        sc.collection.objects.link(o)
        TUB.append((c, o, order.index(tid)))
ld = bpy.data.lights.new('sun', 'SUN')
ld.energy = S['sun_gain']
ld.angle = math.radians(0.53)

# air-mass reddening
am = 1 / (math.sin(math.radians(max(el, 1.5))) + 0.15 * (max(el, 1.5) + 3.885) ** (-1.253))
ld.color = [math.exp(-b * am) / math.exp(-0.06) for b in (0.055, 0.125, 0.29)]
lo = bpy.data.objects.new('sun', ld)
sc.collection.objects.link(lo)
lo.rotation_euler = (-SD).to_track_quat('-Z', 'Y').to_euler()

# camera
cd = bpy.data.cameras.new('cam')
cam = bpy.data.objects.new('cam', cd)
sc.collection.objects.link(cam)
sc.camera = cam
cd.sensor_fit = 'VERTICAL'
cd.clip_start = 0.005
cd.clip_end = 30000
ease = lambda x: 1 - (1 - x) ** S['ease']

def orbit(f):
    x = min(max((f - F0) / (F1 - F0), 0), 1.02)
    e = x * x * (3 - 2 * x) if x < 1 else 1
    K = S['orbit']
    lp = lambda a, b, t: a + (b - a) * t
    d = math.exp(lp(math.log(K['dist'][0]), math.log(K['dist'][1]), e))
    q = e ** K.get('pp', 1)
    a = math.radians(lp(*K['az'], e))
    p = math.radians(lp(*K['pitch'], q))
    fw = np.array([math.sin(a) * math.cos(p), math.cos(a) * math.cos(p), -math.sin(p)])
    tg = np.array(K['target'][0]) * (1 - e) + (np.array(K['target'][1]) if len(K['target']) > 1 else np.array(K['target'][0])) * e
    if DIVE:
        c = at(SM, S['u'][0])
        h = np.array([math.sin(math.radians(K['az'][1])), math.cos(math.radians(K['az'][1])), 0])
        tg = (c + h * S['ahead'] * K['dist'][1]) * e ** 0.5 + np.array(K['target'][0]) * (1 - e ** 0.5)
    return (tg - fw * d, fw, S['u'][0], lp(*K['fov'], e), 0.0)

def pose(f):
    if S.get('orbit'):
        return orbit(f)
    x = (f - F0) / max(1, F1 - F0)
    e = ease(min(max(x, 0), 1.02)) if x <= 1 else 1
    lin = lambda k: S[k][0] + (S[k][1] - S[k][0]) * e if isinstance(S[k], list) else S[k]
    u = lin('u')
    c = at(SM, u)
    a = math.radians(lin('az'))
    p = math.radians(lin('pitch'))
    d = lin('dist')
    fw = np.array([math.sin(a) * math.cos(p), math.cos(a) * math.cos(p), -math.sin(p)])
    sd = np.array([math.cos(a), -math.sin(a), 0])
    tg = c + sd * S['side'] * d + np.array([math.sin(a), math.cos(a), 0]) * S['ahead'] * d
    return (tg - fw * d, fw, u, lin('fov'), math.radians(lin('roll')))

def setf(f):
    P, fw, u, fov, roll = pose(f)
    cam.location = P
    q = Vector(fw).to_track_quat('-Z', 'Y').to_matrix() @ Matrix.Rotation(roll, 3, 'Z')
    cam.rotation_euler = q.to_euler()
    cd.angle = math.radians(fov)
    h = at(Rt, min(u, 0.999))
    hd.location = h
    return (P, u)
for f in range(F0 - 1, F1 + 2):
    P, u = setf(f)
    cam.keyframe_insert('location', frame=f)
    cam.keyframe_insert('rotation_euler', frame=f)
    cd.keyframe_insert('lens', frame=f)
    hd.keyframe_insert('location', frame=f)
    cu.bevel_factor_mapping_end = 'SPLINE'
    cu.bevel_factor_end = min(max(u, 0.001), 1)
    cu.keyframe_insert('bevel_factor_end', frame=f)
    b = f / BPF % 1
    pl = 1 + S['pulse'] * math.exp(-b * 5)
    EM.inputs[1].default_value = S['glow'] * pl
    EM.inputs[1].keyframe_insert('default_value', frame=f)
    if FIN:
        for c_, o_, k_ in TUB:
            v_ = min(max((f / BPF - S['b0'] - k_ * 0.25) / 0.9, 0), 1)
            c_.bevel_factor_end = max(v_, 0.0005)
            c_.keyframe_insert('bevel_factor_end', frame=f)
            o_.hide_render = v_ <= 0
            o_.keyframe_insert('hide_render', frame=f)
    ch = max(float(np.linalg.norm(np.array(P) + [0, 0, 6371]) - 6371), 0.1)

    # local clouds and route would read as a small square block from orbit: show them only once the camera is low
    if DIVE:
        for o_ in [ro, hd] + [o for o in sc.objects if o.type == 'VOLUME']:
            o_.hide_render = ch > 90
            o_.keyframe_insert('hide_render', frame=f)
        print('CH', f, round(ch, 1))
    for v, val in SPC(P, ch):
        v.default_value = val
        v.keyframe_insert('default_value', frame=f)
    for v in CAMH:
        v.outputs[0].default_value = ch
        v.outputs[0].keyframe_insert('default_value', frame=f)
for idb in list(bpy.data.actions):
    for ly in idb.layers:
        for s_ in ly.strips:
            for cb in s_.channelbags:
                for fc in cb.fcurves:
                    for kp in fc.keyframe_points:
                        kp.interpolation = 'LINEAR'
for o in sc.objects:

    # light lines cast no shadow and no blotchy lake reflections
    if o.type == 'CURVE' or o == hd:
        o.visible_shadow = False
        o.visible_glossy = False

# render

def pick_device():
    """First working GPU backend, else CPU (much slower)."""
    p = bpy.context.preferences.addons['cycles'].preferences
    for kind in ('OPTIX', 'CUDA', 'HIP', 'METAL', 'ONEAPI'):
        try:
            p.compute_device_type = kind
        except TypeError:
            continue
        p.get_devices()
        found = [d for d in p.devices if d.type == kind]
        if found:
            for d in p.devices:
                d.use = d.type == kind
            return kind
    return 'CPU'
r = sc.render
r.engine = 'CYCLES'
r.resolution_x, r.resolution_y, r.resolution_percentage = (1080, 1920, RES)
r.fps = 30
r.use_motion_blur = True
r.motion_blur_shutter = S['shutter']
r.use_persistent_data = True
DEVICE = pick_device()
c = sc.cycles
c.device = 'GPU' if DEVICE != 'CPU' else 'CPU'
c.samples = SPP
c.use_adaptive_sampling = True
c.adaptive_threshold = 0.02
c.use_denoising = True
c.denoiser = 'OPENIMAGEDENOISE'
c.denoising_use_gpu = DEVICE != 'CPU'
c.max_bounces = 6
c.diffuse_bounces = 2
c.glossy_bounces = 2
c.volume_bounces = S['vol_bounces']
c.transparent_max_bounces = 8
c.sample_clamp_indirect = 6
c.volume_biased = S['vol_biased']
c.volume_step_rate = S['vol_step']
sc.view_settings.view_transform = 'Raw'
im = r.image_settings
im.file_format = 'OPEN_EXR'
im.color_mode = 'RGB'
im.color_depth = '16'
im.exr_codec = 'DWAA'
OUT.mkdir(parents=True, exist_ok=True)
print('SETUP', round(time.time() - t0, 1), 's verts', sum((len(o.data.vertices) for o in bpy.data.objects if o.type == 'MESH')), flush=True)
for f in FR:
    q = OUT / f'{SHOT}_{f:04d}.exr'
    y = q.with_suffix('.npy')
    if y.exists():
        continue
    t = time.time()
    sc.frame_set(f)
    c.seed = f
    r.filepath = str(q)
    bpy.ops.render.render(write_still=True)
    px = oiio.ImageBuf(str(q)).get_pixels(oiio.HALF)
    tmp = q.with_suffix('.tmp.npy')
    np.save(tmp, px[..., :3])
    tmp.replace(y)
    q.unlink()
    print('FRAME', SHOT, f, round(time.time() - t, 1), 's', flush=True)
