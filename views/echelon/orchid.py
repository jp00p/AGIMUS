import discord

from views.shared.components import BadgeContainer
from views.crystals.components import ART, OpenCrystalHub


def orchid_note(username, levels):
  count = len(levels)
  suffix = "s" if count > 1 else ""
  return f"{username} received **{count} Tuvix Orchid{suffix}** at Echelon{suffix} {', '.join(map(str, levels))}!"


def orchid_card(username, levels):
  return orchid_details(orchid_note(username, levels))


def orchid_details(note):
  card = BadgeContainer(color=discord.Color(0x41C9BB))
  card.add_text("# 🌺 Tuvix Orchid Reward")
  card.add_separator()
  card.add_text(note)
  path = ART / "tuvix_orchid.png"
  art = discord.File(path) if path.is_file() else None
  if art:
    card.add_gallery(discord.MediaGalleryItem(url="attachment://tuvix_orchid.png", description="A blooming Tuvix Orchid"))
  card.add_notices("Use an Orchid to Vix two to four Crystals on a badge, or to Unvix an existing Crystalix.")
  card.add_row(OpenCrystalHub())
  return discord.ui.DesignerView(card, timeout=None, store=False), art
