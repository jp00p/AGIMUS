"""Small controls shared by collection, tagging and wishlist screens."""
from __future__ import annotations

from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING

import discord

from queries.badge_info import db_get_all_badge_info
from queries.badge_instances import db_get_badge_instance_by_id
from queries.badge_tags import db_get_user_badge_tags
from views.badges.actions import BadgeActions
from views.badges.cards import badge_art
from services.badges.sets import set_selections

if TYPE_CHECKING:
  from views.badges.hub import BadgeHubView


CATEGORIES = ("affiliation", "franchise", "time_period", "type")


def button(label, callback, *, style=discord.ButtonStyle.secondary, disabled=False):
  item = discord.ui.Button(label=label, style=style, disabled=disabled)
  item.callback = callback
  return item


def label_for(value):
  return value.replace("_", " ").title()


class HubModal(discord.ui.DesignerModal):
  async def on_error(self, error, interaction):
    self.hub.busy = False
    await super().on_error(error, interaction)
    embed = discord.Embed(description="AGIMUS couldn't finish that request. Open the hub to try again.", color=discord.Color.red())
    await interaction.respond(embed=embed, ephemeral=True)


async def catalog_picker(view: BadgeHubView):
  badges = await db_get_all_badge_info()
  view.picker("badge", [(row["badge_name"], str(row["id"])) for row in badges])


async def set_picker(view: BadgeHubView):
  names = await set_selections(view.request.category)
  view.picker("set", [(name, name) for name in names], selection=True)


async def tag_picker(view: BadgeHubView):
  tags = await db_get_user_badge_tags(view.user_id)
  if not tags:
    view.card.add_text("Create a tag to get started.")
    view.card.add_row(button("Create Tag", partial(view.open_action, action="create")))
    return
  view.choices = [(tag["tag_name"], tag["tag_name"]) for tag in tags[:25]]
  view.select("Choose One of Your Tags", [discord.SelectOption(label=name, value=str(i), default=name == view.request.last_pick)
              for i, (name, _) in enumerate(view.choices)], partial(view.pick, selection=True))


async def badge_preview(view: BadgeHubView, *, spotlight=False):
  """A spotlight identifies an owned copy. All other previews identify a catalog entry."""
  request = view.request
  if spotlight:
    row = await db_get_badge_instance_by_id(int(request.badge))
    if not (row and row["active"] and str(row["owner_discord_id"]) == str(view.user_id)
            and row["prestige_level"] == request.prestige):
      view.card.add_notices("This badge is no longer in your collection. Go back to choose another.")
      return
    info_id = row["badge_info_id"]
    art = await badge_art(view.user_id, row, request.prestige)
  else:
    info_id = int(request.badge)
    row = next((badge for badge in await db_get_all_badge_info() if badge["id"] == info_id), None)
    if not row:
      return
    art = await view.cog.preview_art(view.user_id, row, request.prestige)

  view.request = replace(request, info_id=info_id)
  view.files.append(art)
  view.card.add_badge_preview(discord.MediaGalleryItem(url=f"attachment://{art.filename}"))
  actions = await BadgeActions(view.user_id, info_id, request.prestige,
                               instance_id=row.get("badge_instance_id"), action=request.action).load()
  actions.add_to(view, view.card)
