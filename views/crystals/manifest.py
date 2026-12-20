"""Inventory grouped by rarity with an optional badge preview."""
from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import discord

from queries import crystal_instances as crystals
from views.crystals.components import directions, permitted, rarity_label
from rendering.crystals.manifest import generate_crystal_manifest_images
from .common import ACCESS, MANIFEST_SIZE, normalized

if TYPE_CHECKING:
  from views.crystals.hub import CrystalHubView


#    _____                .__  _____                __
#   /     \ _____    ____ |__|/ ____\____   _______/  |_
#  /  \ /  \\__  \  /    \|  \   __\/ __ \ /  ___/\   __\
# /    Y    \/ __ \|   |  \  ||  | \  ___/ \___ \  |  |
# \____|__  (____  /___|  /__||__|  \___  >____  > |__|
#         \/     \/     \/              \/     \/
def group_inventory(inventory):
  grouped = {}
  for item in inventory:
    types = grouped.setdefault(item["rarity_rank"], {})
    row = types.setdefault(item["crystal_type_id"], dict(item, instance_count=0))
    row["instance_count"] += 1
  return grouped


def rarity_choices(grouped, rank):
  options = []
  for key, types in sorted(grouped.items()):
    name = rarity_label(next(iter(types.values()))["rarity_name"])
    count = f"{len(types)} {'type' if len(types) == 1 else 'types'}"
    options.append(discord.SelectOption(label=f"{name} · {count}", value=str(key), default=rank == key))
  return options


async def render(view: CrystalHubView, interaction, notice):
  screen = view.screen
  view.heading("Crystal Manifest", "manifest", tier=True, notice=notice)
  view.panel.add_text("-# Browse your Crystals by rarity or filter by name. Select a Crystal below the manifest to preview its effect before attaching it.")
  view.panel.add_separator()
  badge = None
  attached = set()
  if screen.badge_id:
    badge = await view.owned_badge()
    if not badge:
      return
    attached = set(await crystals.db_get_attuned_crystal_type_ids(screen.badge_id))

  inventory = await crystals.db_get_user_unattuned_crystals(view.user.id)
  if not inventory:
    view.panel.add_text("Your Crystal inventory is empty. Redeem Pattern Buffers at the Replicator or trade with a crewmate.")
    return
  grouped = group_inventory(inventory)
  rank = screen.rank if screen.rank in grouped else min(grouped)
  if rank != screen.rank:
    view.screen = screen = replace(screen, rank=rank, page=0, query="")
  options = rarity_choices(grouped, rank)
  items = sorted(grouped[rank].values(), key=lambda item: item["crystal_name"].casefold())
  if badge:
    rarity = rarity_label(items[0]["rarity_name"])
    view.panel.add_text(f"Previewing **{rarity}** effects on **{badge['badge_name']}**.")
  items = [c for c in items if normalized(screen.query) in normalized(c["crystal_name"])]
  subset = items[view.page_slice(len(items), MANIFEST_SIZE)]
  if subset:
    first = subset[0]
    images = await generate_crystal_manifest_images(view.user, items, first["rarity_name"], first["emoji"],
      preview_badge=badge, page_number_only=view.screen.page + 1)
    data, filename = images[0]
    view.files.append(discord.File(data, filename=filename))
    gallery = view.panel.add_badge_preview if badge else view.panel.add_gallery
    gallery(discord.MediaGalleryItem(url=f"attachment://{filename}", description=first["rarity_name"]))
  else:
    view.panel.add_text("No matching Crystals. Use `Clear Filter` to see all types in this rarity.")
  view.select("Choose a Rarity", options, view.pick_rank)
  if subset and await permitted(interaction, ACCESS["attach"]):
    available = [c for c in subset if c["crystal_type_id"] not in attached]
    if available:
      label = "Choose a Filtered Crystal" if screen.query else "Choose a Crystal to Preview and Attach"
      view.select(label, [
        discord.SelectOption(label=c["crystal_name"][:100], description=f"{c['instance_count']} available",
                             value=str(c["crystal_type_id"])) for c in available], view.pick_type)
    if len(available) != len(subset):
      view.panel.add_notices("Types already attached to this Badge are excluded from the menu.")
  elif subset:
    view.panel.add_notices(directions(ACCESS["attach"]))
  view.pages(len(items), MANIFEST_SIZE)
