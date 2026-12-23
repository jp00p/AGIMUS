"""Wishlist screens and their explicit cog callbacks."""
from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import discord

from common.channel_utils import get_channel_id
from common.config_utils import config
from utils.check_channel_access import perform_channel_check
from views.shared.components import badge_metadata
from . import menus, wishlist_choices
from .components import CATEGORIES, badge_preview, button, set_picker

if TYPE_CHECKING:
  from views.badges.hub import BadgeHubView


def action_button(view: BadgeHubView, operation, *args, label=None, command=None, style=discord.ButtonStyle.primary):
  async def submit(interaction):
    await interaction.response.defer(ephemeral=True, invisible=False)
    ctx = await view.cog.bot.get_application_context(interaction)
    if command:
      settings = config["commands"][command]
      if not settings.get("enabled", True) or (command != "wishlist matches" and not await perform_channel_check(interaction, settings, command)):
        channels = ", ".join(f"<#{cid}>" for name in settings.get("channels", []) if (cid := get_channel_id(name)))
        message = f"Open the Badge Hub in one of these channels: {channels}." if channels else "This wishlist action is unavailable here."
        await interaction.followup.send(embed=discord.Embed(description=message), ephemeral=True)
        view.busy = False
        return
    await operation(ctx, *args)
    await view.private_message.delete()
    view.stop()

  return button(label or menus.ACTION_NAMES[view.request.action], submit, style=style)


async def single_badge(view: BadgeHubView, interaction):
  view.heading()
  request = view.request
  cog = view.cog.bot.get_cog("Wishlist")
  choices, operation, label = {
    "wish_add": (wishlist_choices.add_choices, cog.run_add, None),
    "wish_remove": (wishlist_choices.remove_choices, cog.run_remove, None),
    "wish_lock": (wishlist_choices.lock_choices, cog.run_lock, "Lock All Tiers"),
    "wish_unlock": (wishlist_choices.unlock_choices, cog.run_unlock, "Unlock All Tiers"),
  }[request.action]
  if not request.badge:
    options = await choices(view.user_id, "")
    view.picker("badge", [(option.name, option.value) for option in options])
    return
  await badge_preview(view)
  view.card.add_notices(badge_metadata(request.badge_name))
  view.card.add_row(action_button(view, operation, request.badge, label=label))


async def badge_set(view: BadgeHubView, interaction):
  view.heading()
  request = view.request
  if not request.category:
    view.field("category", "Choose a Set Category", CATEGORIES)
    return
  if not request.selection:
    await set_picker(view)
    return
  cog = view.cog.bot.get_cog("Wishlist")
  operation = {
    "wish_add_set": cog.run_add_set,
    "wish_remove_set": cog.run_remove_set,
    "wish_lock_set": cog.run_lock_set,
    "wish_unlock_set": cog.run_unlock_set,
  }[request.action]
  view.card.add_text(f"**Set:** {discord.utils.escape_markdown(request.selection)}")
  view.card.add_row(action_button(view, operation, request.category, request.selection))


async def matches(view: BadgeHubView, interaction):
  from views.badges.hub import BadgeRequest

  cog = view.cog.bot.get_cog("Wishlist")
  active, dismissed = await cog.hub_match_availability(view.user_id, view.tiers)
  tiers, operation, command = {
    "wish_matches": (active, cog.run_matches, "wishlist matches"),
    "wish_dismissals": (dismissed, cog.run_dismissals, "wishlist dismissals"),
  }[view.request.action]
  if not tiers:
    view.request = BadgeRequest(section="wishlist", prestige=view.request.prestige)
    view.notice = "There are no matches to review here."
    await menus.wishlist(view, interaction)
    return
  if view.request.prestige not in tiers:
    view.request = replace(view.request, prestige=tiers[-1])
  view.heading(tier=True)
  view.tier_picker(tiers)
  view.card.add_row(action_button(view, operation, str(view.request.prestige), command=command))


async def display(view: BadgeHubView, interaction):
  view.heading(tier=True)
  view.tier_picker()
  cog = view.cog.bot.get_cog("Wishlist")
  view.card.add_row(action_button(view, cog.run_display, str(view.request.prestige), command="wishlist display"))


async def preferences(view: BadgeHubView, interaction):
  view.heading(tier=True)
  view.tier_picker()
  operation = view.cog.bot.get_cog("Wishlist").run_opt_out
  tier = str(view.request.prestige)
  view.card.add_row(
    action_button(view, operation, tier, "yes", label="Opt Out", command="wishlist opt_out", style=discord.ButtonStyle.secondary),
    action_button(view, operation, tier, "no", label="Opt In", command="wishlist opt_out", style=discord.ButtonStyle.secondary),
  )


async def clear(view: BadgeHubView, interaction):
  view.heading()
  view.card.add_text("This removes every badge from your wishlist.")
  cog = view.cog.bot.get_cog("Wishlist")
  view.card.add_row(action_button(view, cog.run_clear, "yes", style=discord.ButtonStyle.danger))
