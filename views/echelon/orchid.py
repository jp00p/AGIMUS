import discord

from views.shared.components import BadgeContainer
from views.crystals.components import ART, OpenCrystalHub


def orchid_card(username, levels):
  count = len(levels)
  card = BadgeContainer(color=discord.Color(0x41C9BB))
  if count == 1:
    card.add_text("# 🌺 Tuvix Orchid Acquired!")
    card.add_separator()
    card.add_text(f"At Echelon {levels[0]}, a **Tuvix Orchid** bloomed for {username}!")
  else:
    card.add_text("# 🌺 Tuvix Orchids Acquired!")
    card.add_separator()
    card.add_text(f"{username} received **{count} Tuvix Orchids** at Echelons {', '.join(map(str, levels))}!")
  card.add_gallery(discord.MediaGalleryItem(url="attachment://tuvix_orchid.png", description="A blooming Tuvix Orchid"))
  card.add_notices("Use an Orchid to Vix two to four Crystals on a badge, or to Unvix an existing Crystalix.")
  card.add_row(OpenCrystalHub())
  return discord.ui.DesignerView(card, timeout=None, store=False), discord.File(ART / "tuvix_orchid.png")
