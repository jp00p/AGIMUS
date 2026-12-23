"""Rematerialization progress and public results."""
from collections import Counter
from pathlib import Path
import random

import discord

from views.crystals.components import OpenCrystalHub, rarity_label
from views.shared.components import BadgeContainer


PROCESSING_GIFS = [
  'https://i.imgur.com/2QW3nqZ.gif',
  'https://i.imgur.com/ortnrA7.gif',
  'https://i.imgur.com/Z4Gr6vQ.gif'
]

PROCESSING_MESSAGES = [
  'Reconfiguring the molecular resequencer',
  'Overclocking the pattern enhancers beyond recommended tolerances',
  'Uncoiling the transporter coils',
  'Disabling quantum clamps',
  'Shunting residual tachyons',
  'Compensating for Heisenberg uncertainty variables',
  'Stabilizing the annular confinement beam',
  'Depolarizing the crystalline matrix',
  'Forcing a harmonic resonance in the Crystal lattice',
  'Implementing bad ideas',
  'Purging corrupted phase data',
  'Flooding the chamber with inverse chronitons',
  'Splicing multiple Crystal signatures into a single waveform',
  'Temporarily ignoring causality',
  'Rewriting the Crystal blueprint mid-cycle',
  'Synchronizing quantum states across all fragments',
  'Suppressing an unexpected resonance spike',
  'Re-engaging safety protocols that were definitely on a moment ago',
]


def progress():
  panel = BadgeContainer(color=discord.Color.teal())
  panel.add_text("# Rematerialization in Progress")
  panel.add_notices(f"{random.choice(PROCESSING_MESSAGES)}...")
  panel.add_separator()
  panel.add_gallery(discord.MediaGalleryItem(url=random.choice(PROCESSING_GIFS), description="Rematerializing Crystals"))
  return discord.ui.DesignerView(panel, timeout=None, store=False)


def summary(items):
  counts = Counter(item["crystal_name"] for item in items)
  return "\n".join(f"### {items[0]['emoji']} {name} ×{counts[name]}" for name in sorted(counts, key=str.casefold))


def crystal_detail(panel, files, crystal, emoji, rarity, *, count=None):
  name = crystal["crystal_name"]
  quantity = f" ×{count}" if count is not None else ""
  text = f"### {emoji} {name}{quantity} · {rarity_label(rarity)}\n{crystal['description'] or ''}".strip()
  icon = crystal.get("icon")
  path = Path("images/templates/crystals/icons") / icon if icon else None
  if not path or not path.is_file():
    panel.add_text(text)
    return
  filename = f"crystal_{len(files) + 1}.png"
  files.append(discord.File(path, filename=filename))
  thumbnail = discord.ui.Thumbnail(url=f"attachment://{filename}", description=name)
  panel.add_item(discord.ui.Section(discord.ui.TextDisplay(text), accessory=thumbnail))


def announcement(user, items, crystal, animation):
  panel = BadgeContainer(color=discord.Color.green())
  files = []
  source = rarity_label(items[0]["rarity_name"])
  target = rarity_label(crystal["rarity_name"])
  panel.add_text("# CRYSTAL REMATERIALIZATION")
  panel.add_text(f"{user.mention} exchanged **{len(items)} {source} Crystals** for **1 {target} Crystal**!")
  if animation:
    files.append(discord.File(animation, filename="rematerialization.webp"))
    panel.add_separator()
    panel.add_gallery(discord.MediaGalleryItem(url="attachment://rematerialization.webp", description="Crystal Rematerialization"))
  panel.add_notices("## Materialized")
  crystal_detail(panel, files, crystal, crystal["emoji"], target)
  panel.add_notices("## Dematerialized")
  panel.add_text(summary(items))
  panel.add_notices("-# Open `/crystals` → **Rematerializer** to exchange your own Crystals!")
  panel.add_row(OpenCrystalHub())
  return discord.ui.DesignerView(panel, timeout=None, store=False), files


def buffer_announcement(user, items, label):
  from views.holodeck.public import OpenHolodeck

  panel = BadgeContainer(color=discord.Color.green())
  source = rarity_label(items[0]["rarity_name"])
  panel.add_text("# CRYSTAL REMATERIALIZATION")
  panel.add_text(f"{user.mention} exchanged **{len(items)} {source} Crystals** for **{label}**!")
  panel.add_notices("## Dematerialized")
  panel.add_text(summary(items))
  panel.add_notices("Spend Pattern Buffers at the Replicator or The Arch.")
  crystals = OpenCrystalHub()
  crystals.label = "Open Crystal Hub"
  panel.add_row(crystals, OpenHolodeck())
  return discord.ui.DesignerView(panel, timeout=None, store=False)
