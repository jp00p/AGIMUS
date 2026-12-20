"""Tagging screens bind each button or modal to the operation it performs."""
from __future__ import annotations

from dataclasses import replace
from functools import partial
from typing import TYPE_CHECKING

import discord

from queries.badge_tags import db_get_last_carousel_badge_info
from views.shared.components import badge_metadata
from .components import HubModal, badge_preview, button, catalog_picker, tag_picker
from .menus import ACTION_NAMES

if TYPE_CHECKING:
  from views.badges.hub import BadgeHubView


async def submit(view: BadgeHubView, operation, interaction, *args):
  await interaction.response.defer()
  await operation(interaction, *args)
  view.stop()
  await interaction.delete_original_response()


class TagNameModal(HubModal):
  def __init__(self, view: BadgeHubView, operation, *args):
    self.hub = view
    self.operation = operation
    self.args = args
    self.name_input = discord.ui.InputText(min_length=1, max_length=47, required=True,
                                           value=view.request.selection or None)
    super().__init__(discord.ui.Label("Tag name", self.name_input), title=ACTION_NAMES[view.request.action], timeout=300)

  async def callback(self, interaction):
    if await self.hub.interaction_check(interaction):
      await submit(self.hub, self.operation, interaction, *self.args, (self.name_input.value or "").strip())


def name_button(view: BadgeHubView, operation, *args):
  async def open_modal(interaction):
    try:
      await interaction.response.send_modal(TagNameModal(view, operation, *args))
    finally:
      view.busy = False

  view.card.add_row(button("Enter Tag Name", open_modal, style=discord.ButtonStyle.primary))


async def create(view: BadgeHubView, interaction):
  view.heading()
  name_button(view, view.cog.bot.get_cog("BadgeTags").create_tag)


async def rename(view: BadgeHubView, interaction):
  view.heading()
  tag = view.request.selection
  if not tag:
    await tag_picker(view)
    return
  view.card.add_text(f"**Tag:** {discord.utils.escape_markdown(tag)}")
  name_button(view, view.cog.bot.get_cog("BadgeTags").rename_tag, tag)


async def delete(view: BadgeHubView, interaction):
  view.heading()
  tag = view.request.selection
  if not tag:
    await tag_picker(view)
    return
  view.card.add_text(f"**Tag:** {discord.utils.escape_markdown(tag)}")
  view.card.add_text("Deleting this tag also removes it from your badges.")

  async def confirm(click):
    await submit(view, view.cog.bot.get_cog("BadgeTags").delete_tag, click, tag)

  view.card.add_row(button("Delete This Tag", confirm, style=discord.ButtonStyle.danger))


async def tag_badge(view: BadgeHubView, interaction):
  view.heading()
  if not view.request.badge:
    await catalog_picker(view)
    return
  await badge_preview(view)
  request = view.request
  view.card.add_notices(badge_metadata(request.badge_name))
  view.card.add_text("Auto-lock also adds tagged badges to your wishlist.")
  view.card.add_row(button(f"Auto-Lock: {'On' if request.auto_lock else 'Off'}",
                           partial(view.go, request=replace(request, auto_lock=not request.auto_lock))))

  async def choose(click):
    await submit(view, view.cog.bot.get_cog("BadgeTags").tag_badge, click,
                 request.badge, request.auto_lock, request.prestige)

  view.card.add_row(button("Choose Tags", choose, style=discord.ButtonStyle.primary))


async def carousel(view: BadgeHubView, interaction):
  view.heading()
  saved = await db_get_last_carousel_badge_info(view.user_id)
  view.card.add_text("`Open Carousel` picks up where you left off, or starts with the first badge.")

  async def start(click, *, position):
    await submit(view, view.cog.bot.get_cog("BadgeTags").open_carousel, click, position, view.request.auto_lock)

  view.card.add_row(
    button("Restart" if saved else "Resume", partial(start, position="beginning" if saved else "resume"), disabled=not saved),
    button("Open Carousel", partial(start, position="resume"), style=discord.ButtonStyle.primary),
  )
