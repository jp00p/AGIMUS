"""Confirm the exact badge and Crystal shown in the Lab preview."""
from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

import discord

from common.db import get_user
from common.logs import logger
from queries import crystal_instances as crystals
from services.crystals.harmonization import attune_crystal_to_badge, change_harmonization
from views.crystals.components import PRIMARY, OpenCrystalHub, button, destination, directions
from services.badges.prestige import PRESTIGE_TIERS, unlocked_prestige_tiers
from .common import ACCESS

if TYPE_CHECKING:
  from views.crystals.hub import CrystalHubView


#    _____   __    __
#   /  _  \_/  |__/  |_ __ __  ____   ____
#  /  /_\  \   __\   __\  |  \/    \_/ __ \
# /    |    \  |  |  | |  |  /   |  \  ___/
# \____|__  /__|  |__| |____/|___|  /\___  >
#         \/                      \/     \/
async def review_badge(view: CrystalHubView, interaction, title, command, notice):
  view.heading(title, notice=notice)
  target = await destination(interaction, command)
  if not target:
    view.panel.add_notices(directions(command))
    return None
  view.panel.add_text(f"-# Saved changes are announced in {target.mention}.")
  return await view.owned_badge()


async def preview(view: CrystalHubView, title, badge, crystal):
  view.current_effect(badge)
  if crystal:
    view.panel.add_text(f"### {crystal['emoji'] or ''} {crystal['crystal_name']} · {crystal['rarity_name']}\n{crystal['description']}")
  await view.show_badge(badge, title, crystal=crystal, clear=True)


async def attach(view: CrystalHubView, interaction, notice):
  screen = view.screen
  title = "Attach Crystal"
  badge = await review_badge(view, interaction, title, ACCESS["attach"], notice)
  if not badge:
    return
  crystal = await crystals.db_get_unattuned_crystals_by_type(view.user.id, screen.type_id)
  attached_types = await crystals.db_get_attuned_crystal_type_ids(screen.badge_id)
  if not crystal or screen.type_id in attached_types:
    view.panel.add_notices("This Crystal is no longer available or already attached. Go back to refresh your selection.")
    return

  auto_harmonize = bool((await get_user(view.user.id))["crystal_autoharmonize"])
  await preview(view, title, badge, crystal)
  mode = ("Auto-Harmonize is on. This effect will display immediately." if auto_harmonize else
          "Auto-Harmonize is off. The preview shows how the Badge will look once harmonized.")
  if badge.get("active_crystalix_id"):
    mode = "Your active Crystalix will stay harmonized."
  view.panel.add_notices(f"⚠️ **Attaching a copy is permanent.** Any open trades using this copy will be canceled.\n{mode} ⚠️")
  label = "Attach & Harmonize" if auto_harmonize and not badge.get("active_crystalix_id") else "Attach Crystal"
  confirm = partial(commit_attachment, view, badge, crystal, auto_harmonize)
  view.panel.add_row(button(label, confirm, PRIMARY))


async def commit_attachment(view: CrystalHubView, badge, crystal, auto_harmonize, interaction):
  target = await commit_channel(view, interaction, ACCESS["attach"])
  if not target:
    return
  screen = view.screen
  canceled = await attune_crystal_to_badge(crystal["crystal_instance_id"], screen.badge_id, view.user.id,
    harmonize=auto_harmonize, expected_active=badge["active_crystal_id"], prestige=screen.prestige,
    expected_mix=badge.get("active_crystalix_id"))
  changed = canceled is not None
  if canceled:
    interaction.client.dispatch("crystal_trades_unavailable", canceled)
  title = "Crystal Attached & Harmonized" if auto_harmonize and not badge.get("active_crystalix_id") else "Crystal Attached"
  await receipt(view, interaction, badge, crystal, changed, title, target)


async def activate(view: CrystalHubView, interaction, notice):
  screen = view.screen
  title = "Harmonize Crystal" if screen.type_id else "Deactivate Effect"
  badge = await review_badge(view, interaction, title, ACCESS["harmonize"], notice)
  if not badge:
    return
  active = badge["active_crystal_id"]
  attached = await crystals.db_get_attuned_crystals(screen.badge_id)
  match = next((c for c in attached if c["crystal_type_id"] == screen.type_id), None)
  if match and match["badge_crystal_id"] == active:
    view.current_effect(badge)
    await view.show_badge(badge, f"Current appearance of {badge['badge_name']}")
    view.panel.add_row(view.link("Deactivate Effect", screen.child("activate", badge_id=screen.badge_id)))
    return
  if (screen.type_id and not match) or (not screen.type_id and active is None):
    view.panel.add_notices("The displayed effect or attachments changed. Go back to review this Badge.")
    return
  await preview(view, title, badge, match)
  view.panel.add_text("Only the displayed effect changes. All Crystals stay attached.")
  label = "Harmonize Crystal" if match else "Deactivate Effect"
  confirm = partial(commit_effect, view, badge, match)
  view.panel.add_row(button(label, confirm, PRIMARY))


async def commit_effect(view: CrystalHubView, badge, crystal, interaction):
  target = await commit_channel(view, interaction, ACCESS["harmonize"])
  if not target:
    return
  screen = view.screen
  link = crystal["badge_crystal_id"] if crystal else None
  changed = await change_harmonization(view.user.id, screen.badge_id, screen.prestige, badge["active_crystal_id"], link,
                                       expected_mix=badge.get("active_crystalix_id"))
  title = "Crystal Harmonized" if crystal else "Effect Deactivated"
  await receipt(view, interaction, badge, crystal, changed, title, target)


async def commit_channel(view: CrystalHubView, interaction, command):
  await interaction.response.defer()
  screen = view.screen
  target = await destination(interaction, command)
  if (not target
      or screen.prestige not in await unlocked_prestige_tiers(view.user.id)):
    await view.return_to(interaction, "collection", notice="That selection is no longer available here.")
    return None
  return target


async def receipt(view: CrystalHubView, interaction, badge, crystal, changed, title, target):
  screen = view.screen
  if not changed:
    await view.move(interaction, screen, "Your inventory, settings, or displayed effect changed. Review the current selection.")
    return
  name = crystal["crystal_name"] if crystal else badge["crystal_name"]
  origin = screen
  while origin.previous and origin.previous.name != "hub":
    origin = origin.previous
  section = "manifest" if origin.name == "manifest" else "collection"
  detail = f"**{name}** · **{badge['badge_name']}** [{PRESTIGE_TIERS[screen.prestige]}]"
  panel = discord.ui.Container()
  panel.add_text(f"# {title}\n{interaction.user.mention} • {detail}")
  panel.add_separator()
  panel.add_row(OpenCrystalHub())
  try:
    message = await target.send(view=discord.ui.DesignerView(panel, timeout=None, store=False),
                                allowed_mentions=discord.AllowedMentions.none())
  except discord.HTTPException:
    logger.exception("Crystal Lab change saved but announcement failed")
    note = "Your change was saved. AGIMUS couldn't post the announcement."
  else:
    note = f"Your results were posted at {message.jump_url}"
  await view.receipt(interaction, title, f"{detail}\n\n{note}", section)
