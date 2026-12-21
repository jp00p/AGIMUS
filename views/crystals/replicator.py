"""Pattern Buffer balance, quantity selection and replication."""
from __future__ import annotations

from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING

import discord

from queries import pattern_buffers
from queries import crystal_instances as crystals
from views.crystals.components import PRIMARY, button, destination, directions
from .common import REPLICATE

if TYPE_CHECKING:
  from views.crystals.hub import CrystalHubView


async def render(view: CrystalHubView, interaction, notice):
  view.heading("Replicator", "replicate")
  count = await pattern_buffers.balance(view.user.id)
  available = await crystals.db_get_user_unattuned_crystal_count(view.user.id)
  attached = await crystals.db_get_user_attuned_badge_count(view.user.id)
  view.panel.add_text(f"**{count:,}** Pattern Buffers available\n**{available:,}** Crystals in inventory · **{attached:,}** Badges with Crystals")
  target = await destination(interaction, REPLICATE)
  if not count or not target:
    if not count:
      view.panel.add_separator()
      view.panel.add_gallery(discord.MediaGalleryItem(
        url="https://i.imgur.com/q6Wls8n.gif", description="No Pattern Buffers"))
    view.panel.add_notices(
      notice,
      "Earn more Pattern Buffers by leveling up or spending Tongo dividends." if not count else "",
      directions(REPLICATE, interaction) if not target else "",
    )
    return
  view.panel.add_notices(notice)
  maximum = min(count, crystals.MAX_REPLICATION_QUANTITY)
  qty = view.screen.quantity
  if qty > maximum:
    view.panel.add_text("Your balance changed. Choose a new quantity.")
    view.screen = replace(view.screen, quantity=1)
    qty = 1
  location = "" if interaction.channel_id == target.id else f" Results post in {target.mention}."
  view.panel.add_text(f"Redeem **{qty}** for **{qty}** random Crystal{'s' if qty != 1 else ''}. "
                      f"**{count - qty:,}** Pattern Buffers will remain.{location}")
  view.panel.add_separator()
  view.panel.add_gallery(discord.MediaGalleryItem(
    url="https://i.imgur.com/bbdDUfo.gif", description="Crystal Replicator"))
  view.select("Choose Quantity", [discord.SelectOption(label=f"{n} Crystal{'s' if n != 1 else ''}",
              value=str(n), default=n == qty) for n in range(1, maximum + 1)], partial(quantity, view))
  view.panel.add_row(button(f"Replicate ({qty})", partial(engage, view, target_id=target.id), PRIMARY))


async def quantity(view: CrystalHubView, interaction, value):
  await view.update(interaction, quantity=int(value))


async def engage(view: CrystalHubView, interaction, *, target_id):
  await interaction.response.defer()
  target = await destination(interaction, REPLICATE)
  if not target or target.id != target_id:
    await view.move(interaction, view.screen, "The posting destination changed. No buffers were spent.")
    return
  cog = interaction.client.get_cog("Crystals")
  result = await cog.replicate(interaction, target, view.screen.quantity)
  if result is None:
    await view.move(interaction, replace(view.screen, quantity=1), "Your balance changed. No buffers were spent.")
    return
  await view.receipt(interaction, "Replication Complete", result, section="replicate")
