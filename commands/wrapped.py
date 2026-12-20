
import discord

from common.config_utils import config
from common.discord_bot import bot
from utils.settings_utils import db_get_current_xp_enabled_value
from wrapped import storage
from wrapped.presentation import notice_embed
from views.wrapped import WrappedSession


@bot.slash_command(name="wrapped", description="Open your AGIMUS Wrapped recap.")
async def wrapped(ctx: discord.ApplicationContext):
  await ctx.defer(ephemeral=True)
  if ctx.guild is None or ctx.guild != getattr(bot, "current_guild", None):
    return await ctx.followup.send(embed=notice_embed("Open your recap aboard The Hood."), ephemeral=True)
  if not await db_get_current_xp_enabled_value(ctx.author.id):
    return await ctx.followup.send(
      embed=notice_embed("Wrapped is available to crew with XP enabled in `/settings`."), ephemeral=True
    )
  year = config["commands"]["wrapped"]["year"]
  scan = await storage.latest_scan(ctx.guild.id, year)
  if not scan:
    return await ctx.followup.send(
      embed=notice_embed(
        f"The {year} Wrapped recap hasn't been published yet.", color=discord.Color.blurple()
      ),
      ephemeral=True,
    )
  session = WrappedSession(scan, ctx.author)
  pages = await session.pages(ctx.author)
  if not pages:
    return await ctx.followup.send(
      embed=notice_embed(f"No recorded activity for your {scan['recap_year']} recap."), ephemeral=True
    )
  await session.show(ctx.interaction, pages, next(iter(pages)))
