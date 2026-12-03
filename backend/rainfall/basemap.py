"""Globe basemap texture from Natural Earth HYP_50M_SR_W (public domain).

Restyled toward the app palette (pale teal water, warm desaturated land). The
basemap is decoration only: no data values are read from it.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image

from rainfall import config
from rainfall.ingest import files

OUT = config.REPO_ROOT / "frontend" / "public" / "textures"


def _restyle(rgb: np.ndarray) -> np.ndarray:
    x = rgb.astype(np.float32) / 255.0
    r, g, b = x[..., 0], x[..., 1], x[..., 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    water = (b > r + 0.04) & (b >= g - 0.02)
    # water: pale teal ramp keyed to original luminance (keeps bathymetric shading)
    teal_hi = np.array([0.78, 0.89, 0.89])
    teal_lo = np.array([0.55, 0.74, 0.77])
    t = np.clip((lum - 0.55) / 0.35, 0, 1)[..., None]
    wcol = teal_lo + (teal_hi - teal_lo) * t
    # land: warm, slightly desaturated, lifted toward the reference's sand tones
    sand = np.array([0.95, 0.76, 0.56])
    grey = lum[..., None]
    arid = np.clip((r - g) * 6 + 0.3, 0, 1)[..., None]  # browner pixels get warmer
    land = 0.58 * x + 0.12 * grey + (0.18 + 0.14 * arid) * sand * (0.6 + 0.6 * grey)
    land = np.clip(land * (0.98 + 0.04 * arid), 0, 1)
    out = np.where(water[..., None], wcol, land)
    res: np.ndarray = (np.clip(out, 0, 1) * 255).astype(np.uint8)
    return res


def build() -> list[Path]:
    e = files.ensure(files.NE_HYP_RELIEF)
    z = config.DATA_DIR / e.local_path
    tif = z.parent / "unz" / "HYP_50M_SR_W.tif"
    if not tif.exists():
        with zipfile.ZipFile(z) as f:
            f.extractall(tif.parent)
    with rasterio.open(tif) as src:
        rgb = np.moveaxis(src.read([1, 2, 3]), 0, -1)
    img = Image.fromarray(_restyle(rgb))
    OUT.mkdir(parents=True, exist_ok=True)
    outs = []
    for w, q in ((4096, 86), (2048, 86)):
        p = OUT / f"earth_{w // 1024}k.jpg"
        img.resize((w, w // 2), Image.Resampling.LANCZOS).save(p, quality=q, optimize=True,
                                                               progressive=True)
        outs.append(p)
    return outs


if __name__ == "__main__":
    for p in build():
        print(p, p.stat().st_size)
