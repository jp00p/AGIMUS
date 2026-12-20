import asyncio
import gc
import io
import os
import textwrap
import time
from functools import partial

import discord
from PIL import Image, ImageDraw

from common import THREAD_POOL
from common.logs import logger
from rendering.badges.cache import get_cached_base_badge_canvas
from rendering.badges.layout import _get_badge_slot_dimensions
from rendering.crystals.crystal_effects import apply_crystal_effect
from rendering.encoding import encode_webp
from rendering.text import load_fonts
from rendering.themes import get_theme_colors, get_theme_preference
from services.badges.prestige import PRESTIGE_THEMES
from utils.thread_utils import threaded_image_open


# -> rendering.badges.slots

# _________                         __                 __
# \_   ___ \  ____   ____   _______/  |______    _____/  |_  ______
# /    \  \/ /  _ \ /    \ /  ___/\   __\__  \  /    \   __\/  ___/
# \     \___(  <_> )   |  \\___ \  |  |  / __ \|   |  \  |  \___ \
#  \______  /\____/|___|  /____  > |__| (____  /___|  /__| /____  >
#         \/            \/     \/            \/     \/          \/
BADGE_PATH = "./images/badges/"
BADGE_SIZE = (300, 300)

# Icons
SPECIAL_ICON = None
LOCK_ICON = None

async def preload_image_assets():
  global SPECIAL_ICON, LOCK_ICON
  if SPECIAL_ICON is None:
    SPECIAL_ICON = await threaded_image_open("./images/templates/badges/special_icon.png")
  if LOCK_ICON is None:
    LOCK_ICON = await threaded_image_open("./images/templates/badges/lock_icon.png")

#  ____ ___   __  .__.__
# |    |   \_/  |_|__|  |   ______
# |    |   /\   __\  |  |  /  ___/
# |    |  /  |  | |  |  |__\___ \
# |______/   |__| |__|____/____  >
#                              \/

async def load_badge_image(filename):
  path = os.path.join(BADGE_PATH, filename)
  return await threaded_image_open(path)

async def load_and_prepare_badge_thumbnail(filename):
  return await get_cached_base_badge_canvas(filename)

async def prepare_badges_with_crystal_effects(badge_list: list[dict]) -> list[tuple[dict, list[Image.Image]]]:
  """
  Loads and applies crystal effects to a list of badge instances.

  Returns:
    List of tuples: (badge_dict, image_frames)
  """

  async def prepare(badge):
    badge_image = await get_cached_base_badge_canvas(badge['badge_filename'])
    result = await apply_crystal_effect(badge_image, badge)
    return badge, result

  return await asyncio.gather(*(prepare(b) for b in badge_list))

# __________             .___                 _________ __         .__
# \______   \_____     __| _/ ____   ____    /   _____//  |________|__|_____
#  |    |  _/\__  \   / __ | / ___\_/ __ \   \_____  \\   __\_  __ \  \____ \
#  |    |   \ / __ \_/ /_/ |/ /_/  >  ___/   /        \|  |  |  | \/  |  |_> >
#  |______  /(____  /\____ |\___  / \___  > /_______  /|__|  |__|  |__|   __/
#         \/      \/      \/_____/      \/          \/                |__|
async def compose_badge_strip(
  badge_list: list[dict],
  theme = 'gold',
  disable_overlays = False
) -> list[Image.Image]:
  """
  Renders a horizontal badge strip (1 row) using compose_badge_slot for each badge.
  Returns a list of frames (for animation).
  """
  start = time.perf_counter()
  slot_dims = _get_badge_slot_dimensions()

  colors = get_theme_colors(theme)

  padding = 24
  strip_width = len(badge_list) * slot_dims.slot_width + (len(badge_list) - 1) * padding
  strip_height = slot_dims.slot_height
  slot_y_offset = 0

  # logger.info(f"[timing] Starting badge strip generation for {len(badge_list)} badges")

  # Apply crystal effects and prepare all badge image stacks
  prepared = await prepare_badges_with_crystal_effects(badge_list)

  loop = asyncio.get_running_loop()
  all_badge_frames = await asyncio.gather(*[
    loop.run_in_executor(THREAD_POOL,
      partial(compose_badge_slot, badge, colors, image_frames, disable_overlays=disable_overlays)
    )
    for badge, image_frames in prepared
  ])

  max_frames = max(len(stack) for stack in all_badge_frames)

  # Normalize frame stacks
  for i in range(len(all_badge_frames)):
    frames = all_badge_frames[i]
    if len(frames) < max_frames:
      looped = [frames[j % len(frames)] for j in range(max_frames)]
      all_badge_frames[i] = looped

  # Compose output frames using zip
  frames = []
  for frame_group in zip(*all_badge_frames):
    frame = Image.new("RGBA", (strip_width, strip_height), (0, 0, 0, 0))
    x = 0
    for badge_img in frame_group:
      frame.paste(badge_img, (x, slot_y_offset), mask=badge_img)
      x += slot_dims.slot_width + padding
    frames.append(frame)

  elapsed = time.perf_counter() - start
  # logger.info(f"[timing] generate_badge_strip completed in {elapsed:.2f}s with {len(frames)} frames")

  del all_badge_frames, prepared
  gc.collect()

  return frames


#   _________.__                             .___
#  /   _____/|  |__ _____ _______   ____   __| _/
#  \_____  \ |  |  \\__  \\_  __ \_/ __ \ / __ |
#  /        \|   Y  \/ __ \|  | \/\  ___// /_/ |
# /_______  /|___|  (____  /__|    \___  >____ |
#         \/      \/     \/            \/     \/
async def generate_badge_preview(user_id, badge, crystal=None, theme=None, disable_overlays=False):
  if not theme:
    theme = await get_theme_preference(user_id, 'collection')
  colors = get_theme_colors(theme)

  badge_image = await get_cached_base_badge_canvas(badge['badge_filename'])
  effect_result = await apply_crystal_effect(badge_image, badge, crystal)

  if crystal:
    badge['crystal_icon'] = crystal.get('icon')
  slot_frames = compose_badge_slot(badge, colors, effect_result, disable_overlays=disable_overlays)

  if len(slot_frames) > 1:
    buf = await encode_webp(slot_frames)
    file = discord.File(buf, filename='preview.webp')
    url = 'attachment://preview.webp'
  else:
    buf = encode_png(slot_frames[0])
    file = discord.File(buf, filename='preview.png')
    url = 'attachment://preview.png'

  return file, url

async def generate_unowned_badge_preview(user_id, badge):
  """
  Unowned badges are never animated or have crystal effects applied to them,
  so this is just a static streamlined version of generate_badge_preview above
  """
  theme = await get_theme_preference(user_id, 'collection')
  colors = get_theme_colors(theme)

  badge_image = await get_cached_base_badge_canvas(badge['badge_filename'])

  slot_frames = compose_badge_slot(badge, colors, badge_image, disable_overlays=None)
  frame = slot_frames[0]

  buf = encode_png(frame)
  file = discord.File(buf, filename='preview.png')
  url = 'attachment://preview.png'

  return file, url

async def generate_singular_badge_slot(badge, border_color=None, crystal=None, show_crystal_icon=False):
  """
  Used by `/profile` to display/show off selected badge
  Just the badge + crystal effects image(s) placed on a simple slot
  (e.g the standard or prestige border/gradient, no badge name/etc)
  """
  dims = _get_badge_slot_dimensions()

  badge_image = await get_cached_base_badge_canvas(badge['badge_filename'])
  effect_result = await apply_crystal_effect(badge_image, badge, crystal)

  if not isinstance(effect_result, list):
    effect_result = [effect_result]

  base_slot_canvas = get_slot_canvas(badge.get('prestige_level', 0), border_color)

  slot_frames = []
  for frame in effect_result:
    slot_canvas = base_slot_canvas.copy()

    target_w = dims.slot_width
    target_h = dims.slot_height

    orig_w, orig_h = frame.size
    aspect = orig_w / orig_h

    if target_w / target_h > aspect:
      new_h = target_h
      new_w = int(new_h * aspect)
    else:
      new_w = target_w
      new_h = int(new_w / aspect)

    scaled_frame = frame.resize((int(new_w * 0.9), int(new_h * 0.9)), resample=Image.Resampling.LANCZOS)

    # Center the scaled frame inside the slot_canvas
    frame_x = round((dims.slot_width - scaled_frame.width) / 2)
    frame_y = round((dims.slot_height - scaled_frame.height) / 2)

    slot_canvas.paste(scaled_frame, (frame_x, frame_y), scaled_frame)

    crystal_icon = badge.get("crystal_icon", None)
    if crystal_icon and show_crystal_icon:
      y_offset = 16
      icon_path = f"./images/templates/crystals/icons/{crystal_icon}"
      try:
        icon_img = Image.open(icon_path).convert("RGBA")
        icon_img.thumbnail((48, 48))
        slot_canvas.paste(icon_img, (dims.slot_width - 42, y_offset), icon_img)
      except Exception as e:
        logger.warning(f"[generate_singular_badge_slot] Could not load icon at {icon_path}: {e}")

    # Final rounded mask to clip anything outside the border
    final_mask = Image.new("L", (dims.slot_width, dims.slot_height), 0)
    ImageDraw.Draw(final_mask).rounded_rectangle(
      (0, 0, dims.slot_width, dims.slot_height),
      radius=32,
      fill=255
    )
    slot_canvas.putalpha(final_mask)
    slot_frames.append(slot_canvas)

  return slot_frames


def encode_png(frame):
  buf = io.BytesIO()
  frame.save(buf, format='PNG')
  buf.seek(0)
  return buf


def compose_badge_slot(
  badge: dict,
  colors,
  image_frames: list[Image.Image],
  unowned: bool = False,
  disable_overlays: bool = False,
  resize: bool = False
) -> list[Image.Image]:
  """
  Renders a badge image (with crystal effects pre-applied) into a slot container with border and label.
  Returns a list of slot frames (supporting animation).

  Args:
    badge: Badge dict containing badge metadata.
    colors: ThemeColors namedtuple for current user/theme.
    image_frames: List of PIL.Image frames with effects already applied.
    unowned: Optional, if True then border/text and background gradient will be "greyed out"
    disable_overlays: Optional, if True skips drawing lock/special icons.
    resize: Optional, if True each frame will be resized to 50% after rendering.
  """
  if not isinstance(image_frames, list):
    image_frames = [image_frames]

  dims = _get_badge_slot_dimensions()
  # Use the OG font sizes explicitly
  fonts = load_fonts(
    title_size=110,
    footer_size=100,
    total_size=54,
    page_size=80,
    label_size=20,
    general_size=70
  )

  border_color, text_color = (colors.highlight, "#FFFFFF")
  if unowned:
    border_color, text_color = ("#909090", "#888888")
  base_slot_canvas = get_slot_canvas(badge.get('prestige_level', 0), border_color, unowned=unowned)

  slot_frames = []
  for frame in image_frames:
    slot_canvas = base_slot_canvas.copy()

    badge_canvas = Image.new('RGBA', (dims.thumbnail_width, dims.thumbnail_height), (255, 255, 255, 0))
    badge_canvas.paste(
      frame,
      ((dims.thumbnail_width - frame.size[0]) // 2, (dims.thumbnail_height - frame.size[1]) // 2),
      frame
    )

    # offset_x = min(0, dims.slot_width - badge_canvas.width) + 4
    offset_y = 20
    paste_x = (dims.slot_width - badge_canvas.width) // 2
    slot_canvas.paste(badge_canvas, (paste_x, offset_y), badge_canvas)

    draw = ImageDraw.Draw(slot_canvas)
    text = badge.get("badge_name", "")
    wrapped = textwrap.fill(text, width=24)
    text_bbox = draw.multiline_textbbox((0, 0), wrapped, font=fonts.label)
    text_block_width = text_bbox[2] - text_bbox[0]
    text_x = (dims.slot_width - text_block_width) // 2
    text_y = 218
    draw.multiline_text((text_x, text_y), wrapped, font=fonts.label, fill=text_color, align="center")

    overlay = None
    if not disable_overlays:
      if badge.get("special"):
        overlay = SPECIAL_ICON
      elif badge.get("locked"):
        overlay = LOCK_ICON
      if overlay:
        slot_canvas.paste(overlay, (dims.slot_width - 40, 16), overlay)

    crystal_icon = badge.get("crystal_icon", None)
    if crystal_icon:
      y_offset = 16
      if overlay:
        y_offset += 38
      icon_path = f"./images/templates/crystals/icons/{crystal_icon}"
      try:
        icon_img = Image.open(icon_path).convert("RGBA")
        icon_img.thumbnail((48, 48))
        slot_canvas.paste(icon_img, (dims.slot_width - 46, y_offset), icon_img)
      except Exception as e:
        logger.warning(f"[compose_badge_slot] Could not load icon at {icon_path}: {e}")

    # Final rounded mask to clip anything outside the border
    final_mask = Image.new("L", (dims.slot_width, dims.slot_height), 0)
    ImageDraw.Draw(final_mask).rounded_rectangle(
      (0, 0, dims.slot_width, dims.slot_height),
      radius=32,
      fill=255
    )
    slot_canvas.putalpha(final_mask)

    if resize:
      # slot_canvas = slot_canvas.resize(
      #   (slot_canvas.width // 2, slot_canvas.height // 2),
      #   resample=Image.Resampling.LANCZOS
      # )
      slot_canvas = slot_canvas.reduce(2)

    slot_frames.append(slot_canvas)

  return slot_frames


_SLOT_CANVAS_CACHE = {}
def get_slot_canvas(prestige, border_color, unowned=False):

  cache_key = (prestige, border_color, unowned)
  if _SLOT_CANVAS_CACHE.get(cache_key):
    return _SLOT_CANVAS_CACHE[cache_key]

  dims = _get_badge_slot_dimensions()
  slot_canvas = Image.new("RGBA", (dims.slot_width, dims.slot_height), (0, 0, 0, 0))

  if unowned:
    gradient = _create_gradient_fill(
      (dims.slot_width, dims.slot_height),
      (14, 14, 14),
      (42, 42, 42)
    )

  if prestige:
    prestige_theme = PRESTIGE_THEMES.get(prestige)
    if not unowned:
      gradient = _create_gradient_fill((dims.slot_width, dims.slot_height), prestige_theme["gradient_start"], prestige_theme["gradient_end"])
    mask = Image.new("L", (dims.slot_width, dims.slot_height), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, dims.slot_width, dims.slot_height), radius=32, fill=255)
    gradient.putalpha(mask)
    prestige_border = _create_border_overlay((dims.slot_width, dims.slot_height), prestige_theme["border_gradient_colors"])

    slot_canvas = Image.new("RGBA", (dims.slot_width, dims.slot_height), (0, 0, 0, 0))
    slot_canvas.paste(gradient, (0, 0), gradient)
    slot_canvas.paste(prestige_border, (0, 0), prestige_border)
  else:
    # Subtle dark gradient for Standard Tier badges
    if not unowned:
      gradient = _create_gradient_fill(
        (dims.slot_width, dims.slot_height),
        (5, 5, 5),
        (30, 30, 30)
      )

    mask = Image.new("L", (dims.slot_width, dims.slot_height), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
      (0, 0, dims.slot_width, dims.slot_height),
      radius=32,
      fill=255
    )
    gradient.putalpha(mask)
    border_overlay = Image.new("RGBA", (dims.slot_width, dims.slot_height), (0, 0, 0, 0))
    ImageDraw.Draw(border_overlay).rounded_rectangle(
      (0, 0, dims.slot_width, dims.slot_height),
      outline=border_color,
      width=4,
      radius=32
    )
    slot_canvas = Image.new("RGBA", (dims.slot_width, dims.slot_height), (0, 0, 0, 0))
    slot_canvas.paste(gradient, (0, 0), gradient)
    slot_canvas.paste(border_overlay, (0, 0), border_overlay)

  _SLOT_CANVAS_CACHE[cache_key] = slot_canvas
  return slot_canvas


def _create_gradient_fill(size: tuple[int, int], start_color: tuple[int, int, int], end_color: tuple[int, int, int]) -> Image.Image:
  width, height = size
  gradient = Image.new("RGBA", size)
  for y in range(height):
    for x in range(width):
      t_raw = (x + y) / (width + height)
      t = _ease_out_start(t_raw)
      r = int(start_color[0] * (1 - t) + end_color[0] * t)
      g = int(start_color[1] * (1 - t) + end_color[1] * t)
      b = int(start_color[2] * (1 - t) + end_color[2] * t)
      gradient.putpixel((x, y), (r, g, b, 255))
  return gradient

def _create_border_overlay(size: tuple[int, int], colors: list[tuple[int, int, int]]) -> Image.Image:
  assert len(colors) == 3, "Expected three-color gradient"
  width, height = size

  # Step 1: Create full-size gradient image
  gradient = Image.new("RGBA", size)
  for y in range(height):
    for x in range(width):
      t = (x + y) / (width + height)
      if t < 0.5:
        blend = t * 2
        r = int(colors[0][0] * (1 - blend) + colors[1][0] * blend)
        g = int(colors[0][1] * (1 - blend) + colors[1][1] * blend)
        b = int(colors[0][2] * (1 - blend) + colors[1][2] * blend)
      else:
        blend = (t - 0.5) * 2
        r = int(colors[1][0] * (1 - blend) + colors[2][0] * blend)
        g = int(colors[1][1] * (1 - blend) + colors[2][1] * blend)
        b = int(colors[1][2] * (1 - blend) + colors[2][2] * blend)
      gradient.putpixel((x, y), (r, g, b, 255))

  # Step 2: Create outer mask with filled border
  mask = Image.new("L", size, 0)
  draw = ImageDraw.Draw(mask)

  # Outer full radius
  outer_radius = 32
  inner_radius = 32 - 4  # 4px border width

  draw.rounded_rectangle((0, 0, width - 1, height - 1), radius=outer_radius, fill=255)
  draw.rounded_rectangle((4, 4, width - 5, height - 5), radius=inner_radius, fill=0)

  # Step 3: Apply mask to gradient
  output = Image.new("RGBA", size, (0, 0, 0, 0))
  output.paste(gradient, (0, 0), mask)
  return output

def _ease_out_start(t: float) -> float:
  return t ** 2
