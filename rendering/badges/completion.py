import gc
import os
import random

import discord
from PIL import Image, ImageDraw

from queries.badge_info import db_get_max_badge_count
from queries.badge_instances import db_get_badge_instances_count_for_user
from rendering.badges.layout import _get_canvas_row_dimensions
from rendering.badges.slots import BADGE_PATH
from rendering.canvas import build_display_canvas
from rendering.shared import BEEP_BOOPS, buffer_image_to_discord_file, paginate
from rendering.text import load_fonts
from rendering.themes import get_theme_colors, get_theme_preference
from services.badges.prestige import PRESTIGE_TIERS
from utils.thread_utils import threaded_image_open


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
