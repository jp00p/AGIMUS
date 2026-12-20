"""Badge First and Crystal First selections and their available Lab actions."""
from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

import discord

from queries import badge_instances as badges
from queries import crystal_instances as crystals
from views.crystals import trade_review
from views.crystals.components import PRIMARY, directions, permitted, rarity_label
from .common import ACCESS

if TYPE_CHECKING:
  from views.crystals.hub import CrystalHubView


async def start(view: CrystalHubView, interaction, notice):
  view.heading("Crystal Lab", "collection", notice=notice)
  view.starting_point(partial(start_lab, view))


async def start_lab(view: CrystalHubView, interaction, value):
  await view.move(interaction, view.screen.child(value))


async def badge_first(view: CrystalHubView, interaction, notice):
  screen = view.screen
  view.heading("Crystal Lab · Badge First", "collection", tier=True, notice=notice)
  view.tier_picker()
  rows = await badges.db_get_user_badge_instances(view.user.id, prestige=screen.prestige)
  view.picker("Choose a Badge", [(b["badge_name"], b["badge_instance_id"], "") for b in rows],
              partial(choose_badge, view), "You don't own any Badges in this tier.")


async def choose_badge(view: CrystalHubView, interaction, value):
  await view.move(interaction, view.screen.child("lab_actions", badge_id=value))


async def crystal_first(view: CrystalHubView, interaction, notice):
  screen = view.screen
  view.heading("Crystal Lab · Crystal First", "collection", tier=True, notice=notice)
  if screen.rank is None:
    view.tier_picker()
  catalog = await crystals.db_get_lab_crystals(view.user.id, screen.prestige)
  if not catalog:
    view.panel.add_text("No Crystals in inventory or attached to Badges in this tier.")
    return
  if screen.rank is None:
    ranks = {c["rarity_rank"]: rarity_label(c["rarity_name"]) for c in catalog}
    view.select("Choose a Rarity", [
      discord.SelectOption(label=name, value=str(rank)) for rank, name in sorted(ranks.items())
    ], partial(pick_lab_rank, view))
    return
  items = [c for c in catalog if c["rarity_rank"] == screen.rank]
  if not items:
    view.panel.add_text("No Crystals left in this rarity. Go back to choose another.")
    return
  rarity = rarity_label(items[0]["rarity_name"])
  view.picker(f"Choose a Crystal · {rarity}", [
    (c["crystal_name"], c["crystal_type_id"], f"{c['available']} available · {c['attached']} attached")
    for c in items], partial(choose_crystal, view), "No Crystals in this rarity.", compact=True)


async def pick_lab_rank(view: CrystalHubView, interaction, value):
  await view.move(interaction, view.screen.child("crystal_first", rank=int(value)))


async def choose_crystal(view: CrystalHubView, interaction, value):
  await view.move(interaction, view.screen.child("lab_actions", type_id=value))


async def actions(view: CrystalHubView, interaction, notice):
  if view.screen.badge_id is not None:
    await badge_actions(view, interaction, notice)
  else:
    await crystal_actions(view, interaction, notice)


async def badge_actions(view: CrystalHubView, interaction, notice):
  screen = view.screen
  view.heading("Crystal Lab", notice=notice)
  reasons = {}
  badge = await view.owned_badge()
  if not badge:
    return
  view.current_effect(badge)
  await view.show_badge(badge, f"Current appearance of {badge['badge_name']}")
  attached = set(await crystals.db_get_attuned_crystal_type_ids(screen.badge_id))
  catalog = await crystals.db_get_lab_crystals(view.user.id, screen.prestige)
  available = [c for c in catalog if c["available"]]
  if not any(c["crystal_type_id"] not in attached for c in available):
    reasons["Attach Crystal"] = "No new Crystal types available for this Badge."
  if not attached or not await crystals.db_get_attuned_crystals(screen.badge_id):
    reasons["Harmonize Crystal"] = "This Badge has no individually attached Crystals."
  harmonize = screen.child("effects", badge_id=screen.badge_id)
  attach = screen.child("attach", badge_id=screen.badge_id)
  await action_buttons(view, interaction, harmonize, attach, reasons)


async def crystal_actions(view: CrystalHubView, interaction, notice):
  screen = view.screen
  view.heading("Crystal Lab", tier=True, notice=notice)
  reasons = {}
  crystal = await selected_type(view)
  if not crystal:
    view.panel.add_notices("That Crystal is no longer available in this tier. Go back to choose another.")
    return
  crystal_detail(view, crystal)
  if not crystal["attached"]:
    reasons["Harmonize Crystal"] = "No matching attachments in this tier."
  if not crystal["available"]:
    reasons["Attach Crystal"] = "No copies available in your inventory."
  harmonize = screen.child("harmonize", type_id=screen.type_id)
  attach = screen.child("target", type_id=screen.type_id)
  await action_buttons(view, interaction, harmonize, attach, reasons)


async def action_buttons(view: CrystalHubView, interaction, harmonize, attach, reasons):
  for action, label in (("harmonize", "Harmonize Crystal"), ("attach", "Attach Crystal")):
    if not await permitted(interaction, ACCESS[action]):
      reasons[label] = directions(ACCESS[action], interaction)
  view.panel.add_row(
    view.link("Harmonize Crystal", harmonize, disabled="Harmonize Crystal" in reasons),
    view.link("Attach Crystal", attach, PRIMARY, disabled="Attach Crystal" in reasons),
  )
  view.panel.add_disabled_help(reasons)


async def attachment_picker(view: CrystalHubView, interaction, notice):
  screen = view.screen
  view.heading("Attach Crystal", notice=notice)
  badge = await view.owned_badge()
  if not badge:
    return
  view.current_effect(badge)
  await view.show_badge(badge, f"Current appearance of {badge['badge_name']}")
  attached = set(await crystals.db_get_attuned_crystal_type_ids(screen.badge_id))
  catalog = await crystals.db_get_lab_crystals(view.user.id, screen.prestige)
  eligible = [c for c in catalog if c["available"] and c["crystal_type_id"] not in attached]
  badge_crystal_picker(view, eligible, attach=True)


def badge_crystal_picker(view: CrystalHubView, eligible, *, attach):
  if not eligible:
    view.panel.add_text("No new Crystal types available for this Badge." if attach else
                        "No other effects are attached to this Badge.")
    return

  groups = {}
  for crystal in eligible:
    groups.setdefault(crystal["rarity_rank"], []).append(crystal)

  options = []
  for rank, items in sorted(groups.items()):
    first = items[0]
    rarity = rarity_label(first["rarity_name"])
    count = len(items)
    label = f"{rarity} · {count} {'type' if count == 1 else 'types'}"
    options.append(discord.SelectOption(label=label, value=str(rank), emoji=first.get("emoji") or None,
                                        default=rank == view.screen.rank))
  view.select("Choose a Rarity", options, view.pick_rank)
  if view.screen.rank not in groups:
    return

  choices = [(c["crystal_name"], c["crystal_type_id"], f"{c['available']} available" if attach else "")
             for c in groups[view.screen.rank]]
  view.picker("Choose a Crystal to Attach" if attach else "Choose a Crystal to Harmonize",
              choices, view.pick_type if attach else partial(pick_effect, view), "No eligible Crystals in this rarity.")


def crystal_detail(view: CrystalHubView, crystal):
  name = crystal["crystal_name"]
  view.panel.add_separator()
  detail = discord.ui.TextDisplay(
    f"### {crystal['emoji'] or ''} {name} · {crystal['rarity_name']}\n{crystal['description']}\n\n"
    f"**{crystal['available']}** available · **{crystal['attached']}** attached in this tier")
  icon = trade_review.ICON_DIR / (crystal["icon"] or "")
  if icon.is_file():
    filename = f"selected_crystal{icon.suffix}"
    view.files.append(discord.File(icon, filename=filename))
    thumb = discord.ui.Thumbnail(url=f"attachment://{filename}", description=name)
    view.panel.add_item(discord.ui.Section(detail, accessory=thumb))
  else:
    view.panel.add_item(detail)


async def selected_type(view: CrystalHubView):
  catalog = await crystals.db_get_lab_crystals(view.user.id, view.screen.prestige)
  return next((c for c in catalog if c["crystal_type_id"] == view.screen.type_id), None)


async def badge_picker(view: CrystalHubView, interaction, notice):
  screen = view.screen
  if screen.name == "target":
    title, art = "Attach Crystal", "attach"
    rows = await badges.db_get_badge_instances_without_crystal_type(view.user.id, screen.type_id, screen.prestige)
  else:
    title, art = "Harmonize Crystal", "harmonize"
    rows = await badges.db_get_badge_instances_with_attuned_crystals(
      view.user.id, screen.prestige, crystal_type_id=screen.type_id)
  view.heading(title, art, tier=True, notice=notice)
  view.tier_picker()
  if screen.type_id:
    crystal = await selected_type(view)
    if not crystal or (screen.name == "target" and not crystal["available"]):
      view.panel.add_notices("That Crystal is no longer available. Go back to refresh your selection.")
      return
    crystal_detail(view, crystal)
  view.picker("Choose a Badge", [(b["badge_name"], b["badge_instance_id"], "") for b in rows],
              partial(pick_badge, view), "No eligible Badges in this tier.")


async def pick_badge(view: CrystalHubView, interaction, badge_id):
  screen = view.screen
  action = "attune" if screen.name == "target" else "activate"
  await view.move(interaction, screen.child(action, badge_id=badge_id, type_id=screen.type_id))


#   ___ ___                                    .__
#  /   |   \_____ _______  _____   ____   ____ |__|_______ ____
# /    ~    \__  \\_  __ \/     \ /  _ \ /    \|  \___   // __ \
# \    Y    // __ \|  | \/  Y Y  (  <_> )   |  \  |/    /\  ___/
#  \___|_  /(____  /__|  |__|_|  /\____/|___|  /__/_____ \\___  >
#        \/      \/            \/            \/         \/    \/
async def effects(view: CrystalHubView, interaction, notice):
  screen = view.screen
  view.heading("Harmonize Crystal", "harmonize", notice=notice)
  badge = await view.owned_badge()
  if not badge:
    return
  view.current_effect(badge)
  await view.show_badge(badge, f"Current appearance of {badge['badge_name']}")
  items = await crystals.db_get_attuned_crystals(screen.badge_id)
  eligible = [c for c in items if c["badge_crystal_id"] != badge["active_crystal_id"]]
  badge_crystal_picker(view, eligible, attach=False)
  if badge["active_crystal_id"] is not None:
    view.panel.add_row(view.link("Deactivate Effect", screen.child("activate", badge_id=screen.badge_id)))


async def pick_effect(view: CrystalHubView, interaction, type_id):
  await view.move(interaction, view.screen.child("activate", badge_id=view.screen.badge_id, type_id=type_id))
