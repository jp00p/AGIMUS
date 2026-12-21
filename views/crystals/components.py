"""Shared private navigation and channel checks for the Crystals Hub."""
import logging
from contextlib import suppress
from pathlib import Path

import discord

from common.channel_utils import get_channel_id
from common.config_utils import config
from utils.check_channel_access import perform_channel_check
from views.crystals.common import REMATERIALIZE, REPLICATE

PRIMARY = discord.ButtonStyle.primary
ART = Path("images/crystal_hub")


class OpenCrystalHub(discord.ui.Button):
  """A persistent launcher shared by public crystal announcements."""
  def __init__(self):
    super().__init__(label="Open Crystals Hub", style=PRIMARY, custom_id="agimus:crystals:open_hub")

  async def callback(self, interaction):
    # A component update would replace the public announcement for everyone.
    await interaction.response.defer(ephemeral=True, invisible=False)
    await interaction.client.get_cog("Crystals").open_hub(interaction)


def rarity_label(name):
  return "Unobtanium" if name == "Unobtainium" else name


def button(label, callback, style=discord.ButtonStyle.secondary, *, disabled=False):
  control = discord.ui.Button(label=label, style=style, disabled=disabled)
  control.callback = callback
  return control


def banner(panel, files, key, title):
  art = discord.File(ART / f"{key}.png")
  files.append(art)
  if not isinstance(panel.items[-1], discord.ui.Separator):
    panel.add_separator()
  panel.add_gallery(discord.MediaGalleryItem(url=f"attachment://{art.filename}", description=title))


def directions(command, interaction=None):
  settings = config["commands"][command]
  if not settings["enabled"]:
    return "This feature is currently disabled."
  places = []
  guild = interaction.guild if interaction else None
  for name in settings["channels"]:
    cid = get_channel_id(name)
    if not cid:
      continue
    channel = guild.get_channel(cid) if guild else None
    if channel and channel.permissions_for(interaction.user).view_channel:
      label = discord.utils.escape_markdown(channel.name)
      places.append(f"**[#{label}](https://discord.com/channels/{guild.id}/{cid})**")
    else:
      places.append(f"<#{cid}>")
  if not places:
    return "This feature is unavailable here."
  purpose = {
    REPLICATE: "to replicate new Crystals",
    REMATERIALIZE: "to exchange Crystals for a higher rarity",
    "crystals trade incoming": "to swap Crystals with another crewmember",
    "crystals trade outgoing": "to swap Crystals with another crewmember",
  }.get(command, "to use this feature")
  return f"Open `/crystals` in {' or '.join(places)} {purpose}."


async def permitted(interaction, command):
  settings = config["commands"][command]
  if not settings["enabled"]:
    return False
  if not settings.get("channels") and not settings.get("blocked_channels"):
    return True
  return await perform_channel_check(interaction, settings, command)


async def destination(interaction, command):
  """Trades post where initiated. Both lab exchanges announce in the main channel."""
  guild = interaction.guild
  if not guild or not await permitted(interaction, command):
    return None
  channel = interaction.channel
  if command in (REPLICATE, REMATERIALIZE):
    lab = get_channel_id("gelrak-v")
    if not lab or not channel or lab not in (channel.id, getattr(channel, "parent_id", None)):
      return None
    channel = guild.get_channel(lab)
  if not channel or not hasattr(channel, "send"):
    return None
  threaded = isinstance(channel, discord.Thread)
  if threaded and (channel.archived or channel.locked):
    return None
  permission = "send_messages_in_threads" if threaded else "send_messages"
  player = channel.permissions_for(interaction.user)
  bot = channel.permissions_for(guild.me)
  if (player.view_channel and player.read_message_history and getattr(player, permission)
      and bot.view_channel and getattr(bot, permission) and bot.attach_files and bot.embed_links):
    return channel
  return None


async def defer_component(interaction):
  """Return False when Discord has already invalidated the initial response."""
  if interaction.response.is_done():
    return True
  started = discord.utils.utcnow()
  try:
    await interaction.response.defer()
  except discord.NotFound as error:
    if error.code != 10062:
      raise
    logging.getLogger(__name__).warning(
      "Discord 10062 on interaction %s (age at defer %.2fs, request %.2fs)",
      interaction.id, (started - interaction.created_at).total_seconds(),
      (discord.utils.utcnow() - started).total_seconds())
    return False
  return True


class PrivateView(discord.ui.DesignerView):
  def __init__(self, actor, *, timeout=600):
    super().__init__(timeout=timeout)
    self.actor = str(actor)
    self.busy = False
    self.prestige = None
    self.files = []
    self.editor = None

  async def interaction_check(self, interaction):
    if str(interaction.user.id) != self.actor or self.busy or self.is_finished():
      await defer_component(interaction)
      return False
    self.busy = True
    return True

  async def on_error(self, error, item, interaction):
    self.stop()
    await super().on_error(error, item, interaction)
    await interaction.respond(embed=discord.Embed(
      description="AGIMUS couldn't finish that request.\n-# Open `/crystals` to check your inventory before trying again.",
      color=discord.Color.red()), ephemeral=True)

  async def on_timeout(self):
    if self.busy:
      return
    self.disable_all_items()
    with suppress(discord.NotFound):
      if self.editor:
        await self.editor(view=self)
      elif self.message:
        await self.message.edit(view=self)

  async def display(self, interaction):
    self.editor = interaction.edit_original_response
    try:
      self.message = await self.editor(view=self, attachments=[], files=self.files,
                                       allowed_mentions=discord.AllowedMentions.none())
    finally:
      for file in self.files:
        file.close()

  async def swap(self, interaction, view):
    await view.display(interaction)
    self.stop()

  async def close(self, interaction):
    if not await defer_component(interaction):
      self.busy = False
      return
    self.stop()
    with suppress(discord.NotFound):
      await interaction.delete_original_response()

  async def return_to(self, interaction, section, *, prestige=None, notice=""):
    if not interaction.response.is_done():
      await interaction.response.defer()
    await interaction.client.get_cog("Crystals").open_hub(interaction, section, prestige, notice)
    self.stop()

  def nav(self, panel, callback, label="⬅️ Back"):
    panel.add_hub_links(self, self.actor, crystals=True, prestige=self.prestige)
    panel.add_row(button(label, callback), button("Close", self.close))


def persistent_launcher():
  return discord.ui.DesignerView(discord.ui.ActionRow(OpenCrystalHub()), timeout=None)
