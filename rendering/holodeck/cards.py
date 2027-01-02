"""Render original-resolution Timelines sprites into gold LCARS panels off the event loop."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from typing import NamedTuple
from functools import lru_cache
from io import BytesIO
from pathlib import Path

import discord
from emoji import emoji_list
from PIL import Image, ImageDraw, ImageFont, ImageOps

from services.holodeck.catalog import CARDS, TEAMS, RARITIES, EMOJI, name, lineup_kind, lineup_title
from . import foil, portrait as basic, ensemble
from .banners import draw_banner
from .ground import ground_shadow
from .scale import hovering, lineup_scale, portrait_target

GOLD = "#ffcb59"
SICKBAY_MINT = "#68dfc5"
SICKBAY_ACCENTS = ("#75baff", "#c4fff1", "#398e92")
IVORY = "#ffe9b0"
PINK = "#ff996a"
MINT = "#74e6cc"
VARIANT_BLUE = "#72baff"
TRADE_GREEN = "#80dc84"
MUTED = "#acb9cc"
BLACK = "#07090e"
PANEL = "#182333"
COLORS = dict(zip(RARITIES, (GOLD, "#edf2fc", "#83e490", "#c594ff", PINK, "#75d6ff", "#ff78d9")))
FONT = "fonts/lcars3.ttf"
BODY = "fonts/FiraCode-Regular.ttf"

IMAGE_ROOT = Path("images/holodeck")
PORTRAITS = IMAGE_ROOT / "stt_portraits"


def sprite(key, head=False):
  return headshot(key) if head else body_sprite(key)


@lru_cache(maxsize=256)
def headshot(key):
  with Image.open(PORTRAITS / f"headshots/{key}_headshot.png") as source:
    return source.convert("RGBA")


@lru_cache(maxsize=32)
def body_sprite(key):
  with Image.open(PORTRAITS / f"full_body/{key}_full.png") as source:
    image = source.convert("RGBA")
  if key == "tucker_offduty_crew" and image.size == (512, 1024):
    # Align the foreground props with the kneeling pose on the original sprite.
    candle = image.crop((295, 762, 350, 917))
    image = image.crop((0, 0, 512, 851))
    image.paste((0, 0, 0, 0), (276, 761, 383, 851))
    lamp = image.crop((45, 690, 247, 851))
    image.paste((0, 0, 0, 0), (45, 690, 247, 851))
    image.alpha_composite(lamp.resize((124, 96), Image.Resampling.LANCZOS), (92, 690))
    image.alpha_composite(candle, (389, 635))
  # Ignore barely visible export noise when measuring a body, retaining soft edges.
  box = image.getchannel("A").point(lambda value: 255 if value >= 24 else 0).getbbox()
  # An exported drop shadow can extend well below the visible footprint.
  # Preserve soft hair and side edges, but anchor the deck at the solid base.
  solid = image.getchannel("A").point(lambda value: 255 if value >= 172 else 0).getbbox()
  if box and solid:
    box = (*box[:3], min(box[3], solid[3]+2))
  return image.crop(box) if box else image

@lru_cache(maxsize=100)
def font(size, face):
  return ImageFont.truetype(face, size)

def text(im, x, y, value, size, width, color=IVORY, face=FONT, anchor="mm"):
  value = str(value)
  if face == FONT:
    value = value.upper().replace("’", "'").replace("–", "-")
  pen = ImageDraw.Draw(im)
  ft = font(size, face)
  if pen.textlength(value, font=ft) > width:
    ft = font(max(10, int(size * width / pen.textlength(value, font=ft))), face)
  pen.text((x, y), value, font=ft, fill=color, anchor=anchor)

def place(im, key, x, y, w, h, target=None):
  source = sprite(key)
  art = ImageOps.contain(source, (w, target or h), Image.Resampling.LANCZOS)
  airborne = hovering(key)
  top = y + ((h-art.height)//2 if airborne else h-art.height)
  left = x+(w-art.width)//2
  ground_shadow(im, art.getchannel("A"), left, top, y+h, airborne)
  im.paste(art, (left, top), art)


def stage(keys, w, h):
  return lineup_scale(keys, [sprite(k) if k else None for k in keys], w, h)


@lru_cache(maxsize=24)
def icon(rank, size):
  path = Path("fonts/twemoji") / f"{ord(EMOJI[rank]):x}.png"
  with Image.open(path) as image:
    return image.convert("RGBA").resize((size,size), Image.Resampling.LANCZOS)


def pill_text(im, cx, cy, value, size, width, color, face=FONT, badge=None):
  """Align the visible bounds of the lettering and icon independently."""
  label = value.upper() if face == FONT else value
  offset = 0
  if badge is not None:
    badge = badge.crop(badge.getchannel("A").getbbox())
    offset = badge.width + 10
  ft = font(size, face)
  available = width - offset
  if ft.getlength(label) > available:
    ft = font(int(size * available / ft.getlength(label)), face)
  x0, y0, x1, y1 = ft.getbbox(label)
  ink = Image.new("L", (x1-x0, y1-y0))
  ImageDraw.Draw(ink).text((-x0,-y0), label, font=ft, fill=255)
  ink = ink.crop(ink.getbbox())
  left = round(cx - (ink.width + offset - 1)/2)
  if badge is not None:
    im.paste(badge, (left, round(cy - (badge.height-1)/2)), badge)
  top = round(cy - (ink.height-1)/2)
  im.paste(color, (left+offset, top, left+offset+ink.width, top+ink.height), ink)


def rarity(im, rank, cx, cy, size, width):
  pill_text(im, cx, cy, rank, size, width, COLORS[rank], badge=icon(rank, int(size*.72)))


def portrait(im, key, x, y, size, *, missing=False, level=0, phase=0):
  if size == 159 and (missing or level < 4):
    tile, mask = static_tile(key, missing, 0 if missing else level)
  else:
    tile, mask = portrait_tile(key, size, missing, level, phase)
  im.paste(tile, (x, y), mask)


@lru_cache(maxsize=256)
def static_tile(key, missing, level):
  return portrait_tile(key, 159, missing, level, 0)


def portrait_tile(key, size, missing, level, phase):
  # Mask the entire tile so hair or costume edges cannot cover the gold corners.
  radius = size//7
  tile = Image.new("RGB", (size,size), PANEL)
  if key:
    if level and not missing:
      from .enhancements import head
      tile = head(key,size,level,phase)
    else:
      face = ImageOps.contain(sprite(key, True), (size-8,size-8), Image.Resampling.LANCZOS)
      tile.paste(face, ((size-face.width)//2,size-face.height-4), face)
    if missing:
      # Dim the composited portrait without modifying the cached source or rarity stripe.
      tile = ImageOps.grayscale(tile).point(lambda v: round(.8*v)).convert("RGB")
    d = ImageDraw.Draw(tile)
    d.rectangle((0,size-15,size,size),BLACK)
    d.rounded_rectangle((radius,size-13,size-radius,size-7),3,COLORS[CARDS[key]["rarity"]])
  mask = Image.new("L", tile.size)
  box = (0,0,size-1,size-1)
  ImageDraw.Draw(mask).rounded_rectangle(box,radius,255)
  ImageDraw.Draw(tile).rounded_rectangle(box,radius,outline="#909090" if missing else GOLD,width=4)
  if level >= 2 and not missing:
    edge = ImageDraw.Draw(tile)
    edge.rounded_rectangle(box,radius,outline="#b57a2c",width=2)
    edge.rounded_rectangle((5,5,size-6,size-6),radius-5,outline="#fff1b6",width=2)
  return tile, mask



def thumbnail(key):
  """Discord attachment with transparent rounded corners and a gold keyline."""
  im = Image.new("RGBA", (384, 384))
  portrait(im, key, 0, 0, 384)
  d = ImageDraw.Draw(im)
  d.rectangle((46, 352, 337, 380), BLACK)
  d.rounded_rectangle((64, 357, 319, 367), 5, COLORS[CARDS[key]["rarity"]])
  d.rounded_rectangle((0, 0, 383, 383), 54, outline=GOLD, width=12)
  return im.resize((256, 256), Image.Resampling.LANCZOS)


def grid(im, box):
  x, y, w, h = box
  area = Image.new("RGB", (w,h), BLACK)
  pen = ImageDraw.Draw(area)
  base = int(h*.79)
  spacing = max(32, w//10)
  for dx in range(0,w,spacing):
    for sign in (-1,1):
      line = w//2 + sign*dx
      pen.line([(line,0),(line,base),(w//2+sign*dx*2.2,h)], "#62461e", 2)
  for yy in [*range(base,0,-spacing), *(base+(h-base)*i for i in (.12,.30,.57,.95))]:
    pen.line((0,yy,w,yy), "#735322", 2)
  im.paste(area,(x,y))

@lru_cache(maxsize=512)
def grid_glyph(char, size):
  """Cache monochrome letter masks independently of grid content and color."""
  ft = font(size, FONT)
  left, top, right, bottom = ft.getbbox(char, anchor="lm")
  mask = Image.new("L", (right-left, bottom-top))
  ImageDraw.Draw(mask).text((-left, -top), char, font=ft, fill=255, anchor="lm")
  return mask, left, top, ft.getlength(char)


def tracked_text(im, x, y, runs, size, width, color, anchor, tracking, *, center_ink=False):
  """Keep fractional advances until placement and fit the complete line as a unit."""
  glyphs = []
  pos = 0
  side = int(size * .86)
  for run in runs:
    if isinstance(run, Path):
      with Image.open(run) as source:
        icon = source.convert("RGBA").resize((side, side), Image.Resampling.LANCZOS)
      glyphs.append((icon, round(pos), size-side//2))
      pos += side + tracking
    else:
      for char in run.upper():
        mask, left, top, advance = grid_glyph(char, size)
        if mask.height:
          glyphs.append((mask, round(pos)+left, size+top))
        pos += advance + tracking
  if not glyphs:
    return
  start = min(a for _, a, _ in glyphs)
  end = max(a+glyph.width for glyph, a, _ in glyphs)
  layer = Image.new("RGBA", (end-start, size*2))
  for glyph, a, b in glyphs:
    if glyph.mode == "L":
      layer.paste(color, (a-start, b, a-start+glyph.width, b+glyph.height), glyph)
    else:
      layer.alpha_composite(glyph, (a-start, b))
  layer.thumbnail((int(width), layer.height), Image.Resampling.LANCZOS)
  if center_ink:
    bounds = layer.getchannel("A").point(lambda alpha: 255 if alpha >= 128 else 0).getbbox()
    if bounds:
      left, top, right, bottom = bounds
      im.paste(layer, (x - (left+right)//2, y - (top+bottom)//2), layer)
      return
  left = x - {"rm": layer.width, "lm": 0, "mm": layer.width//2}[anchor]
  im.paste(layer, (left, y-layer.height//2), layer)


def header_text(im, x, y, value, size, width, color, anchor, *, avatar=None, tracking=0):
  """Measure and align mixed LCARS text and Twemoji as a single title."""
  face = BODY if anchor == "mm" else FONT
  runs = []
  start = 0
  for match in emoji_list(value):
    seq = match["emoji"]
    code = "-".join(f"{ord(c):x}" for c in seq)
    path = Path("fonts/twemoji") / f"{code}.png"
    if not path.exists():
      path = path.with_name(code.replace("-fe0f", "") + ".png")
    if path.exists():
      runs.extend([value[start:match["match_start"]], path])
      start = match["match_end"]
  if tracking:
    return tracked_text(im, x, y, [*runs, value[start:]], size, width, color, anchor, tracking)
  if not runs and not avatar:
    text(im, x, y, value, size, width, color, face, anchor)
    return
  runs.append(value[start:])
  if face == FONT:
    runs = [run.upper() if isinstance(run, str) else run for run in runs]
  ft = font(size, face)
  side = int(size * .86)
  lengths = [round(ft.getlength(run)) if isinstance(run, str) else side for run in runs]
  height = max(size * 2, 64 if avatar else 0)
  offset = 81 if avatar else 0
  layer = Image.new("RGBA", (sum(lengths)+offset, height))
  pen = ImageDraw.Draw(layer)
  if avatar:
    with Image.open(BytesIO(avatar)) as source:
      photo = ImageOps.fit(source.convert("RGBA"), (58, 58), Image.Resampling.LANCZOS)
    mask = Image.new("L", (58, 58))
    ImageDraw.Draw(mask).ellipse((0, 0, 57, 57), 255)
    pen.ellipse((0, 0, 63, 63), GOLD)
    layer.paste(photo, (3, 3), mask)
  pos = offset
  for run, length in zip(runs, lengths):
    if isinstance(run, str):
      pen.text((pos, height//2), run, fill=color, font=ft, anchor="lm")
    else:
      with Image.open(run) as source:
        glyph = source.convert("RGBA").resize((side, side), Image.Resampling.LANCZOS)
      layer.paste(glyph, (pos, (height-side)//2))
    pos += length
  layer.thumbnail((int(width), height), Image.Resampling.LANCZOS)
  left = x - {"rm": layer.width, "lm": 0, "mm": layer.width//2}[anchor]
  im.paste(layer, (left, y - layer.height//2), layer)


def canvas(w,h,title,detail, *, theme=GOLD, accents=(PINK, IVORY, "#ac7834")):
  im = Image.new("RGB",(w,h),BLACK)
  d = ImageDraw.Draw(im)
  d.rounded_rectangle((8,8,w-9,h-9),42,theme)
  d.rounded_rectangle((30,19,w-31,h-20),27,BLACK)
  d.rectangle((0,87,32,h-87),BLACK)
  d.rectangle((w-33,87,w,h-87),BLACK)
  for offset,length,c in [(95,36,accents[0]),(138,16,accents[1]),(161,60,accents[2])]:
    if offset + length > h - 95:
      continue
    d.rectangle((8,offset,23,offset+length),c)
    d.rectangle((w-24,h-offset-length,w-9,h-offset),c)
  if title:
    header_text(im,48,55,title,51,w*.56,theme,anchor="lm",tracking=1.5)
  if detail:
    header_text(im,w-48,54,detail,31,w*.32,accents[1],anchor="rm",tracking=1)
  d.line((47,89,w-48,89),theme,3)
  return im

async def owner_plate(user):
  if user is None:
    return None
  avatar = getattr(user, "display_avatar", None)
  data = None
  if avatar:
    try:
      data = await avatar.with_size(128).with_static_format("png").read()
    except discord.HTTPException:
      # The name still identifies the owner when the avatar CDN is unavailable.
      data = None
  return user.display_name, data


def flavor(im, body, center=1003, maximum=36):
  if not body.strip():
    pen = ImageDraw.Draw(im)
    for side in (-1, 1):
      pen.line((430+side*36, center, 430+side*160, center), "#a67c38", 2)
    foil.star(pen, 430, center, 19, GOLD)
    return
  face = "fonts/holodeck/LiberationSerif-Italic.ttf"
  for size in range(maximum,19,-1):
    ft = font(size,face)
    lines = [""]
    for word in body.split():
      candidate = (lines[-1]+" "+word).strip()
      if lines[-1] and ft.getlength(candidate) > 688:
        lines.append(word)
      else:
        lines[-1] = candidate
    if len(lines)*(size+6) <= 130:
      break
  for i,line in enumerate(lines):
    y = center + (i-(len(lines)-1)/2)*(size+6)
    text(im,430,y,line,size,696,"#fff4df",face)


def card_traits(row):
  # Prefer specific traits over a generic status without changing search metadata.
  traits = row["traits"].split(" | ")
  return "  •  ".join(sorted(traits, key=lambda value: value == "Civilian")[:3])


def catalog_preview(im, cy):
  """Keep only the Database Preview label and rules in color."""
  gray = ImageOps.grayscale(im).convert(im.mode)
  if "A" in im.getbands():
    gray.putalpha(im.getchannel("A"))
  im = gray
  cx = im.width // 2
  pen = ImageDraw.Draw(im)
  for left in (cx-344, cx+196):
    pen.line((left, cy, left+148, cy), "#a67c38", 2)
  pen.rounded_rectangle((cx-178, cy-32, cx+178, cy+32), 31, GOLD)
  pill_text(im, cx, cy, "Database Preview", 46, 295, BLACK)
  return im


def single(key, owner=None, style="basic"):
  if style == "celestial":
    return celestial(key, owner)
  row = CARDS[key]
  target = portrait_target(key, 596)
  im = basic.stage(sprite(key), target, airborne=hovering(key))
  pill_text(im, 430, 69, " ".join(row["series"]), 26, 127, GOLD, BODY)
  pill_text(im, 430, 139, name(key), 77, 730, "#ffe7aa")
  rarity(im, row["rarity"], 430, 851, 56, 275)
  text(im, 430, 917, card_traits(row), 25, 710, IVORY, BODY)
  flavor(im, row["flavor"], 1019, 32)
  if style == "recruited":
    header_text(im, 430, 1155, "Away Mission Recruitment", 30, 706, GOLD, "mm")
    return basic.frame(im)
  if owner:
    display, data = owner
    header_text(im, 430, 1155, f"Owned by {display}", 25, 706, "#faf4e7", "mm", avatar=data)
    return basic.frame(im)
  return catalog_preview(basic.frame(im), 1155 - 17)


def celestial(key, owner=None):
  """Reserved reward style. Activation is independent of rarity."""
  row = CARDS[key]
  rank = row["rarity"]
  im = foil.background(rank)
  foil.figure(im, sprite(key), hovering(key), portrait_target(key, 630, foil=True))
  text(im,430,62,"  ".join(row["series"]),23,520,GOLD,BODY)
  text(im,430,115,name(key),77,706,"#ffe8ad")
  rarity(im,rank,430,846,52,296)
  text(im,430,905,card_traits(row),25,710,"#efd5a1",BODY)
  flavor(im,row["flavor"])
  if owner:
    display, data = owner
    if data:
      with Image.open(BytesIO(data)) as source:
        avatar = ImageOps.fit(source.convert("RGBA"),(82,82),Image.Resampling.LANCZOS)
      mask = Image.new("L",(82,82))
      ImageDraw.Draw(mask).ellipse((0,0,81,81),fill=255)
      ImageDraw.Draw(im).ellipse((384,1071,476,1163),fill=BLACK,outline=GOLD,width=3)
      im.paste(avatar,(389,1076),mask)
    else:
      foil.star(ImageDraw.Draw(im),430,1117,26,GOLD)
    header_text(im,430,1185,"Owned by " + display,25,648,IVORY,"mm")
    return im
  return catalog_preview(im, 1155)


def results(items, owner=None):
  if len(items) == 1:
    return single(items[0]["symbol"], owner)
  # Short portrait cards retain the series, grid and typography of the single.
  width, height, gap = 440, 803, 16
  im = Image.new("RGBA", ((width+gap)*len(items)-gap, height))
  targets = stage([item["symbol"] for item in items], 438, 596)
  for i, (item, target) in enumerate(zip(items, targets)):
    key = item["symbol"]
    source = sprite(key)
    panel = basic.stage(source, target, width=438, airborne=hovering(key))
    panel = panel.crop((170, 17, 690, 966))
    pen = ImageDraw.Draw(panel)
    pen.rectangle((0, 800, 519, 948), BLACK)
    pill_text(panel, 260, 52, " ".join(CARDS[key]["series"]), 28, 142, GOLD, BODY)
    pill_text(panel, 260, 123, name(key), 67, 460, IVORY)
    rarity(panel, item["rarity"], 260, 839, 54, 283)
    for start in (35, 415):
      pen.line((start, 839, start+70, 839), "#ae8540", 2)
    status = item["label"] + (" • Prime" if item["prime"] else "")
    pill_text(panel, 260, 900, status, 27, 455, IVORY, BODY)
    pen.rounded_rectangle((0, 0, 519, 948), 37, outline=GOLD, width=4)
    mask = Image.new("L", panel.size)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 519, 948), 37, 255)
    panel.putalpha(mask)
    panel = panel.resize((width, height), Image.Resampling.LANCZOS)
    im.paste(panel, (i*(width+gap), 0))
  return im


def grid_detail(display, total, page):
  return f"{display} / {total:,} Variant{'s' if total != 1 else ''} / Page {page+1}"


@lru_cache(maxsize=64)
def grid_badge(count=None):
  """Render a copy count or Prime star at triple resolution for smooth edges."""
  badge = Image.new("RGBA", (144, 144))
  draw = ImageDraw.Draw(badge)
  draw.ellipse((0, 0, 143, 143), fill=BLACK)
  draw.ellipse((8, 8, 135, 135), fill=GOLD)
  if count is None:
    draw.ellipse((17, 17, 126, 126), fill=PANEL)
    draw.polygon([(72, 24), (86, 54), (120, 58), (95, 81), (102, 115),
                  (72, 98), (42, 115), (49, 81), (24, 58), (58, 54)], fill=GOLD)
  else:
    pill_text(badge, 72, 72, str(count), 101, 98, BLACK, face="fonts/starfleet_1.ttf")
  return badge.resize((48, 48), Image.Resampling.LANCZOS)


@lru_cache(maxsize=2)
def wishlist_marker(size=48):
  tile = Image.new("RGBA", (144,144))
  draw = ImageDraw.Draw(tile)
  draw.ellipse((0,0,143,143), fill=BLACK)
  draw.ellipse((8,8,135,135), fill=PANEL, outline=GOLD, width=6)
  with Image.open("fonts/twemoji/2728.png") as source:
    tile.alpha_composite(source.convert("RGBA").resize((86,86),Image.Resampling.LANCZOS),(29,29))
  return tile.resize((size, size), Image.Resampling.LANCZOS)


@lru_cache(maxsize=64)
def variant_badge(total, color=VARIANT_BLUE, size=56, *, text_offset=0):
  tile = Image.new("RGBA", (168,168))
  draw = ImageDraw.Draw(tile)
  draw.ellipse((0,0,167,167), fill=BLACK)
  draw.ellipse((8,8,159,159), fill=color)
  pill_text(tile,84 + text_offset,84,str(total),110,118,BLACK,face="fonts/starfleet_1.ttf")
  return tile.resize((size, size), Image.Resampling.LANCZOS)


class GridStrip(NamedTuple):
  label: str
  text: str


def filter_strip(im, summary):
  if not summary:
    return
  pen = ImageDraw.Draw(im)
  right = im.width - 47
  pen.rounded_rectangle((47, 99, right, 139), 20, fill=GOLD)
  pen.rectangle((191, 99, right-78, 139), fill="#30273f")
  for x in (184, right-78, right-53):
    pen.rectangle((x, 99, x+6, 139), fill=BLACK)
  label, text = summary if isinstance(summary, GridStrip) else ("QUERY", summary)
  header_text(im, 116, 119, label, 31, 109, BLACK, "mm", tracking=1.5)
  header_text(im, 211, 119, text, 31, right-309, "#e6d8ff", "lm", tracking=1)


def no_results(summary=""):
  im = canvas(1140, 284 + (48 if summary else 0), "Holodeck", "0 Matches")
  filter_strip(im, summary)
  icon = Image.new("RGBA", (96, 96))
  draw = ImageDraw.Draw(icon)
  draw.ellipse((4, 4, 65, 65), outline=MUTED, width=8)
  draw.line((55, 56, 86, 87), fill=MUTED, width=10)
  draw.line((23, 34, 46, 34), fill=GOLD, width=6)
  label = Image.new("RGBA", (460, 180))
  text(label, 230, 90, "No Results", 82, 410, GOLD)
  icon = icon.crop(icon.getbbox())
  label = label.crop(label.getbbox())
  gap = 24
  x = (im.width - icon.width - gap - label.width) // 2
  # Content starts below the header rule and ends at the inner frame.
  cy = (91 + im.height - 19) // 2
  im.paste(icon, (x, cy - icon.height // 2), icon)
  im.paste(label, (x + icon.width + gap, cy - label.height // 2), label)
  return im


@lru_cache(maxsize=1)
def favorite_marker():
  marker = Image.new("RGBA", (132, 132))
  pen = ImageDraw.Draw(marker)
  pen.ellipse((2, 2, 129, 129), fill=BLACK, outline=GOLD, width=7)
  pen.polygon([(27, 45), (49, 62), (66, 33), (83, 62), (105, 45),
               (96, 82), (36, 82)], fill=GOLD)
  pen.rounded_rectangle((36, 87, 96, 97), 4, fill=GOLD)
  return marker.resize((44, 44), Image.Resampling.LANCZOS)


def roster(keys, captions, title, page, missing=(), counts=None, primes=(), wishes=(), variants=None, trade_flags=None, badge_color=VARIANT_BLUE, favorites=(), trait_markers=None, missing_counts=None, *, levels=None, phase=0, summary="", base=None, template=False):
  sickbay = title == "Sixbay"
  offset = 48 if summary else 0
  h = 141+offset+((len(keys)+4)//5)*218
  if base is None:
    if sickbay:
      im = canvas(1140, h, title, page, theme=SICKBAY_MINT, accents=SICKBAY_ACCENTS)
    else:
      im = canvas(1140,h,title,page)
    filter_strip(im, summary)
  else:
    im = base.copy()
  for i,(k,label) in enumerate(zip(keys,captions)):
    moving = k not in missing and (levels or {}).get(k, 0) >= 4
    if base is not None and not moving:
      continue
    x,y = 46+(i%5)*210,107+offset+(i//5)*218
    if template and moving:
      header_text(im, x+99, y+182, label, 34, 196, "white", "mm", tracking=.5)
      continue
    portrait(im, k, x+20, y, 159, missing=k in missing, level=(levels or {}).get(k,0), phase=phase)
    if sickbay and k not in missing:
      # Tint only the outer keyline on the composite, preserving cached tiles and rarity stripes.
      inset = 2 if (levels or {}).get(k, 0) >= 2 else 0
      ImageDraw.Draw(im).rounded_rectangle((x+20+inset, y+inset, x+178-inset, y+158-inset),
                                           22-inset, outline=SICKBAY_MINT, width=4-inset)
    if trade_flags and trade_flags.get(k):
      flags = trade_flags[k]
      colors = {"locked": "#ff786d", "spares": "#ffcc58", "open": "#71dfa0"}
      draw = ImageDraw.Draw(im)
      cx, cy = x+163, y+14
      bounds = (cx-20, cy-20, cx+20, cy+20)
      step = 360 / len(flags)
      for j, flag in enumerate(flags):
        draw.pieslice(bounds, j*step-90, (j+1)*step-90, fill=colors[flag])
      draw.ellipse(bounds, outline="#090b10", width=3)
      if flags == ["spares"]:
        draw.ellipse((cx-2, cy-12, cx+12, cy+2), outline=BLACK, width=4)
        draw.line((cx+1, cy-1, cx-10, cy+10), fill=BLACK, width=4)
        for tooth in (5, 9):
          draw.line((cx-tooth, cy+tooth, cx-tooth+4, cy+tooth+4), fill=BLACK, width=3)
      elif len(flags) == 1:
        shift = 5 if flags == ["open"] else 0
        draw.arc((cx-6+shift, cy-12, cx+6+shift, cy+1), 180, 360, fill=BLACK, width=3)
        draw.line((cx-5+shift, cy-6, cx-5+shift, cy-1), fill=BLACK, width=3)
        if not shift:
          draw.line((cx+5, cy-6, cx+5, cy-1), fill=BLACK, width=3)
        draw.rounded_rectangle((cx-9, cy-2, cx+9, cy+11), radius=2, fill=BLACK)
    if k in favorites:
      crown = favorite_marker()
      im.paste(crown, (x+6, y+117), crown)
    copies = counts.get(k, 0) if counts else 0
    if variants is not None and variants.get(k,0):
      badge = variant_badge(variants[k], badge_color)
      bx, by = x+138, y+111
      if missing_counts and missing_counts.get(k):
        marker = variant_badge(missing_counts[k], "#bfc3ca", round(badge.width * .72), text_offset=-13 if missing_counts[k] >= 10 else 0)
        im.paste(marker, (bx - marker.width + 10, by + badge.height - marker.height), marker)
      im.paste(badge, (bx, by), badge)
    elif variants is None and copies and k not in missing:
      badge = grid_badge(copies)
      im.paste(badge, (x+145, y+117), badge)
    if trait_markers and k in trait_markers:
      icon = mission_icon(f"{ord(trait_markers[k][0]):x}", 39)
      ImageDraw.Draw(im).rounded_rectangle((x+4, y-9, x+48, y+35), 10, fill=BLACK)
      im.paste(icon, (x+7, y-6), icon)
    else:
      prime = k in primes and k not in missing
      if prime:
        star = grid_badge()
        im.paste(star, (x+6, y-8), star)
      if k in wishes:
        marker = wishlist_marker(38 if prime else 48)
        im.paste(marker, (x+58 if prime else x+6, y-8), marker)
    if base is None:
      header_text(im, x+99, y+182, label, 34, 196, "#aaa" if k in missing else "white", "mm", tracking=.5)
  return im

def team_title(team, custom):
  return lineup_title(team, custom)


def club_lineup(keys, title, detail, *, counts=None):
  """Share the six-position club stage with compact, centered trade lineups."""
  trade = counts is not None
  width = 316 if trade else 270
  span = max(1080, len(keys)*width)
  im = canvas(80+span, 730, title, detail)
  grid(im, (40, 106, span, 450))
  left = 40 + (span-len(keys)*width)//2
  # Reserve headroom below the header rail, including for hovering portraits.
  height = 405 if trade else 432
  targets = stage(keys, width-8, height)
  for i, k in enumerate(keys):
    x = left+i*width
    cx = x+width//2
    if k:
      place(im, k, x+4, 547-height, width-8, height, min(targets[i] or height, height))
    else:
      text(im, cx, 317, i+1, 100, 170, "#806741")
    crew_caption(im, cx, 629, width, k, i > 0, quantity=counts[k] if trade else None)
    if k:
      rarity(im, CARDS[k]["rarity"], cx, 679, 32, width-28)
    else:
      pill_text(im, cx, 679, TEAMS["club"][i], 29, width-28, MUTED)
  return im


def trade_lineup(counts, title, detail):
  return club_lineup(list(counts), title, detail, counts=counts)


def cast(team, keys, owner, custom=""):
  title = team_title(team, custom)
  team = lineup_kind(team)
  if team=="club":
    return club_lineup(keys, title, owner)
  im = canvas(1520, 878, title, owner)
  d = ImageDraw.Draw(im)
  d.rounded_rectangle((507, 116, 1012, 830), 30, "#141922", "#896634", 2)
  stage_img = basic.backdrop().crop((180, 130, 680, 845))
  ImageDraw.Draw(stage_img).rectangle((0, 600, 499, 714), BLACK)
  mask = Image.new("L", (500, 710))
  ImageDraw.Draw(mask).rounded_rectangle((0, 0, 499, 709), 28, 255)
  im.paste(stage_img.crop((0, 0, 500, 710)), (510, 118), mask)
  if keys[0]:
    place(im, keys[0], 522, 138, 476, 565, portrait_target(keys[0], 565))
  else:
    d.ellipse((704, 352, 816, 464), "#101923", "#877044", 2)
    text(im, 760, 407, "01", 44, 97, GOLD, BODY)
  d.rounded_rectangle((525, 721, 995, 815), 17, "#10141d")
  for x in (565, 848):
    d.line((x, 746, x+107, 746), "#a87f46", 2)
  text(im, 760, 746, "Captain", 34, 145, GOLD)
  text(im, 760, 789, name(keys[0]) if keys[0] else "Open", 46, 437, "white" if keys[0] else MUTED)
  for i, k in enumerate(keys[1:]):
    left = i < 4
    y = 116 + i%4*184
    x = 49 if left else 1040
    px = 338 if left else 1054
    tx = 317 if left else 1210
    anchor = "rm" if left else "lm"
    d.rounded_rectangle((x, y, x+431, y+161), 23, "#101722", "#273547", 2)
    color = [GOLD, PINK, MINT, PINK, MINT, GOLD, PINK, GOLD][i]
    edge = x+9 if left else x+422
    d.rounded_rectangle((edge-3, y+46, edge+3, y+115), 3, color)
    if k:
      portrait(im, k, px, y+16, 130)
    else:
      d.rounded_rectangle((px, y+16, px+129, y+145), 18, "#151f2c", "#524c40", 2)
      text(im, px+65, y+81, f"{i+2:02}", 33, 114, "#8091a8", BODY)
    text(im, tx, y+53, TEAMS[team][i+1], 34, 242, color, anchor=anchor)
    text(im, tx, y+105, name(k) if k else "Open", 41, 242, "white" if k else MUTED, anchor=anchor)
  return im


def crew_caption(im, cx, cy, stride, key, divider, *, quantity=None):
  """Center the series or quantity, title and dividers on a crew member's column."""
  pen = ImageDraw.Draw(im)
  width = int(stride) - 28
  if divider:
    mid = round(cx-stride/2)
    pen.line((mid, cy-47, mid, cy-9), "#644a27", 1)
    pen.line((mid, cy+9, mid, cy+47), "#644a27", 1)
    pen.polygon([(mid, cy-7), (mid+3, cy), (mid, cy+7), (mid-3, cy)], "#d7a74e")
  half = width//2 - 7
  if not key:
    pen.line((cx-half, cy-47, cx+half, cy-47), "#644a27", 2)
    pill_text(im, cx, cy, "Open", 43, width, MUTED)
    return
  tag = f"×{quantity}" if quantity is not None else " ".join(CARDS[key]["series"])
  gap = min(half-22, round(font(20, BODY).getlength(tag)/2)+10)
  for left, right in [(cx-half, cx-gap), (cx+gap, cx+half)]:
    pen.line((left, cy-47, right, cy-47), "#a67c38", 2)
  pill_text(im, cx, cy-47, tag, 20, gap*2-18, GOLD, BODY)
  # Balance longer variant names across two lines before reducing the type size.
  face = font(31, FONT)
  label = name(key).upper()
  words = label.split()
  if len(words) > 1 and face.getlength(label) > width:
    breaks = [(" ".join(words[:i]), " ".join(words[i:])) for i in range(1, len(words))]
    top, bottom = min(breaks, key=lambda pair: max(map(face.getlength, pair)))
    size = min(34, int(face.size * width / max(face.getlength(top), face.getlength(bottom))))
    for y, line in [(cy-15, top), (cy+14, bottom)]:
      pill_text(im, cx, y, line, size, width, "#ffe7aa")
  else:
    pill_text(im, cx, cy, label, 43, width, "#ffe7aa")


def bridge_caption(im, cx, stride, role, key, color, divider):
  crew_caption(im, cx, 847, stride, key, divider)
  pill_text(im, cx, 897, role, 32, int(stride)-28, color)


def poster(keys, owner, custom="", team="bridge"):
  colors = (GOLD, GOLD, PINK, MINT, PINK, MINT, GOLD, PINK, GOLD)
  cast = [(role, k, sprite(k), color)
          for role, k, color in zip(TEAMS["bridge"], keys, colors) if k]
  return ensemble.render(cast, team_title(team, custom), owner, canvas, bridge_caption)


def banner(title, style=None):
  return draw_banner(title, text, style)


def encode(draw, *args):
  data = BytesIO()
  draw(*args).save(data, format="PNG")
  return data.getvalue()

async def render(draw, *args):
  return await asyncio.to_thread(encode, draw, *args)


# Bound frame buffers independently of ordinary PNG work in the default pool.
ANIMATIONS = ThreadPoolExecutor(max_workers=2, thread_name_prefix="holo-animation")


async def enhanced(draw, args, levels, *, summary=""):
  from .enhancements import encode as encode_enhanced
  grid = draw in (roster, mission_portraits)
  if grid:
    missing = args[4] if draw == roster and len(args) > 4 else ()
    levels = {k: levels[k] for k in args[0] if k not in missing and k in levels}
  animated = any(level >= 4 for level in levels.values()) if grid else levels.get(args[0], 0) >= 4
  if not animated:
    return await asyncio.to_thread(encode_enhanced, draw, args, levels, summary)
  cancelled = Event()
  try:
    return await asyncio.get_running_loop().run_in_executor(
      ANIMATIONS, encode_enhanced, draw, args, levels, summary, cancelled)
  except asyncio.CancelledError:
    cancelled.set()
    raise


def away_team(keys, roles, progress=None, checkpoint=None):
  """Use the Bridge Crew stage and station plates for three field positions."""
  im = canvas(1320, 828 if progress is not None else 784, "Away Team", "In the field")
  pen = ImageDraw.Draw(im)
  targets = stage(keys, 380, 473)
  backdrop = basic.backdrop().crop((180, 130, 680, 730)).resize((392, 484), Image.Resampling.LANCZOS)
  mask = Image.new("L", backdrop.size)
  ImageDraw.Draw(mask).rounded_rectangle((0, 0, 391, 483), 25, 255)
  for i, key in enumerate(keys):
    cx = 246 + i*414
    pen.rounded_rectangle((cx-199, 105, cx+198, 736), 28, "#10141d", "#896634", 3)
    im.paste(backdrop, (cx-196, 108), mask)
    place(im, key, cx-190, 115, 380, 473, targets[i])
    for x in (cx-170, cx+104):
      pen.line((x, 632, x+66, 632), "#a87f46", 2)
    text(im, cx, 632, roles[i], 37, 184, GOLD)
    text(im, cx, 688, name(key), 46, 358, "white")
  if progress is not None:
    amber = "#ffab00"
    minutes = int(round(180 * min(1, max(0, progress)), 9))
    for i in range(36):
      x = 48 + 30*i
      color = amber if i < minutes // 5 else "#443a39"
      pen.rounded_rectangle((x, 758, x+24, 784), 5, fill=color)
      if checkpoint:
        # Each five-minute cell has 25 pixels. A partial cell ends at the decision time.
        left, right = (round(25 * max(0, min(1, t / 300 - i))) for t in checkpoint)
        if left < right:
          tint = IVORY if i < minutes // 5 else "#78658f"
          mask = Image.new("L", (25, 27))
          ImageDraw.Draw(mask).rounded_rectangle((0, 0, 24, 26), 5, fill=255)
          im.paste(tint, (x+left, 758, x+right, 785), mask.crop((left, 0, right, 27)))
    header_text(im, 1272, 771, f"{minutes} / 180 MIN", 36, 136, amber, anchor="rm", tracking=1)
  return im


@lru_cache(maxsize=4)
def discipline_icon(index):
  discipline = ("command", "science", "engineering", "diplomacy")[index]
  with Image.open(IMAGE_ROOT / "disciplines" / f"{discipline}.png") as insignia:
    return insignia.convert("RGBA")


@lru_cache(maxsize=7)
def mission_icon(code, size=43):
  with Image.open(Path("fonts/twemoji") / f"{code}.png") as icon_image:
    return icon_image.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)


MISSION_THEMES = {
  "success": ("Mission Success", "#72dbac", "#c4f8df", "#39876d"),
  "exceptional": ("Exceptional Success", "#c180ff", "#f3ceff", "#8745ed"),
  "failure": ("Mission Failure", "#ff8174", "#ffd0ba", "#ab4840"),
  "catastrophic": ("Catastrophic Failure", "#ff4767", "#ffb7c7", "#a51d46"),
}
MISSION_THEMES["lethal"] = ("Lethal Disaster", *MISSION_THEMES["catastrophic"][1:])
RETURNED = "#72dbac"
KIA = "#ff7378"


RECOVERY_COLORS = {"injured": ("#703511", "#ffb347"), "resting": ("#352967", "#bbabff")}


def recovery_tint(tile, status):
  dark, light = RECOVERY_COLORS[status]
  tint = ImageOps.colorize(ImageOps.grayscale(tile), dark, light).convert(tile.mode)
  mask = Image.new("L", tile.size)
  ImageDraw.Draw(mask).rounded_rectangle((0, 0, 158, 158), 22, fill=98)
  result = Image.composite(tint, tile, mask)
  ImageDraw.Draw(result).rounded_rectangle((0, 0, 158, 158), 22, outline=light, width=4)
  return result


@lru_cache(maxsize=3)
def mission_badge(status):
  """Composite the entire badge before reducing it to its final size."""
  fill, edge, code = {
    "injured": (*RECOVERY_COLORS["injured"], "1fa7c"),
    "resting": (*RECOVERY_COLORS["resting"], None),
    "lost": ("#411321", KIA, "1f480"),
    "new": ("#244e89", VARIANT_BLUE, "1f680"),
    "returned": ("#207049", RETURNED, None),
  }[status]
  badge = Image.new("RGBA", (264, 264))
  pen = ImageDraw.Draw(badge)
  pen.ellipse((2, 2, 261, 261), fill=BLACK)
  pen.ellipse((12, 12, 251, 251), fill=fill, outline=edge, width=12)
  if code:
    size = 126 if status == "injured" else 148
    offset = (264-size)//2
    badge.alpha_composite(mission_icon(code, size), (offset, offset))
  else:
    pen.line([(72, 131), (115, 174), (193, 88)], "white", width=26, joint="curve")
  return badge.resize((66, 66), Image.Resampling.LANCZOS)


def result_portrait(key, slot, lost, injured, levels, phase):
  status = "lost" if slot in lost else "returned"
  edge = KIA if slot in lost else RETURNED
  level = (levels or {}).get(key, 0)
  tile, mask = portrait_tile(key, 159, False, level, phase)
  if slot in injured and slot < 3 and slot not in lost:
    status = "injured"
    edge = RECOVERY_COLORS[status][1]
    tile = recovery_tint(tile, status)
  if slot in lost:
    tint = ImageOps.colorize(ImageOps.grayscale(tile), "#32121b", "#ffafa1")
    tile.paste(Image.blend(tile, tint, 0.5).crop((0, 0, 159, 144)), (0, 0))
  ImageDraw.Draw(tile).rounded_rectangle((0, 0, 158, 158), 22, outline=edge, width=4)
  return tile, mask, status, edge


RESULT_COLORS = {
  "exceptional": ("#64e1ff", "1f3c6"),
  "success": (RETURNED, None),
  "failure": ("#ffb542", "26a0"),
  "catastrophic": ("#ff5969", "1f6a8"),
  "lethal": ("#ff5969", "2620"),
}


@lru_cache(maxsize=128)
def effect_icon(symbol):
  """Resolve complete Twemoji sequences, including joined and variation-selector forms."""
  code = "-".join(f"{ord(c):x}" for c in symbol)
  for candidate in dict.fromkeys((code, code.replace("-fe0f", ""))):
    if (Path("fonts/twemoji") / f"{candidate}.png").is_file():
      return mission_icon(candidate, 28)
  return None


def result_grid(keys, lost, outcome, title, injured, report, levels, phase):
  theme, code = RESULT_COLORS[outcome]
  black, white = "#080b12", "#f3f6ff"
  # Render at 1.5 times the original 766 x 362 canvas.
  im = Image.new("RGB", (1149, 543), black)
  pen = ImageDraw.Draw(im)

  def box(x, y, w, h, color, radius=0):
    pen.rounded_rectangle((x, y, x+w-1, y+h-1), radius, color)

  def tag(x, y, width, height, text, color, size):
    box(x-width//2, y-height//2, width, height, color, height//2)
    pill_text(im, x, y, text, size, width-16, black)

  def label(x, y, text, size, width, color):
    ft = font(size, FONT)
    text = text.upper()
    if ft.getlength(text) > width:
      ft = font(max(1, int(size * width / ft.getlength(text))), FONT)
    left, top, right, bottom = ft.getbbox(text)
    pen.text((x-left, y-(top+bottom)//2), text, font=ft, fill=color)

  box(8, 8, 1133, 527, theme, 43)
  box(29, 29, 1112, 485, black, 25)
  box(54, 29, 1087, 485, black)
  for y in (98, 160, 302, 395, 447):
    box(8, y, 21, 6, black)
  for y, cuts in ((8, (330, 441, 512)), (514, (254, 308, 412))):
    for x in cuts:
      box(x, y, 6, 21, black)
  box(47, 37, 473, 58, theme, 29)
  pen.ellipse((54, 42, 102, 90), fill=black)
  icon = (mission_icon(code, 31) if code else
          mission_badge("returned").crop((3, 3, 63, 63)).resize((31, 31), Image.Resampling.LANCZOS))
  im.paste(icon, (63, 51), icon)
  pill_text(im, 304, 66, title, 46, 393, black)
  tag(646, 66, 190, 46, report["difficulty"], "#c0a5ff", 31)
  tag(855, 66, 170, 46, report["route"], "#ff8b80", 31)
  pill_text(im, 1040, 66, "Away Team", 38, 168, theme)
  box(49, 104, 1082, 2, theme)

  for i, key in enumerate(keys):
    y = 175 + 136*i
    tile, mask, status, edge = result_portrait(key, i, lost, injured, levels, phase)
    im.paste(tile.resize((126, 126), Image.Resampling.LANCZOS), (53, y-63), mask.resize((126, 126)))
    badge = mission_badge(status).resize((48, 48), Image.Resampling.LANCZOS)
    im.paste(badge, (144, y+20), badge)
    label(216, y-41, report["roles"][i], 29, 165, "#a4b4cd")
    tag(651, y, 160, 40, "KIA" if status == "lost" else status, edge, 29)
    label(216, y-1, name(key), 45, 340, white)
    effect = report["effects"].get(i)
    if effect:
      symbol, effect_title, kind = effect
      icon = effect_icon(symbol)
      if icon:
        im.paste(icon, (216, y+27), icon)
      offset = 36 if icon else 0
      label(216+offset, y+41, effect_title, 30, 348-offset, "#79dfb8" if kind == "Ability" else "#ff8b80")
    else:
      label(216, y+41, "No valid effect", 27, 340, "#a4b4cd")
    if i < 2:
      box(216, y+68, 515, 2, "#38455c")

  box(758, 119, 373, 384, "#171f30", 29)
  for y, field, color in ((151, "success", "#8ec9ff"), (279, "casualty", "#ffcc62")):
    value = report[field]
    pill_text(im, 944, y, f"Final {field}", 30, 260, color)
    pill_text(im, 944, y+49, f"{value:.1f}%", 59, 260, white)
    for j in range(20):
      box(796+15*j, y+79, 12, 17, color if j < round(value/5) else "#303948", 3)
  summary = "  /  ".join(f"{len(group)} {word}" for group, word in ((injured, "Injured"), (lost, "KIA")) if group)
  tag(944, 451, 294, 45, summary or "3 Returned",
      KIA if lost else RECOVERY_COLORS["injured"][1] if injured else RETURNED, 31)
  return im


def mission_portraits(keys, lost, outcome, title=None, injured=(), report=None, *, levels=None, phase=0):
  """Display the three deployed Holos and their outcomes."""
  if report is not None:
    return result_grid(keys, lost, outcome, title, injured, report, levels, phase)
  width = 100 + len(keys)*222
  label, theme, light, dark = MISSION_THEMES[outcome]
  label = title or label
  im = canvas(width, 362, "", "", theme=theme, accents=(theme, light, dark))
  pen = ImageDraw.Draw(im)
  counts = []
  if injured:
    counts.append(f"{len(injured)} Injured")
  if lost:
    counts.append(f"{len(lost)} KIA")
  summary = "  /  ".join(counts) or "3 Returned"
  span = (width-292)//2
  for center, value, color in ((48+span//2, label, theme),
                                (width-48-span//2, summary, KIA if lost else RECOVERY_COLORS["injured"][1] if injured else RETURNED)):
    pen.rounded_rectangle((center-span//2, 32, center+span//2, 78), 23, fill=color)
    tracked_text(im, center, 55, [value], 34, span-32, BLACK, "mm", 1, center_ink=True)
  tracked_text(im, width//2, 55, ["Away Team"], 38, 164, theme, "mm", 1.5, center_ink=True)
  for slot, key in enumerate(keys):
    cx = 161 + 222*slot
    tile, mask, status, edge = result_portrait(key, slot, lost, injured, levels, phase)
    im.paste(tile, (cx-79, 116), mask)
    badge = mission_badge(status)
    im.paste(badge, (cx+32, 227), badge)
    header_text(im, cx, 311, name(key), 31, 206, "#f7f9ff", "mm", tracking=.5)
  return im


def authorization(key, display_name):
  """Render a personalized command clearance for the first Holodeck visit."""
  im = Image.new("RGB", (1000, 440), BLACK)
  pen = ImageDraw.Draw(im)
  pen.rounded_rectangle((0, 0, 999, 439), 54, fill=GOLD)
  pen.rounded_rectangle((16, 16, 983, 423), 40, fill="#090e18")
  for x, y, width, color in ((89, 0, 116, PINK), (753, 424, 96, "#ba9afa")):
    pen.rectangle((x, y, x+width, y+15), fill=BLACK)
    pen.rectangle((x+6, y+2, x+width-6, y+13), fill=color)
  glow = Image.radial_gradient("L").resize((370, 392))
  im.paste(ImageOps.colorize(glow, "#946132", "#090e18", mid="#30283e"), (24, 24),
           glow.point(lambda n: 255 if n < 220 else (255-n)*7))
  for i in range(9):
    x, y = 56+38*i, 60+39*i
    pen.line((x, 36, x, 396), fill="#574432")
    pen.line((36, y, 381, y), fill="#574432")
  pen.ellipse((76, 362, 340, 396), fill="#382c24", outline=GOLD)
  place(im, key, 91, 56, 234, 323)
  text(im, 434, 84, "U.S.S. HOOD   /   NCC-42296", 24, 506, GOLD, BODY, "lm")
  pen.line((434, 116, 944, 116), fill="#806036", width=2)
  text(im, 432, 171, "Captain Robert DeSoto", 75, 510, anchor="lm")
  text(im, 436, 230, "C O M M A N D I N G   O F F I C E R", 18, 510, GOLD, BODY, "lm")
  pen.rounded_rectangle((432, 275, 945, 368), 16, fill=GOLD)
  text(im, 570, 321, "Access Granted", 52, 244, BLACK)
  pen.line((710, 290, 710, 353), fill=BLACK, width=2)
  label = display_name
  for token in reversed(emoji_list(display_name)):
    label = label[:token["match_start"]]+label[token["match_end"]:]
  text(im, 827, 321, label.strip() or "Crew", 48, 209, BLACK)
  text(im, 436, 394, "HOLODECK AUTHORIZATION", 18, 505, IVORY, BODY, "lm")
  return im
