import discord

from utils.image_utils import (generate_singular_badge_slot, buffer_image_to_discord_file,
                              db_get_user_badge_page_color_preference, get_theme_colors)
from utils.encode_utils import encode_webp
from utils.prestige import PRESTIGE_THEMES


from utils.component_layout import BADGE_ACCENT, BadgeContainer


async def badge_art(user_id, badge, tier):
  if tier:
    color = PRESTIGE_THEMES[tier]["primary"]
  else:
    pref = await db_get_user_badge_page_color_preference(user_id)
    color = get_theme_colors(pref).highlight
  frames = await generate_singular_badge_slot(dict(badge, prestige_level=tier), border_color=color, show_crystal_icon=False)
  if len(frames) > 1:
    return discord.File(await encode_webp(frames), filename="badge.webp")
  return buffer_image_to_discord_file(frames[0], "badge.png")


def report_card(embed, filenames):
  card = BadgeContainer(color=embed.color if embed.color in (discord.Color.red(), discord.Color.orange()) else BADGE_ACCENT)
  card.add_text(f"# {embed.title}")
  card.add_separator()
  if embed.description:
    card.add_text(embed.description)
    if embed.fields:
      card.add_separator()
  for field in embed.fields:
    card.add_text(f"**{field.name}:** {field.value}")
  if filenames:
    card.add_badge_preview(*(discord.MediaGalleryItem(url=f"attachment://{name}") for name in filenames))
  if embed.footer and embed.footer.text:
    card.add_text(embed.footer.text)
  return card
