"""Away team transport on fixed pad positions, including empty positions on return."""
from io import BytesIO
from math import cos, pi, sin
from random import Random

from PIL import Image, ImageDraw, ImageFilter

from rendering.holodeck import cards

CENTERS = (156, 300, 442)
FEET = (411, 415, 412)
HEIGHT = 308
WIDTH = 142


def transport(crew, returning=None, roles=None):
  """A static empty pad represents a deployment with no survivors."""
  with Image.open(cards.IMAGE_ROOT / "transporter.png") as image:
    pad = image.convert("RGB").resize((880, 495), Image.Resampling.LANCZOS)
  if returning is None and roles:
    # Composite before blending so the manifest remains stable throughout beam-out.
    manifest = pad.resize((1760, 990), Image.Resampling.LANCZOS)
    panels(manifest, crew, roles)
    pad.paste(manifest.crop((1160, 24, 1720, 644)).resize((280, 310), Image.Resampling.LANCZOS), (580, 12))
  slots = range(3) if returning is None else returning
  output = BytesIO()
  if not slots:
    pad.save(output, "PNG")
    return output.getvalue()
  targets = cards.stage(crew, WIDTH, HEIGHT)
  actors = pad.copy()
  rng = Random(1701)
  particles = {}
  for i in slots:
    cards.place(actors, crew[i], CENTERS[i] - WIDTH//2, FEET[i]-HEIGHT, WIDTH, HEIGHT, targets[i])
    particles[i] = [(rng.uniform(-55, 55), rng.random(), rng.uniform(.4, 1.3), rng.randint(1, 3))
                    for _ in range(165)]
  frames = [pad if returning is not None else actors]
  for step in range(1, 19):
    t = step / 19
    strength = sin(pi*t)
    opacity = max(0, min(1, 2*t - .5))
    frame = Image.blend(pad, actors, opacity if returning is not None else 1 - opacity)
    light = Image.new("RGBA", frame.size)
    rays = ImageDraw.Draw(light)
    for i in slots:
      x, y = CENTERS[i], FEET[i]
      rays.rounded_rectangle((x-54, 91, x+54, y), 35, (72, 198, 255, int(198*strength)))
      rays.ellipse((x-65, y-7, x+65, y+7), (180, 247, 255, int(245*strength)))
    frame = Image.alpha_composite(frame.convert("RGBA"), light.filter(ImageFilter.GaussianBlur(9)))
    sparks = Image.new("RGBA", frame.size)
    draw = ImageDraw.Draw(sparks)
    for i in slots:
      x, y = CENTERS[i], FEET[i]
      for offset, start, speed, size in particles[i]:
        px = x + offset
        py = y - (y-94)*((start + t*speed) % 1)
        alpha = round(255*strength*(.75 + .25*sin(28*t+offset)))
        draw.line((px, py, px, py-size*4), (164, 233, 255, alpha//2), width=size)
        draw.ellipse((px-size/2, py-size/2, px+size/2, py+size/2), (246, 255, 255, alpha))
    frames.append(Image.alpha_composite(frame, sparks).convert("RGB"))
  frames.append(actors if returning is not None else pad)
  if returning is None and roles:
    for step, frame in enumerate(frames):
      draw = ImageDraw.Draw(frame)
      filled = round(16 * step / (len(frames) - 1))
      for i in slots:
        y = 112 + 90*i
        for j in range(16):
          x = 608 + 10*j
          draw.rounded_rectangle((x, y-3, x+7, y+3), 2, cards.MINT if j < filled else "#37475e")
  frames[0].save(output, "WEBP", save_all=True, append_images=frames[1:], quality=83, method=1,
                 duration=[1800 if returning is not None else 950] + [85]*18 +
                 [1200 if returning is not None else 1800], loop=0)
  return output.getvalue()


def lineup(crew, roles, points, details=None):
  """Align the three static pad positions with the Bridge Crew caption treatment."""
  with Image.open(cards.IMAGE_ROOT / "transporter.png") as source:
    pad = source.convert("RGB").resize((880, 495), Image.Resampling.LANCZOS)
  targets = cards.stage(crew, WIDTH, HEIGHT)
  for i, key in enumerate(crew):
    if key:
      cards.place(pad, key, CENTERS[i]-WIDTH//2, FEET[i]-HEIGHT, WIDTH, HEIGHT, targets[i])
  im = pad.resize((1760, 990), Image.Resampling.LANCZOS)
  panels(im, crew, roles, points, details)
  return im


def panels(im, crew, roles, points=None, details=None):
  """Draw the manifest at double resolution for both the review and beam-out views."""
  pen = ImageDraw.Draw(im, "RGBA")
  outbound = points is None
  center = 1632
  ink = cards.BLACK
  lavender = "#bbaaff"

  def label(x, y, value, size, color, width, face=cards.FONT, right=False):
    value = value.upper()
    ft = cards.font(size, face)
    if ft.getlength(value) > width:
      ft = cards.font(max(1, int(size * width / ft.getlength(value))), face)
    l, t, r, b = ft.getbbox(value)
    mask = Image.new("L", (r-l, b-t))
    ImageDraw.Draw(mask).text((-l, -t), value, font=ft, fill=255)
    mask = mask.crop(mask.getbbox())
    left = x-mask.width if right else x
    top = y-mask.height//2
    im.paste(color, (left, top, left+mask.width, top+mask.height), mask)

  pen.rounded_rectangle((1172, 36, 1708, 632), 24, (6, 11, 23, 206))
  pen.rounded_rectangle((1172, 36, 1708, 78), 21, lavender)
  pen.rectangle((1172, 57, 1708, 78), lavender)
  title = "Transporter Manifest" + ("  •  Beam Out" if outbound else "")
  label(1192, 57, title, 31, ink, 402)
  label(1688, 57, f"{sum(bool(k) for k in crew):02d} / 03", 28, ink, 82, right=True)
  for i, role in enumerate(roles):
    y = 92 + i*180
    key = crew[i]
    row = cards.CARDS[key] if key else None
    accent = cards.COLORS[row["rarity"]] if row else cards.MUTED
    copies, matches = details[i] if details else (None, ())
    pen.rounded_rectangle((1190, y+10, 1198, y+154), 4, accent)
    pen.line((1554, y+12, 1554, y+152), (172, 195, 230, 95), 2)
    label(1216, y+30, role, 33, cards.GOLD, 128)
    if row:
      label(1536, y+30, f"{row['series']} • {row['rarity']}", 19, accent, 182, cards.BODY, True)
    label(1216, y+81, cards.name(key) if key else "Select a crewmember", 53, "white", 320)
    if matches:
      trait_line(im, 1216, y+132, matches, 320)
    if outbound or not key:
      number, unit = f"{i+1:02d}", "Pad"
      badge = "ENERGIZING" if outbound else "Open"
    else:
      number, unit = f"+{points[i]}", "Points"
      badge = "Last copy" if copies == 1 else f"{copies} copies" if copies else "Assigned"
    cards.pill_text(im, center, y+(72 if outbound else 46), number, 62, 120, cards.GOLD)
    cards.pill_text(im, center, y+(30 if outbound else 86), unit, 25, 120, "#e5edff")
    color = cards.MINT if outbound else "#ff9784" if copies == 1 else "#29384d"
    pen.rounded_rectangle((center-63, y+113, center+63, y+151), 19, color)
    cards.pill_text(im, center, y+132, badge, 27, 108, ink if outbound or copies == 1 else "white")
    if i < 2:
      pen.line((1190, y+171, 1690, y+171), (172, 195, 230, 110), 2)


def trait_line(im, x, y, matches, width):
  """Fit the entire line at a shared size, drawing the star independently of font coverage."""
  pen = ImageDraw.Draw(im)
  colors = {"specialty": cards.GOLD, "bonus": cards.MINT, "match": "white"}
  for size in range(22, 0, -1):
    ft = cards.font(size, cards.BODY)
    gap = round(ft.getlength(" • "))
    span = sum(round(ft.getlength(t)) + (size + 4 if kind == "specialty" else 0)
               for t, kind in matches)
    if span + gap * (len(matches) - 1) <= width:
      break
  for i, (trait, kind) in enumerate(matches):
    if i:
      pen.ellipse((x+gap//2-2, y-2, x+gap//2+2, y+2), cards.MUTED)
      x += gap
    if kind == "specialty":
      radii = [size * .48, size * .22] * 5
      pen.polygon([(x + size/2 + r*sin(j*pi/5), y - r*cos(j*pi/5))
                   for j, r in enumerate(radii)], cards.GOLD)
      x += size + 4
    pen.text((x, y), trait, font=ft, fill=colors[kind], anchor="lm")
    x += round(ft.getlength(trait))
