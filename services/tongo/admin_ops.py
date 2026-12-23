from collections import defaultdict

import discord

from queries.badge_instances import db_get_badge_instance_by_id
from queries.tongo import (
  db_get_full_continuum_badges,
  db_get_game_by_id,
  db_get_players_for_game,
  db_get_rewards_for_game,
  db_get_tongo_refund_users,
  db_has_tongo_payout,
  db_get_throws_for_game,
  db_update_game_status,
)
from services.badges.prestige import PRESTIGE_TIERS
from views.tongo.game import TongoCard, TongoPaginator
from views.tongo.refunds import ManageTongoGamesView
from queries import admin_ops as queries


async def check_tongo_games(bot, author_id):
  games = await queries.recent_games()

  if not games:
    card = TongoCard(
      title='No Tongo Games Found',
      description='No Tongo games found.',
      color=discord.Color.orange()
    )
    return card.view()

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
        chair_member = await bot.current_guild.fetch_member(int(chair_user_id))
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
          member = await bot.current_guild.fetch_member(int(uid))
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
            player = await bot.current_guild.fetch_member(int(uid))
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

  paginator = TongoPaginator(all_pages, author_id=author_id, public=False)
  return paginator


async def debug_tongo_pot(bot, author_id):
  continuum = await db_get_full_continuum_badges()
  if not continuum:
    card = TongoCard(
      title='Tongo Continuum Empty',
      description='The Tongo continuum is currently empty.',
      color=discord.Color.orange()
    )
    return card.view()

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
          player = await bot.current_guild.fetch_member(badge['thrown_by_user_id'])
          player_mention = player.mention
        except discord.NotFound:
          pass
        except Exception:
          pass

      card.sections.append((f"{badge_name} ({prestige})", f"Instance: `{badge['badge_instance_id']}`\nRisked by: {player_mention}"))

    continuum_pages.append(card)

  paginator = TongoPaginator(continuum_pages, author_id=author_id, public=False)
  return paginator


async def manage_tongo_game_players(bot, game_id):
  game = await db_get_game_by_id(game_id)
  if not game or game["status"] in ("resolved", "in_progress") or await db_has_tongo_payout(game_id):
    return TongoCard(title=f"Game #{game_id} Is Unavailable For Player Refunds.").view()

  candidates = await db_get_tongo_refund_users(game_id)
  if not candidates:
    return TongoCard(title=f"Game #{game_id} Has No Players Or Outstanding Wagers.").view()

  guild = bot.current_guild

  return ManageTongoGamesView(game_id, candidates, guild)


async def set_tongo_game_status(game_id, status):
  if not await db_get_game_by_id(game_id):
    return TongoCard(
      title="Tongo Game Not Found",
      description=f"No Tongo game has ID #{game_id}.",
      color=discord.Color.red()
    )

  if not await db_update_game_status(game_id, status):
    if await db_has_tongo_payout(game_id):
      return TongoCard(
        title="Tongo Game Already Paid Out",
        description=f"Game #{game_id} has already distributed rewards and cannot be reopened.",
        color=discord.Color.red()
      )
    return TongoCard(
      title="Another Tongo Game Is Active",
      description=f"Game #{game_id} cannot be marked **{status}** while another game is open or in progress.",
      color=discord.Color.red()
    )

  card = TongoCard(
    title='Tongo Status Updated',
    description=f"Tongo game #{game_id} status set to **{status}**.",
    color=discord.Color.green()
  )
  return card
