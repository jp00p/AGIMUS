import random
from io import BytesIO
from datetime import datetime
from collections import defaultdict

import discord
from discord import option
from discord.ext import commands

from common.config_utils import config
from common.logs import logger
from handlers.echelon_xp import post_badge_grant_embed
from queries.badge_info import db_get_all_badge_info, db_get_badge_info_by_id
from queries.badge_instances import (
  db_get_badge_instance_by_badge_info_id,
  db_get_badge_instance_by_id,
)
from queries.crystal_instances import (
  db_get_crystal_rank_by_rarity_rank,
  db_get_user_crystal_buffer_count,
  db_increment_user_crystal_buffer,
  db_select_random_crystal_type_by_rarity_rank,
)
from queries.echelon_xp import db_get_echelon_progress
from queries.orchids import MAX_ORCHID_BALANCE, db_grant_tuvix_orchids
from queries.server_settings import db_set_bonus_xp, db_toggle_bonus_xp
from queries.tongo import (
  grant_tongo_badge,
  db_get_full_continuum_badges,
  db_get_game_by_id,
  db_get_players_for_game,
  db_get_rewards_for_game,
  db_get_tongo_refund_users,
  db_has_tongo_payout,
  db_get_throws_for_game,
  db_remove_from_continuum,
  db_refund_tongo_players,
  db_update_game_status,
)
from utils.badge_instances import create_new_badge_instance, transfer_badge_instance
from utils.check_user_access import user_check
from utils.crystal_effects import delete_crystal_effects_cache
from utils.crystal_instances import create_new_crystal_instance
from queries.wishlists import db_get_active_wants
from utils.database import AgimusDB, AgimusTransactionDB
from utils.exception_logger import log_manual_exception
from utils.prestige import PRESTIGE_TIERS
from utils.settings_utils import db_get_current_xp_enabled_value
from utils.string_utils import strip_bullshit
from utils.tongo_views import TongoCard, TongoPaginator
from wrapped.presentation import notice_embed
from wrapped.scan import start_scan
from wrapped.sources import FIRST_YEAR, PACIFIC


async def can_grant_orchids(ctx):
  """Inherit Pattern Buffer grant permissions unless an Orchid policy is configured."""
  policies = config["commands"]
  policy = policies.get("zed_ops grant_tuvix_orchids", policies.get("zed_ops grant_crystal_buffer_patterns", {}))
  if policy.get("enabled", True) and ctx.author.id in (policy.get("allowed_user_ids") or []):
    return True
  await ctx.respond("That command is restricted.", ephemeral=True)
  return False


async def grant_random_badges(user_id, prestige, number):
  """Grant the full requested batch or leave the recipient's inventory untouched."""
  async with AgimusTransactionDB(dictionary=True) as db:
    await db.begin()
    # Serialize concurrent random grants to the same recipient before reading inventory.
    await db.execute("SELECT discord_id FROM users WHERE discord_id = %s FOR UPDATE", (user_id,))
    await db.fetchone()
    await db.execute("""
      SELECT bi.id, bi.badge_name FROM badge_info bi
      WHERE NOT EXISTS (
        SELECT 1 FROM badge_instances b
        WHERE b.badge_info_id = bi.id AND b.owner_discord_id = %s
          AND b.prestige_level = %s AND b.active = TRUE
      )
    """, (user_id, prestige))
    candidates = await db.fetchall()
    if len(candidates) < number:
      await db.rollback()
      return [], len(candidates)

    wants = await db_get_active_wants(user_id, prestige, cursor=db)
    wanted_ids = {row["badge_info_id"] for row in wants}
    grants = []
    for badge in random.sample(candidates, number):
      wanted = badge["id"] in wanted_ids
      instance_id = await grant_tongo_badge(db, user_id, badge["id"], prestige, "admin", locked=wanted)
      grants.append((badge["badge_name"], instance_id, wanted))
    await db.commit()
  return grants, len(candidates)


class Admin(commands.Cog):
  def __init__(self, bot):
    self.bot = bot

  async def autocomplete_prestige_for_user(ctx: discord.AutocompleteContext):
    target_user_id = ctx.options.get('user')
    if not target_user_id:
      return [discord.OptionChoice(name='Standard', value=0)]

    progress = await db_get_echelon_progress(int(target_user_id))
    max_prestige = progress['current_prestige_tier'] if progress else 0
    return [discord.OptionChoice(name=PRESTIGE_TIERS[i], value=str(i)) for i in range(max_prestige + 1)]

  async def autocomplete_all_badges(ctx: discord.AutocompleteContext):
    badge_records = await db_get_all_badge_info()
    choices = [
      discord.OptionChoice(
        name=b['badge_name'],
        value=str(b['id'])
      )
      for b in badge_records if strip_bullshit(ctx.value.lower()) in strip_bullshit(b['badge_name'].lower())
    ]
    return choices

  admin_group = discord.SlashCommandGroup('zed_ops', 'Admin-only commands for Badge and Tongo Management.')

  @admin_group.command(name="scan_year", description="Build or resume the annual yearly stats snapshot.")
  @option("year", int, description="The year to scan.", required=True, min_value=FIRST_YEAR)
  @option("refresh", bool, description="Update a published year using retained channel history.", default=False)
  @option("full_rebuild", bool, description="Rescan the entire year, including reactions on older posts.", default=False)
  @commands.check(user_check)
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
    await ctx.followup.send(
      embed=notice_embed(status, title=title, color=discord.Color.blurple()), ephemeral=True
    )

  @admin_group.command(name='set_bonus_xp', description='(ADMIN RESTRICTED)')
  @option('enabled', bool, description='Enabled', required=True)
  @option('bonus', int, description='Bonus', required=False)
  @commands.check(user_check)
  async def set_bonus_xp(self, ctx: discord.ApplicationContext, enabled: bool, bonus: int):
    await db_toggle_bonus_xp(enabled)
    bonus_set = None
    if bonus is not None:
      await db_set_bonus_xp(bonus)
      bonus_set = bonus
    else:
      bonus_set = 2
      await db_set_bonus_xp(2)

    embed = discord.Embed(
      title='Bonus XP Has Been Set/Reset',
      description='Custom Bonus Updated',
      color=discord.Color.blurple()
    )
    embed.add_field(name='Enabled', value=f"{'On' if enabled else 'Off'}")
    embed.add_field(name='Bonus Amount', value=f"{bonus_set}")

    await ctx.respond(
      embed=embed,
      ephemeral=True
    )

  @admin_group.command(name='grant_random_badges', description='(ADMIN RESTRICTED) Grant random badges to a user.')
  @option('prestige', int, description='Prestige Tier', required=True, autocomplete=autocomplete_prestige_for_user)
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
  @commands.check(user_check)
  async def grant_random_badges(self, ctx, user: discord.User, prestige: int, public: bool, reason: str = None, number: int = 1):
    await ctx.defer(ephemeral=True)
    prestige = int(prestige)
    grants, available = await grant_random_badges(str(user.id), prestige, number)
    if not grants:
      embed = discord.Embed(
        title="Not Enough Eligible Badges",
        description=f"{user.mention} has **{available}** eligible badges at **{PRESTIGE_TIERS[prestige]}**. Requested **{number}**. No badges were granted.",
        color=discord.Color.red()
      )
      return await ctx.respond(embed=embed, ephemeral=True)

    lines = [f"{name} [{instance_id}]" for name, instance_id, _ in grants]
    noun = "Badge" if number == 1 else "Badges"
    summary = f"Granted **{number} {noun.lower()}** to {user.mention} at **{PRESTIGE_TIERS[prestige]}**."
    details = "\n".join(lines)
    embed = discord.Embed(title=f"Random {noun} Granted", description=summary, color=discord.Color.green())
    if len((summary + "\n\n" + details).encode("utf-16-le")) <= 8192:
      embed.description += "\n\n" + details
      await ctx.respond(embed=embed, ephemeral=True)
    else:
      receipt = discord.File(BytesIO(details.encode("utf-8")), filename="granted_badges.txt")
      await ctx.respond(embed=embed, file=receipt, ephemeral=True)

    if public:
      for _, instance_id, wanted in grants:
        badge = await db_get_badge_instance_by_id(instance_id)
        badge["was_on_wishlist"] = wanted
        await post_badge_grant_embed(user, badge, reason=reason)

  @admin_group.command(name='grant_specific_badge', description='(ADMIN RESTRICTED) Grant a specific badge to a user.')
  @option('user', discord.User, description='The user to receive the badge.', required=True)
  @option('prestige', int, description='Prestige Tier', required=True, autocomplete=autocomplete_prestige_for_user)
  @option('badge', int, description='Badge', required=True, autocomplete=autocomplete_all_badges)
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
  @commands.check(user_check)
  async def grant_specific_badge(self, ctx, user: discord.User, prestige: str, badge: str, public: bool, reason: str):
    await ctx.defer(ephemeral=True)
    prestige = int(prestige)
    badge_info = await db_get_badge_info_by_id(badge)

    if not badge_info:
      embed = discord.Embed(
        title='Badge Not Found',
        description='No badge found for that selection.',
        color=discord.Color.red()
      )
      return await ctx.respond(embed=embed, ephemeral=True)

    existing = await db_get_badge_instance_by_badge_info_id(user.id, badge_info['id'], prestige)
    if existing:
      embed = discord.Embed(
        title='Already Owned',
        description=f"{user.mention} already owns **{badge_info['badge_name']}** at **{PRESTIGE_TIERS[prestige]}**.",
        color=discord.Color.orange()
      )
      return await ctx.respond(embed=embed, ephemeral=True)

    new_badge = await create_new_badge_instance(user.id, badge_info['id'], prestige, event_type='admin')
    if public:
      await post_badge_grant_embed(user, new_badge, reason=reason)

    embed = discord.Embed(
      title='Badge Granted',
      description=f"Granted **{badge_info['badge_name']}** to {user.mention} at **{PRESTIGE_TIERS[prestige]}** [{new_badge['badge_instance_id']}].",
      color=discord.Color.green()
    )
    await ctx.respond(embed=embed, ephemeral=True)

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
  @commands.check(user_check)
  async def grant_random_crystals(self, ctx: discord.ApplicationContext, user: discord.User, rarity_rank: int, amount: int):
    await ctx.defer(ephemeral=True)

    user_discord_id = str(user.id)

    counts_by_type: dict[str, int] = {}
    created_ids: list[int] = []

    for _ in range(amount):
      crystal_type = await db_select_random_crystal_type_by_rarity_rank(rarity_rank)
      if not crystal_type:
        embed = discord.Embed(
          title='No Crystal Types Found',
          description=f"No Crystal types exist for rarity rank `{rarity_rank}`.",
          color=discord.Color.red()
        )
        return await ctx.respond(embed=embed, ephemeral=True)

      created = await create_new_crystal_instance(
        user_discord_id,
        crystal_type['id'],
        event_type='admin'
      )

      created_ids.append(created['crystal_instance_id'])
      key = created.get('crystal_name') or f"Type {crystal_type['id']}"
      counts_by_type[key] = counts_by_type.get(key, 0) + 1

    rarity = await db_get_crystal_rank_by_rarity_rank(rarity_rank)
    rarity_name = rarity['name'] if rarity else f"Rank {rarity_rank}"
    rarity_emoji = rarity.get('emoji') if rarity else None

    embed = discord.Embed(
      title='Crystals Granted',
      description=f'Granted **{amount}** {rarity_name} Crystal(s) to {user.mention}.',
      color=discord.Color.green()
    )

    if rarity_emoji:
      embed.add_field(name='Rarity', value=f"{rarity_emoji} {rarity_name}", inline=True)
    else:
      embed.add_field(name='Rarity', value=rarity_name, inline=True)

    embed.add_field(name='Created', value=str(len(created_ids)), inline=True)

    top = sorted(counts_by_type.items(), key=lambda kv: (-kv[1], kv[0].lower()))
    lines = []
    for name, cnt in top[:15]:
      lines.append(f"{cnt}x {name}")
    if len(top) > 15:
      lines.append(f"...and {len(top) - 15} more types")

    if lines:
      embed.add_field(name='Breakdown', value='\n'.join(lines), inline=False)

    await ctx.respond(embed=embed, ephemeral=True)

  @admin_group.command(name='transfer_badge_instance', description='(ADMIN RESTRICTED) Transfer a specific badge instance to a user.')
  @option('badge_instance_id', int, description='The ID of the badge instance to transfer')
  @option('to_user', discord.Member, description='User who should receive the badge')
  @commands.check(user_check)
  async def admin_transfer_badge_instance(self, ctx, badge_instance_id: int, to_user: discord.Member):
    await ctx.defer(ephemeral=True)

    instance = await db_get_badge_instance_by_id(badge_instance_id)
    if not instance:
      return await ctx.respond(embed=discord.Embed(
        title='Badge Not Found',
        description=f'Badge instance ID `{badge_instance_id}` does not exist.',
        color=discord.Color.red()
      ), ephemeral=True)

    existing = await db_get_badge_instance_by_badge_info_id(
      to_user.id,
      instance['badge_info_id'],
      instance['prestige_level']
    )
    if existing:
      return await ctx.respond(embed=discord.Embed(
        title='Transfer Blocked',
        description=f"{to_user.mention} already owns **{instance['badge_name']}** at the {PRESTIGE_TIERS[instance['prestige_level']]} Prestige Tier.",
        color=discord.Color.red()
      ), ephemeral=True)

    try:
      await transfer_badge_instance(badge_instance_id, to_user.id, event_type='admin')
      await db_remove_from_continuum(badge_instance_id)

      embed = discord.Embed(
        title='Badge Transferred',
        description=(
          f"Badge `{instance['badge_name']} {PRESTIGE_TIERS[instance['prestige_level']]}` (ID `{badge_instance_id}`) has been transferred to {to_user.mention}.\n"
          'Status set to `active`. Removed from Continuum if present.'
        ),
        color=discord.Color.green()
      )
      await ctx.respond(embed=embed, ephemeral=True)

    except Exception as e:
      await log_manual_exception(e, 'Error transfering badge via admin command')
      return await ctx.respond(embed=discord.Embed(
        title='Error',
        description='An unexpected error occurred while transferring the badge.',
        color=discord.Color.orange()
      ), ephemeral=True)

  @admin_group.command(name='grant_crystal_buffer_patterns', description='(ADMIN RESTRICTED) Grant Crystal pattern buffers to a user.')
  @option('user', discord.User, description='The user to receive buffers.', required=True)
  @option('amount', int, description='How many to grant.', required=True, min_value=1, max_value=50)
  @commands.check(user_check)
  async def grant_crystal_buffer_patterns(self, ctx, user: discord.User, amount: int):
    await ctx.defer(ephemeral=True)

    user_discord_id = str(user.id)
    await db_increment_user_crystal_buffer(user_discord_id, amount)

    new_total = await db_get_user_crystal_buffer_count(user_discord_id)

    embed = discord.Embed(
      title='Pattern Buffer(s) Granted',
      description=(
        f'Granted {amount} Crystal Pattern Buffer(s) to {user.mention}.\n\n'
        f'They now have **{new_total}** total.'
      ),
      color=discord.Color.blue()
    )
    await ctx.respond(embed=embed, ephemeral=True)

  @admin_group.command(name="grant_tuvix_orchids", description="(ADMIN RESTRICTED) Grant Tuvix Orchids to a user.")
  @option("user", discord.User, description="The user to receive the Orchids.", required=True)
  @option("amount", int, description="How many to grant.", required=True, min_value=1, max_value=MAX_ORCHID_BALANCE)
  @commands.check(can_grant_orchids)
  async def grant_tuvix_orchids(self, ctx: discord.ApplicationContext, user: discord.User, amount: int):
    await ctx.defer(ephemeral=True)
    total, error = await db_grant_tuvix_orchids(str(user.id), amount, ctx.interaction.id)
    if error:
      await ctx.respond(error, ephemeral=True)
      return

    logger.info(f"Admin {ctx.author.id} granted {amount} Tuvix Orchids to {user.id} (interaction {ctx.interaction.id}).")
    reward = "Tuvix Orchid" if amount == 1 else "Tuvix Orchids"
    username = discord.utils.escape_markdown(discord.utils.escape_mentions(user.name))
    embed = discord.Embed(
      title=f"{reward} Granted",
      description=f"Granted **{amount} {reward}** to **{username}**.\n\nNew balance: **{total}**",
      color=discord.Color.teal()
    )
    await ctx.respond(embed=embed, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

  @admin_group.command(name='check_tongo_games', description='(ADMIN RESTRICTED) Check recent Tongo games with details.')
  @commands.check(user_check)
  async def check_tongo_games(self, ctx):
    await ctx.defer(ephemeral=True)

    async with AgimusDB(dictionary=True) as db:
      sql = 'SELECT * FROM tongo_games ORDER BY created_at DESC LIMIT 3'
      await db.execute(sql)
      games = await db.fetchall()

    if not games:
      card = TongoCard(
        title='No Tongo Games Found',
        description='No Tongo games found.',
        color=discord.Color.orange()
      )
      return await ctx.interaction.edit_original_response(view=card.view())

    throws_by_game = defaultdict(lambda: defaultdict(list))
    for game in games:
      game_id = game['id']
      created_at = game['created_at']
      throw_rows = await db_get_throws_for_game(game_id, created_at)
      for row in throw_rows:
        throws_by_game[game_id][row['from_user_id']].append((row['badge_name'], row['badge_instance_id']))

    all_pages: list[TongoCard] = []

    for game in games:
      game_id = game['id']
      players = await db_get_players_for_game(game_id)
      rewards = await db_get_rewards_for_game(game_id)

      chair_user_id = game.get('chair_user_id')
      chair_name = f"<@{chair_user_id}>"
      try:
        if chair_user_id is not None:
          chair_member = await self.bot.current_guild.fetch_member(int(chair_user_id))
          chair_name = f"{chair_member.display_name} ({chair_member.mention})"
      except Exception:
        pass

      overview = TongoCard(
        title=f"Tongo Game ID: {game_id}",
        description=(
          f"Status: {game['status'].capitalize()}\n"
          f"Chair: {chair_name}\n"
          f"Created: {discord.utils.format_dt(game['created_at'], 'R')}\n"
          f"Players: {len(players)}\n"
          f"Rewards: {len(rewards)}"
        ),
        color=discord.Color.teal()
      )
      overview.footer = f"Game {game_id} | Overview"
      all_pages.append(overview)

      user_throws = throws_by_game.get(game_id, {})
      throw_user_ids = list(user_throws.keys())

      for i in range(0, len(throw_user_ids), 5):
        card = TongoCard(title=f'Badge Throws (Game {game_id})', color=discord.Color.teal())

        for uid in throw_user_ids[i:i + 5]:
          data = user_throws[uid]
          player_name = str(uid)

          try:
            member = await self.bot.current_guild.fetch_member(int(uid))
            player_name = f"{member.display_name} ({member.mention})"
          except Exception:
            pass

          value = '\n'.join(f"- {badge_name} [{instance_id}]" for badge_name, instance_id in data)
          card.sections.append((player_name, value or '*No badges*'))

        card.footer = f"Game {game_id} | Throws {i + 1}-{min(i + 5, len(throw_user_ids))}"
        all_pages.append(card)

      if rewards:
        rewards_by_user = defaultdict(list)
        for reward in rewards:
          rewards_by_user[reward['user_discord_id']].append(reward)

        reward_user_ids = list(rewards_by_user.keys())

        for i in range(0, len(reward_user_ids), 5):
          card = TongoCard(title=f'Game Rewards (Game {game_id})', color=discord.Color.teal())

          for uid in reward_user_ids[i:i + 5]:
            player_name = f"User ID: {uid}"
            try:
              player = await self.bot.current_guild.fetch_member(int(uid))
              player_name = f"{player.display_name} ({uid})"
            except Exception:
              pass

            entries = []
            for reward in rewards_by_user[uid]:
              badge_id = reward.get('badge_instance_id')
              crystal_id = reward.get('crystal_id')

              desc = ''
              if badge_id:
                badge_instance = await db_get_badge_instance_by_id(badge_id)
                if badge_instance:
                  desc += f"Badge {badge_id} - {badge_instance['badge_name']} (Prestige {badge_instance['prestige_level']})"
                else:
                  desc += f"Badge {badge_id} (Unknown)"
              if crystal_id:
                desc += f" + Crystal {crystal_id}"

              entries.append(desc or 'Unknown Reward')

            card.sections.append((player_name, '\n'.join(f"- {entry}" for entry in entries)))

          card.footer = f"Game {game_id} | Rewards {i + 1}-{min(i + 5, len(reward_user_ids))}"
          all_pages.append(card)

    paginator = TongoPaginator(all_pages, author_id=ctx.author.id, public=False)
    await ctx.interaction.edit_original_response(view=paginator)

  @admin_group.command(name='examine_tongo_continuum', description='(ADMIN RESTRICTED) View the full details of the Tongo Continuum.')
  @commands.check(user_check)
  async def debug_tongo_pot(self, ctx: discord.ApplicationContext):
    await ctx.defer(ephemeral=True)

    continuum = await db_get_full_continuum_badges()
    if not continuum:
      card = TongoCard(
        title='Tongo Continuum Empty',
        description='The Tongo continuum is currently empty.',
        color=discord.Color.orange()
      )
      return await ctx.interaction.edit_original_response(view=card.view())

    chunks = [continuum[i:i + 10] for i in range(0, len(continuum), 10)]
    continuum_pages = []

    for chunk in chunks:
      card = TongoCard(
        title="Tongo Continuum Snapshot",
        description='Current badge instances in the continuum:',
        color=discord.Color.dark_gold()
      )

      for badge in chunk:
        badge_name = badge['badge_name']
        prestige = PRESTIGE_TIERS[badge['prestige_level']]
        player_mention = '**Unknown Member**'
        if badge['thrown_by_user_id'] is None:
          player_mention = '**Grand Nagus Zek**'
        else:
          try:
            player = await self.bot.current_guild.fetch_member(badge['thrown_by_user_id'])
            player_mention = player.mention
          except discord.NotFound:
            pass
          except Exception:
            pass

        card.sections.append((f"{badge_name} ({prestige})", f"Instance: `{badge['badge_instance_id']}`\nRisked by: {player_mention}"))

      continuum_pages.append(card)

    paginator = TongoPaginator(continuum_pages, author_id=ctx.author.id, public=False)
    await ctx.interaction.edit_original_response(view=paginator)

  @admin_group.command(name='manage_tongo_game_players', description="(ADMIN RESTRICTED) Manage a given Tongo Game's players.")
  @option('game_id', int, description='Game.', required=True)
  @commands.check(user_check)
  async def manage_tongo_game_players(self, ctx: discord.ApplicationContext, game_id: int):
    await ctx.defer(ephemeral=True)

    game = await db_get_game_by_id(game_id)
    if not game or game["status"] in ("resolved", "in_progress") or await db_has_tongo_payout(game_id):
      return await ctx.interaction.edit_original_response(view=TongoCard(title=f"Game #{game_id} Is Unavailable For Player Refunds.").view())

    candidates = await db_get_tongo_refund_users(game_id)
    if not candidates:
      return await ctx.interaction.edit_original_response(view=TongoCard(title=f"Game #{game_id} Has No Players Or Outstanding Wagers.").view())

    guild = self.bot.current_guild

    class ManageTongoGamesView(discord.ui.DesignerView):
      def __init__(self):
        super().__init__(timeout=120)
        self.page = 0
        self.selected_ids = set()
        self.player_select = discord.ui.Select(placeholder="Select players to remove and refund", min_values=0)
        self.player_select.callback = self.select_players
        self.previous = discord.ui.Button(label="Previous")
        self.previous.callback = self.previous_page
        self.following = discord.ui.Button(label="Next")
        self.following.callback = self.next_page
        self.confirm = discord.ui.Button(label="Confirm Removal", style=discord.ButtonStyle.danger)
        self.confirm.callback = self.confirm_removal
        container = TongoCard(
          title=f"Manage Tongo Game Players #{game_id}",
          description="Remove selected players and return their remaining wagers from this game.",
          color=discord.Color.teal()
        ).container()
        container.add_separator()
        container.add_row(self.player_select)
        if len(candidates) > 25:
          container.add_row(self.previous, self.following, self.confirm)
        else:
          container.add_row(self.confirm)
        self.add_item(container)
        self.show_page()

      def show_page(self):
        start = self.page * 25
        self.page_ids = candidates[start:start + 25]
        options = []
        for uid in self.page_ids:
          member = guild.get_member(int(uid))
          label = member.display_name if member else f"User {uid}"
          options.append(discord.SelectOption(label=label, value=uid, description=uid, default=uid in self.selected_ids))
        self.player_select.options = options
        self.player_select.max_values = len(options)
        self.previous.disabled = start == 0
        self.following.disabled = start + 25 >= len(candidates)
        self.confirm.label = f"Confirm Removal ({len(self.selected_ids)})"

      async def select_players(self, interaction):
        self.selected_ids.difference_update(self.page_ids)
        self.selected_ids.update(self.player_select.values)
        self.show_page()
        await interaction.response.edit_message(view=self)

      async def previous_page(self, interaction):
        self.page = max(0, self.page - 1)
        self.show_page()
        await interaction.response.edit_message(view=self)

      async def next_page(self, interaction):
        self.page = min((len(candidates) - 1) // 25, self.page + 1)
        self.show_page()
        await interaction.response.edit_message(view=self)

      async def confirm_removal(self, interaction):
        if not self.selected_ids:
          return await interaction.response.send_message(view=TongoCard(title="Select At Least One Player.").view(), ephemeral=True)

        await interaction.response.defer()
        refund = await db_refund_tongo_players(game_id, list(self.selected_ids))
        if refund.status == "closed":
          description = "This game is already settling or closed to refunds."
        elif refund.status == "conflict":
          description = (
            f"Badge instance #{refund.conflict_instance} has an ownership conflict. "
            "The selected players and all their wagers were left intact."
          )
        elif refund.counts:
          description = "\n".join(f"<@{uid}> — {count} badge(s) returned" for uid, count in refund.counts.items())
          if len(description) > 3900:
            description = f"Processed {len(refund.counts)} players and returned {sum(refund.counts.values())} badges."
        else:
          description = "These players have already been removed and have no outstanding wagers."

        await interaction.edit_original_response(
          view=TongoCard(title=f"Tongo Game #{game_id} Refunds", description=description, color=discord.Color.orange()).view()
        )
        self.stop()

    await ctx.interaction.edit_original_response(view=ManageTongoGamesView())

  @admin_group.command(name='set_tongo_game_status', description='(ADMIN RESTRICTED) Manually set the status of a Tongo game.')
  @option('game_id', int, description='The ID of the Tongo game.', required=True)
  @option('status', str, description='The new status.', required=True, choices=[
    discord.OptionChoice(name='Open', value='open'),
    discord.OptionChoice(name='In Progress', value='in_progress'),
    discord.OptionChoice(name='Resolved', value='resolved'),
    discord.OptionChoice(name='Cancelled', value='cancelled')
  ])
  @commands.check(user_check)
  async def set_tongo_game_status(self, ctx, game_id: int, status: str):
    await ctx.defer(ephemeral=True)
    if not await db_get_game_by_id(game_id):
      return await ctx.interaction.edit_original_response(view=TongoCard(
        title="Tongo Game Not Found",
        description=f"No Tongo game has ID #{game_id}.",
        color=discord.Color.red()
      ).view())

    if not await db_update_game_status(game_id, status):
      if await db_has_tongo_payout(game_id):
        return await ctx.interaction.edit_original_response(view=TongoCard(
          title="Tongo Game Already Paid Out",
          description=f"Game #{game_id} has already distributed rewards and cannot be reopened.",
          color=discord.Color.red()
        ).view())
      return await ctx.interaction.edit_original_response(view=TongoCard(
        title="Another Tongo Game Is Active",
        description=f"Game #{game_id} cannot be marked **{status}** while another game is open or in progress.",
        color=discord.Color.red()
      ).view())

    card = TongoCard(
      title='Tongo Status Updated',
      description=f"Tongo game #{game_id} status set to **{status}**.",
      color=discord.Color.green()
    )
    await ctx.interaction.edit_original_response(view=card.view())

  @admin_group.command(name='clear_crystal_effects_cache', description='(ADMIN RESTRICTED) Clear the Crystal effects disk cache')
  @commands.check(user_check)
  async def clear_crystal_images_cache(self, ctx):
    delete_crystal_effects_cache()
    embed = discord.Embed(
      title='Crystal Image Caches Cleared',
      description='All cached Crystal effect images, and replicator animations, have been deleted.',
      color=discord.Color.orange()
    )
    await ctx.respond(embed=embed, ephemeral=True)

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
  @commands.check(user_check)
  async def grant_founders_bucket(self, ctx: discord.ApplicationContext, dry_run: bool = True):
    await ctx.defer(ephemeral=True)

    if not ctx.guild:
      embed = discord.Embed(
        title='Guild Required',
        description='This command can only be run from a server.',
        color=discord.Color.red()
      )
      return await ctx.respond(embed=embed, ephemeral=True)

    founders_bucket_role_id = 1505225552599187476
    founders_bucket_filename = 'Founders_Bucket.png'
    founders_bucket_standard_prestige = 0

    role = ctx.guild.get_role(founders_bucket_role_id)
    if not role:
      embed = discord.Embed(
        title='Role Not Found',
        description=f"Could not find role ID `{founders_bucket_role_id}` in this server.",
        color=discord.Color.red()
      )
      return await ctx.respond(embed=embed, ephemeral=True)

    async with AgimusDB(dictionary=True) as db:
      sql = '''
        SELECT *
        FROM badge_info
        WHERE badge_filename = %s
        LIMIT 1
      '''
      vals = (founders_bucket_filename,)
      await db.execute(sql, vals)
      badge_info = await db.fetchone()

    if not badge_info:
      embed = discord.Embed(
        title='Badge Not Found',
        description=f"No badge_info row found for `{founders_bucket_filename}`.",
        color=discord.Color.red()
      )
      return await ctx.respond(embed=embed, ephemeral=True)

    members = []
    async for member in ctx.guild.fetch_members(limit=None):
      if member.bot:
        continue

      if member.get_role(founders_bucket_role_id):
        members.append(member)

    if not members:
      embed = discord.Embed(
        title='No Members Found',
        description=f"No non-bot members were found with {role.mention}.",
        color=discord.Color.orange()
      )
      return await ctx.respond(embed=embed, ephemeral=True)

    member_ids = [str(member.id) for member in members]
    member_lookup = {str(member.id): member for member in members}
    placeholders = ', '.join(['%s'] * len(member_ids))

    async with AgimusDB(dictionary=True) as db:
      sql = f'''
        SELECT
          ep.user_discord_id,
          ep.current_prestige_tier,
          standard_instance.id AS standard_instance_id
        FROM echelon_progress ep
        LEFT JOIN badge_instances standard_instance
          ON standard_instance.owner_discord_id = ep.user_discord_id
          AND standard_instance.badge_info_id = %s
          AND standard_instance.prestige_level = %s
          AND standard_instance.status = 'active'
        WHERE ep.user_discord_id IN ({placeholders})
      '''
      vals = (
        badge_info['id'],
        founders_bucket_standard_prestige,
        *member_ids
      )
      await db.execute(sql, vals)
      progress_rows = await db.fetchall()

    skipped_rows = [
      row
      for row in progress_rows
      if row['standard_instance_id']
    ]

    target_rows = [
      row
      for row in progress_rows
      if not row['standard_instance_id']
    ]

    missing_progress_ids = set(member_ids) - {row['user_discord_id'] for row in progress_rows}

    grant_rows = []
    for row in target_rows:
      for prestige in range(row['current_prestige_tier'] + 1):
        grant_rows.append((row['user_discord_id'], prestige))

    if not dry_run and grant_rows:
      union_rows = []
      vals = []

      for user_discord_id, prestige in grant_rows:
        union_rows.append('SELECT %s AS user_discord_id, %s AS prestige_level')
        vals.extend([user_discord_id, prestige])

      target_sql = '\nUNION ALL\n'.join(union_rows)

      async with AgimusDB(dictionary=True) as db:
        sql = f'''
          INSERT INTO badge_instances (
            badge_info_id,
            owner_discord_id,
            origin_user_id,
            status,
            prestige_level
          )
          SELECT
            %s,
            targets.user_discord_id,
            targets.user_discord_id,
            'active',
            targets.prestige_level
          FROM (
            {target_sql}
          ) targets
          WHERE NOT EXISTS (
            SELECT 1
            FROM badge_instances existing
            WHERE existing.owner_discord_id = targets.user_discord_id
              AND existing.badge_info_id = %s
              AND existing.prestige_level = targets.prestige_level
              AND existing.status = 'active'
          )
        '''
        insert_vals = (
          badge_info['id'],
          *vals,
          badge_info['id']
        )
        await db.execute(sql, insert_vals)

        sql = f'''
          INSERT INTO badge_instance_history (
            badge_instance_id,
            from_user_id,
            to_user_id,
            event_type
          )
          SELECT
            i.id,
            NULL,
            i.owner_discord_id,
            'admin'
          FROM badge_instances i
          JOIN (
            {target_sql}
          ) targets
            ON targets.user_discord_id = i.owner_discord_id
            AND targets.prestige_level = i.prestige_level
          WHERE i.badge_info_id = %s
            AND i.status = 'active'
            AND NOT EXISTS (
              SELECT 1
              FROM badge_instance_history h
              WHERE h.badge_instance_id = i.id
                AND h.event_type = 'admin'
            )
        '''
        history_vals = (
          *vals,
          badge_info['id']
        )
        await db.execute(sql, history_vals)

    total_badges = len(grant_rows)

    embed = discord.Embed(
      title="Founders' Bucket Grant Preview" if dry_run else "Founders' Bucket Granted",
      description=(
        f"Role: {role.mention}\n"
        f"Badge: **{badge_info['badge_name']}**\n"
        f"Standard ownership is used as the re-run skip check."
      ),
      color=discord.Color.orange() if dry_run else discord.Color.green()
    )

    embed.add_field(name='Role Members Found', value=str(len(members)), inline=True)
    embed.add_field(name='Users Skipped', value=str(len(skipped_rows)), inline=True)
    embed.add_field(name='Badges To Grant' if dry_run else 'Badges Granted', value=str(total_badges), inline=True)

    if missing_progress_ids:
      embed.add_field(
        name='Skipped - No Echelon Progress',
        value=str(len(missing_progress_ids)),
        inline=True
      )

    if target_rows:
      lines = []
      for row in target_rows[:15]:
        member = member_lookup[row['user_discord_id']]
        prestige_names = ', '.join(
          PRESTIGE_TIERS[i]
          for i in range(row['current_prestige_tier'] + 1)
        )
        lines.append(f"{member.mention}: {prestige_names}")

      if len(target_rows) > 15:
        lines.append(f"...and {len(target_rows) - 15} more users")

      embed.add_field(
        name='Would Receive' if dry_run else 'Received',
        value='\n'.join(lines),
        inline=False
      )

    if skipped_rows:
      lines = []
      for row in skipped_rows[:25]:
        member = member_lookup[row['user_discord_id']]
        lines.append(member.mention)

      if len(skipped_rows) > 25:
        lines.append(f"...and {len(skipped_rows) - 25} more")

      embed.add_field(
        name='Skipped - Already Owns Standard',
        value='\n'.join(lines),
        inline=False
      )

    if dry_run:
      embed.set_footer(text='Run again with dry_run: False to grant the badge.')

    await ctx.respond(embed=embed, ephemeral=True)
