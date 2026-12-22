import asyncio
import logging

import discord
from discord.ext import commands, tasks

from common.channel_utils import get_channel_id
from queries import holodeck as db
from utils.database import AgimusDB
from views.holodeck.hub import Hub, Screen
from views.holodeck.public import persistent_controls
from views.holodeck.achievements import deliver


class Holodeck(commands.Cog):
  def __init__(self, bot):
    self.bot = bot
    self.launcher = None

  @discord.slash_command(name="holodeck", description="Collect Holos, run Programs, trade, and assemble your crew.")
  async def hub(self, ctx: discord.ApplicationContext):
    await ctx.defer(ephemeral=True)
    await self.open_hub(ctx.interaction)

  async def open_hub(self, interaction, key=None):
    screen = Screen()
    if key:
      screen = screen.child("detail", key=key)
    view = await Hub(interaction, screen).build()
    await view.display(interaction)

  @commands.Cog.listener()
  async def on_ready(self):
    if self.launcher is None:
      self.launcher = persistent_controls()
      self.bot.add_view(self.launcher)
    if not self.history.is_running():
      self.history.start()
    if not self.announcements.is_running():
      self.announcements.start()

  def cog_unload(self):
    self.history.cancel()
    self.announcements.cancel()
    if self.launcher:
      self.launcher.stop()

  @tasks.loop(hours=24)
  async def history(self):
    """Resume unfinished historical scans after a restart."""
    for owner in await db.history_owners():
      await db.backfill_achievements(owner)
      await asyncio.sleep(0.25)

  @tasks.loop(seconds=15)
  async def announcements(self):
    channel = self.bot.get_channel(get_channel_id("holodeck-4"))
    if channel is None:
      return
    async with AgimusDB(dictionary=True) as cursor:
      try:
        await deliver(cursor, channel)
      except discord.HTTPException:
        logging.exception("Holodeck achievement delivery failed. The batch remains queued.")
