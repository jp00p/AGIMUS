"""Auto Attach entry points and the set picker for new and existing rules."""
from __future__ import annotations

from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING

import discord

from common.db import get_user
from views.shared.loading import show_loading
from queries import crystal_auto_attach as auto
from services.crystals.auto_attach import BadgeSet
from views.crystals import rules as sets
from services.badges.sets import set_selections
from views.crystals.components import PRIMARY, button, directions, permitted
from services.badges.prestige import unlocked_prestige_tiers
from .common import ACCESS

if TYPE_CHECKING:
  from views.crystals.hub import CrystalHubView


async def menu(view: CrystalHubView, interaction, notice):
  view.heading("Auto Attach", "auto", tier=True, notice=notice)
  view.panel.add_text("Choose a set to preview, bulk attach, or harmonize existing Crystals. "
                      "Save a rule to attach future copies automatically, or use `My Rules` to edit or stop one.")
  view.tier_picker()
  rules_enabled = await permitted(interaction, ACCESS["rules"])
  sets_enabled = await permitted(interaction, ACCESS["sets"])
  view.panel.add_row(
    button("My Rules", partial(rules, view), disabled=not rules_enabled),
    view.link("Choose a Set", view.screen.child("sets"), PRIMARY, disabled=not sets_enabled),
  )
  reasons = []
  if not rules_enabled:
    reasons.append(f"-# `My Rules` is disabled. {directions(ACCESS['rules'])}")
  if not sets_enabled:
    reasons.append(f"-# `Choose a Set` is disabled. {directions(ACCESS['sets'])}")
  view.panel.add_notices("\n\n".join(reasons))


async def choose_set(view: CrystalHubView, interaction, notice):
  screen = view.screen
  view.heading("Choose a Set", "sets", tier=True, notice=notice)
  if screen.editing_rule:
    view.tier_picker()
  view.select("Choose a Category", [
    discord.SelectOption(label=k.replace("_", " ").title(), value=k, default=k == screen.category)
    for k in auto.SET_FILTERS], partial(category, view))
  if screen.category:
    names = await set_selections(screen.category)
    view.picker("Choose a Set", [(n, n, "") for n in names if n], partial(open_set, view), "No sets in this category.")


async def category(view: CrystalHubView, interaction, value):
  await view.update(interaction, category=value, page=0, query="")


async def rules(view: CrystalHubView, interaction):
  await show_loading(view, interaction)
  if not await permitted(interaction, ACCESS["rules"]):
    await view.move(interaction, view.screen, directions(ACCESS["rules"]))
    return
  rules_view = await sets.build(view.user, sets.Screen(name="rules", origin=view.screen))
  await view.swap(interaction, rules_view)


async def open_set(view: CrystalHubView, interaction, name):
  await show_loading(view, interaction)
  screen = view.screen
  if not await permitted(interaction, ACCESS["sets"]) or screen.prestige not in await unlocked_prestige_tiers(view.user.id):
    await view.return_to(interaction, "auto", notice="Choose an available set.")
    return
  user = await get_user(view.user.id)
  if not user:
    await view.move(interaction, screen, "Your user record has not been created yet.")
    return
  scope = BadgeSet(screen.prestige, screen.category, name)
  if screen.editing_rule:
    screen = replace(screen.editing_rule, scope=scope, grid_page=0, page=0)
  else:
    screen = sets.Screen(scope=scope, harmonize=bool(user["crystal_autoharmonize"]), origin=screen)
  await view.swap(interaction, await sets.build(view.user, screen))
