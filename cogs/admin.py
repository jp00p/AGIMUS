import os
from datetime import datetime

import discord

from discord import option
from discord.ext import commands

from common.logs import logger
from queries.orchids import MAX_ORCHID_BALANCE
from wrapped.presentation import notice_embed
from wrapped.scan import start_scan
from wrapped.sources import FIRST_YEAR, PACIFIC
from queries.trade_transactions import TradeConflict
from utils import admin_access
from services.badges import admin_ops as badges
from services.crystals import admin_ops as crystals
from services.echelon import admin_ops as echelon
from services.holodeck import admin_ops as holodeck
from services.tongo import admin_ops as tongo


def audit(ctx, result):
  options = ctx.selected_options or []
  fields = {entry["name"]: entry.get("value") for entry in options if entry["name"] != "reason"}
  logger.info(f"Zed Ops {ctx.command} actor={ctx.author.id} interaction={ctx.interaction.id} options={fields} result={result}")


def private_response(ctx):
  async def respond(content=None, **kwargs):
    embed = kwargs.get("embed")
    audit(ctx, embed.title if embed else content)
    return await ctx.respond(content, ephemeral=True, **kwargs)
  return respond


async def member_action(ctx, user, operation):
  await ctx.defer(ephemeral=True)
  if user.bot or user.guild != ctx.guild:
    return await ctx.respond("Select a member of this server.", ephemeral=True)
  try:
    result = await operation()
  except TradeConflict as error:
    return await ctx.respond(str(error), ephemeral=True)
  audit(ctx, "History viewed" if ctx.command.name == "holo_history" else result)
  await ctx.respond(f"{user.mention} • {result}", ephemeral=True, allowed_mentions=discord.AllowedMentions.none())


class Admin(commands.Cog):
  def __init__(self, bot):
    self.bot = bot

  admin_group = discord.SlashCommandGroup('zed_ops', 'Admin-only commands for Badge and Tongo Management.')

  @admin_group.command(name="scan_year", description="Build or resume the annual yearly stats snapshot.")
  @option("year", int, description="The year to scan.", required=True, min_value=FIRST_YEAR)
  @option("refresh", bool, description="Update a published year using retained channel history.", default=False)
  @option("full_rebuild", bool, description="Rescan the entire year, including reactions on older posts.", default=False)
  @commands.check(admin_access.authorized)
  async def scan_year(
    self, ctx: discord.ApplicationContext, year: int, refresh: bool = False, full_rebuild: bool = False
  ):
    await ctx.defer(ephemeral=True)
    title = "AGIMUS Wrapped - Year Scan"
    if ctx.guild is None or ctx.guild != getattr(self.bot, "current_guild", None):
      return await ctx.followup.send(
        embed=notice_embed("Run this command aboard The Hood.", title=title), ephemeral=True
      )
    if not FIRST_YEAR <= year <= datetime.now(PACIFIC).year:
      return await ctx.followup.send(
        embed=notice_embed(f"Choose a recap year from {FIRST_YEAR} through the current year.", title=title),
        ephemeral=True,
      )
    status = await start_scan(ctx.guild, year, refresh, full_rebuild)
    audit(ctx, status)
    await ctx.followup.send(
      embed=notice_embed(status, title=title, color=discord.Color.blurple()), ephemeral=True
    )

  @admin_group.command(name='set_bonus_xp', description='(ADMIN RESTRICTED)')
  @option('enabled', bool, description='Enabled', required=True)
  @option('bonus', int, description='Bonus', required=False)
  @commands.check(admin_access.authorized)
  async def set_bonus_xp(self, ctx: discord.ApplicationContext, enabled: bool, bonus: int):
    return await echelon.set_bonus_xp(private_response(ctx), enabled, bonus)

  @admin_group.command(name='grant_random_badges', description='(ADMIN RESTRICTED) Grant random badges to a user.')
  @option('prestige', int, description='Prestige Tier', required=True, autocomplete=badges.autocomplete_prestige_for_user)
  @option('user', discord.User, description='The user to receive a random badge.', required=True)
  @option(
    'public',
    bool,
    description='Show to public?',
    required=True,
    choices=[
      discord.OptionChoice(
        name='No',
        value=False
      ),
      discord.OptionChoice(
        name='Yes',
        value=True
      )
    ]
  )
  @option('reason', str, description='Reason for Grant', required=False)
  @option('number', int, description='How many distinct random badges to grant.', default=1, min_value=1)
  @commands.check(admin_access.authorized)
  async def grant_random_badges(self, ctx, user: discord.User, prestige: int, public: bool, reason: str = None, number: int = 1):
    await ctx.defer(ephemeral=True)
    return await badges.grant_random_badges(private_response(ctx), user, prestige, public, reason, number)

  @admin_group.command(name='grant_specific_badge', description='(ADMIN RESTRICTED) Grant a specific badge to a user.')
  @option('user', discord.User, description='The user to receive the badge.', required=True)
  @option('prestige', int, description='Prestige Tier', required=True, autocomplete=badges.autocomplete_prestige_for_user)
  @option('badge', int, description='Badge', required=True, autocomplete=badges.autocomplete_all_badges)
  @option(
    'public',
    bool,
    description='Show to public?',
    required=True,
    choices=[
      discord.OptionChoice(
        name='No',
        value=False
      ),
      discord.OptionChoice(
        name='Yes',
        value=True
      )
    ]
  )
  @option('reason', str, description='Reason for Grant', required=False)
  @commands.check(admin_access.authorized)
  async def grant_specific_badge(self, ctx, user: discord.User, prestige: str, badge: str, public: bool, reason: str):
    await ctx.defer(ephemeral=True)
    return await badges.grant_specific_badge(private_response(ctx), user, prestige, badge, public, reason)

  @admin_group.command(
    name='grant_random_crystals',
    description='(ADMIN RESTRICTED) Grant X random Crystals to a user at a specific rarity.'
  )
  @option('user', discord.User, description='The user to receive Crystals.', required=True)
  @option(
    'rarity_rank',
    int,
    description='Crystal rarity rank.',
    required=True,
    choices=[
      discord.OptionChoice(name='Common (1)', value=1),
      discord.OptionChoice(name='Uncommon (2)', value=2),
      discord.OptionChoice(name='Rare (3)', value=3),
      discord.OptionChoice(name='Legendary (4)', value=4),
      discord.OptionChoice(name='Mythic (5)', value=5)
    ]
  )
  @option('amount', int, description='How many to grant.', required=True, min_value=1, max_value=250)
  @commands.check(admin_access.authorized)
  async def grant_random_crystals(self, ctx: discord.ApplicationContext, user: discord.User, rarity_rank: int, amount: int):
    await ctx.defer(ephemeral=True)
    return await crystals.grant_random_crystals(private_response(ctx), user, rarity_rank, amount)

  @admin_group.command(name='transfer_badge_instance', description='(ADMIN RESTRICTED) Transfer a specific badge instance to a user.')
  @option('badge_instance_id', int, description='The ID of the badge instance to transfer')
  @option('to_user', discord.Member, description='User who should receive the badge')
  @commands.check(admin_access.authorized)
  async def admin_transfer_badge_instance(self, ctx, badge_instance_id: int, to_user: discord.Member):
    await ctx.defer(ephemeral=True)
    return await badges.admin_transfer_badge_instance(private_response(ctx), badge_instance_id, to_user)

  @admin_group.command(name='grant_crystal_buffer_patterns', description='(ADMIN RESTRICTED) Grant Pattern Buffers to a user.')
  @option('user', discord.User, description='The user to receive buffers.', required=True)
  @option('amount', int, description='How many to grant.', required=True, min_value=1, max_value=50)
  @commands.check(admin_access.authorized)
  async def grant_crystal_buffer_patterns(self, ctx, user: discord.User, amount: int):
    await ctx.defer(ephemeral=True)
    return await echelon.grant_crystal_buffer_patterns(private_response(ctx), user, amount)

  @admin_group.command(name="grant_tuvix_orchids", description="(ADMIN RESTRICTED) Grant Tuvix Orchids to a user.")
  @option("user", discord.User, description="The user to receive the Orchids.", required=True)
  @option("amount", int, description="How many to grant.", required=True, min_value=1, max_value=MAX_ORCHID_BALANCE)
  @commands.check(admin_access.authorized)
  async def grant_tuvix_orchids(self, ctx: discord.ApplicationContext, user: discord.User, amount: int):
    await ctx.defer(ephemeral=True)
    return await crystals.grant_tuvix_orchids(private_response(ctx), ctx.interaction.id, user, amount)

  @admin_group.command(name='check_tongo_games', description='(ADMIN RESTRICTED) Check recent Tongo games with details.')
  @commands.check(admin_access.authorized)
  async def check_tongo_games(self, ctx):
    await ctx.defer(ephemeral=True)
    view = await tongo.check_tongo_games(self.bot, ctx.author.id)
    await ctx.interaction.edit_original_response(view=view)

  @admin_group.command(name='examine_tongo_continuum', description='(ADMIN RESTRICTED) View the full details of the Tongo Continuum.')
  @commands.check(admin_access.authorized)
  async def debug_tongo_pot(self, ctx: discord.ApplicationContext):
    await ctx.defer(ephemeral=True)
    view = await tongo.debug_tongo_pot(self.bot, ctx.author.id)
    await ctx.interaction.edit_original_response(view=view)

  @admin_group.command(name='manage_tongo_game_players', description="(ADMIN RESTRICTED) Manage a given Tongo Game's players.")
  @option('game_id', int, description='Game.', required=True)
  @commands.check(admin_access.authorized)
  async def manage_tongo_game_players(self, ctx: discord.ApplicationContext, game_id: int):
    await ctx.defer(ephemeral=True)
    view = await tongo.manage_tongo_game_players(self.bot, game_id)
    await ctx.interaction.edit_original_response(view=view)

  @admin_group.command(name='set_tongo_game_status', description='(ADMIN RESTRICTED) Manually set the status of a Tongo game.')
  @option('game_id', int, description='The ID of the Tongo game.', required=True)
  @option('status', str, description='The new status.', required=True, choices=[
    discord.OptionChoice(name='Open', value='open'),
    discord.OptionChoice(name='In Progress', value='in_progress'),
    discord.OptionChoice(name='Resolved', value='resolved'),
    discord.OptionChoice(name='Cancelled', value='cancelled')
  ])
  @commands.check(admin_access.authorized)
  async def set_tongo_game_status(self, ctx, game_id: int, status: str):
    await ctx.defer(ephemeral=True)
    card = await tongo.set_tongo_game_status(game_id, status)
    audit(ctx, card.title)
    await ctx.interaction.edit_original_response(view=card.view())

  @admin_group.command(name='clear_crystal_effects_cache', description='(ADMIN RESTRICTED) Clear the Crystal effects disk cache')
  @commands.check(admin_access.authorized)
  async def clear_crystal_images_cache(self, ctx):
    return await crystals.clear_crystal_images_cache(private_response(ctx))

  @admin_group.command(
    name='grant_founders_bucket',
    description="(ADMIN RESTRICTED) Grant Founders' Bucket to all users with the Founders role."
  )
  @option(
    'dry_run',
    bool,
    description='Preview recipients without granting badges.',
    required=False,
    default=True
  )
  @commands.check(admin_access.authorized)
  async def grant_founders_bucket(self, ctx: discord.ApplicationContext, dry_run: bool = True):
    await ctx.defer(ephemeral=True)
    return await badges.grant_founders_bucket(private_response(ctx), ctx.guild, dry_run)

  if os.getenv("AGIMUS_MISSION_TESTING") == "1":
    @admin_group.command(name="clear_recovery", description="Clear all Away Mission rest and injury cooldowns for a member.")
    @option("user", discord.Member, description="Member whose resting and injured Holos should return to duty.")
    @commands.check(admin_access.authorized)
    async def clear_recovery(self, ctx, user: discord.Member):
      await member_action(ctx, user, lambda: holodeck.clear_recovery(str(user.id)))

    @admin_group.command(name="trigger_checkpoint", description="Advance an active Away Mission to its checkpoint.")
    @option("user", str, description="Choose a member with an active Away Mission.", autocomplete=holodeck.checkpoint_choices)
    @option("checkpoint", str, choices=["Safe", "Moderate", "Risky"], required=False,
            description="Set the checkpoint decision, replacing any saved choice on completion.")
    @option("trait_interaction", bool, required=False,
            description="Force an eligible trait scene or suppress it. Omit to keep the launch roll.")
    @commands.check(admin_access.authorized)
    async def trigger_checkpoint(self, ctx, user: str, checkpoint=None, trait_interaction=None):
      await self.mission_action(ctx, user, holodeck.trigger_checkpoint, checkpoint, trait_interaction)

    @admin_group.command(name="complete_mission", description="Settle an active Away Mission immediately. Overrides affect real inventory.")
    @option("user", str, description="Choose a member with an active Away Mission.", autocomplete=holodeck.mission_choices)
    @option("injury", bool, description="Force or prevent one injury. Omit for normal odds.", required=False)
    @option("deaths", int, description="Exact number of permanent Holo losses. Omit for normal odds.", min_value=0, max_value=3, required=False)
    @option("recruitment", bool, description="Force or prevent a recruit. Omit for normal odds.", required=False)
    @option("checkpoint", str, choices=["Safe", "Moderate", "Risky"], required=False,
            description="Set the checkpoint decision, replacing any saved choice on completion.")
    @option("trait_interaction", bool, required=False,
            description="Force an eligible trait scene or suppress it. Omit to keep the launch roll.")
    @commands.check(admin_access.authorized)
    async def complete_mission(self, ctx, user: str, injury=None, deaths=None, recruitment=None,
                               checkpoint=None, trait_interaction=None):
      overrides = {k: v for k, v in dict(
        injury=injury, deaths=deaths, recruitment=recruitment, checkpoint=checkpoint,
        trait_interaction=trait_interaction).items() if v is not None}
      await self.mission_action(ctx, user, holodeck.complete_mission, overrides)

  async def mission_action(self, ctx, user, action, *args):
    owner, _, mission = user.partition(":")
    member = ctx.guild.get_member(int(owner)) if owner.isascii() and owner.isdigit() else None
    if not member or not mission.isascii() or not mission.isdigit():
      return await ctx.respond("Choose a member from the active mission list.", ephemeral=True)
    await member_action(ctx, member, lambda: action(member, int(mission), ctx.author.id, *args))

  @admin_group.command(name="grant_holo_enhancements", description="Grant Universal Upgrade Units.")
  @option("user", discord.Member, description="Target member.")
  @option("amount", int, description="Universal Upgrade Units to grant.", min_value=1, max_value=1000000)
  @commands.check(admin_access.authorized)
  async def grant_holo_enhancements(self, ctx, user: discord.Member, amount: int):
    await member_action(ctx, user, lambda: holodeck.grant_enhancements(
      str(user.id), str(ctx.author.id), ctx.interaction.id, amount))

  @admin_group.command(name="grant_random_holos", description="Grant random Holos from To Boldly Go without spending Pattern Buffers.")
  @option("user", discord.Member, description="Target member.")
  @option("number", int, description="Number of random Holos to grant.", min_value=1, max_value=100)
  @commands.check(admin_access.authorized)
  async def grant_random_holos(self, ctx, user: discord.Member, number: int):
    await member_action(ctx, user, lambda: holodeck.grant_random_holos(
      str(user.id), str(ctx.author.id), ctx.interaction.id, number))

  @admin_group.command(name="grant_holo", description="Grant copies of a Holo.")
  @option("user", discord.Member, description="Target member.")
  @option("holo", str, description="Search by Holo, character, series, or rarity.", autocomplete=holodeck.choices)
  @option("copies", int, description="Number of copies to grant.", min_value=1, max_value=100, default=1)
  @commands.check(admin_access.authorized)
  async def grant_holo(self, ctx, user: discord.Member, holo: str, copies: int = 1):
    await member_action(ctx, user, lambda: holodeck.change(str(user.id), str(ctx.author.id), ctx.interaction.id, "grant", holo, copies=copies))

  @admin_group.command(name="remove_holo", description="Preview or remove one copy of a Holo.")
  @option("user", discord.Member, description="Target member.")
  @option("holo", str, description="Search by Holo, character, series, or rarity.", autocomplete=holodeck.choices)
  @option("confirm", bool, description="Apply removal. Defaults to preview.", default=False)
  @commands.check(admin_access.authorized)
  async def remove_holo(self, ctx, user: discord.Member, holo: str, confirm: bool = False):
    await member_action(ctx, user, lambda: holodeck.change(str(user.id), str(ctx.author.id), ctx.interaction.id, "remove", holo, confirm=confirm))

  @admin_group.command(name="inspect_holo", description="Check ownership, Prime, Wishlist, and lineup status.")
  @option("user", discord.Member, description="Target member.")
  @option("holo", str, description="Search by Holo, character, series, or rarity.", autocomplete=holodeck.choices)
  @commands.check(admin_access.authorized)
  async def inspect_holo(self, ctx, user: discord.Member, holo: str):
    await member_action(ctx, user, lambda: holodeck.change(str(user.id), str(ctx.author.id), ctx.interaction.id, "inspect", holo))

  @admin_group.command(name="set_xp", description="Enable or disable XP earning for a member.")
  @option("user", discord.Member, description="Target member.")
  @option("enabled", bool, description="Enable XP earning for this member.")
  @commands.check(admin_access.authorized)
  async def set_xp(self, ctx, user: discord.Member, enabled: bool):
    await member_action(ctx, user, lambda: echelon.set_xp(str(user.id), enabled))

  @admin_group.command(name="holo_history", description="Review Holo acquisitions, trades, and admin removals, newest first.")
  @option("user", discord.Member, description="Target member.")
  @option("holo", str, description="Filter by variant, including previously owned Holos.", autocomplete=holodeck.choices, required=False)
  @option("page", int, description="History page, starting at 1.", min_value=1, default=1)
  @commands.check(admin_access.authorized)
  async def holo_history(self, ctx, user: discord.Member, holo: str = None, page: int = 1):
    await member_action(ctx, user, lambda: holodeck.change(str(user.id), str(ctx.author.id), ctx.interaction.id, "history", holo, page=page))

  @admin_group.command(name="set_level_up_mentions", description="Enable or disable level-up and Badge Award pings.")
  @option("user", discord.Member, description="Target member.")
  @option("enabled", bool, description="Enable notification pings for this member.")
  @commands.check(admin_access.authorized)
  async def set_level_up_mentions(self, ctx, user: discord.Member, enabled: bool):
    await member_action(ctx, user, lambda: echelon.set_level_up_mentions(str(user.id), enabled))
