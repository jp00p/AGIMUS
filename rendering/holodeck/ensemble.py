"""Wide public Bridge Crew portrait on the Holodeck."""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .ground import ground_shadow
from .scale import hovering, standing_height


def room(width, height, horizon):
  y, x = np.ogrid[:height, :width]
  y = y.astype(np.float32)
  u = (x.astype(np.float32)-width/2)/(width/2)
  glow = np.exp(-1.65*u**2 - ((y-horizon)/420)**2)
  floor = np.clip((y-horizon)/200, 0, 1)
  background = np.empty((height, width, 3), dtype=np.uint8)
  for j, (base, warm, cool) in enumerate(((9, 49, 10), (12, 39, 13), (19, 24, 18))):
    background[:, :, j] = base + glow*warm + floor*cool
  im = Image.fromarray(background)
  pen = ImageDraw.Draw(im, "RGBA")
  step = 116
  for j in range(-width//step, width//step+1):
    dx = (j+.5)*step
    pen.line([(width/2+dx, 0), (width/2+dx, horizon), (width/2+2.2*dx, height)],
             (246, 177, 61, 110), 2)
  for row in [*range(horizon, 0, -step), horizon+20, horizon+49, horizon+90, horizon+149, horizon+233]:
    pen.line((0, row, width, row), (245, 176, 62, 116), 2)
  return im


def render(cast, title, owner, canvas, caption):
  if not cast:
    raise ValueError("A Bridge Crew portrait requires at least one assigned station.")
  # Rank by station, then alternate sides with the lead closest to the camera.
  count = len(cast)
  order = list(range(1, count, 2))[::-1] + list(range(0, count, 2))
  width = max(1140, 112+count*213)
  im = canvas(width, 948, title, owner)
  stage = room(width-88, 667, 422)
  center = stage.width/2
  stride = min(340, (stage.width-48)/count)
  figures = []
  for column, index in enumerate(order):
    role, key, source, color = cast[index]
    depth = (index+1)//2
    cx = round(center+(column-(count-1)/2)*stride)
    feet = 629-depth*36
    height = standing_height(key, source)
    scale = 1-depth*.081
    if height:
      target = round(min(590, (590 if index == 0 else 540)*height/172)*scale)
    else:
      target = round(302*scale)
    cap = round(stride*(1.36 if height else 1.08))
    # Allow the captain's chair the same scale increase in a full lineup.
    if key == "picard_bridge_crew":
      cap = round(stride*1.47)
    if count == 1:
      cap = 670
    cap = min(cap, 2*min(cx, stage.width-cx)-8)
    if key == "tribble_captain_crew":
      cap, target = round(.8 * cap), round(.8 * target)
    figure = ImageOps.contain(source, (cap, target), Image.Resampling.LANCZOS)
    airborne = hovering(key)
    lift = 48 if key == "troi_night_terrors_crew" else 120
    top = feet-figure.height - (round(lift*scale) if airborne else 0)
    figures.append((depth, cx, top, feet, figure, airborne))
    caption(im, cx+44, stride, role, key, color, column > 0)
  # Composite rear stations first. Keep the glow clear of the floor.
  for _, cx, top, feet, figure, airborne in sorted(figures, reverse=True):
    x = cx-figure.width//2
    mask = figure.getchannel("A")
    glow = ImageOps.expand(mask, 24).filter(ImageFilter.GaussianBlur(10))
    if not airborne:
      fade = np.clip((figure.height+24-np.arange(glow.height))/(figure.height*.24), 0, 1)
      glow = Image.fromarray(np.uint8(np.asarray(glow)*fade[:, None]))
    stage.paste("#776342", (x-24, top-24, x+figure.width+24, top+figure.height+24), glow)
    ground_shadow(stage, mask, x, top, feet, airborne)
    stage.paste(figure, (x, top), figure)
  im.paste(stage, (44, 105))
  ImageDraw.Draw(im).line((44, 773, width-45, 773), "#cb9f50", 2)
  return im
