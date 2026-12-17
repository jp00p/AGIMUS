"""Shared transparent Crystalix thumbnails, ordered by crystal type."""
import asyncio
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image, ImageOps, ImageChops, ImageFilter, ImageDraw


LAYOUTS = {
  2: (154, ((81, 103), (175, 153))),
  3: (144, ((128, 73), (74, 176), (182, 176))),
  4: (150, ((80, 80), (176, 80), (80, 176), (176, 176))),
}


SHELL = Path("images/crystal_hub/crystalix_prisms.png")
SHELL_STYLE = 8
CLUSTER_SIZE = {2: 180, 3: 162, 4: 152}


@lru_cache(maxsize=1)
def _shell(modified, style):
  if not 1 <= style <= 10:
    raise ValueError("Choose a Crystalix shell from 1 through 10.")
  row, column = divmod(style - 1, 5)
  x = (225, 611, 992, 1376, 1759)[column]
  y = (193, 578)[row]
  with Image.open(SHELL) as source:
    frame = source.crop((x - 188, y - 188, x + 188, y + 188)).convert("RGBA")
  # Preserve the mineral's own facet lighting across the entire face.
  light = frame.convert("L").point(lambda value: 198 + int(57 * (value / 255) ** 3))
  frame.putalpha(ImageChops.multiply(frame.getchannel("A"), light))
  frame = frame.resize((256, 256), Image.Resampling.LANCZOS)
  return frame, sha256(frame.tobytes()).digest()


def _encase(cluster, frame, count):
  canvas = Image.new("RGBA", frame.size)
  side = CLUSTER_SIZE[count]
  inset = (256 - side) // 2
  canvas.alpha_composite(cluster.resize((side, side), Image.Resampling.LANCZOS), (inset, inset))
  base = Image.alpha_composite(frame, canvas)
  surface = frame.copy()
  light = surface.convert("L")
  opacity = light.point(lambda v: round(0.512 * min(255, 73 + int(185 * (v/255)**2))))
  surface.putalpha(ImageChops.multiply(opacity, canvas.getchannel("A")))
  base = Image.alpha_composite(base, surface)
  reflection = Image.new("RGBA", frame.size)
  draw = ImageDraw.Draw(reflection)
  draw.polygon([(25,142),(200,48),(214,57),(27,164)], fill=(185,240,255,24))
  draw.polygon([(28,165),(214,57),(218,60),(28,171)], fill=(214,250,255,14))
  draw.polygon([(76,206),(223,129),(219,153),(99,218)], fill=(176,150,255,18))
  reflection = reflection.filter(ImageFilter.GaussianBlur(1.3))
  reflection.putalpha(ImageChops.multiply(reflection.getchannel("A"),frame.getchannel("A")))
  return Image.alpha_composite(base, reflection)


def _icon(sources):
  frame, fingerprint = _shell(SHELL.stat().st_mtime_ns, SHELL_STYLE)
  digest = sha256(b"crystalix-icons-balanced512" + fingerprint)
  for ident, data in sources:
    digest.update(f"{ident}:".encode())
    digest.update(sha256(data).digest())
  folder = Path(".cache/crystal_effects/crystalix/icons")
  path = folder / f"{digest.hexdigest()}.png"
  if path.is_file():
    return path

  size, centers = LAYOUTS[len(sources)]
  canvas = Image.new("RGBA", (256, 256))
  for (_, data), (x, y) in zip(sources, centers):
    with Image.open(BytesIO(data)) as image:
      layer = image.convert("RGBA")
    bounds = layer.getchannel("A").point(lambda a: 255 if a > 12 else 0).getbbox()
    layer = ImageOps.contain(layer.crop(bounds), (size, size), Image.Resampling.LANCZOS)
    canvas.alpha_composite(layer, (x - layer.width // 2, y - layer.height // 2))

  folder.mkdir(parents=True, exist_ok=True)
  with NamedTemporaryFile(dir=folder, delete=False) as output:
    temporary = Path(output.name)
    try:
      _encase(canvas, frame, len(sources)).save(output, format="PNG")
      output.close()
      temporary.replace(path)
    finally:
      temporary.unlink(missing_ok=True)
  return path


def _load(parts, directory):
  sources = []
  for part in sorted(parts, key=lambda p: p["id"]):
    path = directory / (part["icon"] or "")
    if not path.is_file():
      return None
    sources.append((part["id"], path.read_bytes()))
  return _icon(sources)


async def crystalix_icon(parts, directory):
  return await asyncio.to_thread(_load, parts, directory)
