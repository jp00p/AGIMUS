"""Away team transport on fixed pad positions, including empty positions on return."""
from io import BytesIO
from math import pi, sin
from random import Random

from PIL import Image, ImageDraw, ImageFilter

from rendering.holodeck import cards

CENTERS = (156, 300, 442)
FEET = (411, 415, 412)
HEIGHT = 308
WIDTH = 142


def transport(crew, returning=None):
  """A static empty pad represents a deployment with no survivors."""
  with Image.open(cards.IMAGE_ROOT / "transporter.png") as image:
    pad = image.convert("RGB").resize((880, 495), Image.Resampling.LANCZOS)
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
  frames[0].save(output, "WEBP", save_all=True, append_images=frames[1:], quality=83, method=1,
                 duration=[1800 if returning is not None else 950] + [85]*18 +
                 [1200 if returning is not None else 1800], loop=0)
  return output.getvalue()


def lineup(crew, roles, points):
  """Align the three static pad positions with the Bridge Crew caption treatment."""
  with Image.open(cards.IMAGE_ROOT / "transporter.png") as source:
    pad = source.convert("RGB").resize((880, 495), Image.Resampling.LANCZOS)
  targets = cards.stage(crew, WIDTH, HEIGHT)
  for i, key in enumerate(crew):
    if key:
      cards.place(pad, key, CENTERS[i]-WIDTH//2, FEET[i]-HEIGHT, WIDTH, HEIGHT, targets[i])
  im = pad.resize((1760, 990), Image.Resampling.LANCZOS)
  pen = ImageDraw.Draw(im, "RGBA")
  for i, role in enumerate(roles):
    cx, cy = 1440, 121 + 205*i
    pen.rounded_rectangle((cx-268, cy-85, cx+268, cy+100), 23, (6, 9, 18, 211), cards.GOLD, 4)
    cards.crew_caption(im, cx, cy, 515, crew[i], False)
    label = f"{role} • +{points[i]} pts" if crew[i] else role
    cards.text(im, cx, cy+60, label, 41, 474, cards.GOLD)
  return im
