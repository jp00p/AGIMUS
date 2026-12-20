import asyncio
import gc
import io
import math
import random

import discord
from PIL import Image

from common import THREAD_POOL
from queries.badge_info import db_get_max_badge_count
from rendering.badges.layout import (
  _get_badge_slot_dimensions,
  _get_collection_grid_dimensions,
  _get_collection_grid_layout,
)
from rendering.badges.slots import compose_badge_slot, prepare_badges_with_crystal_effects
from rendering.canvas import build_display_canvas
from rendering.encoding import encode_webp
from rendering.shared import BEEP_BOOPS, paginate
from rendering.themes import get_theme_colors, get_theme_preference
from services.badges.prestige import PRESTIGE_TIERS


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
