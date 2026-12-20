import asyncio
import gc
import io
import random

import discord
from PIL import Image, ImageDraw

from common.logs import logger
from queries.badge_info import db_get_badge_info_by_name
from rendering.badges.cache import get_cached_base_badge_canvas
from rendering.badges.layout import _get_canvas_row_dimensions
from rendering.badges.slots import _create_border_overlay
from rendering.canvas import build_display_canvas
from rendering.crystals.crystal_effects import apply_crystal_effect
from rendering.encoding import encode_webp
from rendering.shared import BEEP_BOOPS, normalize_frame_stacks, paginate
from rendering.text import draw_dynamic_text, load_fonts
from rendering.themes import get_theme_colors, get_theme_preference
from services.badges.prestige import PRESTIGE_THEMES, PRESTIGE_TIERS
from utils.thread_utils import threaded_image_open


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
