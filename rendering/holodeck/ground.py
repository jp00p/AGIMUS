"""Place occlusion at the actual points of contact in each rendered pose."""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def ground_shadow(stage, mask, x, top, feet, airborne):
  width, height = mask.size
  if airborne:
    radius = min(85, width // 3)
    shadow = Image.new("L", (2*radius + 48, 48))
    ImageDraw.Draw(shadow).ellipse((24, 17, 24 + 2*radius, 31), 160)
    stage.paste("#03060c", (x + width//2 - radius - 24, feet - 24),
                shadow.filter(ImageFilter.GaussianBlur(7)))
    return

  # Ignore translucent painted shadows and export padding when locating soles.
  silhouette = np.asarray(mask) >= 172
  occupied = np.flatnonzero(silhouette.any(axis=1))
  if not occupied.size:
    return
  bottom = int(occupied[-1]) + 1
  depth = max(1, round(bottom * .21))
  base = silhouette[bottom-depth:bottom]
  columns = np.flatnonzero(base.any(axis=0))
  heights = depth - 1 - base[::-1].argmax(axis=0)
  margin = 28
  footprint = Image.new("L", (width+2*margin, depth+2*margin))
  pen = ImageDraw.Draw(footprint)
  # Split a wide stance into independent contacts. Exclude the steep outer
  # edges of a leg, coat or chair above the lowest point of each support.
  cuts = (np.diff(columns) > 1) | (np.abs(np.diff(heights[columns])) > max(4, depth//8))
  for group in np.split(columns, np.flatnonzero(cuts)+1):
    if len(group) < max(2, width//110):
      continue
    limit = heights[group].max() - max(5, round(.038*height))
    for col in group[heights[group] >= limit]:
      y = margin + int(heights[col])
      u = margin + int(col)
      pen.line((u, y-3, u, y+4), 250)
  pos = (x-margin, top+bottom-depth-margin)
  soft = footprint.filter(ImageFilter.MaxFilter(11)).filter(ImageFilter.GaussianBlur(8))
  stage.paste("#03060c", pos, soft)
  stage.paste("#010207", pos, footprint.filter(ImageFilter.GaussianBlur(1.6)))


def stage_glow(mask):
  """Fade the rim light before it reaches knees, boots or chair legs on the deck."""
  alpha = np.asarray(mask)
  fade = np.clip((mask.height-np.arange(mask.height))/(mask.height*.24), 0, 1)
  return Image.fromarray(np.uint8(np.where(alpha >= 150, alpha, 0)*fade[:, None]))
