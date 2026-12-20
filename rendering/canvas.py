import discord
from PIL import Image, ImageDraw

from rendering.text import draw_dynamic_text, load_fonts
from rendering.themes import get_theme_colors
from utils.thread_utils import threaded_image_open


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
