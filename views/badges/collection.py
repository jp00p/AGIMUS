"""Collection screens compose filters, badge previews and report controls."""
from __future__ import annotations

from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING

import discord

from queries.badge_instances import db_get_user_badge_instances
from .components import CATEGORIES, badge_preview, button, catalog_picker, label_for, set_picker, tag_picker

if TYPE_CHECKING:
  from views.badges.hub import BadgeHubView


COLORS = ("green", "orange", "purple", "teal")
FILTERS = ("unlocked", "locked", "special", "crystallized")
SORTS = ("date_ascending", "date_descending", "locked_first", "special_first")


def page_color(view: BadgeHubView):
  if view.request.prestige == 0:
    view.field("color", "Standard Page Color", COLORS, default_label="Saved Page Color")


def report_buttons(view: BadgeHubView, *details):
  if view.request.color:
    details = (*details, f"**Page Color:** {view.request.color.title()}")
  if details:
    view.card.add_text("\n".join(details))
  view.card.add_row(
    button("View Privately", partial(view.launch, public=False), style=discord.ButtonStyle.primary),
    button("Post to Channel", partial(view.launch, public=True), disabled=view.destination is None),
  )


async def collection(view: BadgeHubView, interaction):
  request = view.request
  view.heading(tier=True)
  view.field("filter", "Filter Badges", FILTERS, default_label="All Badges")
  view.field("sortby", "Sort Badges", SORTS, default_label="Badge Name")
  page_color(view)
  report_buttons(view,
    f"**Filter:** {label_for(request.filter) if request.filter else 'All Badges'}",
    f"**Sort By:** {label_for(request.sortby) if request.sortby else 'Badge Name'}",
  )


async def missing(view: BadgeHubView, interaction):
  view.heading(tier=True)
  page_color(view)
  report_buttons(view)


async def progress(view: BadgeHubView, interaction):
  view.heading(tier=True)
  page_color(view)
  if not view.request.category:
    view.field("category", "Choose a Set Category", CATEGORIES)
    return
  report_buttons(view)


async def browse_set(view: BadgeHubView, interaction):
  view.heading(tier=True)
  page_color(view)
  if not view.request.category:
    view.field("category", "Choose a Set Category", CATEGORIES)
    return
  if not view.request.selection:
    await set_picker(view)
    return
  report_buttons(view, f"**Set:** {discord.utils.escape_markdown(view.request.selection)}")


async def tagged(view: BadgeHubView, interaction):
  view.heading(tier=True)
  view.tier_picker()
  if not view.request.selection:
    await tag_picker(view)
    return
  report_buttons(view, f"**Tag:** {discord.utils.escape_markdown(view.request.selection)}")


async def lookup(view: BadgeHubView, interaction):
  view.heading(title=view.request.badge_name, tier=True)
  if not view.request.badge:
    await catalog_picker(view)
    return
  await badge_preview(view)
  report_buttons(view)


async def spotlight(view: BadgeHubView, interaction):
  request = view.request
  view.heading(title=request.badge_name, tier=True)
  if not request.badge:
    owned = await db_get_user_badge_instances(view.user_id, prestige=request.prestige)
    view.picker("badge", [(row["badge_name"], str(row["badge_instance_id"])) for row in owned])
    return
  await badge_preview(view, spotlight=True)
  view.card.add_row(button(f"Full Metadata: {'On' if request.full_metadata else 'Off'}",
                           partial(view.go, request=replace(request, full_metadata=not request.full_metadata))))
  report_buttons(view)
