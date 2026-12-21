"""Basic Holodeck portrait stage and clipped gold frame."""
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .ground import ground_shadow, stage_glow


@lru_cache(maxsize=1)
def backdrop():
  y, x = np.ogrid[:1240, :860]
  glow = np.clip(1 - np.hypot(x-430, y-535)/570, 0, 1)**1.55
  im = Image.fromarray(np.uint8([8, 11, 17] + glow[..., None]*[43, 36, 26]))
  lines = Image.new("L", im.size)
  d = ImageDraw.Draw(lines)
  for dx in range(-392, 393, 112):
    d.line([(430+dx, 0), (430+dx, 664), (430+dx*2.6, 868)], 126, 2)
  for row in [*range(664, 0, -112), 687, 719, 760, 817]:
    d.line((0, row, 860, row), 126, 2)
  fade = np.interp(np.arange(1240), [0, 165, 407, 694, 868], [0, .53, 1, 1, 0])
  im.paste("#d39a37", (0, 0, *im.size), Image.fromarray(np.uint8(np.asarray(lines)*fade[:, None])))
  d = ImageDraw.Draw(im)
  for a, b, y in [(76, 356, 69), (82, 278, 851)]:
    d.line((a, y, b, y), "#a67c38", 2)
    d.line((860-b, y, 860-a, y), "#a67c38", 2)
  return im


def stage(source, target=None, *, width=690, airborne=False):
  im = backdrop().copy()
  art = ImageOps.contain(source, (width, target or 596), Image.Resampling.LANCZOS)
  x = (860-art.width)//2
  y = 495-art.height//2 if airborne else 792-art.height
  aura = Image.new("L", (860, 830))
  alpha = art.getchannel("A")
  aura.paste(alpha if airborne else stage_glow(alpha), (x, y))
  im.paste("#695234", (0, 0, 860, 830), aura.filter(ImageFilter.GaussianBlur(14)))
  ground_shadow(im, alpha, x, y, 792, airborne)
  im.paste(art, (x, y), art)
  return im


@lru_cache(maxsize=2)
def mask(inset):
  matte = Image.new("L", (1652, 2412))
  ImageDraw.Draw(matte).rounded_rectangle((inset, inset, 1651-inset, 2411-inset), 74-inset, 255)
  return matte.resize((826, 1206), Image.Resampling.BOX)


def frame(im):
  result = Image.new("RGB", (826, 1206), "#ffcb59")
  result.paste(im.crop((17, 17, 843, 1223)), (0, 0), mask(6))
  result.putalpha(mask(0))
  return result
