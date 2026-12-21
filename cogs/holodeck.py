import discord
from discord.ext import commands, tasks

from common.channel_utils import get_channel_id
from queries import holodeck as db
from utils.database import AgimusDB
from views.holodeck.hub import Hub, Screen
from views.holodeck.public import heading, persistent_controls, public, GOLD, OpenHolodeck
from views.shared.components import BadgeContainer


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
    if db.MILESTONES and not self.announcements.is_running():
      self.announcements.start()

  def cog_unload(self):
    self.announcements.cancel()
    if self.launcher:
      self.launcher.stop()

  @tasks.loop(minutes=1)
  async def announcements(self):
    """Only approved milestones can produce a public notice."""
    channel = self.bot.get_channel(get_channel_id("holodeck-4"))
    if not channel:
      return
    async with AgimusDB(dictionary=True) as cursor:
      await cursor.execute("""SELECT owner_id, milestone FROM holo_accomplishments
                              WHERE announced_at IS NULL ORDER BY earned_at LIMIT 10""")
      pending = await cursor.fetchall()
    for row in pending:
      key = row["milestone"]
      if key not in db.MILESTONES:
        continue
      owner = discord.Object(id=int(row["owner_id"]))
      card = BadgeContainer(color=GOLD)
      heading(card, "Holodeck Accomplishment!")
      card.add_text(f"<@{owner.id}> unlocked **{db.MILESTONES[key][1]['title']}**!")
      card.add_row(OpenHolodeck())
      await channel.send(view=public(card), allowed_mentions=discord.AllowedMentions(users=[owner], roles=False, everyone=False))
      async with AgimusDB() as cursor:
        await cursor.execute("""UPDATE holo_accomplishments SET announced_at=CURRENT_TIMESTAMP
                                WHERE owner_id=%s AND milestone=%s""", (row["owner_id"], key))
