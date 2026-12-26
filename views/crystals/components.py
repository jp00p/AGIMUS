"""Shared private navigation and channel checks for the Crystals Hub."""
from contextlib import suppress
from pathlib import Path

import discord

from views.shared.loading import check_navigation

from common.channel_utils import get_channel_id
from common.config_utils import config
from utils.check_channel_access import perform_channel_check
from views.shared.announcements import announcement_channel
from views.shared.navigation import hub_links
from views.crystals.common import INCOMING, OUTGOING, REMATERIALIZE, REPLICATE

ANNOUNCEMENTS = {
  INCOMING: "bahrats-bazaar", OUTGOING: "bahrats-bazaar",
  REPLICATE: "gelrak-v", REMATERIALIZE: "gelrak-v",
  "crystals attach": "gelrak-v", "crystals activate": "gelrak-v",
}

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
  if command in ANNOUNCEMENTS:
    return f"Cannot post results in #{ANNOUNCEMENTS[command]}. Check channel access."
  places = [f"<#{cid}>" for name in settings["channels"] if (cid := get_channel_id(name))]
  if not places:
    return "This feature is unavailable here."
  return f"Open `/crystals` in {' or '.join(places)} to use this feature."


async def permitted(interaction, command):
  settings = config["commands"][command]
  if not settings["enabled"]:
    return False
  if command in ANNOUNCEMENTS:
    return True
  if not settings.get("channels") and not settings.get("blocked_channels"):
    return True
  return await perform_channel_check(interaction, settings, command)


async def destination(interaction, command):
  """Only automatic announcements use the designated guild destination."""
  if command not in ANNOUNCEMENTS or not await permitted(interaction, command):
    return None
  return announcement_channel(interaction, ANNOUNCEMENTS[command])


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
      await interaction.response.defer()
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
    check_navigation(self)
    await view.display(interaction)
    self.stop()

  async def close(self, interaction):
    if not interaction.response.is_done():
      await interaction.response.defer()
    self.stop()
    with suppress(discord.NotFound):
      await interaction.delete_original_response()

  async def return_to(self, interaction, section, *, prestige=None, notice=""):
    if not interaction.response.is_done():
      await interaction.response.defer()
    await interaction.client.get_cog("Crystals").open_hub(interaction, section, prestige, notice)
    self.stop()

  def receipt_nav(self, panel, callback, label):
    hub, = hub_links(self, self.actor, crystals=True, prestige=self.prestige)
    hub.style = discord.ButtonStyle.secondary
    panel.add_row(button(label, callback, PRIMARY))
    panel.add_toggle_row(hub, button("Close", self.close))

  def nav(self, panel, callback, label="⬅️ Back"):
    panel.add_hub_links(self, self.actor, crystals=True, prestige=self.prestige)
    panel.add_row(button(label, callback), button("Close", self.close))


def persistent_launcher():
  return discord.ui.DesignerView(discord.ui.ActionRow(OpenCrystalHub()), timeout=None)
