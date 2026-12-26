import asyncio
import gc
import io
import math
import os
import random
import textwrap
import threading
import time
from asyncio import to_thread
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

import cv2
import discord
import regex
from PIL import Image, ImageChops, ImageDraw, ImageFont
from emoji import EMOJI_DATA

from common import THREAD_POOL
from common.logs import logger
from queries.badge_info import db_get_badge_info_by_name, db_get_max_badge_count
from queries.badge_instances import db_get_badge_instances_count_for_user
from rendering.animation_cache import (
  get_cached_crystal_replicator_animation_path,
  save_cached_crystal_replicator_animation,
)
from rendering.badges.cache import get_cached_base_badge_canvas
from rendering.crystals.crystal_effects import apply_crystal_effect
from utils.database import AgimusDB, AgimusTransactionDB
from rendering.encoding import encode_webp
from services.badges.prestige import PRESTIGE_THEMES, PRESTIGE_TIERS
from utils.thread_utils import threaded_image_open

BEEP_BOOPS = [
  "... beep boop beep ...",
  ". boop boop .",
  ".. boop boop ba boop ..",
  "... beep BOOP boop BEEP ...",
  ". BEEP BEEP BEEP .",
  ".. BOOP beep BOOP BOOP ..",
  ".. beep ba beep boop ba boop ..",
  "...  ..... BEEP .....  ...",
  ".. BOOP beep BOOP ..",
  "... BooOOOOoooOOoOoOooooooP ...",
  ".. beep BEEEEP beep (boop) ..",
  ".... beep-beep ba-boop-boop ....",
  ". BOOP .",
  ".. beep ba-da boop ..",
]

# -> utils.image_utils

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

def paginate(data_list, items_per_page):
  for i in range(0, len(data_list), items_per_page):
    yield data_list[i:i + items_per_page], (i // items_per_page) + 1

def normalize_frame_stacks(row_stacks):
  max_len = max(len(stack) for stack in row_stacks)
  return [
    [frames[i % len(frames)] for i in range(max_len)]
    for frames in row_stacks
  ]



# ___________.__                          .__
# \__    ___/|  |__   ____   _____   ____ |__| ____    ____
#   |    |   |  |  \_/ __ \ /     \_/ __ \|  |/    \  / ___\
#   |    |   |   Y  \  ___/|  Y Y  \  ___/|  |   |  \/ /_/  >
#   |____|   |___|  /\___  >__|_|  /\___  >__|___|  /\___  /
#                 \/     \/      \/     \/        \//_____/
async def get_theme_preference(user_id, theme_type):
  theme = "green"
  try:
    pref = await db_get_user_badge_page_color_preference(user_id, theme_type)
    if pref:
      theme = pref
  except:
    pass

  return theme


ThemeColors = namedtuple("ThemeColors", ("primary", "highlight", "darker_primary", "darker_highlight"))
def get_theme_colors(theme: str):
  """
  Returns (primary_color, highlight_color) based on the user's theme.
  Values are RGBA tuples.
  """
  colors = THEME_TO_RGBS.get(theme, THEME_TO_RGBS['green'])
  primary = colors['primary']
  highlight = colors['highlight']

  darker_primary = tuple(
    int(channel * 0.65) if index < 3 else channel
    for index, channel in enumerate(primary)
  )

  darker_highlight = tuple(
    int(channel * 0.85) if index < 3 else channel
    for index, channel in enumerate(highlight)
  )

  return ThemeColors(primary, highlight, darker_primary, darker_highlight)

THEME_TO_RGBS = {
  'orange': {
    'primary': (152, 85, 39),
    'highlight': (186, 111, 59)
  },
  'purple': {
    'primary': (59, 17, 96),
    'highlight': (87, 64, 183)
  },
  'teal': {
    'primary': (22, 96, 109),
    'highlight': (71, 170, 177)
  },
  'green': { # Default if not explicit
    'primary': (6, 102, 25),
    'highlight': (84, 177, 69)
  },

  # Special Themes
  'gold': { # Used for Trade images
    'primary': (213, 172, 91),
    'highlight': (255, 215, 0)
  },

  # Prestige Themes
  "nebula": {
    "primary": PRESTIGE_THEMES[1]["primary"],
    "highlight": PRESTIGE_THEMES[1]["highlight"]
  },
  "galaxy": {
    "primary": PRESTIGE_THEMES[2]["primary"],
    "highlight": PRESTIGE_THEMES[2]["highlight"]
  },
  "supernova": {
    "primary": PRESTIGE_THEMES[3]["primary"],
    "highlight": PRESTIGE_THEMES[3]["highlight"]
  },
  "cascade": {
    "primary": PRESTIGE_THEMES[4]["primary"],
    "highlight": PRESTIGE_THEMES[4]["highlight"]
  },
  "nexus": {
    "primary": PRESTIGE_THEMES[5]["primary"],
    "highlight": PRESTIGE_THEMES[5]["highlight"]
  },
  "transcendence": {
    "primary": PRESTIGE_THEMES[6]["primary"],
    "highlight": PRESTIGE_THEMES[6]["highlight"]
  }
}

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


# _________        .__  .__                 __  .__
# \_   ___ \  ____ |  | |  |   ____   _____/  |_|__| ____   ____   ______
# /    \  \/ /  _ \|  | |  | _/ __ \_/ ___\   __\  |/  _ \ /    \ /  ___/
# \     \___(  <_> )  |_|  |_\  ___/\  \___|  | |  (  <_> )   |  \\___ \
#  \______  /\____/|____/____/\___  >\___  >__| |__|\____/|___|  /____  >
#         \/                      \/     \/                    \/     \/
async def generate_badge_collection_images(user, prestige, badge_data, collection_type, collection_label, discord_message=None, *, page_number_only=None, owned_only=False):
  # start = time.perf_counter()
  # logger.info("[timing] Starting generate_badge_collection_images")

  layout = _get_collection_grid_layout()
  theme = (
    await get_theme_preference(user.id, collection_type)
    if prestige == 0
    else PRESTIGE_TIERS[prestige].lower()
  )

  images = []
  visible = [b for b in badge_data if b["in_user_collection"]] if owned_only else badge_data
  pages = list(paginate(visible, layout.badges_per_page))
  total_pages = len(pages)

  for page_badges, page_number in pages:
    if page_number_only is not None and page_number != page_number_only:
      continue
    if discord_message:
      try:
        await discord_message.edit(
          embed=discord.Embed(
            title="Processing Badge Grids",
            description=f"Working on Page {page_number} of {total_pages}...",
            color=discord.Color.blurple()
          ).set_footer(text=random.choice(BEEP_BOOPS))
        )
      except discord.errors.NotFound:
        # The user may have dismissed the original message so just catch and pass
        pass

    # canvas_start = time.perf_counter()
    canvas = await build_collection_canvas(
      user,
      prestige,
      page_badges,
      badge_data,
      page_number,
      total_pages,
      collection_label,
      collection_type,
      theme
    )
    # canvas_end = time.perf_counter()
    # logger.info(f"[timing] build_collection_canvas took {round(canvas_end - canvas_start, 2)}s")

    final = await compose_badge_grid(
      canvas,
      page_badges,
      theme,
      collection_type
    )

    if isinstance(final, list):
      webp_buf = await encode_webp(final)
      images.append(discord.File(webp_buf, filename=f"collection_page{page_number}.webp"))
    else:
      buf = io.BytesIO()
      final.save(buf, format="PNG")
      buf.seek(0)
      images.append(discord.File(buf, filename=f"collection_page{page_number}.png"))

  # end = time.perf_counter()
  # logger.info(f"[benchmark] generate_badge_collection_images() took {round(end - start, 2)} seconds")

  gc.collect()
  return images

async def build_collection_canvas(user, prestige, page_data, all_data, page_number, total_pages, collection_label, collection_type, theme):
  total_rows = max(math.ceil(len(page_data) / 6) - 1, 0)

  if collection_type == "sets":
    title_text = f"{user.display_name}'s Badge Set [{PRESTIGE_TIERS[prestige]}]"
    collected_count = len([b for b in all_data if b.get('in_user_collection')])
    total_count = len(all_data)
  else:
    title_text = f"{user.display_name}'s Badge Collection [{PRESTIGE_TIERS[prestige]}]"
    collected_count = len(all_data)
    total_count = await db_get_max_badge_count()

  if collection_label:
    title_text += f": {collection_label}"

  canvas = await build_display_canvas(
    user=user,
    theme=theme,
    layout_type="sets",
    content_rows=total_rows,
    page_number=page_number,
    total_pages=total_pages,
    title_text=title_text,
    footer_left_text=f"{total_count}",
    footer_center_text=f"{collected_count} ON THE USS HOOD"
  )

  return canvas

async def compose_badge_grid(canvas, badge_data, theme, collection_type):
  # logger.info("[timing] compose_badge_grid() entry")
  # start_total = time.perf_counter()

  # Stage 1: load + crystal effects (async)
  # logger.info("[timing] Starting Stage 1: load + crystal effects")
  # t1 = time.perf_counter()
  prepared = await prepare_badges_with_crystal_effects(badge_data)
  # t2 = time.perf_counter()
  # logger.info(f"[timing] Stage 1 complete in {round(t2 - t1, 2)}s")

  # Stage 2: slot composition (threaded)
  # logger.info("[timing] Starting Stage 2: slot composition")
  loop = asyncio.get_running_loop()
  # t2b = time.perf_counter()
  slot_frame_stacks = await loop.run_in_executor(
    THREAD_POOL,
    lambda prepared_badges=prepared: [
      _compose_grid_slot(badge, collection_type, theme, image)
      for badge, image in prepared_badges
    ]
  )
  # t3 = time.perf_counter()
  # logger.info(f"[timing] Stage 2 complete in {round(t3 - t2b, 2)}s")
  del prepared
  gc.collect()

  # Compute slot positions
  dims = _get_collection_grid_dimensions()
  layout = _get_collection_grid_layout()
  slot_dims = _get_badge_slot_dimensions()
  positions = []
  for idx in range(len(badge_data)):
    row, col = divmod(idx, layout.badges_per_row)
    x = dims.margin + col * (slot_dims.slot_width + dims.margin) + layout.init_x
    y = dims.header_height + row * dims.row_height + layout.init_y
    positions.append((x, y))

  # Stage 3: frame stitching (threaded)
  # logger.info("[timing] Starting Stage 3: frame stitching")
  def _sync_stitch():
    # Build a grid-only blank canvas (grid_width × grid_height)
    badges_per_row = layout.badges_per_row
    total_rows = (len(badge_data) + badges_per_row - 1) // badges_per_row
    # Full-size slot and margin dims
    slot_w = slot_dims.slot_width
    slot_h = slot_dims.slot_height
    margin = dims.margin
    # Compute grid extents
    grid_w = badges_per_row * slot_w + (badges_per_row - 1) * margin
    grid_h = total_rows * (slot_h + margin)
    blank = Image.new("RGBA", (grid_w, grid_h), (0, 0, 0, 0))

    stitched = []
    for frame_idx in range(max(len(stack) for stack in slot_frame_stacks)):
      # blank grid region only
      empty_grid = blank.copy()
      # paste each slot onto blank grid
      for idx, stack in enumerate(slot_frame_stacks):
        row, col = divmod(idx, badges_per_row)
        x = col * (slot_w + margin)
        y = row * (slot_h + margin)
        slot_frame = stack[frame_idx % len(stack)]
        empty_grid.paste(slot_frame, (x, y), slot_frame)
      # downscale the entire grid
      half_grid = empty_grid.reduce(2)
      # overlay onto full-size canvas
      full_frame = canvas.copy()
      full_frame.paste(
        half_grid,
        (layout.init_x + dims.margin, layout.init_y + dims.header_height),
        half_grid
      )
      stitched.append(full_frame)
    return stitched

  stitched = await loop.run_in_executor(THREAD_POOL, _sync_stitch)

  # t4 = time.perf_counter()
  # logger.info(f"[timing] Stage 3 complete in {round(t4 - t3, 2)}s")
  # logger.info(f"[timing] compose_badge_grid total duration: {round(t4 - start_total, 2)}s")

  return stitched if any(len(s) > 1 for s in slot_frame_stacks) else stitched[0]

def _compose_grid_slot(badge, collection_type, theme, badge_image):
  # start = time.perf_counter()

  colors = get_theme_colors(theme)

  unowned = badge.get('in_user_collection') is not None and badge.get('in_user_collection') is False
  if unowned:
    faded_frames = []
    frames = badge_image if isinstance(badge_image, list) else [badge_image]
    for frame in frames:
      frame = frame.convert('RGBA')
      # Extract the alpha channel as a mask
      alpha = frame.getchannel('A')
      # Create a transparent image
      transparent_layer = Image.new('RGBA', frame.size, (0, 0, 0, 0))
      # Blend the original frame with transparent using the alpha as the mask
      faded = Image.composite(transparent_layer, frame, alpha.point(lambda a: int(a * 0.2)))
      faded_frames.append(faded)
    badge_image = faded_frames
  else:
    badge_image = badge_image if isinstance(badge_image, list) else [badge_image]

  slot_frames = compose_badge_slot(badge, colors, badge_image, unowned=unowned)

  # duration = round(time.perf_counter() - start, 3)
  # logger.info(f"[timing] compose_grid_slot took {duration}s for badge_id={badge.get('badge_info_id')}")
  return slot_frames


#   _   _ _   _ _
#  | | | | |_(_) |___
#  | |_| |  _| | (_-<
#   \___/ \__|_|_/__/
CollectionGridDimensions = namedtuple("CollectionGridDimensions", ["margin", "header_height", "footer_height", "row_height", "canvas_width"])
def _get_collection_grid_dimensions() -> CollectionGridDimensions:
  return CollectionGridDimensions(
    margin=6,
    header_height=265,
    footer_height=100,
    row_height=145,
    canvas_width=945
  )

CollectionGridLayout = namedtuple("CollectionGridLayout", ["badges_per_page", "badges_per_row", "init_x", "init_y"])
def _get_collection_grid_layout() -> CollectionGridLayout:
  return CollectionGridLayout(
    badges_per_page=30,
    badges_per_row=6,
    init_x=45,
    init_y=-140
  )

BadgeSlotDimensions = namedtuple("BadgeSlotDimensions", ["slot_width", "slot_height", "badge_width", "badge_height", "badge_padding", "thumbnail_width", "thumbnail_height"])
def _get_badge_slot_dimensions() -> BadgeSlotDimensions:
  return BadgeSlotDimensions(
    slot_width=280,
    slot_height=280,
    badge_width=200,
    badge_height=200,
    badge_padding=40,
    thumbnail_width=190,
    thumbnail_height=190
  )

def buffer_image_to_discord_file(image: Image.Image, filename: str) -> discord.File:
  buf = io.BytesIO()
  image.save(buf, format="PNG")
  buf.seek(0)
  return discord.File(buf, filename=filename)


#   _________       __    _________                       .__          __  .__
#  /   _____/ _____/  |_  \_   ___ \  ____   _____ ______ |  |   _____/  |_|__| ____   ____
#  \_____  \_/ __ \   __\ /    \  \/ /  _ \ /     \\____ \|  | _/ __ \   __\  |/  _ \ /    \
#  /        \  ___/|  |   \     \___(  <_> )  Y Y  \  |_> >  |_\  ___/|  | |  (  <_> )   |  \
# /_______  /\___  >__|    \______  /\____/|__|_|  /   __/|____/\___  >__| |__|\____/|___|  /
#         \/     \/               \/             \/|__|             \/                    \/
async def generate_badge_set_completion_images(user, prestige, badge_data, category, discord_message=None):
  """
  Renders paginated badge completion images using themed components and returns discord.File[]
  """
  dims = _get_canvas_row_dimensions()
  theme = (
    await get_theme_preference(user.id, 'sets')
    if prestige == 0
    else PRESTIGE_TIERS[prestige].lower()
  )

  rows_per_page = 7

  max_badge_count = await db_get_max_badge_count()
  collected_count = await db_get_badge_instances_count_for_user(user.id, prestige=prestige)

  filtered_rows = [r for r in badge_data if r.get("collected", 0) > 0]

  # If we have no data, early return with no data message
  if not filtered_rows:
    canvas = await build_completion_canvas(
      user=user,
      prestige=prestige,
      max_badge_count=max_badge_count,
      collected_count=collected_count,
      category=category,
      page_number=1,
      total_pages=1,
      row_count=0,
      theme=theme
    )

    row_img = await compose_empty_completion_row(theme)
    canvas.paste(row_img, (110, dims.start_y), row_img)

    image_file = buffer_image_to_discord_file(canvas, f"completion_no_data.png")
    return [image_file]

  # Otherwise, paginate out the rows and create the images
  pages = list(paginate(filtered_rows, rows_per_page))
  total_pages = len(pages)

  images = []
  for page_rows, page_number in pages:
    if discord_message:
      try:
        await discord_message.edit(
          embed=discord.Embed(
            title="Processing Badge Grids",
            description=f"Working on Page {page_number} of {total_pages}...",
            color=discord.Color.blurple()
          ).set_footer(text=random.choice(BEEP_BOOPS))
        )
      except discord.errors.NotFound:
        # The user may have dismissed the original message so just catch and pass
        pass

    canvas = await build_completion_canvas(
      user=user,
      prestige=prestige,
      max_badge_count=max_badge_count,
      collected_count=collected_count,
      category=category,
      page_number=page_number,
      total_pages=total_pages,
      row_count=len(page_rows) - 1,
      theme=theme
    )

    current_y = dims.start_y
    for row_data in page_rows:
      row_img = await compose_completion_row(row_data, theme)
      canvas.paste(row_img, (55, current_y), row_img)
      current_y += dims.row_height + dims.row_margin
      del row_img
      gc.collect()

    image_file = buffer_image_to_discord_file(canvas, f"completion_page_{page_number}.png")
    images.append(image_file)
    del canvas
    gc.collect()

  return images


async def build_completion_canvas(user, prestige, max_badge_count, collected_count, category, page_number, total_pages, row_count, theme):
  title_text = f"{user.display_name}'s Badge Completion [{PRESTIGE_TIERS[prestige]}]: {category.replace('_', ' ').title()}"

  canvas = await build_display_canvas(
    user=user,
    theme=theme,
    layout_type="completion",
    content_rows=row_count,
    page_number=page_number,
    total_pages=total_pages,
    title_text=title_text,
    footer_left_text=f"{max_badge_count}",
    footer_center_text=f"{collected_count} ON THE USS HOOD",
  )

  return canvas


async def compose_completion_row(row_data, theme):
  """
  Draws a single row for a badge set including:
  - Badge image (optional)
  - Set title
  - Percent collected text
  - Progress bar with gradient overlay

  Expects `row_data` with keys:
    'name', 'percentage', 'owned', 'total', 'featured_badge'
  """
  colors = get_theme_colors(theme)
  dims = _get_canvas_row_dimensions()

  row_canvas = Image.new("RGBA", (dims.row_width, dims.row_height), (0, 0, 0, 0))
  draw = ImageDraw.Draw(row_canvas)

  draw.rounded_rectangle(
    (0, 0, dims.row_width, dims.row_height),
    fill="#181818",
    outline="#181818",
    width=4,
    radius=32
  )

  fonts = load_fonts(title_size=80, general_size=60)

  title = row_data.get("name") or "Unassociated"
  draw.text((dims.offset, 40), title, font=fonts.title, fill=colors.highlight)

  draw.text(
    (dims.row_width - 10, 85),
    f"{row_data['percentage']}% ({row_data['collected']} of {row_data['total']})",
    fill=colors.highlight,
    font=fonts.general,
    anchor="rb"
  )

  await draw_completion_row_progress_bar(row_canvas, row_data, theme)

  if row_data.get("featured_badge"):
    try:
      badge_path = os.path.join(BADGE_PATH, row_data["featured_badge"])
      badge_img = await threaded_image_open(badge_path)
      badge_img.thumbnail((100, 100))
      row_canvas.paste(badge_img, (12, 12), badge_img)
    except:
      pass

  return row_canvas

async def draw_completion_row_progress_bar(row_canvas, row_data, theme):
  """
  Renders a progress bar onto the given canvas using the row data and theme colors.

  Parameters:
    row_canvas (Image): The PIL image to draw onto.
    row_data (dict): Badge set row data. Requires 'percentage' key.
    theme (str): User-selected theme name (e.g., "green", "orange").
  """

  colors = get_theme_colors(theme)
  gradient_end_color = (24, 24, 24)

  dims = _get_canvas_row_dimensions()

  draw = ImageDraw.Draw(row_canvas)
  percentage_width = int((row_data["percentage"] / 100) * dims.bar_w)

  if row_data["percentage"] < 100:
    bar_fill = Image.new("RGBA", (dims.bar_w, dims.bar_h), (0, 0, 0, 0))
    gradient_start = int(percentage_width * 0.8)

    for x in range(gradient_start):
      for y in range(dims.bar_h):
        bar_fill.putpixel((x, y), (*colors.darker_highlight, 255))

    for x in range(gradient_start, percentage_width):
      fade_ratio = (x - gradient_start) / max(1, (percentage_width - gradient_start))
      r = int((colors.darker_highlight[0] * (1 - fade_ratio)) + (gradient_end_color[0] * fade_ratio))
      g = int((colors.darker_highlight[1] * (1 - fade_ratio)) + (gradient_end_color[1] * fade_ratio))
      b = int((colors.darker_highlight[2] * (1 - fade_ratio)) + (gradient_end_color[2] * fade_ratio))
      for y in range(dims.bar_h):
        bar_fill.putpixel((x, y), (r, g, b, 255))

    for x in range(percentage_width, dims.bar_w):
      for y in range(dims.bar_h):
        bar_fill.putpixel((x, y), (*gradient_end_color, 255))

    rounded_mask = Image.new("L", (dims.bar_w, dims.bar_h), 0)
    draw_mask = ImageDraw.Draw(rounded_mask)
    draw_mask.rounded_rectangle((0, 0, dims.bar_w, dims.bar_h), radius=dims.bar_h // 2, fill=255)
    row_canvas.paste(bar_fill, (dims.bar_x, dims.bar_y), rounded_mask)
  else:
    draw.rounded_rectangle(  (
        dims.bar_x,
        dims.bar_y,
        dims.bar_x + percentage_width,
        dims.bar_y + dims.bar_h
      ),
      fill=colors.darker_highlight,
      radius=dims.bar_h // 2
    )


async def compose_empty_completion_row(theme, message: str = "No Data Available"):
  """
  Returns a fallback row image with a centered message.
  """
  colors = get_theme_colors(theme)
  dims = _get_canvas_row_dimensions()

  row_canvas = Image.new("RGBA", (dims.row_width, dims.row_height), (0, 0, 0, 0))
  draw = ImageDraw.Draw(row_canvas)

  draw.rounded_rectangle(
    (0, 0, dims.row_width, dims.row_height),
    fill="#181818",
    outline="#181818",
    width=4,
    radius=32
  )

  fonts = load_fonts(title_size=80)

  text_w = draw.textlength(message, font=fonts.title)
  draw.text(((dims.row_width - text_w) // 2, (dims.row_height // 2) - 25), message, font=fonts.title, fill=colors.highlight)

  return row_canvas


#   _   _ _   _ _
#  | | | | |_(_) |___
#  | |_| |  _| | (_-<
#   \___/ \__|_|_/__/
CanvasRowDimensions = namedtuple("CanvasRowDimensions", ["row_width", "row_height", "row_margin", "offset", "bar_margin", "bar_x", "bar_w", "bar_h", "bar_y", "start_y"])
def _get_canvas_row_dimensions() -> CanvasRowDimensions:
  """
  Returns layout metrics for drawing a single badge row and its components.

  Returns:
    dict: A dictionary containing:
      - row_width (int): Total width of the row image.
      - row_height (int): Total height of the row image.
      - offset (int): Left margin where text and content begin.
      - bar_margin (int): Right padding after progress bar.
      - bar_x (int): X-coordinate where progress bar starts.
      - bar_w (int): Width of the progress bar.
      - bar_h (int): Height of the progress bar.
      - bar_y (int): Y-coordinate of the progress bar.
      - start_y (int): Y-position of the first row on the page image.
  """
  row_width = 850
  row_height = 140
  row_margin = 5
  offset = 125
  bar_margin = 20
  bar_x = offset
  bar_w = row_width - offset - bar_margin
  bar_h = 16
  bar_y = row_height - bar_h - 15
  start_y = 122

  return CanvasRowDimensions(
    row_width, row_height, row_margin, offset,
    bar_margin, bar_x, bar_w, bar_h, bar_y,
    start_y
  )


# _________                         __         .__       _____                .__  _____                __
# \_   ___ \_______ ___.__. _______/  |______  |  |     /     \ _____    ____ |__|/ ____\____   _______/  |_
# /    \  \/\_  __ <   |  |/  ___/\   __\__  \ |  |    /  \ /  \\__  \  /    \|  \   __\/ __ \ /  ___/\   __\
# \     \____|  | \/\___  |\___ \  |  |  / __ \|  |__ /    Y    \/ __ \|   |  \  ||  | \  ___/ \___ \  |  |
#  \______  /|__|   / ____/____  > |__| (____  /____/ \____|__  (____  /___|  /__||__|  \___  >____  > |__|
#         \/        \/         \/            \/               \/     \/     \/              \/     \/
async def generate_crystal_manifest_images(user: discord.User, crystal_data: list[dict], rarity: str, emoji: str, return_buffers: bool = False, preview_badge: dict = None, discord_message=None, *, page_number_only=None) -> list[tuple[io.BytesIO, str]]:
  """
  Generates paginated inventory-style crystal manifest images for a user's unattuned crystals.

  Args:
    user: The Discord user.
    crystal_data: A list of crystal instance dicts filtered by rarity.
    rarity: The rarity name, for header labeling.
    emoji: The rarity's emoji, for footer labeling.

  Returns:
    List of (BytesIO, filename) tuples.
  """
  dims = _get_canvas_row_dimensions()
  rows_per_page = 7

  prestige = 0
  if preview_badge:
    prestige = preview_badge['prestige_level']
  theme = (
    await get_theme_preference(user.id, 'collection')
    if prestige == 0
    else PRESTIGE_TIERS[prestige].lower()
  )

  pages = list(paginate(crystal_data, rows_per_page))
  total_pages = len(pages)

  results = []

  for page_rows, page_number in pages:
    if page_number_only is not None and page_number != page_number_only:
      continue
    if discord_message:
      try:
        await discord_message.edit(
          embed=discord.Embed(
            title="Processing Manifest",
            description=f"Generating **{emoji} {rarity.title()}** Pages...",
            color=discord.Color.blurple()
          ).set_footer(text=random.choice(BEEP_BOOPS))
        )
      except discord.errors.NotFound:
        # The user may have dismissed the original message so just catch and pass
        pass

    canvas = await build_crystal_manifest_canvas(
      user=user,
      all_crystal_data=crystal_data,
      page_number=page_number,
      total_pages=total_pages,
      row_count=max(len(page_rows) - 1, 0),
      rarity=rarity,
      emoji=emoji,
      theme=theme
    )

    if not page_rows:
      empty_row = await compose_empty_crystal_manifest_row(theme)
      frame = canvas.copy()
      frame.paste(empty_row, (55, dims.start_y), empty_row)
      buf = io.BytesIO()
      frame.save(buf, format="PNG")
      buf.seek(0)
      filename = f"crystal_manifest_{rarity}_{page_number}.png"
      results.append((buf, filename))
      continue

    prepared_rows = await asyncio.gather(*[
      compose_crystal_manifest_row(crystal, theme, preview_badge) for crystal in page_rows
    ])

    animated = any(isinstance(row, list) and len(row) > 1 for row in prepared_rows)
    row_stacks = [r if isinstance(r, list) else [r] for r in prepared_rows]
    aligned_stacks = normalize_frame_stacks(row_stacks)

    frame_stack = []
    for frame_index in range(len(aligned_stacks[0])):
      frame = canvas.copy()
      current_y = dims.start_y
      for row_frames in aligned_stacks:
        frame.paste(row_frames[frame_index], (55, current_y), row_frames[frame_index])
        current_y += dims.row_height + dims.row_margin
      frame_stack.append(frame)

    if animated:
      webp_buf = await encode_webp(frame_stack)
      filename = f"crystal_manifest_{rarity}_{page_number}.webp"
      results.append((webp_buf, filename))
    else:
      buf = io.BytesIO()
      frame_stack[0].save(buf, format="PNG")
      buf.seek(0)
      filename = f"crystal_manifest_{rarity}_{page_number}.png"
      results.append((buf, filename))

    del frame_stack, row_stacks, prepared_rows, aligned_stacks
    gc.collect()

  return results


async def build_crystal_manifest_canvas(user: discord.User, all_crystal_data, page_number: int, total_pages: int, row_count: int, rarity: str, emoji:str, theme: str) -> Image.Image:
  """
  Constructs the base canvas for a crystal manifest page.
  """
  canvas = await build_display_canvas(
    user=user,
    theme=theme,
    layout_type="crystals",
    content_rows=row_count,
    page_number=page_number,
    total_pages=total_pages,
    title_text=f"{user.display_name}'s {rarity.title()} Crystal Manifest",
    footer_center_text=f"{len(all_crystal_data)} Available"
  )

  # Draw the rarity emoji in the bottom left corner
  fonts = load_fonts()
  w, h = canvas.size
  draw = ImageDraw.Draw(canvas)
  await draw_dynamic_text(canvas, draw, text=emoji, position=(42, h - 65), font_obj=fonts.general, max_width=75, starting_size=60)

  return canvas

_DUMMY_BADGE_INFO_CACHE = None
async def compose_crystal_manifest_row(crystal: dict, theme: str, preview_badge: dict = None) -> list[Image.Image]:
  """
  Composes a single crystal manifest row.
  """
  dims = _get_canvas_row_dimensions()
  colors = get_theme_colors(theme)
  row_canvas = get_crystal_manifest_row_canvas(prestige=preview_badge.get('prestige_level', 0) if preview_badge else 0)
  draw = ImageDraw.Draw(row_canvas)

  fonts = load_fonts(title_size=70, general_size=40)

  icon_path = f"./images/templates/crystals/icons/{crystal['icon']}"
  try:
    icon_img = await threaded_image_open(icon_path)
    icon_img.thumbnail((100, 100))
    row_canvas.paste(icon_img, (15, 20), icon_img)
  except Exception as e:
    logger.warning(f"[manifest] Could not load icon at {icon_path}: {e}")

  title_x = dims.offset
  title = crystal['crystal_name']
  draw.text((title_x, 20), title, font=fonts.title, fill=colors.highlight)
  if 'instance_count' in crystal and crystal['instance_count'] > 1:
    count_text = f"(x{crystal['instance_count']})"
    # Calculate width of the name so we can offset the count right after it
    title_width = draw.textlength(title, font=fonts.title)
    count_x = title_x + title_width + 10  # small padding after name
    count_y = 40  # align with name baseline
    draw.text((count_x, count_y), count_text, font=fonts.general, fill=colors.darker_highlight)

  await draw_dynamic_text(row_canvas, draw, text=crystal['description'], font_obj=fonts.general, position=(title_x, 82), max_width=(dims.row_width - (dims.offset * 2)), starting_size=40, fill=(221, 221, 221))

  # Render preview of crystal effect on "dummy" badge
  dummy_badge = None
  if preview_badge:
    dummy_badge = {
      **preview_badge,
      'crystal_id': crystal['crystal_instance_id'],
      'effect': crystal['effect']
    }
  else:
    global _DUMMY_BADGE_INFO_CACHE
    if _DUMMY_BADGE_INFO_CACHE is None:
      _DUMMY_BADGE_INFO_CACHE = await db_get_badge_info_by_name("Starfleet Crew 2160s (Kelvin)")
    dummy_badge_info = _DUMMY_BADGE_INFO_CACHE
    dummy_badge = {
      **dummy_badge_info,
      'badge_info_id': dummy_badge_info['id'],
      'crystal_id': crystal['crystal_instance_id'],
      'effect': crystal['effect']
    }

  badge_img = await get_cached_base_badge_canvas(dummy_badge['badge_filename'])
  preview_frames = await apply_crystal_effect(badge_img, dummy_badge, crystal=crystal)
  if not isinstance(preview_frames, list):
    preview_frames = [preview_frames]

  row_frames = []
  for frame in preview_frames:
    composed = row_canvas.copy()
    preview = frame.copy()
    preview.thumbnail((100, 100))
    composed.paste(preview, (dims.row_width - 120, 20), preview)
    row_frames.append(composed)

  return row_frames


async def compose_empty_crystal_manifest_row(theme: str, message: str = "No Crystals Available") -> Image.Image:
  dims = _get_canvas_row_dimensions()
  colors = get_theme_colors(theme)

  row_canvas = get_crystal_manifest_row_canvas()
  draw = ImageDraw.Draw(row_canvas)

  draw.rounded_rectangle(
    (0, 0, dims.row_width, dims.row_height),
    fill="#181818",
    outline="#181818",
    width=4,
    radius=32
  )

  fonts = load_fonts(title_size=80)

  text_w = draw.textlength(message, font=fonts.title)
  draw.text(((dims.row_width - text_w) // 2, (dims.row_height // 2) - 25), message, font=fonts.title, fill=colors.highlight)

  return row_canvas

def get_crystal_manifest_row_canvas(prestige: int = 0) -> Image.Image:
  dims = _get_canvas_row_dimensions()
  row_canvas = Image.new("RGBA", (dims.row_width, dims.row_height), (0, 0, 0, 0))

  # Determine colors
  if prestige:
    prestige_theme = PRESTIGE_THEMES.get(prestige)
    g_s = prestige_theme['gradient_start']
    g_e = prestige_theme['gradient_end']
    start_color = (g_s[0], g_s[1], g_s[2], 255)
    end_color = (g_e[0], g_e[1], g_e[2], 255)
    border_colors = prestige_theme['border_gradient_colors']
  else:
    start_color = (24, 24, 24, 255)
    end_color = (64, 64, 64, 255)
    border_colors = None

  # Build diagonal gradient
  gradient = Image.new("RGBA", (dims.row_width, dims.row_height), (0, 0, 0, 0))
  grad_pixels = gradient.load()

  total_diagonal = dims.row_width + dims.row_height
  gradient_start = int(total_diagonal * 0.75)
  gradient_range = total_diagonal - gradient_start

  for y in range(dims.row_height):
    for x in range(dims.row_width):
      distance = x + y
      t = 0.0 if distance < gradient_start else min((distance - gradient_start) / gradient_range, 1.0)
      r = int(start_color[0] * (1 - t) + end_color[0] * t)
      g = int(start_color[1] * (1 - t) + end_color[1] * t)
      b = int(start_color[2] * (1 - t) + end_color[2] * t)
      a = 255
      grad_pixels[x, y] = (r, g, b, a)

  # Apply rounded corner mask
  mask = Image.new("L", (dims.row_width, dims.row_height), 0)
  ImageDraw.Draw(mask).rounded_rectangle(
    (0, 0, dims.row_width, dims.row_height),
    fill=255,
    radius=32
  )
  row_canvas.paste(gradient, (0, 0), mask)

  # Add prestige gradient border if applicable
  if border_colors:
    border = _create_border_overlay((dims.row_width, dims.row_height), border_colors)
    row_canvas.paste(border, (0, 0), border)
  else:
    # Default outline
    draw = ImageDraw.Draw(row_canvas)
    draw.rounded_rectangle(
      (0, 0, dims.row_width, dims.row_height),
      outline="#181818",
      width=4,
      radius=32
    )

  return row_canvas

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



async def build_display_canvas(
  user: discord.User,
  theme: str,
  layout_type: str,
  content_rows: int,
  page_number: int,
  total_pages: int,
  title_text: str = "",
  footer_left_text: str = "",
  footer_center_text: str = "",
) -> Image.Image:
  """
  Builds a themed display canvas shared by both collection and completion layouts.
  """
  colors = get_theme_colors(theme)

  # start = time.perf_counter()

  # TO-DO - Make header and footer fully generic (write all text in image generation so we can simplify this)
  asset_prefix = "images/templates/lcars_canvases/"
  header_img = await threaded_image_open(f"{asset_prefix}lcars_canvas_{theme}_header.png")
  footer_img = await threaded_image_open(f"{asset_prefix}lcars_canvas_{theme}_footer.png")
  row_img = await threaded_image_open(f"{asset_prefix}lcars_canvas_{theme}_row.png")

  footer_center_label = ""
  footer_left_label = "TOTAL BADGES"
  if layout_type == 'collection':
    footer_center_label = "COLLECTED"
  if layout_type == 'sets':
    footer_center_label = "COMPLETED"
    footer_left_label = "TOTAL IN SET"
  if layout_type == 'completion':
    footer_center_label = "COMPLETED"
  if layout_type == 'crystals':
    footer_center_label = "CRYSTALS"
    footer_left_label = ""

  header_h = header_img.height
  footer_h = footer_img.height
  row_h = row_img.height
  base_w = header_img.width
  total_h = header_h + footer_h + row_h * content_rows

  canvas = Image.new("RGBA", (base_w, total_h), (0, 0, 0, 0))
  canvas.paste(header_img, (0, 0), header_img)

  for i in range(content_rows):
    y = header_h + i * row_h
    canvas.paste(row_img, (0, y), row_img)

  canvas.paste(footer_img, (0, header_h + content_rows * row_h), footer_img)

  fonts = load_fonts(general_size=24)
  draw = ImageDraw.Draw(canvas)

  await draw_canvas_labels(
    canvas=canvas,
    draw=draw,
    title_text=title_text,
    footer_left_label=footer_left_label,
    footer_left_text=footer_left_text,
    footer_center_label=footer_center_label,
    footer_center_text=footer_center_text,
    page_number=page_number,
    total_pages=total_pages,
    base_w=base_w,
    base_h=total_h,
    fonts=fonts,
    colors=colors
  )

  # duration = round(time.perf_counter() - start, 3)
  # logger.info(f"[timing] build_display_canvas took {duration}s")

  return canvas

async def draw_canvas_labels(canvas, draw, title_text, footer_left_label, footer_left_text, footer_center_label, footer_center_text, page_number, total_pages, base_w, base_h, fonts, colors):
  await draw_dynamic_text(
    canvas=canvas,
    draw=draw,
    position=(50, 32),
    text=title_text,
    max_width=base_w - 100,
    font_obj=fonts.title,
    fill=colors.highlight
  )

  await draw_dynamic_text(
    canvas=canvas,
    draw=draw,
    position=(168, base_h - 58),
    text=footer_center_label,
    max_width=116,
    font_obj=fonts.title,
    fill=(0, 0, 0)
  )

  draw.text(
    (295, base_h - 62),
    footer_center_text,
    font=fonts.footer,
    fill=colors.highlight
  )

  draw.text(
    (15, base_h - 68),
    footer_left_label,
    font=fonts.general,
    fill=colors.primary
  )

  await draw_dynamic_text(
    canvas=canvas,
    draw=draw,
    position=(15, base_h - 45),
    text=footer_left_text,
    max_width=100,
    font_obj=fonts.title,
    starting_size=27,
    fill=colors.highlight
  )

  draw.text(
    (base_w - 180, base_h - 56),
    f"PAGE {page_number:02} OF {total_pages:02}",
    font=fonts.pages,
    fill=colors.highlight
  )



# ___________                  .___.__
# \__    ___/___________     __| _/|__| ____    ____
#   |    |  \_  __ \__  \   / __ | |  |/    \  / ___\
#   |    |   |  | \// __ \_/ /_/ | |  |   |  \/ /_/  >
#   |____|   |__|  (____  /\____ | |__|___|  /\___  /
#                       \/      \/         \//_____/
async def generate_badge_trade_images(
  badges: list[dict],
  header_text="",
  footer_text=""
) -> discord.File:
  """
  Generates a trade image showcasing up to 6 badge slots in a horizontal strip format.
  This does not paginate (trades never exceed 6 badges)

  Args:
    badges: List of enriched badge instance dicts.
    user: The Discord user this image is for.
    header_text: Text displayed in the trade image header.
    footer_text: Text displayed in the trade image footer.

  Returns:
    A discord.File containing the image or animation.
  """
  fonts = load_fonts(label_size=100)

  # 1. Load and copy the trade background once
  bg_path = Path("./images/trades/assets/trade_bg.jpg")
  base_bg = Image.open(bg_path).convert("RGBA")

  # 2. Pre-render title + footer ONTO the base_bg once
  trade_canvas = base_bg.copy()
  draw = ImageDraw.Draw(trade_canvas)

  # Title at the top
  await draw_dynamic_text(
    canvas=trade_canvas,
    draw=draw,
    position=(base_bg.width // 2, 40),
    text=header_text,
    max_width=base_bg.width - 40,
    font_obj=fonts.title,
    starting_size=100,
    min_size=38,
    fill=(255, 255, 255),
    centered=True
  )

  # Footer at the bottom
  w = fonts.footer.getlength(footer_text)
  draw.text(((base_bg.width - w) // 2, base_bg.height - 110), footer_text, font=fonts.footer, fill=(255, 255, 255))

  # Early return with empty image if no badges were passed in
  if not badges:
    center_text = "None, Zilch, Zero"
    text_width = fonts.label.getlength(center_text)
    text_x = (base_bg.width - text_width) // 2
    text_y = base_bg.height // 2 - fonts.label.size // 2
    draw.text((text_x, text_y), center_text, font=fonts.label, fill=(255, 255, 255))

    buf = io.BytesIO()
    trade_canvas.save(buf, format="PNG")
    buf.seek(0)
    return discord.File(buf, filename="trade_showcase.png"), 'attachment://trade_showcase.png'

  # 3. Now paste each strip frame centered onto a copy of that base
  # Generate badge strip frames (each frame is a full strip of up to 6 badge slots)
  strip_frames = await compose_badge_strip(badge_list=badges, theme='gold', disable_overlays=True)

  final_frames = []
  for strip in strip_frames:
    frame = trade_canvas.copy()
    x = (frame.width - strip.width) // 2
    y = (frame.height - strip.height) // 2
    frame.paste(strip, (x, y), strip)
    final_frames.append(frame)

  if len(final_frames) == 1:
    buf = io.BytesIO()
    final_frames[0].save(buf, format="PNG")
    buf.seek(0)
    return discord.File(buf, filename="trade_showcase.png"), 'attachment://trade_showcase.png'
  else:
    buf = await encode_webp(final_frames)
    return discord.File(buf, filename="trade_showcase.webp"), 'attachment://trade_showcase.webp'


# __________              .__  .__               __
# \______   \ ____ ______ |  | |__| ____ _____ _/  |_  ___________
#  |       _// __ \\____ \|  | |  |/ ___\\__  \\   __\/  _ \_  __ \
#  |    |   \  ___/|  |_> >  |_|  \  \___ / __ \|  | (  <_> )  | \/
#  |____|_  /\___  >   __/|____/__|\___  >____  /__|  \____/|__|
#         \/     \/|__|                \/     \/
async def generate_crystal_replicator_confirmation_frames(crystal, replicator_type='standard'):
  # Purposeful 3 second delay to build suspense (cached replicator webps return very quickly once generated)...
  await asyncio.sleep(3)

  replicator_confirmation_filename = f"{replicator_type}-crystal_materialization_{crystal['crystal_name']}.webp"

  cached_path = get_cached_crystal_replicator_animation_path(crystal['crystal_name'], replicator_type)
  if cached_path:
    return discord.File(cached_path, filename=replicator_confirmation_filename), replicator_confirmation_filename

  def _sync_build_replicator():
    fps = 12
    duration_seconds = 5
    num_frames = fps * duration_seconds
    start_fade_frame = int(0.5 * fps)
    end_hold_duration = int(1.0 * fps)
    fade_duration = num_frames - start_fade_frame - end_hold_duration
    effect_start_frame = start_fade_frame + 6
    fade_out_frames = 6

    baseline_width, baseline_height = 256, 256
    cropped_align_x = 40
    cropped_align_y_bottom = 90 - 50 + 25 + 10 + baseline_height

    crystal_templates_dir = "./images/templates/crystals"
    base_bg = Image.open(f"{crystal_templates_dir}/{replicator_type}-replicator.png").convert("RGBA")
    icon = Image.open(f"{crystal_templates_dir}/icons/{crystal['icon']}").convert("RGBA")

    bbox = icon.getbbox()
    cropped = icon.crop(bbox)

    x = base_bg.width // 2 - baseline_width // 2 + cropped_align_x + (baseline_width - cropped.width) // 2
    y = cropped_align_y_bottom - cropped.height
    crystal_pos = (x, y)

    effect_dir = f"{crystal_templates_dir}/replicator_effect/"
    effect_filenames = sorted(os.listdir(effect_dir))
    shifted_effect_position = (base_bg.width // 2 - 300 // 2 + 50, 100)
    effect_total_frames = len(effect_filenames)

    frames = []
    for i in range(num_frames):
      frame = base_bg.copy()

      # Crystal fade-in
      if i >= start_fade_frame:
        fade_progress = min(1.0, (i - start_fade_frame) / fade_duration)
        crystal_temp = cropped.copy()
        alpha_mask = crystal_temp.split()[3].point(lambda p: int(p * fade_progress))
        crystal_temp.putalpha(alpha_mask)

        overlay = Image.new("RGBA", frame.size)
        overlay.paste(crystal_temp, crystal_pos, crystal_temp)
        frame = Image.alpha_composite(frame, overlay)

      # Materialization Effect
      effect_index = i - effect_start_frame
      if 0 <= effect_index < effect_total_frames:
        effect_path = os.path.join(effect_dir, effect_filenames[effect_index])
        effect = Image.open(effect_path).convert("RGBA")

        if effect_index >= effect_total_frames - fade_out_frames:
          frame_pos = effect_index - (effect_total_frames - fade_out_frames)
          linear_alpha = 1.0 - (frame_pos / (fade_out_frames - 1))
          faded_effect = effect.copy()
          alpha = faded_effect.split()[3].point(lambda p: int(p * linear_alpha))
          faded_effect.putalpha(alpha)
          effect = faded_effect

        overlay = Image.new("RGBA", frame.size)
        overlay.paste(effect, shifted_effect_position, effect)
        frame = Image.alpha_composite(frame, overlay)

      frames.append(frame)

    # Final crystal-only hold
    for _ in range(fps):
      frame = base_bg.copy()
      crystal_temp = cropped.copy()
      crystal_temp.putalpha(crystal_temp.split()[3])
      overlay = Image.new("RGBA", frame.size)
      overlay.paste(crystal_temp, crystal_pos, crystal_temp)
      frame = Image.alpha_composite(frame, overlay)
      frames.append(frame)

    return frames

  # Off-load CPU-heavy build
  loop = asyncio.get_running_loop()
  frames = await loop.run_in_executor(None, _sync_build_replicator)
  # Encode with async helper
  webp_buf = await encode_webp(frames)
  # Cache the result
  await save_cached_crystal_replicator_animation(webp_buf, crystal['crystal_name'], replicator_type)
  # Return Discord file and filename
  return discord.File(webp_buf, filename=replicator_confirmation_filename), replicator_confirmation_filename


# _____________________   _____      _____________________________________.___   _____  .____    ._____________  ________________.___________    _______
# \______   \_   _____/  /     \    /  _  \__    ___/\_   _____/\______   \   | /  _  \ |    |   |   \____    / /  _  \__    ___/|   \_____  \   \      \
#  |       _/|    __)_  /  \ /  \  /  /_\  \|    |    |    __)_  |       _/   |/  /_\  \|    |   |   | /     / /  /_\  \|    |   |   |/   |   \  /   |   \
#  |    |   \|        \/    Y    \/    |    \    |    |        \ |    |   \   /    |    \    |___|   |/     /_/    |    \    |   |   /    |    \/    |    \
#  |____|_  /_______  /\____|__  /\____|__  /____|   /_______  / |____|_  /___\____|__  /_______ \___/_______ \____|__  /____|   |___\_______  /\____|__  /
#         \/        \/         \/         \/                 \/         \/            \/        \/           \/       \/                     \/         \/
_REMATERIALIZATION_LOCK = threading.Lock()
_REMATERIALIZATION_CACHE = {
  'bg': None,
  'bg_size': None,
  'mask_l': None,
  'mask_l_resized': None,
  'mask_l_resized_key': None,
  'effect_frames': None,
  'scaled_fx': {},
  'effect_key': None
}

def _get_rematerializer_canvas_size(bg_path: str) -> tuple[int, int]:
  with _REMATERIALIZATION_LOCK:
    cached = _REMATERIALIZATION_CACHE.get('bg_size')
    if cached is not None:
      return cached

  with Image.open(bg_path) as bg:
    size = bg.size

  with _REMATERIALIZATION_LOCK:
    _REMATERIALIZATION_CACHE['bg_size'] = size

  return size

async def get_rematerialization_animation(
  *,
  session_id: int,
  items: list[dict],
  created_crystal: dict
) -> io.BytesIO | None:
  icon_name = created_crystal.get('icon')
  if not icon_name:
    return None

  result_path = f'./images/templates/crystals/icons/{icon_name}'
  if not os.path.exists(result_path):
    return None

  bg_path = './images/templates/rematerialize/rematerializer.png'
  canvas_size = _get_rematerializer_canvas_size(bg_path)

  seed = abs(hash(str(session_id))) % (2**31)

  loop = asyncio.get_running_loop()
  pile_buf = await loop.run_in_executor(
    THREAD_POOL,
    lambda: build_rematerialization_pile(
      items=items,
      canvas_size=canvas_size,
      seed=seed
    )
  )

  pile_bytes = pile_buf.getvalue()

  anim_buf = await build_rematerialization_animation(
    pile_bytes=pile_bytes,
    result_crystal_path=result_path
  )

  anim_buf.seek(0)
  return anim_buf

async def get_bulk_replication_animation(crystals: list[dict]) -> io.BytesIO:
  """Materialize a pile on the Rematerializer pad without a dematerialization phase."""
  if not 2 <= len(crystals) <= 10:
    raise ValueError("Bulk replication requires between 2 and 10 crystals.")

  bg_path = './images/templates/rematerialize/rematerializer.png'
  canvas_size = _get_rematerializer_canvas_size(bg_path)
  for crystal in crystals:
    icon_path = f"./images/templates/crystals/icons/{crystal['icon']}"
    if not os.path.isfile(icon_path):
      raise FileNotFoundError(icon_path)

  loop = asyncio.get_running_loop()
  pile_buf = await loop.run_in_executor(
    THREAD_POOL,
    lambda: build_rematerialization_pile(items=crystals, canvas_size=canvas_size)
  )
  return await build_rematerialization_animation(
    pile_bytes=pile_buf.getvalue(),
    materialize_pile=True,
    result_cy_offset=0,
    fx_mat_w=440,
    fx_mat_h=320
  )


def _frames_are_opaque(frames: list[Image.Image]) -> bool:
  for im in frames:
    if im.mode != 'RGBA':
      return False
    a = im.getchannel('A')
    lo, hi = a.getextrema()
    if lo != 255 or hi != 255:
      return False
  return True


def _pil_trim_alpha(img: Image.Image, *, threshold: int = 8) -> Image.Image:
  if img.mode != 'RGBA':
    img = img.convert('RGBA')

  a = img.getchannel('A')
  if threshold > 0:
    a2 = a.point(lambda v: 255 if v > threshold else 0)
  else:
    a2 = a

  bbox = a2.getbbox()
  if not bbox:
    return img

  try:
    import numpy as np

    arr = np.array(a, dtype=np.uint8)
    if threshold > 0:
      mask = (arr > threshold).astype(np.uint8) * 255
    else:
      mask = (arr > 0).astype(np.uint8) * 255

    num, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if num <= 1:
      return img.crop(bbox)

    areas = stats[1:, cv2.CC_STAT_AREA]
    if areas.size <= 0:
      return img.crop(bbox)

    keep_label = int(1 + int(np.argmax(areas)))
    keep = (labels == keep_label).astype(np.uint8) * 255

    ys, xs = np.where(keep > 0)
    if xs.size <= 0 or ys.size <= 0:
      return img.crop(bbox)

    x0 = int(xs.min())
    x1 = int(xs.max()) + 1
    y0 = int(ys.min())
    y1 = int(ys.max()) + 1
    return img.crop((x0, y0, x1, y1))

  except Exception:
    return img.crop(bbox)


def _pil_rotate_rgba(img: Image.Image, degrees: float, *, expand: bool = True) -> Image.Image:
  if img.mode != 'RGBA':
    img = img.convert('RGBA')
  return img.rotate(degrees, resample=Image.Resampling.BICUBIC, expand=expand)


def _shift_rgba(im: Image.Image, dx: int, dy: int, *, out_size: tuple[int, int]) -> Image.Image:
  w, h = out_size
  out = Image.new('RGBA', (w, h), (0, 0, 0, 0))
  out.alpha_composite(im, (int(dx), int(dy)))
  return out


def _pil_scale_xy(img: Image.Image, sx: float, sy: float) -> Image.Image:
  if img.mode != 'RGBA':
    img = img.convert('RGBA')

  w, h = img.size
  nw = max(1, int(round(w * sx)))
  nh = max(1, int(round(h * sy)))
  if (nw, nh) == (w, h):
    return img
  return img.resize((nw, nh), resample=Image.Resampling.LANCZOS)


def _pil_composite_center(dst: Image.Image, src: Image.Image, cx: int, cy: int) -> None:
  if src.mode != 'RGBA':
    src = src.convert('RGBA')
  x = int(round(cx - (src.size[0] / 2)))
  y = int(round(cy - (src.size[1] / 2)))
  dst.alpha_composite(src, (x, y))


def _fit_xy(im: Image.Image, target_w: int, target_h: int) -> Image.Image:
  if im.mode != 'RGBA':
    im = im.convert('RGBA')
  target_w = max(1, int(target_w))
  target_h = max(1, int(target_h))
  if im.size == (target_w, target_h):
    return im
  return im.resize((target_w, target_h), resample=Image.Resampling.LANCZOS)


def _composite_center_with_anchor(
  dst: Image.Image,
  src: Image.Image,
  *,
  cx: int,
  cy: int,
  anchor_y: float = 1.0,
  ox: int = 0,
  oy: int = 0
) -> None:
  if src.mode != 'RGBA':
    src = src.convert('RGBA')

  x = int(round(cx - (src.width / 2))) + int(ox)
  y = int(round(cy - (src.height * anchor_y))) + int(oy)
  dst.alpha_composite(src, (x, y))


def _place_fx_frame(
  fx: Image.Image,
  *,
  out_size: tuple[int, int],
  center_x: int,
  anchor_y_px: int,
  target_w: int,
  target_h: int,
  anchor_y: float = 1.0,
  offset_x: int = 0,
  offset_y: int = 0
) -> Image.Image:
  w, h = out_size

  if fx.mode != 'RGBA':
    fx = fx.convert('RGBA')

  fx2 = _fit_xy(fx, target_w, target_h)

  layer = Image.new('RGBA', (w, h), (0, 0, 0, 0))
  _composite_center_with_anchor(
    layer,
    fx2,
    cx=center_x,
    cy=anchor_y_px,
    anchor_y=anchor_y,
    ox=offset_x,
    oy=offset_y
  )
  return layer


def _alpha_mul(im: Image.Image, a: float) -> Image.Image:
  if a >= 0.999:
    return im
  if a <= 0.001:
    out = im.copy()
    out.putalpha(0)
    return out

  out = im.copy()
  la = out.getchannel('A')
  la = la.point(lambda v: int(v * a))
  out.putalpha(la)
  return out


def _apply_mask_luma(layer: Image.Image, mask_l: Image.Image) -> Image.Image:
  if layer.mode != 'RGBA':
    layer = layer.convert('RGBA')
  if mask_l.mode != 'L':
    mask_l = mask_l.convert('L')

  out = layer.copy()
  la = out.getchannel('A')
  out.putalpha(ImageChops.multiply(la, mask_l))
  return out


def build_rematerialization_pile(
  *,
  items: list[dict],
  canvas_size: tuple[int, int],
  icons_dir: str = './images/templates/crystals/icons',
  seed: int | None = None,
  pile_cx: int = 356,
  pile_cy: int = 300,
  pile_canvas: tuple[int, int] = (560, 340),
  pile_tilt: float = -12.0,
  pile_tighten: float = 0.30,
  pile_center_nx: float = 0.52,
  pile_center_ny: float = 0.66,
  icon_px: int = 92
) -> io.BytesIO:
  def _load_rgba(path: str) -> Image.Image:
    with Image.open(path) as im:
      if im.mode != 'RGBA':
        im = im.convert('RGBA')
      return im.copy()

  def _safe_open_icon(icon_name: str) -> Image.Image | None:
    if not icon_name:
      return None
    path = f'{icons_dir}/{icon_name}'
    if not os.path.exists(path):
      return None
    try:
      return _load_rgba(path)
    except Exception:
      return None

  def _pil_trim_alpha(img: Image.Image, *, threshold: int = 8) -> Image.Image:
    if img.mode != 'RGBA':
      img = img.convert('RGBA')

    a = img.getchannel('A')
    if threshold > 0:
      a = a.point(lambda v: 255 if v > threshold else 0)

    bbox = a.getbbox()
    if not bbox:
      return img
    return img.crop(bbox)

  def _pil_scale_to_max(img: Image.Image, max_px: int) -> Image.Image:
    if img.mode != 'RGBA':
      img = img.convert('RGBA')
    w, h = img.size
    m = max(w, h)
    if m <= 0:
      return img
    s = float(max_px) / float(m)
    nw = max(1, int(round(w * s)))
    nh = max(1, int(round(h * s)))
    if (nw, nh) == (w, h):
      return img
    return img.resize((nw, nh), resample=Image.Resampling.LANCZOS)

  def _pil_scale_xy(img: Image.Image, sx: float, sy: float) -> Image.Image:
    if img.mode != 'RGBA':
      img = img.convert('RGBA')
    w, h = img.size
    nw = max(1, int(round(w * sx)))
    nh = max(1, int(round(h * sy)))
    if (nw, nh) == (w, h):
      return img
    return img.resize((nw, nh), resample=Image.Resampling.LANCZOS)

  def _pil_rotate_rgba(img: Image.Image, degrees: float, *, expand: bool = True) -> Image.Image:
    if img.mode != 'RGBA':
      img = img.convert('RGBA')
    return img.rotate(degrees, resample=Image.Resampling.BICUBIC, expand=expand)

  def _pil_composite_center(dst: Image.Image, src: Image.Image, cx: int, cy: int) -> None:
    if src.mode != 'RGBA':
      src = src.convert('RGBA')
    x = int(round(cx - (src.size[0] / 2)))
    y = int(round(cy - (src.size[1] / 2)))
    dst.alpha_composite(src, (x, y))

  def _build_pile_layer(
    *,
    icon_images: list[Image.Image],
    out_size: tuple[int, int],
    seed: int | None,
    icon_px: int,
    pile_tilt: float
  ) -> Image.Image:
    rng = random.Random(seed)
    cw, ch = out_size

    src_icons: list[Image.Image] = []
    for im in icon_images:
      if im.mode != 'RGBA':
        im = im.convert('RGBA')
      im = _pil_trim_alpha(im, threshold=8)
      if im.size[0] > 1 and im.size[1] > 1:
        src_icons.append(im)

    if not src_icons:
      return Image.new('RGBA', (cw, ch), (0, 0, 0, 0))

    rng.shuffle(src_icons)

    n = len(src_icons)

    target_px = int(max(64, min(118, int(icon_px))))
    icons: list[Image.Image] = []
    for im in src_icons:
      icons.append(_pil_scale_to_max(im, target_px))

    # Six hand-tuned templates: 10 slots each.
    # Slots are normalized in the pre-tilt pile canvas space.
    # Each slot: (nx, ny, rot_deg, scale_mul)
    templates: list[list[tuple[float, float, float, float]]] = [
      # Template A (picked: 4)
      [
        (0.20, 0.70, -18.0, 1.05), (0.33, 0.74,  10.0, 0.95), (0.48, 0.77,  -8.0, 1.00), (0.64, 0.76,  14.0, 0.92), (0.79, 0.71,  24.0, 1.06),
        (0.28, 0.58, -10.0, 0.92), (0.43, 0.60,   6.0, 0.90), (0.58, 0.60,  -2.0, 0.92), (0.72, 0.58,  12.0, 0.94), (0.52, 0.46,   4.0, 0.86),
      ],
      # Template B (picked: 10)
      [
        (0.18, 0.73, -22.0, 1.08), (0.34, 0.77,   8.0, 0.96), (0.50, 0.79,  -6.0, 0.98), (0.67, 0.77,  16.0, 0.96), (0.82, 0.73,  26.0, 1.08),
        (0.27, 0.61, -12.0, 0.92), (0.44, 0.63,   5.0, 0.90), (0.58, 0.63,  -3.0, 0.92), (0.74, 0.61,  13.0, 0.92), (0.55, 0.50,   2.0, 0.86),
      ],
      # Template C (picked: 11)
      [
        (0.22, 0.72, -14.0, 1.02), (0.38, 0.76,   6.0, 0.96), (0.52, 0.78,  -8.0, 1.00), (0.66, 0.76,  14.0, 0.96), (0.80, 0.70,  22.0, 1.04),
        (0.30, 0.60, -10.0, 0.92), (0.45, 0.61,   4.0, 0.90), (0.60, 0.61,  -4.0, 0.92), (0.72, 0.58,  12.0, 0.90), (0.52, 0.49,   0.0, 0.86),
      ],
      # Template D (picked: 12)
      [
        (0.19, 0.71, -20.0, 1.06), (0.35, 0.76,   9.0, 0.96), (0.51, 0.78,  -7.0, 0.98), (0.67, 0.76,  15.0, 0.96), (0.83, 0.70,  28.0, 1.06),
        (0.26, 0.59, -12.0, 0.92), (0.42, 0.61,   5.0, 0.90), (0.59, 0.61,  -2.0, 0.92), (0.74, 0.59,  12.0, 0.92), (0.54, 0.48,   2.0, 0.86),
      ],
      # Template E (picked: 21)
      [
        (0.21, 0.73, -16.0, 1.06), (0.36, 0.77,   7.0, 0.96), (0.50, 0.80,  -6.0, 1.00), (0.65, 0.77,  13.0, 0.96), (0.79, 0.72,  21.0, 1.06),
        (0.28, 0.61, -10.0, 0.92), (0.44, 0.63,   4.0, 0.90), (0.58, 0.63,  -3.0, 0.92), (0.71, 0.60,  11.0, 0.92), (0.52, 0.50,   1.0, 0.86),
      ],
      # Template F (picked: 28)
      [
        (0.20, 0.74, -18.0, 1.08), (0.36, 0.78,   9.0, 0.96), (0.52, 0.80,  -5.0, 0.98), (0.68, 0.78,  15.0, 0.96), (0.82, 0.74,  25.0, 1.08),
        (0.27, 0.62, -12.0, 0.92), (0.43, 0.64,   5.0, 0.90), (0.59, 0.64,  -2.0, 0.92), (0.74, 0.62,  12.0, 0.92), (0.54, 0.52,   2.0, 0.86),
      ],
    ]

    slots = templates[rng.randrange(0, len(templates))]
    # Guarantee deterministic selection for a given seed by consuming one RNG draw per pile.
    # If seed is None, it is still randomized like before.
    used_slots = list(slots)

    # If we ever get more than 10 icons, reuse slots with small jitter.
    extra_jitter = int(round(min(cw, ch) * 0.015))

    placements: list[tuple[int, int, float, float, Image.Image]] = []
    for i, im in enumerate(icons):
      if i < len(used_slots):
        nx, ny, rot, sm = used_slots[i]
        jx = 0
        jy = 0
      else:
        nx, ny, rot, sm = used_slots[i % len(used_slots)]
        jx = rng.randint(-extra_jitter, extra_jitter)
        jy = rng.randint(-extra_jitter, extra_jitter)

      # Tighten template spacing by pulling points toward a center.
      t = max(0.0, min(0.35, float(pile_tighten)))
      cxn = float(pile_center_nx)
      cyn = float(pile_center_ny)

      nx = cxn + ((nx - cxn) * (1.0 - t))
      ny = cyn + ((ny - cyn) * (1.0 - t))

      px = int(round(nx * cw)) + jx
      py = int(round(ny * ch)) + jy

      # Keep everything inside the canvas pre-tilt to avoid edge clipping.
      px = max(int(target_px * 0.55), min(cw - int(target_px * 0.55), px))
      py = max(int(target_px * 0.55), min(ch - int(target_px * 0.55), py))

      icon2 = im
      if abs(sm - 1.0) > 0.001:
        icon2 = _pil_scale_xy(icon2, float(sm), float(sm))
      if abs(rot) > 0.001:
        icon2 = _pil_rotate_rgba(icon2, float(rot), expand=True)

      icon2 = _pil_trim_alpha(icon2, threshold=8)
      placements.append((px, py, rot, sm, icon2))

    # Depth ordering by y so "front" pieces cover "back" pieces.
    placements.sort(key=lambda p: p[1])

    base = Image.new('RGBA', (cw, ch), (0, 0, 0, 0))
    for px, py, _rot, _sm, icon2 in placements:
      _pil_composite_center(base, icon2, int(px), int(py))

    # Apply pile tilt without clipping by rotating on a padded surface, then re-centering.
    if abs(float(pile_tilt)) > 0.001:
      pad = int(round(max(cw, ch) * 0.28))
      tmp = Image.new('RGBA', (cw + (pad * 2), ch + (pad * 2)), (0, 0, 0, 0))
      tmp.alpha_composite(base, (pad, pad))
      tmp = _pil_rotate_rgba(tmp, float(pile_tilt), expand=True)
      tmp = _pil_trim_alpha(tmp, threshold=8)

      out = Image.new('RGBA', (cw, ch), (0, 0, 0, 0))
      _pil_composite_center(out, tmp, cw // 2, ch // 2)
      return out

    return base

  w, h = canvas_size
  full = Image.new('RGBA', (w, h), (0, 0, 0, 0))

  icon_images: list[Image.Image] = []
  for it in items:
    im = _safe_open_icon(it.get('icon'))
    if im is not None:
      icon_images.append(im)

  if not icon_images:
    out = io.BytesIO()
    full.save(out, format='PNG')
    out.seek(0)
    return out

  # Move the pile up a touch to better sit on the tray.
  pile_cy_eff = int(pile_cy) - 5

  pile = _build_pile_layer(
    icon_images=icon_images,
    out_size=pile_canvas,
    seed=seed,
    icon_px=int(icon_px),
    pile_tilt=float(pile_tilt)
  )
  pile = _pil_trim_alpha(pile, threshold=8)

  _pil_composite_center(full, pile, int(pile_cx), int(pile_cy_eff))

  out = io.BytesIO()
  full.save(out, format='PNG')
  out.seek(0)
  return out


async def build_rematerialization_animation(
  *,
  pile_bytes: io.BytesIO | bytes,
  result_crystal_path: str | None = None,
  materialize_pile: bool = False,
  hold_start_frames: int = 10,
  hold_mid_frames: int = 8,
  hold_end_frames: int = 24,
  fade_in_start_frame: int = 5,
  fade_in_done_frames_from_end: int = 10,
  fade_out_start_frame: int = 5,
  fade_out_done_frames_from_end: int = 10,
  result_cy_offset: int = 10,
  pile_cx: int = 356,
  pile_cy: int = 300,
  pile_tilt: float = -12.0,
  fx_floor_y: int = 345 + 60,
  fx_anchor_y: float = 1.0,
  fx_demat_w: int = 440,
  fx_demat_h: int = 320,
  fx_demat_ox: int = 0,
  fx_demat_oy: int = -20,
  fx_mat_w: int | None = None,
  fx_mat_h: int | None = None,
  fx_mat_ox: int = 0,
  fx_mat_oy: int = -20,
  icon_px: int = 92
) -> io.BytesIO:
  def _build_rematerialization_success_frames() -> list[Image.Image]:
    def _load_rgba(path: str) -> Image.Image:
      with Image.open(path) as im:
        if im.mode != 'RGBA':
          im = im.convert('RGBA')
        return im.copy()

    def _load_rgba_from_bytes(buf: io.BytesIO | bytes) -> Image.Image:
      if isinstance(buf, (bytes, bytearray)):
        buf = io.BytesIO(buf)
      try:
        buf.seek(0)
      except Exception:
        pass
      with Image.open(buf) as im:
        if im.mode != 'RGBA':
          im = im.convert('RGBA')
        return im.copy()

    def _list_frame_paths(frames_dir: str) -> list[str]:
      files = []
      for name in os.listdir(frames_dir):
        lower = name.lower()
        if lower.endswith('.png') or lower.endswith('.webp'):
          files.append(os.path.join(frames_dir, name))

      def _key(p: str):
        base = os.path.basename(p)
        digits = ''.join([c if c.isdigit() else ' ' for c in base]).split()
        return (int(digits[-1]) if digits else 0, base)

      return sorted(files, key=_key)

    def _get_rematerialization_assets(*, bg_path: str, effect_frames_dir: str, mask_path: str):
      key = f'{bg_path}|{effect_frames_dir}|{mask_path}'
      with _REMATERIALIZATION_LOCK:
        if _REMATERIALIZATION_CACHE['effect_key'] != key:
          _REMATERIALIZATION_CACHE['bg'] = None
          _REMATERIALIZATION_CACHE['mask_l'] = None
          _REMATERIALIZATION_CACHE['mask_l_resized'] = None
          _REMATERIALIZATION_CACHE['mask_l_resized_key'] = None
          _REMATERIALIZATION_CACHE['effect_frames'] = None
          _REMATERIALIZATION_CACHE['scaled_fx'] = {}
          _REMATERIALIZATION_CACHE['effect_key'] = key

        if _REMATERIALIZATION_CACHE['bg'] is None:
          _REMATERIALIZATION_CACHE['bg'] = _load_rgba(bg_path)

        if _REMATERIALIZATION_CACHE['mask_l'] is None:
          with Image.open(mask_path) as im:
            _REMATERIALIZATION_CACHE['mask_l'] = im.convert('L')

        if _REMATERIALIZATION_CACHE['effect_frames'] is None:
          frame_paths = _list_frame_paths(effect_frames_dir)
          if not frame_paths:
            raise ValueError(f'No effect frames found in: {effect_frames_dir}')
          _REMATERIALIZATION_CACHE['effect_frames'] = [_load_rgba(p) for p in frame_paths]

      return (
        _REMATERIALIZATION_CACHE['bg'],
        _REMATERIALIZATION_CACHE['mask_l'],
        _REMATERIALIZATION_CACHE['effect_frames']
      )

    bg_path = './images/templates/rematerialize/rematerializer.png'
    effect_frames_dir = './images/templates/rematerialize/effect'
    mask_path = './images/templates/rematerialize/mask.png'

    bg, mask_l, effect_frames = _get_rematerialization_assets(
      bg_path=bg_path,
      effect_frames_dir=effect_frames_dir,
      mask_path=mask_path
    )

    w, h = bg.size

    mask_key = (w, h)
    with _REMATERIALIZATION_LOCK:
      if _REMATERIALIZATION_CACHE['mask_l_resized_key'] != mask_key:
        _REMATERIALIZATION_CACHE['mask_l_resized'] = None
        _REMATERIALIZATION_CACHE['mask_l_resized_key'] = mask_key

      if _REMATERIALIZATION_CACHE['mask_l_resized'] is None:
        if mask_l.size != (w, h):
          _REMATERIALIZATION_CACHE['mask_l_resized'] = mask_l.resize((w, h), resample=Image.Resampling.LANCZOS)
        else:
          _REMATERIALIZATION_CACHE['mask_l_resized'] = mask_l

      mask_l = _REMATERIALIZATION_CACHE['mask_l_resized']

    keep_soft_l = mask_l
    keep_hard_l = mask_l.point(lambda v: 255 if v > 8 else 0)

    keep_bbox = keep_hard_l.getbbox()
    if keep_bbox:
      mx0, my0, mx1, my1 = keep_bbox
    else:
      mx0, my0, mx1, my1 = (0, 0, w, h)

    win_w = max(1, mx1 - mx0)
    win_h = max(1, my1 - my0)
    win_pad = int(min(win_w, win_h) * 0.06)

    result_cx = int(pile_cx)
    result_cy = int(pile_cy) + int(result_cy_offset)

    pile_full = _load_rgba_from_bytes(pile_bytes)
    if pile_full.size != (w, h):
      pile_full = pile_full.resize((w, h), resample=Image.Resampling.LANCZOS)

    if materialize_pile:
      result_frame = pile_full
    else:
      if result_crystal_path is None:
        raise ValueError('A result crystal is required for rematerialization.')
      pile_trim = _pil_trim_alpha(pile_full)

      result_icon = _load_rgba(result_crystal_path)
      result_icon = _pil_trim_alpha(result_icon)

      eff_icon_px = int(icon_px)
      if pile_trim.size[0] > 0 and pile_trim.size[1] > 0:
        pile_ref = max(pile_trim.size)
        eff_icon_px = int(round(max(eff_icon_px, min(140, pile_ref * 0.28))))

      rm = max(result_icon.size)
      if rm > 0:
        s = eff_icon_px / float(rm)
        result_icon = _pil_scale_xy(result_icon, s, s)

      result_icon = _pil_rotate_rgba(result_icon, float(pile_tilt))

      result_frame = Image.new('RGBA', (w, h), (0, 0, 0, 0))
      _pil_composite_center(result_frame, result_icon, result_cx, result_cy)

    max_fx_w = max(1, win_w - (win_pad * 2))
    max_fx_h = max(1, win_h - (win_pad * 2))

    fx_demat_w_eff = int(min(max_fx_w, max(1, fx_demat_w)))
    fx_demat_h_eff = int(min(max_fx_h, max(1, fx_demat_h)))

    if fx_mat_w is None:
      fx_mat_w_eff = int(min(max_fx_w, max(220, int(_pil_trim_alpha(result_frame).width * 1.25))))
    else:
      fx_mat_w_eff = int(min(max_fx_w, max(1, fx_mat_w)))

    if fx_mat_h is None:
      fx_mat_h_eff = int(min(max_fx_h, max(200, fx_demat_h_eff)))
    else:
      fx_mat_h_eff = int(min(max_fx_h, max(1, fx_mat_h)))

    def _get_scaled_fx(tw: int, th: int) -> list[Image.Image]:
      key2 = (int(tw), int(th))
      with _REMATERIALIZATION_LOCK:
        cached = _REMATERIALIZATION_CACHE['scaled_fx'].get(key2)
        if cached is not None:
          return cached

      out = []
      for fx in effect_frames:
        fx2 = fx
        if fx2.mode != 'RGBA':
          fx2 = fx2.convert('RGBA')
        if fx2.size != (tw, th):
          fx2 = fx2.resize((tw, th), resample=Image.Resampling.LANCZOS)
        out.append(fx2)

      with _REMATERIALIZATION_LOCK:
        _REMATERIALIZATION_CACHE['scaled_fx'][key2] = out

      return out

    mat_fx = _get_scaled_fx(fx_mat_w_eff, fx_mat_h_eff)

    n = len(effect_frames)
    if n < 2:
      raise ValueError('Need at least 2 effect frames.')

    def _fade_out_alpha(i: int) -> float:
      start = max(0, fade_out_start_frame)
      done = max(0, n - fade_out_done_frames_from_end)
      if i < start:
        return 1.0
      if i >= done:
        return 0.0
      t = (i - start) / max(1, (done - start))
      return max(0.0, min(1.0, 1.0 - t))

    def _fade_in_alpha(i: int) -> float:
      start = max(0, fade_in_start_frame)
      done = max(0, n - fade_in_done_frames_from_end)
      if i < start:
        return 0.0
      if i >= done:
        return 1.0
      t = (i - start) / max(1, (done - start))
      return max(0.0, min(1.0, t))

    def _compose_payload_fx(
      *,
      payload_layer: Image.Image | None,
      fx_src: Image.Image | None,
      fx_center_x: int,
      fx_floor_y_px: int,
      fx_target_w: int,
      fx_target_h: int,
      fx_ox: int,
      fx_oy: int
    ) -> Image.Image:
      layer = Image.new('RGBA', (w, h), (0, 0, 0, 0))

      if payload_layer is not None:
        layer.alpha_composite(payload_layer)

      if fx_src is not None:
        fx_layer = _place_fx_frame(
          fx_src,
          out_size=(w, h),
          center_x=fx_center_x,
          anchor_y_px=fx_floor_y_px,
          target_w=fx_target_w,
          target_h=fx_target_h,
          anchor_y=fx_anchor_y,
          offset_x=fx_ox,
          offset_y=fx_oy
        )
        layer.alpha_composite(fx_layer)

      layer = _apply_mask_luma(layer, keep_soft_l)

      out = bg.copy()
      out.alpha_composite(layer)
      return out

    frames: list[Image.Image] = []

    if materialize_pile:
      for _ in range(max(0, hold_start_frames)):
        frames.append(bg.copy())
    else:
      demat_fx = _get_scaled_fx(fx_demat_w_eff, fx_demat_h_eff)
      start_frame = bg.copy()
      start_frame.alpha_composite(pile_full)
      for _ in range(max(0, hold_start_frames)):
        frames.append(start_frame)

      for i in range(n):
        pile_layer = _alpha_mul(pile_full, _fade_out_alpha(i))
        frames.append(_compose_payload_fx(
          payload_layer=pile_layer,
          fx_src=demat_fx[i],
          fx_center_x=int(pile_cx),
          fx_floor_y_px=int(fx_floor_y),
          fx_target_w=fx_demat_w_eff,
          fx_target_h=fx_demat_h_eff,
          fx_ox=int(fx_demat_ox),
          fx_oy=int(fx_demat_oy)
        ))

      for _ in range(max(0, hold_mid_frames)):
        frames.append(bg.copy())

    for i in range(n):
      crystal_layer = _alpha_mul(result_frame, _fade_in_alpha(i))
      frames.append(_compose_payload_fx(
        payload_layer=crystal_layer,
        fx_src=mat_fx[i],
        fx_center_x=result_cx,
        fx_floor_y_px=int(fx_floor_y),
        fx_target_w=fx_mat_w_eff,
        fx_target_h=fx_mat_h_eff,
        fx_ox=int(fx_mat_ox),
        fx_oy=int(fx_mat_oy)
      ))

    end_frame = bg.copy()
    end_frame.alpha_composite(result_frame)
    for _ in range(max(0, hold_end_frames)):
      frames.append(end_frame)

    return frames

  loop = asyncio.get_running_loop()
  frames = await loop.run_in_executor(THREAD_POOL, _build_rematerialization_success_frames)

  if not frames:
    raise ValueError('No frames returned for rematerialization success animation.')

  if _frames_are_opaque(frames):
    fixed = [im.convert('RGB') if im.mode != 'RGB' else im for im in frames]
  else:
    fixed = [im.convert('RGBA') if im.mode != 'RGBA' else im for im in frames]

  webp_buf = await encode_webp(fixed, fps=30)

  try:
    webp_buf.seek(0)
  except Exception:
    pass

  return webp_buf


# ________                      .__
# \_____  \  __ __   ___________|__| ____   ______
#  /  / \  \|  |  \_/ __ \_  __ \  |/ __ \ /  ___/
# /   \_/.  \  |  /\  ___/|  | \/  \  ___/ \___ \
# \_____\ \_/____/  \___  >__|  |__|\___  >____  >
#        \__>           \/              \/     \/
BADGE_COLOR_COLUMNS = {"collection": "badge_showcase_color", "sets": "badge_sets_color"}


async def db_set_user_badge_page_color_preference(user_id, type, color):
  column = BADGE_COLOR_COLUMNS[type]
  async with AgimusTransactionDB() as db:
    await db.begin()
    # The preferences table has no unique key on the user. Serialize first-time writes per account.
    await db.execute("SELECT discord_id FROM users WHERE discord_id = %s FOR UPDATE", (user_id,))
    await db.fetchone()
    await db.execute("SELECT id FROM user_preferences WHERE user_discord_id = %s LIMIT 1", (user_id,))
    if await db.fetchone():
      await db.execute(f"UPDATE user_preferences SET {column} = %s WHERE user_discord_id = %s", (color, user_id))
    else:
      await db.execute(f"INSERT INTO user_preferences (user_discord_id, {column}) VALUES (%s, %s)", (user_id, color))
    await db.commit()


async def db_get_user_badge_page_color_preference(user_id, type="collection"):
  column = BADGE_COLOR_COLUMNS[type]
  async with AgimusDB(dictionary=True) as query:
    await query.execute(f"SELECT {column} AS color FROM user_preferences WHERE user_discord_id = %s ORDER BY id LIMIT 1", (user_id,))
    row = await query.fetchone()
  return row["color"] if row else {"collection": "orange", "sets": "teal"}[type]
