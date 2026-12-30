"""Runs inside Blender, once. Writes three cumulus cloud fields as OpenVDB: b = heavy, a = medium, c = light.

Each field is 52 x 52 x 2.6 km with a flat base at z = 0.
"""
import sys
from pathlib import Path

import numpy as np
import openvdb

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import CACHE

VOX = 0.05
SHAPE = (1040, 1040, 52)


def noise(shape, vox, slope, longest, shortest, rng):
    """Random field with detail only between two wavelengths (km)."""
    freq = [np.fft.fftfreq(n, v) for n, v in zip(shape[:-1], vox[:-1])] + [np.fft.rfftfreq(shape[-1], vox[-1])]
    k = np.sqrt(sum(a**2 for a in np.meshgrid(*freq, indexing="ij", sparse=True))).astype(np.float32)
    amp = np.where((k > 1 / longest) & (k < 1 / shortest), np.maximum(k, 1e-6) ** -slope, 0).astype(np.float32)
    out = np.fft.irfftn(np.fft.rfftn(rng.standard_normal(shape).astype(np.float32)) * amp, s=shape, axes=(0, 1, 2)).astype(np.float32)
    return out / out.std()


def field(seed, cover):
    rng = np.random.default_rng(seed)
    nx, ny, nz = SHAPE
    z = ((np.arange(nz) + 0.5) * VOX)[None, None]
    flat, vox2, vox3 = (nx, ny, 2), (VOX, VOX, 1), (VOX,) * 3
    big = noise(flat, vox2, 1.7, 14, 0.9, rng)[..., 0] + 0.55 * noise(flat, vox2, 1.5, 60, 14, rng)[..., 0]
    top = np.clip((big - cover) * 1.5, 0, 2.1)[..., None] * 0.95
    billow = np.full(SHAPE, -0.62, np.float32)
    for size, amount in ((1.3, 0.42), (0.62, 0.28), (0.3, 0.17), (0.15, 0.09)):
        billow += amount * np.abs(noise(SHAPE, vox3, 1.0, size * 1.5, size * 0.7, rng))
    inside = np.minimum(top - z, z * 3.2 + 0.05)  # flat base, domed top
    d = np.clip((inside + billow * 0.55 * np.clip(z / 0.35, 0.15, 1)) / 0.16, 0, 1) * (top > 0.02)
    d *= 0.55 + 0.45 * np.clip(z, 0, 1)
    edge = np.clip(np.minimum(np.arange(nx), nx - 1 - np.arange(nx)) / 80, 0, 1)
    d *= edge[:, None, None] * edge[None, :, None]
    d[d < 0.02] = 0
    return d.astype(np.float32)


for name, seed, cover in (("a", 3, 0.95), ("b", 11, 0.55), ("c", 29, 1.35)):
    grid = openvdb.FloatGrid()
    grid.copyFromArray(field(seed, cover), tolerance=0.01)
    grid.name = "density"
    grid.gridClass = openvdb.GridClass.FOG_VOLUME
    move = openvdb.createLinearTransform(VOX)
    move.postTranslate((-SHAPE[0] * VOX / 2, -SHAPE[1] * VOX / 2, 0))
    grid.transform = move
    grid.saveFloatAsHalf = True
    openvdb.write(str(CACHE / f"cloud_{name}.vdb"), grids=[grid])
    print("cloud", name)
