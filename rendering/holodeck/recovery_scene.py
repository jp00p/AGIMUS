"""Depth masks and silhouette lighting for Away Mission recovery rooms."""
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import NamedTuple

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from .ground import ground_shadow
from .scale import POSE_SCALE, hovering, standing_height


@lru_cache(maxsize=2)
def background(filename):
  with Image.open(Path("images/holodeck/missions") / filename) as source:
    return source.convert("RGB")


@lru_cache(maxsize=2)
def frame(filename):
  with Image.open(Path("images/holodeck/missions") / filename.replace(".png", "_frame.png")) as source:
    return source.convert("RGBA")


class Position(NamedTuple):
  center: int
  deck: int
  standing: int
  width: int
  top: int
  edge: tuple = ()
  shadow: bool = False
  openings: tuple = ()
  blur: float = 0
  hover_unit: int = 0


@lru_cache(maxsize=6)
def visibility(size, edge, openings=()):
  # Masks are immutable and shared across all casts.
  w, h = size
  mask = Image.new("L", (w, h), 255)
  draw = ImageDraw.Draw(mask)
  draw.polygon((*edge, (edge[-1][0], h), (edge[0][0], h)), fill=0)
  for opening in openings:
    draw.polygon(opening, fill=255)
  return mask.filter(ImageFilter.GaussianBlur(1.05))


def light_field(guest, left, top, radius, direction):
  # Sample the edge facing the overhead panel and diffuse its reflection inward.
  alpha = guest.getchannel("A")
  soft = ImageOps.expand(alpha, 2 * radius).filter(ImageFilter.GaussianBlur(radius))
  dx = direction * radius
  sample = soft.crop((2*radius + dx, radius, 2*radius + dx + guest.width, radius + guest.height))
  rim = 1 - np.asarray(sample, dtype=np.float32) / 255
  x = left + np.arange(guest.width, dtype=np.float32)
  y = top + np.arange(guest.height, dtype=np.float32)[:, None]
  return rim, x, y


def shade(guest, rim, key, bounce, tint, highlight=(82, 73, 65)):
  pixels = np.array(guest, dtype=np.float32)
  rgb = pixels[:, :, :3]
  # Soften painted outlines and retain the dark range of the surrounding set.
  rgb += (rgb.mean(axis=2, keepdims=True) - rgb) * (.09 + .32 * rim[:, :, None])
  rgb *= (.73 + .28 * key)[:, :, None]
  warm = rim * (.21 + .79 * key)
  reflected = bounce * (.23 + .77 * rim)
  for channel, light in enumerate(highlight):
    band = rgb[:, :, channel]
    band += (warm * light + reflected * tint[channel]) * (1 - band / 290) + (6, 4, 6)[channel]
  return Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8))


def clean_base(source):
  """Suppress the translucent oval exported beneath some feet before resampling."""
  guest = source.copy()
  alpha = guest.getchannel("A")
  start = round(guest.height * .89)
  base = alpha.crop((0, start, guest.width, guest.height))
  alpha.paste(base.point(lambda v: max(0, round((v-166)*255/89))), (0, start))
  guest.putalpha(alpha)
  return guest


def staging(keys, sprite, places, floor):
  """Reserve open deck space for low poses, including wide, width-limited art."""
  regular, low = [], []
  for key in keys:
    source = sprite(key)
    height = standing_height(key, source) or 153
    airborne = hovering(key)
    # The card's height calibration includes seated and kneeling variants.
    # Wide poses can also lose most of their height when constrained by a slot.
    needs_floor = not airborne and (
      height <= 142 or POSE_SCALE.get(key, 1) <= .82 or source.width > source.height * .87
    )
    (low if needs_floor else regular).append((key, source, height, airborne))

  slots = floor(len(low))
  # Leave the foreground seat clear when it would hide a second floor pose.
  start = int(len(slots) > 1 and slots[1].center >= places[0].center)
  cast = [(i, places[i], guest) for i, guest in enumerate(regular, start)]
  for place, guest in zip(slots, low):
    cast.append((2, place, guest))
  return sorted(cast, key=lambda item: item[1].deck)


def render(keys, sprite, filename, places, floor, light):
  """Composite back to front. Preserve furniture over shadows and figures alike."""
  room = background(filename).copy()
  for i, place, (_, source, height, airborne) in staging(keys, sprite, places, floor):
    unit = place.hover_unit if airborne and place.hover_unit else place.standing
    target = min(place.deck - place.top, round(unit * height / 176))
    if place.shadow and not airborne:
      source = clean_base(source)
    guest = ImageOps.contain(source, (place.width, target), Image.Resampling.LANCZOS)
    x = place.center - guest.width // 2
    y = place.deck - guest.height
    if airborne:
      y = min(y, max(place.top, round(place.deck - .72 * unit - guest.height / 2)))
    guest = light(guest, i, x, y)
    mask = visibility(room.size, place.edge, place.openings) if place.edge else None
    if place.shadow:
      layer = room.copy() if mask else room
      ground_shadow(layer, guest.getchannel("A"), x, y, place.deck, airborne)
      if mask:
        room.paste(layer, (0, 0), mask)
    if place.blur:
      guest = guest.convert("RGBa").filter(ImageFilter.GaussianBlur(place.blur)).convert("RGBA")
    alpha = guest.getchannel("A")
    if mask:
      alpha = ImageChops.multiply(alpha, mask.crop((x, y, x + guest.width, y + guest.height)))
    room.paste(guest, (x, y), alpha)
  data = BytesIO()
  border = frame(filename)
  framed = Image.new("RGB", border.size, "#07090e")
  framed.paste(room, ((border.width-room.width)//2, (border.height-room.height)//2))
  framed.paste(border, mask=border.getchannel("A"))
  framed.save(data, format="WEBP", quality=93, method=3)
  return data.getvalue()
