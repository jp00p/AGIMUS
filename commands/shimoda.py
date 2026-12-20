import discord

from common.discord_bot import bot
from views.shimoda import ShimodaModal


@bot.slash_command(
  name="shimoda",
  description="Nominate a character for an episode's Drunk Shimoda poll!"
)
async def shimoda(ctx:discord.ApplicationContext):
  modal = ShimodaModal(title="Drunk Shimoda Nomination")
  await ctx.send_modal(modal)
