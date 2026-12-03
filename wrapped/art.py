"""1200 × 720 Obsidian Core cards; Pillow work runs off the bot's event loop."""

import calendar
import math
from collections import Counter
from datetime import date, timedelta
from functools import lru_cache
from io import BytesIO
from itertools import islice
from pathlib import Path

import regex
from emoji import EMOJI_DATA
from matplotlib import get_data_path
from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

from wrapped.cards import duty_shift
from wrapped.dividends import spend_details

BG, PANEL, SHADE = "#09090C", "#251317", "#1E1418"
INK, MUTED, RED, AMBER = "#F1EDF0", "#C2B5BD", "#DE3946", "#FFB347"
TRACK, LINE = "#442A33", "#50313B"
HEAT = ("#351F26", "#53232D", "#792935", "#A93242", "#CE4449", "#EF6256")
FONTS = Path(get_data_path()) / "fonts" / "ttf"
SANS, BOLD, SERIF, MONO = "DejaVuSans", "DejaVuSans-Bold", "DejaVuSerif-Italic", "DejaVuSansMono"
CUSTOM_EMOJI = regex.compile(r"<a?:(?P<name>[A-Za-z0-9_]{1,32}):(?P<id>[0-9]{13,20})>")
GRAPHEME = regex.compile(r"\X")
QUOTE_UNIT = regex.compile(rf"{CUSTOM_EMOJI.pattern}|\X")
TITLES = {
  "overview": "There's Coffee in That Data ☕",
  "months": "The Measure of a Month",
  "duty": "Duty Shift",
  "hailing": "Hailing Frequencies",
  "subspace": "Subspace Frequencies",
  "shaka": "Shaka, When The Memes Fell",
  "crystals": "Crystal Lab Analysis",
  "ferengi": "Ferengi Audit",
  "translator": "Universal Translator",
  "target_lock": "Target Lock, Full Spread",
}
LABELS = dict(
  zip(
    TITLES,
    (
      "Year Overview",
      "Monthly Activity",
      "Posting Patterns",
      "Channel Activity",
      "Channel Affinity",
      "Meme Dankness",
      "Crystal Synthesis",
      "Tongo Action",
      "Wordcloud Highlights",
      "Top Post",
    ),
  )
)


@lru_cache(maxsize=256)
def font(face, size):
  return ImageFont.truetype(str(FONTS / f"{face}.ttf"), size=size)


@lru_cache(maxsize=512)
def pictogram(cluster):
  if cluster not in EMOJI_DATA:
    return None
  name = "-".join(f"{ord(c):x}" for c in cluster)
  for filename in (name, name.replace("-fe0f", "")):
    path = Path("fonts/twemoji") / f"{filename}.png"
    if path.is_file():
      return path
  return None


def runs(text, custom_ids=None):
  """Keep Unicode sequences and Discord custom emoji together during layout."""
  plain = []
  pattern = GRAPHEME if custom_ids is None else QUOTE_UNIT
  for unit in pattern.finditer(text):
    cluster = unit[0]
    if custom_ids is not None and unit["id"]:
      emoji_id = int(unit["id"])
      cluster = f":{unit['name']}:"
      icon = emoji_id if emoji_id in custom_ids else None
    else:
      icon = "bracket" if cluster in ("〔", "〕") else pictogram(cluster)
    if icon:
      if plain:
        yield "".join(plain), None
        plain.clear()
      yield cluster, icon
    else:
      plain.append(cluster)
  if plain:
    yield "".join(plain), None


def length(parts, face):
  return sum(
    face.getlength(text) if not icon else face.size * (0.55 if icon == "bracket" else 1)
    for text, icon in parts
  )


def fit_line(text, size, face, width, custom_ids=None):
  text = " ".join(str(text).split())
  parts = list(runs(text, custom_ids))
  f = font(face, size)
  if width:
    while f.size > max(13, size // 2) and length(parts, f) > width:
      f = font(face, f.size - 1)
    if length(parts, f) > width:
      pattern = GRAPHEME if custom_ids is None else QUOTE_UNIT
      units = [unit[0] for unit in pattern.finditer(text)]
      lo, hi = 0, len(units)
      while lo < hi:
        mid = (lo + hi + 1) // 2
        if length(runs("".join(units[:mid]) + "…", custom_ids), f) <= width:
          lo = mid
        else:
          hi = mid - 1
      parts = list(runs("".join(units[:lo]) + "…", custom_ids))
  return f, parts


def wrap_lines(words_by_line, width, f, custom_ids):
  for words in words_by_line:
    line = ""
    for word in words:
      candidate = f"{line} {word}" if line else word
      if line and length(runs(candidate, custom_ids), f) > width:
        yield line
        line = word
      else:
        line = candidate
    yield line


def paragraph_layout(paragraphs, width, height, size, face, custom_ids=None):
  words_by_line = [paragraph.split() for paragraph in paragraphs]
  for n in range(size, 16, -2):
    step = round(n * 1.4)
    limit = max(1, height // step)
    lines = list(islice(wrap_lines(words_by_line, width, font(face, n), custom_ids), limit + 1))
    if len(lines) * step <= height:
      break
  if len(lines) > limit:
    lines[limit - 1] = lines[limit - 1].rstrip(".,; ") + "…"
  for index, line in enumerate(lines[:limit]):
    f, parts = fit_line(line, n, face, width, custom_ids)
    yield index * step, f, parts


def quote_lines(quote, custom_ids):
  return paragraph_layout(f"“{quote}”".splitlines(), 642, 264, 39, SERIF, custom_ids)


def visible_quote_emoji(quote, custom_ids):
  return {
    icon for _, _, parts in quote_lines(quote, custom_ids) for _, icon in parts if isinstance(icon, int)
  }


def result_colors(values):
  """Give each distinct positive result a color from red (highest) to amber (lowest)."""
  ranked = sorted({value for value in values if value > 0}, reverse=True)
  intervals = max(1, len(ranked) - 1)
  start, end = ImageColor.getrgb(RED), ImageColor.getrgb(AMBER)
  colors = {}
  for index, value in enumerate(ranked):
    fraction = index / intervals
    colors[value] = tuple(round(a + (b - a) * fraction) for a, b in zip(start, end))
  return colors


def decoded_image(blob):
  if not blob:
    return None
  try:
    with Image.open(BytesIO(blob), formats=("PNG", "JPEG", "GIF", "WEBP")) as original:
      if original.width * original.height > 20_000_000:
        return None
      return ImageOps.exif_transpose(original).convert("RGBA")
  except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
    return None


class Card:
  def __init__(self):
    self.image = Image.new("RGB", (1200, 720), BG)
    self.draw = ImageDraw.Draw(self.image)

  def box(self, x, y, w, h, color=PANEL, radius=18):
    self.draw.rounded_rectangle((int(x), int(y), int(x + w), int(y + h)), radius=radius, fill=color)

  def rule(self, x, y, end):
    self.draw.line((x, y, end, y), fill=LINE, width=2)

  def text(self, x, y, text, size, face=SANS, color=INK, *, width=None, align="left"):
    f, parts = fit_line(text, size, face, width)
    self.draw_line(x, y, f, parts, color, align)

  def draw_line(self, x, y, f, parts, color=INK, align="left", custom_emoji=None):
    advance = length(parts, f)
    if align == "right":
      x -= advance
    elif align == "center":
      x -= advance / 2
    ascent = f.getbbox("H")[3] - f.getbbox("H")[1]
    baseline = y + ascent
    for text, icon in parts:
      if icon == "bracket":
        direction = 1 if text == "〔" else -1
        mid = x + f.size * 0.27
        self.draw.line(
          [
            (mid + direction * f.size * 0.17, y - 1),
            (mid, y + f.size * 0.13),
            (mid, y + f.size * 0.78),
            (mid + direction * f.size * 0.17, y + f.size * 0.94),
          ],
          fill=color,
          width=max(1, f.size // 14),
        )
        x += f.size * 0.55
      elif isinstance(icon, int):
        self.paste(custom_emoji[icon], round(x), round(y - 2), f.size, f.size)
        x += f.size
      elif icon:
        with Image.open(icon) as source:
          stamp = source.convert("RGBA").resize((f.size, f.size), Image.Resampling.LANCZOS)
        self.image.paste(stamp, (round(x), round(y - 2)), stamp)
        x += f.size
      else:
        self.draw.text((round(x), round(baseline)), text, font=f, fill=color, anchor="ls")
        x += f.getlength(text)

  def paragraph(self, x, y, text, width, height, size=32, face=SERIF, color=INK, *, align="left"):
    for dy, f, parts in paragraph_layout([text], width, height, size, face):
      self.draw_line(x, y + dy, f, parts, color, align)

  def stat(self, x, y, value, label, width, color=INK):
    self.text(x, y, value, 56, BOLD, color, width=width)
    self.text(x, y + 70, label, 23, SANS, MUTED, width=width)

  def paste(self, image, x, y, width, height):
    thumb = ImageOps.contain(image, (width, height), Image.Resampling.LANCZOS)
    self.image.paste(thumb, (x + (width - thumb.width) // 2, y + (height - thumb.height) // 2), thumb)

  def header(self, card, year, name, sub):
    self.box(42, 32, 13, 174, "#DE3B42", 2)
    self.box(42, 215, 13, 28, "#F0EDF1", 2)
    self.box(42, 252, 13, 423, "#4C4E50", 2)
    self.text(82, 41, f"AGIMUS WRAPPED / {year}", 21, MONO)
    if card == "shaka":
      self.text(80, 107, "Shaka, When", 51, BOLD, width=449)
      self.text(80, 177, "The Memes Fell", 51, BOLD, width=450)
      self.text(84, 248, sub, 24, SERIF, width=443)
    else:
      self.text(80, 91, TITLES[card], 57, BOLD, width=1078)
      self.text(84, 173, sub, 27, SERIF, width=1068)
    self.text(1156, 691, f"{name} / {LABELS[card]}", 15, MONO, MUTED, width=1050, align="right")


def overview(c, p, year):
  c.box(78, 230, 1080, 231)
  c.text(107, 255, "ECHELON XP EARNED", 19, MONO, AMBER)
  c.text(100, 306, f"{p['xp']:,}", 112, BOLD, width=390)
  c.text(530, 255, "Your Year Visualized!", 25, BOLD)
  first = date(year, 1, 1)
  monday = first - timedelta(days=first.weekday())
  weeks = (date(year, 12, 31) - monday).days // 7 + 1
  values = sorted(p["activity"].values())
  cuts = [values[(len(values) - 1) * q // 4] for q in (1, 2, 3)] if values else []
  for week in range(weeks):
    for row in range(7):
      day = monday + timedelta(days=7 * week + row)
      if day.year == year:
        value = p["activity"].get(day.isoformat(), 0)
        color = ["#6D2934", "#A13240", RED, AMBER][sum(value > v for v in cuts)] if value else "#38252B"
        c.box(532 + week * 600 / weeks, 298 + 15 * row, 8, 11, color, 2)
  c.text(532, 423, "JAN", 14, MONO, MUTED)
  c.text(1129, 423, "DEC", 14, MONO, MUTED, align="right")
  c.box(78, 477, 531, 192, SHADE)
  c.box(626, 477, 532, 192, SHADE)
  c.stat(107, 505, len(values), "Days with Recorded Activity", 470)
  c.stat(656, 505, f"{p['streak']} days", "Longest Active Streak", 465, AMBER)


def months(c, p):
  values = p["months"]
  c.box(78, 231, 1080, 447)
  c.text(105, 255, "XP-Earning Messages", 24, BOLD)
  c.text(1128, 255, f"{sum(values):,} posts", 22, SANS, INK, align="right")
  peak = max(values)
  colors = result_colors(values)
  raw = max(1, peak / 4)
  power = 10 ** math.floor(math.log10(raw))
  tick = int(next(f for f in (1, 2, 2.5, 5, 10) if f * power >= raw) * power)
  ceiling = max(tick, math.ceil(max(1, peak) / tick) * tick)
  for val in range(0, ceiling + 1, tick):
    y = 596 - 245 * val / ceiling
    c.rule(138, y, 1128)
    c.text(127, y - 7, f"{val:,}", 15, MONO, MUTED, align="right", width=48)
  for i, val in enumerate(values):
    x = 138 + (i + 0.5) * 990 / 12
    top = 596 - 245 * val / ceiling
    if val > 0:
      c.box(x - 21, top, 42, 596 - top, colors[val], 3)
    c.text(x, top - 26, f"{val:,}", 19, BOLD, width=76, align="center")
    label_color = INK if val > 0 and val == peak else MUTED
    c.text(x, 617, calendar.month_abbr[i + 1], 18, MONO, label_color, align="center")


def duty_heat_colors(heat):
  """Rank this member's active hours across the red shades, with all peak hours in amber."""
  frequencies = Counter(count for row in heat for count in row if count > 0)
  colors = {0: HEAT[0]}
  if not frequencies:
    return colors

  peak = max(frequencies)
  colors[peak] = AMBER
  del frequencies[peak]

  # Tied counts share the midpoint of the ranks occupied by those day/hour slots.
  ranks = {}
  slots_seen = 0
  for count, frequency in sorted(frequencies.items()):
    ranks[count] = slots_seen + (frequency - 1) / 2
    slots_seen += frequency
  if ranks:
    lowest = min(ranks.values())
    span = max(ranks.values()) - lowest or 1
    reds = HEAT[1:]
    for count, rank in ranks.items():
      colors[count] = reds[round((rank - lowest) / span * (len(reds) - 1))]
  return colors


def duty(c, p):
  c.box(78, 224, 1080, 304)
  c.text(105, 243, "XP-Earning Posts by Day and Hour", 24, BOLD)
  c.text(668, 247, "Quieter", 16, SANS, MUTED)
  for i, color in enumerate(HEAT[1:]):
    c.box(734 + i * 17, 246, 13, 14, color, 3)
  c.text(826, 247, "Busier", 16, SANS, MUTED)
  c.box(908, 246, 13, 14, AMBER, 3)
  c.text(929, 247, "Peak", 16, SANS, MUTED)
  c.text(1129, 247, "PACIFIC TIME", 16, MONO, MUTED, align="right")
  heat = p["heat"]
  colors = duty_heat_colors(heat)
  for hour in range(0, 24, 3):
    c.text(187 + hour * 39.6, 287, f"{hour:02}:00", 16, MONO, MUTED)
  for day, row in enumerate(heat):
    c.text(106, 316 + day * 28, calendar.day_abbr[day], 17, BOLD, MUTED)
    for hour, val in enumerate(row):
      c.box(186 + hour * 39.6, 313 + day * 28, 34, 21, colors[val], 3)
  shift, desc = duty_shift(heat)
  c.box(78, 544, 533, 130, SHADE)
  c.box(627, 544, 531, 130, SHADE)
  c.text(106, 563, "USUAL SHIFT", 17, MONO, AMBER)
  c.text(106, 590, shift, 30, BOLD)
  c.text(106, 637, desc, 19, SANS, MUTED)
  c.text(655, 563, "BIGGEST XP DAY", 17, MONO, AMBER)
  if p["peak"]:
    day = date.fromisoformat(p["peak"])
    c.text(655, 592, f"{day:%B} {day.day} · {p['amount']:,} XP", 30, BOLD, width=473)
    reason = {
      "posted_message": "posting messages",
      "got_single_reaction": "receiving reactions",
      "added_reaction": "giving reactions",
    }.get(p["reason"], p["reason"].replace("_", " "))
    c.text(655, 637, f"Top source: {reason}", 19, SANS, MUTED, width=473)
  else:
    c.text(655, 592, "No XP recorded", 27, BOLD)


def hailing(c, p):
  c.box(78, 224, 710, 451)
  c.text(106, 254, "Most XP by Channel", 28, BOLD)
  if not p["xp"]:
    c.text(108, 331, "No channel XP recorded.", 24, SANS, MUTED)
  amounts = [xp for _, xp in p["xp"]]
  colors = result_colors(amounts)
  peak = max(amounts, default=0)
  for i, (name, xp) in enumerate(p["xp"]):
    y = 326 + 103 * i
    c.text(108, y, "#" + name, 25, BOLD, width=402)
    c.text(750, y, f"{xp:,} XP", 21, MONO, align="right", width=210)
    c.box(108, y + 42, 640, 16, TRACK, 7)
    if xp > 0:
      c.box(108, y + 42, 640 * xp / peak, 16, colors[xp], 7)
  c.box(804, 224, 354, 451, SHADE)
  c.text(832, 255, "Reaction Traffic", 27, BOLD, width=297)
  c.stat(832, 322, f"{p['given']:,}", "Reactions Given", 295)
  c.rule(832, 445, 1127)
  c.stat(832, 476, f"{p['received']:,}", "Reactions Received", 295, AMBER)


def subspace(c, p):
  c.box(78, 224, 1080, 451)
  c.text(108, 253, "Channel", 24, BOLD)
  for x, heading in ((631, "Your Posts"), (865, "Crew Posts"), (1125, "Your Frequency")):
    c.text(x, 255, heading, 20, BOLD, MUTED, align="right")
  multiples = [round(mine / other, 1) for _, _, _, mine, other in p["rows"]]
  colors = result_colors(multiples)
  for i, (name, posts, days, mine, other) in enumerate(p["rows"]):
    y = 320 + i * 90
    c.text(108, y, "#" + name, 25, BOLD, width=355)
    c.text(109, y + 38, f"{posts:,} posts across {days} days", 18, SANS, MUTED)
    for x, val in ((630, mine), (866, other)):
      pct = f"{val * 100:.2g}%" if val < 0.01 else f"{val:.1%}".replace(".0%", "%")
      c.text(x, y, pct, 32, BOLD, INK if x == 630 else MUTED, width=160, align="right")
    value = multiples[i]
    c.text(1125, y, multiple(value), 36, BOLD, colors[value], width=198, align="right")
    c.rule(108, y + 69, 1127)
  c.text(
    108,
    621,
    "Your share of posts in each channel compared with the rest of the crew’s share.",
    21,
    SANS,
    width=1018,
  )


def multiple(value):
  return f"{value:,.1f}".removesuffix(".0") + "×"


def shaka(c, p, images):
  c.box(78, 309, 451, 365)
  values = p["months"]
  month = values.index(max(values)) + 1
  c.text(106, 336, f"{sum(values):,}", 81, BOLD, AMBER, width=393)
  c.text(108, 429, "Memes Shared (approx)", 26, BOLD, width=395)
  c.rule(108, 486, 498)
  c.text(108, 514, "Peak Meme Month", 20, SANS, MUTED)
  c.text(108, 549, calendar.month_name[month], 34, BOLD, width=207)
  c.text(498, 558, f"{max(values):,} image posts", 20, SANS, align="right", width=170)
  c.text(108, 630, f"{p['clips']:,} made a Clip Show board", 21, SANS, MUTED, width=392)
  c.box(546, 76, 612, 598, "#29181D")
  c.text(570, 97, "MAXIMUM IMPACT", 17, MONO)
  source = p.get("source")
  if not source:
    c.text(852, 333, "No featured image available", 24, SANS, MUTED, width=538, align="center")
    return
  c.text(1133, 97, p["date"], 17, MONO, align="right")
  if images.get("meme"):
    c.paste(images["meme"], 563, 132, 578, 470)
  else:
    c.text(852, 334, "Image unavailable · Revisit Original", 22, SANS, MUTED, width=555, align="center")
  c.box(546, 617, 612, 57, "#60222F", 16)
  c.box(546, 617, 612, 26, "#60222F", 0)
  data = source["emoji"]
  slots = len(data)
  slot_width = 95
  left = 852 - (162 + slots * slot_width) / 2
  c.text(left, 639, f"{source['total']:,} Reactions", 20, BOLD, width=156)
  for i, r in enumerate(data):
    x = left + 166 + i * slot_width
    if images.get(str(r["id"])):
      c.paste(images[str(r["id"])], int(x), 629, 33, 33)
    else:
      name = f":{r['name']}:" if r["id"] else r["name"]
      c.text(x, 637, name, 23, color=INK, width=42)
    c.text(x + 44, 638, f"{r['count']:,}", 20, BOLD, width=47)


def crystals(c, p):
  c.box(78, 224, 535, 450)
  c.text(108, 253, "Replications by Rarity", 27, BOLD, width=476)
  ranks = p["ranks"]
  peak = max((r[1] for r in ranks), default=0)
  colors = result_colors(rank for _, count, rank in ranks if count > 0)
  for i, (name, value, rank) in enumerate(ranks):
    step = min(47, 280 / max(1, len(ranks)))
    y = 320 + i * step
    c.text(109, y, name, 20, width=124)
    c.box(246, y + 5, 258, 10, TRACK, 4)
    color = colors[rank] if value > 0 else MUTED
    if value > 0:
      c.box(246, y + 5, max(5, 258 * value / peak), 10, color, 4)
    c.text(568, y, f"{value:,}", 21, BOLD, color, align="right", width=55)
  c.text(108, 625, f"{p['remats']:,} completed rematerializations", 20, SANS, MUTED, width=478)
  c.box(630, 224, 528, 450, SHADE)
  c.text(660, 250, "RAREST PULL", 17, MONO, AMBER)
  rare = p["rarest"]
  if not rare:
    c.text(894, 420, "No replications recorded", 24, SANS, MUTED, width=453, align="center")
    return
  rank = next((r[0] for r in ranks if r[2] == rare["rarity_rank"]), "")
  for radius in (120, 155, 184):
    c.draw.ellipse(
      (894 - radius, 414 - radius * 0.5, 894 + radius, 414 + radius * 0.5), outline=LINE, width=2
    )
  icon = Path("images/templates/crystals/icons") / Path(rare["icon"] or "").name
  if icon.is_file():
    c.text(1127, 250, rank.upper(), 17, MONO, align="right", width=225)
    with Image.open(icon) as image:
      c.paste(image.convert("RGBA"), 778, 294, 232, 228)
  else:
    c.text(894, 395, rank, 40, SERIF, RED, width=300, align="center")
  c.text(894, 548, rare["name"], 38, BOLD, width=468, align="center")
  if rare["description"]:
    c.paragraph(894, 606, rare["description"], 467, 55, 22, align="center")


def ferengi(c, p):
  label, total, rows, notes = spend_details(p["dividends"])
  c.box(78, 224, 667, 451)
  c.text(106, 248, label.upper(), 18, MONO, AMBER)
  c.text(102, 284, f"{total:,}", 74, BOLD, width=595)
  c.text(107, 381, "Itemized Purchases", 23, BOLD)
  c.text(580, 385, "Qty", 19, MONO, MUTED, align="right")
  c.text(715, 385, "Dividends", 19, MONO, MUTED, align="right")
  for i, (reward, quantity, spent) in enumerate(rows):
    y = 431 + 53 * i
    c.text(108, y, reward, 22, width=386)
    c.text(580, y, f"{quantity:,}", 22, MONO, align="right", width=71)
    c.text(715, y, f"{spent:,}", 23, BOLD, AMBER if spent else MUTED, align="right", width=111)
    c.rule(108, y + 35, 716)
  for i, note in enumerate(notes):
    c.text(108, 597 + 31 * i, note, 18, SANS, MUTED, width=609)

  c.box(761, 224, 397, 451, SHADE)
  c.text(789, 250, "AT ZEK’S TABLE", 18, MONO)
  for i, (key, title) in enumerate((("games", "Games Played"), ("chaired", "Games Chaired"))):
    y = 305 + 57 * i
    c.text(789, y, title, 24, width=239)
    c.text(1126, y, f"{p[key]:,}", 26, BOLD, align="right", width=92)
  c.rule(789, 414, 1127)
  c.text(789, 445, "RETURN TO SENDER", 18, MONO)
  c.text(784, 485, f"{p['returned']:,}", 80, BOLD, AMBER, width=339)
  c.text(789, 566, "time the Continuum" if p["returned"] == 1 else "times the Continuum", 23, BOLD, width=339)
  c.text(789, 602, "returned your own badge.", 22, BOLD, width=339)


def translator(c, p):
  c.box(78, 224, 688, 451)
  c.text(108, 252, "SIGNATURE WORD", 18, MONO)
  word, n, lift = p["words"][0]
  c.text(132, 315, word.capitalize(), 93, SERIF, AMBER, width=591)
  c.text(108, 468, f"{n:,} of {p['documents']:,} saved messages", 31, BOLD, width=620)
  c.rule(109, 528, 733)
  if lift is None:
    c.text(108, 563, "Only in your saved messages.", 28, BOLD, width=620)
  else:
    c.text(108, 563, multiple(lift) + " the rate across", 29, BOLD, width=620)
    c.text(108, 607, "the rest of the crew.", 28, BOLD)
  c.box(782, 224, 376, 451, SHADE)
  c.text(813, 253, "ALSO DISTINCTIVE", 18, MONO)
  for i, (w, count, _) in enumerate(p["words"][1:]):
    y = 330 + i * 130
    c.text(813, y, w, 38, SERIF, width=314)
    c.text(813, y + 63, f"{count:,} messages", 22, SANS, MUTED)
  if len(p["words"]) == 1:
    c.text(813, 333, "One signature word this year.", 21, SANS, MUTED, width=312)


def target_lock(c, p, name, images):
  c.box(78, 224, 708, 451, SHADE)
  c.text(109, 255, f"{name} / {p['date']}", 18, MONO, MUTED, width=640)
  for dy, f, parts in quote_lines(p["quote"], images):
    c.draw_line(109, 316 + dy, f, parts, custom_emoji=images)
  c.text(109, 626, "#" + p["channel_name"], 20, SANS, MUTED, width=645)
  c.box(806, 224, 352, 451)
  c.text(832, 259, "CREW RESPONSE", 18, MONO)
  c.text(827, 308, f"{p['source']['total']:,}", 95, BOLD, AMBER, width=295)
  c.text(832, 420, "Total Reactions", 24)
  c.rule(832, 484, 1129)
  c.text(832, 521, f"{p['source']['crew']:,}", 48, BOLD, width=290)
  c.text(832, 594, "Individual Crewmates Reacted", 20, SANS, MUTED, width=299)


def render(key, year, name, page, images):
  c = Card()
  subs = {
    "overview": f"A year aboard The Hood, brewed for {name}.",
    "months": "The Long-Range Scan",
    "duty": "Were you on Alpha, Beta, Gamma, or Delta Shift?",
    "hailing": "Which channels were your usual hangs?",
    "subspace": "The less-traveled corners of The Hood you kept coming back to.",
    "shaka": "Darmok and Jalad on The Hood",
    "ferengi": "A year of questionable investments at Zek’s Table.",
    "translator": "The words that gave you away.",
    "target_lock": "Your most-reacted-to post aboard The Hood.",
  }
  if key == "crystals":
    count = sum(qty for _, qty, _ in page["ranks"])
    rarest = next(((tier, qty) for tier, qty, _ in page["ranks"] if qty), None)
    if rarest:
      tier, qty = rarest
      pulls = f"One {tier} pull" if qty == 1 else f"{qty:,} {tier} pulls"
      subs[key] = f"{pulls} in {count:,} replication{'s' if count != 1 else ''}."
    else:
      subs[key] = "Your year at the rematerializer."
  c.header(key, year, name, subs[key])
  if key == "overview":
    overview(c, page, year)
  elif key == "shaka":
    shaka(c, page, images)
  elif key == "target_lock":
    target_lock(c, page, name, images)
  else:
    {
      "months": months,
      "duty": duty,
      "hailing": hailing,
      "subspace": subspace,
      "crystals": crystals,
      "ferengi": ferengi,
      "translator": translator,
    }[key](c, page)
  output = BytesIO()
  c.image.save(output, "PNG")
  return output.getvalue()
