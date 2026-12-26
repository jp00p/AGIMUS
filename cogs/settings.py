
from views.shared.notification_dms import persistent_controls
import discord
from discord.ext import commands

from common.db import get_user
from views.settings import SettingsView


class Settings(commands.Cog):
  def __init__(self, bot):
    self.bot = bot
    self.dm_controls = None

  @commands.Cog.listener()
  async def on_ready(self):
    if self.dm_controls is None:
      self.dm_controls = persistent_controls()
      self.bot.add_view(self.dm_controls)

  def cog_unload(self):
    if self.dm_controls is not None:
      self.dm_controls.stop()

  @commands.slash_command(
    name="settings",
    description="Configure your AGIMUS settings!"
  )
  async def settings(self, ctx: discord.ApplicationContext):
    await ctx.defer(ephemeral=True)

    user_discord_id = str(ctx.user.id)
    user_details = await get_user(user_discord_id)

    view = SettingsView(self, ctx.user, user_details)
    await view.render_initial()

    msg = await ctx.followup.send(view=view, ephemeral=True)
    view._message = msg
