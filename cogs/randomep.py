
import discord
from discord.ext import commands

from queries.randomep import db_get_user_randomep_shows
from views.randomep import RandomEpSelectView


class RandomEp(commands.Cog):
  def __init__(self, bot):
    self.bot = bot

  @commands.slash_command(
    name="randomep",
    description="Select your shows and roll for a random episode!"
  )
  async def randomep(self, ctx: discord.ApplicationContext):
    await ctx.defer(ephemeral=True)

    selected_shows = await db_get_user_randomep_shows(ctx.author.id)

    view = RandomEpSelectView(self, ctx.author.id, selected_shows)
    embed = discord.Embed(
      title="🎲 Random Episode 🎲",
      description="Choose one or more shows!",
      color=discord.Color.dark_purple()
    )
    embed.set_footer(text="Your selections will be saved for the next time you use the command!")

    await ctx.followup.send(embed=embed, view=view, ephemeral=True)
