
import discord
from discord.ext import commands

from common.db import get_user
from views.settings import SettingsView


class Settings(commands.Cog):
  def __init__(self, bot):
    self.bot = bot

  @commands.slash_command(
    name="settings",
    description="Configure your AGIMUS settings!"
  )
  async def settings(self, ctx: discord.ApplicationContext):
    try:
      await ctx.defer(ephemeral=True)
    except Exception:
      pass

    user_discord_id = str(ctx.user.id)
    user_details = await get_user(user_discord_id)

    view = SettingsView(self, ctx.user, user_details)
    await view.render_initial()

    msg = await ctx.followup.send(view=view, ephemeral=True)
    view._message = msg
