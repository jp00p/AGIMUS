import io
from pathlib import Path

import discord
from PIL import Image, ImageDraw

from rendering.badges.slots import compose_badge_strip
from rendering.encoding import encode_webp
from rendering.text import draw_dynamic_text, load_fonts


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
