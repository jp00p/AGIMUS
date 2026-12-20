from collections import namedtuple
from pathlib import Path

import regex
from PIL import Image, ImageDraw, ImageFont
from emoji import EMOJI_DATA

from common.logs import logger
from utils.thread_utils import threaded_image_open


# ___________            __
# \_   _____/___   _____/  |_  ______
#  |    __)/  _ \ /    \   __\/  ___/
#  |     \(  <_> )   |  \  |  \___ \
#  \___  / \____/|___|  /__| /____  >
#      \/             \/          \/
_FONT_CACHE = {}
def get_cached_font(font_path, size):
  cache_key = f"{font_path}__{size}"
  if _FONT_CACHE.get(cache_key):
    return _FONT_CACHE[cache_key]

  font = ImageFont.truetype(font_path, size)
  _FONT_CACHE[cache_key] = font
  return font

FontSet = namedtuple("FontSet", ["title", "footer", "total", "pages", "label", "general"])
def load_fonts(title_size=55, footer_size=50, total_size=27, page_size=42, label_size=11, general_size=35, fallback=True):
  try:
    return FontSet(
      title=get_cached_font("fonts/lcars3.ttf", title_size),
      footer=get_cached_font("fonts/lcars3.ttf", footer_size),
      total=get_cached_font("fonts/lcars3.ttf", total_size),
      pages=get_cached_font("fonts/lcars3.ttf", page_size),
      label=get_cached_font("fonts/context_bold.ttf", label_size),
      general=get_cached_font("fonts/lcars3.ttf", general_size)
    )
  except:
    if fallback:
      default = ImageFont.load_default()
      return FontSet(default, default, default, default, default, default)
    raise


# ________                              .__         ___________              __
# \______ \ ___.__. ____ _____    _____ |__| ____   \__    ___/___ ___  ____/  |_
#  |    |  <   |  |/    \\__  \  /     \|  |/ ___\    |    |_/ __ \\  \/  /\   __\
#  |    `   \___  |   |  \/ __ \|  Y Y  \  \  \___    |    |\  ___/ >    <  |  |
# /_______  / ____|___|  (____  /__|_|  /__|\___  >   |____| \___  >__/\_ \ |__|
#         \/\/         \/     \/      \/        \/               \/      \/
# (Handles dynamic resizing and emoji)
async def draw_dynamic_text(
  canvas: Image.Image,
  draw: ImageDraw.ImageDraw,
  position: tuple,
  text: str,
  max_width: int,
  font_obj: ImageFont.FreeTypeFont,
  starting_size=55,
  min_size=15,
  fill=(255, 255, 255),
  centered=False
):
  font_path = font_obj.path if hasattr(font_obj, "path") else "fonts/lcars3.ttf"
  size = starting_size
  clusters = split_text_into_emoji_clusters(text)

  def get_fonts(size):
    return ImageFont.truetype(font_path, size), int(size * 0.75)

  def get_width(cluster, font, emoji_size):
    return emoji_size if is_emoji(cluster) else font.getlength(cluster)

  while size > min_size:
    font, emoji_size = get_fonts(size)
    total_width = sum(get_width(cluster, font, emoji_size) for cluster in clusters)
    if total_width <= max_width:
      break
    size -= 1

  font, emoji_size = get_fonts(size)
  total_width = sum(get_width(cluster, font, emoji_size) for cluster in clusters)

  x, y = position
  current_x = x - total_width // 2 if centered else x

  for cluster in clusters:
    if is_emoji(cluster):
      emoji_file = EMOJI_IMAGE_PATH / emoji_to_filename(cluster)
      if emoji_file.exists():
        emoji_img = await threaded_image_open(emoji_file)
        emoji_img = emoji_img.resize((emoji_size, emoji_size))
        canvas.paste(emoji_img, (int(current_x), int(y)), emoji_img)
        current_x += emoji_size
      else:
        logger.debug("[emoji-missing] %s → %s", cluster, emoji_file)
    else:
      draw.text((current_x, y), cluster, font=font, fill=fill)
      current_x += font.getlength(cluster)

  return total_width

EMOJI_IMAGE_PATH = Path("fonts/twemoji")

def is_emoji(seq: str) -> bool:
  return seq in EMOJI_DATA

def emoji_to_filename(emoji_seq: str) -> str:
  return "-".join(f"{ord(c):x}" for c in emoji_seq) + ".png"

def split_text_into_emoji_clusters(text: str):
  return regex.findall(r'\X', text)
