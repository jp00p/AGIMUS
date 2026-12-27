from views.shared.notification_dms import send_notification
import asyncio
import math
import random
from collections import defaultdict
from typing import Optional

import discord
from PIL import Image, ImageDraw
from discord import option
from discord.ext import commands
from pymysql.err import OperationalError

from common.channel_utils import get_channel_id
from common.config_utils import config
from common.db import get_user
from common.logs import logger
from queries.badge_info import db_get_special_badge_info
from queries.badge_instances import db_get_badge_instance_by_id
from queries.echelon_xp import db_get_echelon_progress
from queries.tongo import (
  TONGO_DURATION_SECONDS,
  db_make_consortium_investment,
  db_get_active_game,
  db_get_consortium_tiers_for_game,
  db_get_full_continuum_badges,
  db_get_grouped_continuum_badge_info_ids_by_prestige,
  db_get_open_game,
  db_get_players_for_game,
  db_get_tongo_dividends,
  db_get_tongo_settings,
  db_is_user_in_game,
  db_place_tongo_wager,
  db_get_wagerable_tiers,
  db_set_tongo_block_new_games,
)
from queries.tongo_payouts import DIVIDEND_REWARDS, MINIMUM_AVARICE_QUOTIENT, db_settle_tongo_game
from queries.trade import db_cancel_trade
from queries.wishlists import db_get_active_wants
from rendering.badges.cache import get_cached_base_badge_canvas
from services.badges.trading import get_offered_and_requested_badge_names
from utils.check_channel_access import access_check, perform_channel_check
from utils.check_user_access import user_check
from utils.database import AgimusDB
from rendering.encoding import encode_webp
from rendering.badges.slots import generate_singular_badge_slot
from rendering.badges.trades import generate_badge_trade_images
from rendering.shared import buffer_image_to_discord_file
from rendering.text import load_fonts
from rendering.themes import get_theme_colors
from services.badges.prestige import PRESTIGE_TIERS, autocomplete_prestige_tiers, parse_prestige_tier
from utils.string_utils import escape_discord_formatting as edf
from views.tongo.game import QUARK_THUMBNAIL, ZEK_THUMBNAIL, TongoCard, TongoPaginator, WagerPicker
from utils.thread_utils import threaded_image_open
from views.tongo.cards import (
  rules_of_acquisition,
  badge_list,
  add_roster,
  add_continuum_summary,
  continuum_pages,
  build_confront_results_cards,
  build_confront_player_card,
  build_confront_dm_card,
  build_confront_no_rewards_card,
  build_liquidation_card,
  build_liquidation_dm_card,
  build_liquidation_removal_card,
)
from views.tongo.dividends import TongoDividendsView
from views.tongo.game import persistent_controls
from views.tongo.cards import consortium_investment


# ___________                          _________
# \__    ___/___   ____    ____   ____ \_   ___ \  ____   ____
#   |    | /  _ \ /    \  / ___\ /  _ \/    \  \/ /  _ \ / ___\
#   |    |(  <_> )   |  \/ /_/  >  <_> )     \___(  <_> ) /_/  >
#   |____| \____/|___|  /\___  / \____/ \______  /\____/\___  /
#                     \//_____/                \/      /_____/
class Tongo(commands.Cog):
  def __init__(self, bot):
    self.bot: commands.Bot = bot
    self.play_handler = None
    self._confront_timers = {}
    self._timer_tasks = set()

  tongo = discord.SlashCommandGroup("tongo", "Commands for Tongo Badge Game")

  #   _    _    _
  #  | |  (_)__| |_ ___ _ _  ___ _ _ ___
  #  | |__| (_-<  _/ -_) ' \/ -_) '_(_-<
  #  |____|_/__/\__\___|_||_\___|_| /__/
  @commands.Cog.listener()
  async def on_ready(self):
    if self.play_handler is None:
      self.play_handler = persistent_controls()
      self.bot.add_view(self.play_handler)
    game = await db_get_open_game()
    if game:
      await self._recover_confront(game, "reboot")

  def cog_unload(self):
    if self.play_handler:
      self.play_handler.stop()
    for timer in self._confront_timers.values():
      timer.cancel()
    self._confront_timers.clear()
    for task in self._timer_tasks:
      task.cancel()

  #   _   __         __
  #  | | / /__ ___  / /___ _________
  #  | |/ / -_) _ \/ __/ // / __/ -_)
  #  |___/\__/_//_/\__/\_,_/_/  \__/
  @tongo.command(
    name="play",
    description="Wager three badges to start a Tongo game or join the open table."
  )
  @option(
    name="prestige",
    description="Which Prestige Tier to risk?",
    required=True,
    autocomplete=autocomplete_prestige_tiers
  )
  @commands.check(access_check)
  async def play(self, ctx: discord.ApplicationContext, prestige: str):
    await ctx.defer(ephemeral=True)
    await self.submit_wager(ctx.interaction, parse_prestige_tier(prestige))

  async def _can_play_here(self, interaction):
    commands_config = config["commands"]
    play_config = commands_config.get("tongo play") or commands_config["tongo"]
    if interaction.guild and await perform_channel_check(interaction, play_config, "tongo play"):
      return True
    await interaction.edit_original_response(view=TongoCard(
      title="Tongo Table Unavailable Here", description=f"Visit <#{get_channel_id('zeks-table')}> to play."
    ).view())
    return False

  async def open_wager_picker(self, interaction):
    # A component defer with a visible response opens a new, private message.
    await interaction.response.defer(ephemeral=True, invisible=False)
    if not await self._can_play_here(interaction):
      return
    if (await db_get_tongo_settings())["block_new_games"]:
      await self._send_games_blocked(interaction)
      return
    game = await db_get_active_game()
    if game:
      if game["status"] == "open" and game["seconds_remaining"] <= 0:
        await interaction.edit_original_response(view=TongoCard(
          title="Wagers Closed", description="This game's six hours are up. Checking its results."
        ).view())
        await self._confront_game(game, "risk")
        return
      if game["status"] != "open" or await db_is_user_in_game(game["id"], interaction.user.id):
        await self._send_existing_game(interaction, game)
        return

    progress = await db_get_echelon_progress(interaction.user.id)
    tiers = await db_get_wagerable_tiers(interaction.user.id, min(progress["current_prestige_tier"], max(PRESTIGE_TIERS)))
    if not tiers:
      await interaction.edit_original_response(view=TongoCard(
        title="No Wagerable Prestige Tiers",
        description=(
          "You need **3 eligible badges in one unlocked Prestige tier**. Badges must be active, unlocked, "
          "non-special, free of Crystals and outside pending or active trades. A badge already in the "
          "Continuum at the same tier is ineligible."
        )
      ).view())
      return
    picker = WagerPicker(self, interaction.user.id, tiers, game["id"] if game else None)
    await interaction.edit_original_response(view=picker)

  #    ___  _     __
  #   / _ \(_)__ / /__
  #  / , _/ (_-</  '_/
  # /_/|_/_/___/_/\_\
  async def submit_wager(self, interaction, prestige, *, game_id=None):
    if not await self._can_play_here(interaction):
      return
    user_id = interaction.user.id
    progress = await db_get_echelon_progress(user_id)
    if prestige not in PRESTIGE_TIERS or prestige > progress["current_prestige_tier"]:
      await interaction.edit_original_response(view=TongoCard(
        title="Invalid Prestige Tier", description="Choose one of your unlocked Prestige tiers."
      ).view())
      return

    result = await self._place_wager(interaction, prestige, game_id)
    if not result:
      return
    game = result.game
    opening = result.opened
    title = "Venture Acknowledged!" if opening else "Risk Acknowledged!"
    action = "started" if opening else "joined"
    tier = PRESTIGE_TIERS[prestige]
    await interaction.edit_original_response(view=TongoCard(
      title=title, description=f"You {action} the Tongo game with **3 {tier} badges** and earned **1 Tongo Dividend**."
    ).view())
    await self._cancel_tongo_related_trades(user_id, result.badges)
    member = interaction.user
    name = edf(member.display_name)
    continuum = await db_get_full_continuum_badges()
    if opening:
      card = TongoCard(
        title="TONGO! Badges Ventured!",
        description=f"**{name}** has begun a new game of Tongo! They threw **3 {tier} badges** into the Great Material Continuum and earned **1 Tongo Dividend**.",
        image="https://i.imgur.com/tRi1vYq.gif"
      )
    else:
      players = await db_get_players_for_game(game["id"])
      card = TongoCard(
        title=f"TONGO! {tier} Badges Risked!",
        description=f"**{name}** has joined the table! Player {len(players)} risked **3 {tier} badges** and earned **1 Tongo Dividend**.",
        image=random.choice(["https://i.imgur.com/zEvF7uO.gif", "https://i.imgur.com/iX9ZCpH.gif"])
      )
    card.description += f"\n\nThe wheel stops <t:{game['created_epoch'] + TONGO_DURATION_SECONDS}:R>."
    card.sections.append((f"{tier} Badges {'Ventured' if opening else 'Risked'} By {name}", badge_list(result.badges)))
    roster_pages = [] if opening else add_roster(card, players)
    add_continuum_summary(card, continuum)
    images = await generate_paginated_continuum_images(continuum)
    paginator = TongoPaginator([card, *roster_pages, *continuum_pages(continuum)], images, author_id=user_id)
    await interaction.channel.send(view=paginator, allowed_mentions=discord.AllowedMentions.none())
    if opening:
      return

    # Potentially trigger a Consortium post-join
    if len(players) >= 5 and random.random() < 0.2:
      consortium_result = await self._find_consortium_badge_to_add(game['id'])
      if consortium_result:
        badge_info_id, prestige_level = consortium_result
        await self._invoke_zek_consortium(badge_info_id, prestige_level, game_id=game['id'])

  async def _send_games_blocked(self, interaction: discord.Interaction):
    zeks_table = await self.bot.fetch_channel(get_channel_id("zeks-table"))
    megalomaniacal = await self.bot.current_guild.fetch_channel(get_channel_id("megalomaniacal-computer-storage"))
    await interaction.edit_original_response(view=TongoCard(
      title="Tongo Temporarily Disabled",
      description=f"Tongo games are currently on hiatus for a minute.\n\nStay tuned to {zeks_table.mention} and/or {megalomaniacal.mention} for updates.",
      color=discord.Color.orange()
    ).view())

  async def _send_existing_game(self, interaction: discord.Interaction, game):
    if game and game["status"] == "in_progress":
      title = "Tongo Already In Progress"
      description = "The Tongo game is in progress and is closed to new wagers."
    elif game and await db_is_user_in_game(game["id"], interaction.user.id):
      title = "Already Participating"
      description = "You've already joined this Tongo game!"
      if interaction.user.id == int(game["chair_user_id"]):
        description += "\n\nPlus you're the one that started it!"
    elif game:
      title = "Tongo Already In Progress"
      description = "There's already an ongoing Tongo game!\n\nUse `/tongo play` to join!"
    else:
      title = "Tongo Table Changed"
      description = "Another game started first and has since closed. Use `/tongo index` to check the table."

    await interaction.edit_original_response(view=TongoCard(
      title=title, description=description, color=discord.Color.red()
    ).view())

  async def _place_wager(self, interaction: discord.Interaction, prestige: int, game_id=None):
    result = await db_place_tongo_wager(interaction.user.id, prestige, game_id=game_id)
    game = result.game
    if result.status == "placed":
      self._schedule_confront(game)
      return result
    if result.status == "blocked":
      await self._send_games_blocked(interaction)
      return
    if result.status == "game_active":
      await self._send_existing_game(interaction, await db_get_active_game())
      return
    if result.status == "already_joined":
      await self._send_existing_game(interaction, game)
      return
    if result.status == "game_closed":
      await interaction.edit_original_response(view=TongoCard(
        title="Tongo Game Closed",
        description="That game closed before your wager was placed. Use `/tongo index` to check the table.",
        color=discord.Color.red()
      ).view())
      if game and game["status"] == "open":
        await self._confront_game(game, "risk")
      return

    tier = PRESTIGE_TIERS[prestige]
    description = f"You only have {len(result.badges)} {tier} badges eligible to throw in — you need at least 3!"
    if result.trade_count:
      description += (
        f"\n\n-# Note that {result.trade_count} badges were deemed ineligible because they are involved in pending trades. "
        "You may want to review your outgoing or incoming trades with **Badge Trading → Outgoing Trade** and **Badge Trading → Incoming Trades** before attempting again!"
      )
    await interaction.edit_original_response(view=TongoCard(
      title=f"Not Enough Viable {tier} Badges To Wager!",
      description=description,
      color=discord.Color.red(), footer="Try unlocking some others!"
    ).view())

  async def _cancel_tongo_related_trades(self, user_discord_id, selected_badges: list[dict]):
    trades_to_cancel = await db_get_related_tongo_badge_trades(user_discord_id, selected_badges)
    if not trades_to_cancel:
      return

    for trade in trades_to_cancel:
      await db_cancel_trade(trade)

      requestor = await self.bot.current_guild.fetch_member(trade['requestor_id'])
      requestee = await self.bot.current_guild.fetch_member(trade['requestee_id'])

      offered_badge_names, requested_badge_names = await get_offered_and_requested_badge_names(trade)

      # Notify requestee
      requestee_user = await get_user(requestee.id)
      if trade['status'] == 'active' and requestee_user["receive_notifications"]:
        try:
          card = TongoCard(
            title="Trade Canceled",
            description=f"Just a heads up! Your USS Hood Badge Trade initiated by **{requestor.display_name}** was canceled because one or more of the badges involved were added to The Great Material Continuum!",
            color=discord.Color.purple()
          )
          card.sections.append((f"Offered By {requestor.display_name}", offered_badge_names))
          card.sections.append((f"Requested From {requestee.display_name}", requested_badge_names))
          card.footer = "Note: You can use `/settings` to enable or disable these messages, or use the toggles below.."
          await send_notification(requestee, "badge_trade", view=card.view())
        except discord.Forbidden:
          logger.info(f"Unable to send trade cancellation message to {requestee.display_name}, they have their DMs closed.")

      # Notify requestor
      requestor_user = await get_user(requestor.id)
      if requestor_user["receive_notifications"]:
        try:
          card = TongoCard(
            title="Trade Canceled",
            description=f"Just a heads up! Your USS Hood Badge Trade requested from **{requestee.display_name}** was canceled because one or more of the badges involved were added to The Great Material Continuum!",
            color=discord.Color.purple()
          )
          card.sections.append((f"Offered By {requestor.display_name}", offered_badge_names))
          card.sections.append((f"Requested From {requestee.display_name}", requested_badge_names))
          card.footer = "Note: You can use `/settings` to enable or disable these messages, or use the toggles below.."
          await send_notification(requestor, "badge_trade", view=card.view())
        except discord.Forbidden:
          logger.info(f"Unable to send trade cancellation message to {requestor.display_name}, they have their DMs closed.")

  async def _find_consortium_badge_to_add(self, game_id: int) -> Optional[tuple[int, int]]:
    """
    Attempts to find a badge_info_id and prestige_level pair that:
      - Appears on the wishlists of 3 or more players at the same prestige level
      - Does not already exist in the tongo_continuum at that badge_info_id + prestige_level
      - Is not a Special badge
      - Has not already received a consortium toss at that prestige level this game

    Returns:
      (badge_info_id, prestige_level) or None
    """
    # Get all continuum entries currently in play
    existing_by_prestige = await db_get_grouped_continuum_badge_info_ids_by_prestige()

    # Get all players in the game
    players = await db_get_players_for_game(game_id)

    # Get Special badge IDs to exclude
    special_badge_ids = {b['id'] for b in await db_get_special_badge_info()}

    # Track wishlist counts by (badge_info_id, prestige_level)
    combo_counts = defaultdict(int)

    for p in players:
      user_id = p['user_discord_id']
      echelon = await db_get_echelon_progress(user_id)
      prestige = echelon['current_prestige_tier'] if echelon else 0

      if prestige in await db_get_consortium_tiers_for_game(game_id):
        continue  # already granted consortium at this tier

      wants = await db_get_active_wants(user_id, prestige)
      if len(wants) < MINIMUM_AVARICE_QUOTIENT:
        continue

      for w in wants:
        key = (w['badge_info_id'], prestige)
        if key not in existing_by_prestige and w['badge_info_id'] not in special_badge_ids:
          combo_counts[key] += 1

    # Randomly choose one eligible (badge_info_id, prestige_level) pair among those wishlisted by at least users
    eligible = [(bid, prestige) for (bid, prestige), count in combo_counts.items() if count >= 3]
    if not eligible:
      return None

    return random.choice(eligible)


  async def _invoke_zek_consortium(self, badge_info_id: int, prestige_level: int, game_id: int):
    # Create a Consortium reward only while this specific game is still open.
    instance_id = await db_make_consortium_investment(game_id, badge_info_id, prestige_level)
    if instance_id is None:
      return
    instance = await db_get_badge_instance_by_id(instance_id)

    main_color_tuple = discord.Color.gold().to_rgb()
    badge_frames = await generate_singular_badge_slot(instance, border_color=main_color_tuple)

    if len(badge_frames) > 1:
      buf = await encode_webp(badge_frames)
      discord_file = discord.File(buf, filename='consortium_badge.webp')
    else:
      discord_file = buffer_image_to_discord_file(badge_frames[0], 'consortium_badge.png')

    zeks_table = await self.bot.fetch_channel(get_channel_id("zeks-table"))
    view = consortium_investment(instance, prestige_level, discord_file.filename)
    await zeks_table.send(allowed_mentions=discord.AllowedMentions.none(), view=view, file=discord_file)


  #    ____        __
  #   /  _/__  ___/ /____ __
  #  _/ // _ \/ _  / -_) \ /
  # /___/_//_/\_,_/\__/_\_\
  @tongo.command(
    name="index",
    description="Check the current status of the active game of Tongo!"
  )
  @commands.check(access_check)
  async def index(self, ctx:discord.ApplicationContext):
    await ctx.defer(ephemeral=True)
    user_discord_id = ctx.user.id
    user_member = ctx.author

    active_tongo = await db_get_active_game()
    if not active_tongo:
      await ctx.interaction.edit_original_response(view=TongoCard(
        title="No Tongo Game In Progress",
        description="No one is playing Tongo yet!\n\nUse **Play Tongo** to choose a Prestige tier and open the table!",
        color=discord.Color.red()
      ).view(play=True))
      return
    if active_tongo["status"] != "open":
      await self._send_existing_game(ctx.interaction, active_tongo)
      return

    if active_tongo["seconds_remaining"] <= 0:
      await ctx.interaction.edit_original_response(view=TongoCard(title="Wagers Closed", description="This game's six hours are up. Checking its results.").view())
      await self._confront_game(active_tongo, "index")
      return
    self._schedule_confront(active_tongo)

    await ctx.interaction.edit_original_response(view=TongoCard(
      title="Index Request Processed!",
      color=discord.Color.dark_purple()
    ).view())

    active_tongo_chair_id = int(active_tongo['chair_user_id'])
    active_chair_member = await self.bot.current_guild.fetch_member(active_tongo_chair_id)

    # Get current players
    tongo_players = await db_get_players_for_game(active_tongo['id'])
    tongo_continuum_badges = await db_get_full_continuum_badges()
    card = TongoCard(
      title="TONGO! Call For Index!",
      description=f"Index requested by **{edf(user_member.display_name)}**! This game will confront <t:{active_tongo['created_epoch'] + TONGO_DURATION_SECONDS}:R>.",
      image="https://i.imgur.com/aWLYGKQ.gif"
    )
    card.sections.append(("Tongo Chair", edf(active_chair_member.display_name)))
    roster_pages = add_roster(card, tongo_players)
    add_continuum_summary(card, tongo_continuum_badges)
    paginator = TongoPaginator([card, *roster_pages, *continuum_pages(tongo_continuum_badges)], author_id=user_discord_id)
    await ctx.channel.send(view=paginator, allowed_mentions=discord.AllowedMentions.none())

    # Continuum image display
    continuum_images = await generate_paginated_continuum_images(tongo_continuum_badges)
    zeks_table = await self.bot.fetch_channel(get_channel_id("zeks-table"))
    await send_continuum_images_to_channel(zeks_table, continuum_images)


  @tongo.command(
    name="dividends",
    description="View and Redeem your Tongo Dividends!"
  )
  @commands.check(access_check)
  async def dividends(self, ctx):
    await ctx.defer(ephemeral=True)
    await self.show_dividends(ctx.interaction)

  async def open_dividends(self, interaction):
    await interaction.response.defer(ephemeral=True, invisible=False)
    commands_config = config["commands"]
    settings = commands_config.get("tongo dividends") or commands_config["tongo"]
    if not interaction.guild or not await perform_channel_check(interaction, settings, "tongo dividends"):
      await interaction.edit_original_response(view=TongoCard(
        title="Dividends Unavailable Here", description=f"Visit <#{get_channel_id('zeks-table')}> to redeem Dividends."
      ).view())
      return
    await self.show_dividends(interaction)

  async def show_dividends(self, interaction):
    user_id = interaction.user.id
    record = await db_get_tongo_dividends(user_id)
    balance = record['current_balance'] if record else 0
    lifetime = record['lifetime_earned'] if record else 0

    if balance == 0 and lifetime == 0:
      await interaction.edit_original_response(
        view=TongoCard(
          title="You Haven't Earned Any Dividends Yet!",
          description="Your avarice is insufficient! Get out there and play some Tongo to earn and redeem Dividends!",
          color=discord.Color.red(), icon=ZEK_THUMBNAIL
        ).view()
      )
      return

    card = TongoCard(
      title="Tongo Dividends",
      description=f"Your devotion to Ferengi Principles and the 285 Rules of Acquisition have earned you favor from Grand Nagus Zek.\n"
                  f"### Current Balance\n**{balance}** Dividends\n"
                  f"### Lifetime Earned\n**{lifetime}** Dividends\n\n"
                  "Each Tongo game you participate in earns you *one* Dividend to spend on the rewards below.",
      color=discord.Color.gold()
    )
    card.image = "https://i.imgur.com/UjZkGLf.gif"
    card.sections.append(("Dividend Exchange Rate", "\n".join([
        f"* {reward['label']} — **{reward['cost']}** Dividends" for reward in DIVIDEND_REWARDS.values()
      ])))
    card.sections.append((DIVIDEND_REWARDS["buffer"]["label"], "A Pattern Buffer you may use in the regular Starfleet Crystal Replicator."))
    card.sections.append((DIVIDEND_REWARDS["orchid"]["label"], "A beautiful flower you can use to Vix or Unvix a Crystalix on a badge."))
    card.sections.append((DIVIDEND_REWARDS["wishlist"]["label"], "An immediate Wishlist Endowment courtesy of Grand Nagus Zek."))
    card.sections.append((DIVIDEND_REWARDS["replication"]["label"], "The Materialization of a Guaranteed Rare(*+?*) Crystal via a delicious Ferengi Honeystick."))
    card.footer = f"Ferengi Rule of Acquisition {random.choice(rules_of_acquisition)}"
    card.icon = ZEK_THUMBNAIL

    await interaction.edit_original_response(view=TongoDividendsView(self, balance, card, user_id))


  #    ___       __           _____          ___              __
  #   / _ |__ __/ /____  ____/ ___/__  ___  / _/______  ___  / /_
  #  / __ / // / __/ _ \/___/ /__/ _ \/ _ \/ _/ __/ _ \/ _ \/ __/
  # /_/ |_\_,_/\__/\___/    \___/\___/_//_/_//_/  \___/_//_/\__/
  async def _confront_game(self, game, source: str):
    settlement = await db_settle_tongo_game(game["id"], force=(source == "referee"))
    if settlement is None:
      return None

    # Only the winner of the database claim announces this game's result.
    timer = self._confront_timers.pop(game["id"], None)
    if timer:
      timer.cancel()
    if settlement.status == "cancelled":
      chair = await self.bot.current_guild.fetch_member(int(game["chair_user_id"]))
      announcement = await self._announce_cancellation(chair)
    else:
      announcement = await self._announce_settlement(settlement)
    return settlement.status

  async def _announce_cancellation(self, active_chair):
    # Alert the channel
    zeks_table = await self.bot.fetch_channel(get_channel_id("zeks-table"))
    await zeks_table.send(allowed_mentions=discord.AllowedMentions.none(), view=TongoCard(
        title="TONGO! Auto-Canceled!",
        description=f"Whoops, the Tongo game started by {active_chair.display_name} didn't get any other takers and the "
                    "time has run out! Game has been automatically canceled.",
        color=discord.Color.red()
      ).view(play=True)
    )
    # Alert the chair
    try:
      canceled_card = TongoCard(
        title="TONGO! Auto-Canceled!",
        description=f"Hey there {active_chair.display_name}, looks like time ran out on your Tongo game and there were not "
              "enough players. Your game has been automatically canceled.",
        color=discord.Color.red()
      )
      canceled_card.footer = "Note: You can use `/settings` to enable or disable these messages, or use the toggles below.."
      await send_notification(active_chair, "tongo", view=canceled_card.view())
    except discord.Forbidden:
      logger.info(f"Unable to Tongo auto-cancel message to {active_chair.display_name}, they have their DMs closed.")

  async def _announce_settlement(self, settlement):
    # Send main channel results card
    results_cards = build_confront_results_cards(settlement.remaining)
    zeks_table = await self.bot.fetch_channel(get_channel_id("zeks-table"))

    channel_message = await zeks_table.send(allowed_mentions=discord.AllowedMentions.none(), view=TongoPaginator(results_cards))

    # Send per-player results cards
    for user_id, badges_received in settlement.badges.items():
      member = await self.bot.current_guild.fetch_member(user_id)
      dividends_rewarded = 3 - len(badges_received)
      if badges_received:
        wishlist_filenames = settlement.wishlists.get(user_id, set())
        wishlist_filenames_received = [
          b['badge_filename'] for b in badges_received if b['badge_filename'] in wishlist_filenames
        ]

        received_image, received_image_url = await generate_badge_trade_images(
          badges_received,
          f"Badges Won By {member.display_name}",
          f"{len(badges_received)} Badges"
        )

        player_card = build_confront_player_card(member, badges_received, wishlist_filenames_received, dividends_rewarded)
        player_card.badge_preview = True
        player_card.image = received_image_url
        await zeks_table.send(allowed_mentions=discord.AllowedMentions.none(), view=player_card.view(), file=received_image)

        dm_card = build_confront_dm_card(member, badges_received, wishlist_filenames_received, channel_message.jump_url, dividends_rewarded)
        try:
          await send_notification(member, "tongo", view=dm_card.view())
        except discord.Forbidden:
          logger.info(f"Unable to DM {member.display_name} — DMs closed.")
      else:
        channel_card = build_confront_no_rewards_card(member, dividends_rewarded)
        await zeks_table.send(allowed_mentions=discord.AllowedMentions.none(), view=channel_card.view())

        dm_card = build_confront_dm_card(member, [], [], channel_message.jump_url, dividends_rewarded)
        try:
          await send_notification(member, "tongo", view=dm_card.view())
        except discord.Forbidden:
          logger.info(f"Unable to DM {member.display_name} — DMs closed.")

    # Send liquidation results cards (if a liquidation did in fact occur)
    liquidation_result = settlement.liquidation
    if liquidation_result:
      member = await self.bot.current_guild.fetch_member(liquidation_result['beneficiary_id'])
      reward = await db_get_badge_instance_by_id(liquidation_result['beneficiary_reward_id'])
      removed = liquidation_result['tongo_badges_to_remove']

      # Main card
      await zeks_table.send(allowed_mentions=discord.AllowedMentions.none(), view=build_liquidation_card(member, reward, removed).view())

      # Liquidated image
      removal_image, removal_image_url = await generate_badge_trade_images(removed, "Badges Liquidated", f"{len(removed)} Badges Liquidated")
      await zeks_table.send(allowed_mentions=discord.AllowedMentions.none(), view=build_liquidation_removal_card(removed, removal_image_url).view(), file=removal_image)

      # Endowment image
      main_color_tuple = discord.Color.gold().to_rgb()
      badge_frames = await generate_singular_badge_slot(reward, border_color=main_color_tuple)

      endowment_file = None
      if len(badge_frames) > 1:
        # We might throw a crystallized one in here at some point?
        buf = await encode_webp(badge_frames)
        endowment_file = discord.File(buf, filename='liquidation_reward.webp')
      else:
        endowment_file = buffer_image_to_discord_file(badge_frames[0], 'liquidation_reward.png')

      endowment_card = TongoCard(
        title=f"{member.display_name}'s Liquidation Endowment",
        description=f"## {reward['badge_name']} [{PRESTIGE_TIERS[reward['prestige_level']]}]",
        color=discord.Color.gold()
      )
      endowment_card.badge_preview = True
      endowment_card.image = f"attachment://{endowment_file.filename}"
      await zeks_table.send(allowed_mentions=discord.AllowedMentions.none(), view=endowment_card.view(), file=endowment_file)

      # DM
      try:
        await send_notification(member, "tongo", view=build_liquidation_dm_card(member, reward).view())
      except discord.Forbidden:
        logger.info(f"Unable to DM {member.display_name} about liquidation — DMs closed.")

    # Render the continuum as it stood when this round committed.
    if settlement.remaining:
      images = await generate_paginated_continuum_images(settlement.remaining)
      await send_continuum_images_to_channel(zeks_table, images)
    else:
      card = TongoCard(
        title="The Great Material Continuum", description="No badges remain in the Continuum.",
        color=discord.Color.dark_gold()
      )
      await zeks_table.send(view=card.view(play=True))

  # ___________      .__.__                  _____
  # \_   _____/____  |__|  |   ___________ _/ ____\____
  #  |    __) \__  \ |  |  |  /  ___/\__  \\   __\/ __ \
  #  |     \   / __ \|  |  |__\___ \  / __ \|  | \  ___/
  #  \___  /  (____  /__|____/____  >(____  /__|  \___  >
  #      \/        \/             \/      \/          \/
  def _schedule_confront(self, game, delay=None):
    game_id = game["id"]
    if game_id in self._confront_timers:
      return False
    seconds = game["seconds_remaining"] if delay is None else delay
    self._confront_timers[game_id] = asyncio.get_running_loop().call_later(
      max(0, seconds), self._timer_expired, game
    )
    return True

  def _timer_expired(self, game):
    self._confront_timers.pop(game["id"], None)
    task = asyncio.create_task(self._run_confront_timer(game))
    self._timer_tasks.add(task)
    task.add_done_callback(self._timer_finished)

  def _timer_finished(self, task):
    self._timer_tasks.discard(task)
    if not task.cancelled() and (error := task.exception()):
      logger.error("Tongo auto-confront failed", exc_info=error)

  async def _run_confront_timer(self, game):
    try:
      await self._confront_game(game, "timer")
    except OperationalError as exc:
      if exc.args[0] in (1205, 1213, 2002, 2003, 2006, 2013):
        self._schedule_confront(game, delay=60)
      raise

  async def _recover_confront(self, game, source: str):
    if game["seconds_remaining"] <= 0:
      return await self._confront_game(game, source)
    if self._schedule_confront(game) and source == "reboot":
      chair = await self.bot.current_guild.fetch_member(int(game["chair_user_id"]))
      zeks_table = await self.bot.fetch_channel(get_channel_id("zeks-table"))
      card = TongoCard(
        title="REBOOT DETECTED! Resuming Tongo...",
        description="We had a game in progress! ***Rude!***\n\n"
                    f"The current game started by **{chair.display_name}** has been resumed.\n\n"
                    f"This Tongo game will end <t:{game['created_epoch'] + TONGO_DURATION_SECONDS}:R>.",
        color=discord.Color.red()
      )
      card.image = "https://i.imgur.com/K4hUjh6.gif"
      card.footer = f"Ferengi Rule of Acquisition {random.choice(rules_of_acquisition)}"
      card.icon = QUARK_THUMBNAIL
      await zeks_table.send(allowed_mentions=discord.AllowedMentions.none(), view=card.view(play=True))

  # __________        _____
  # \______   \ _____/ ____\___________   ____   ____
  #  |       _// __ \   __\/ __ \_  __ \_/ __ \_/ __ \
  #  |    |   \  ___/|  | \  ___/|  | \/\  ___/\  ___/
  #  |____|_  /\___  >__|  \___  >__|    \___  >\___  >
  #         \/     \/          \/            \/     \/
  tongo_referee_group = discord.SlashCommandGroup("referee", "Referee commands for Tongo.")

  @tongo_referee_group.command(name="toggle_block_tongo", description="(ADMIN RESTRICTED) Enable or disable Tongo games.")
  @commands.check(user_check)
  async def toggle_block_tongo(self, ctx: discord.ApplicationContext, block: bool):
    await db_set_tongo_block_new_games(block)
    await ctx.respond(
      view=TongoCard(
        title="Tongo Game Blocking Updated",
        description=f"New games are now {'blocked' if block else 'allowed'}.",
        color=discord.Color.blurple()
      ).view(),
      ephemeral=True
    )

  @tongo_referee_group.command(name="confront_tongo_game", description="(ADMIN RESTRICTED) Force Confrontation of the current Tongo game.")
  @commands.check(user_check)
  async def confront_tongo_game(self, ctx):
    await ctx.defer(ephemeral=True)

    active_game = await db_get_open_game()
    if not active_game:
      return await ctx.respond(view=TongoCard(
        title="No Active Tongo Game",
        description="There is currently no open Tongo game to confront.",
        color=discord.Color.red()
      ).view(), ephemeral=True)

    status = await self._confront_game(active_game, "referee")
    if status is None:
      return await ctx.respond(view=TongoCard(title="Another Handler Already Closed Or Claimed That Game.").view(), ephemeral=True)
    await ctx.respond(view=TongoCard(
      title="Tongo Game Confronted!",
      description=f"Game #{active_game['id']} is **{status}**.",
      color=discord.Color.gold()
    ).view(), ephemeral=True)

  # @tongo_referee_group.command(
  #   name="zek_investment",
  #   description="(ADMIN RESTRICTED) Have Zek make things extra spicy."
  # )
  # @commands.check(user_check)
  # async def zek_investment(self, ctx: discord.ApplicationContext):
  #   await ctx.defer(ephemeral=True)

  #   game = await db_get_open_game()
  #   if not game:
  #     return await ctx.respond(embed=discord.Embed(
  #       title="No Active Tongo Game",
  #       description="There is no ongoing Tongo game to add a Consortium badge to!",
  #       color=discord.Color.red()
  #     ), ephemeral=True)

  #   self.zek_consortium_activated = False

  #   result = await self._find_consortium_badge_to_add(game['id'])
  #   if not result:
  #     return await ctx.respond(embed=discord.Embed(
  #       title="No Eligible Consortium Badge",
  #       description="There is no badge that 3 or more players want at a shared prestige level.",
  #       color=discord.Color.red()
  #     ), ephemeral=True)

  #   badge_info_id, prestige = result
  #   await self._invoke_zek_consortium(badge_info_id, prestige)
  #   self.zek_consortium_activated = True

  #   await ctx.respond(embed=discord.Embed(
  #     title="Consortium Toss Complete",
  #     description="A badge has been thrown into the Continuum by Grand Nagus Zek.",
  #     color=discord.Color.gold()
  #   ), ephemeral=True)


#
# UTILS
#
async def send_continuum_images_to_channel(trade_channel, continuum_images):
  for page, image in enumerate(continuum_images, start=1):
    card = TongoCard(title="The Great Material Continuum", color=discord.Color.dark_gold(), badge_preview=True, image=f"attachment://{image.filename}")
    await trade_channel.send(view=card.view(play=page == len(continuum_images)), file=image)


# ________                      .__
# \_____  \  __ __   ___________|__| ____   ______
#  /  / \  \|  |  \_/ __ \_  __ \  |/ __ \ /  ___/
# /   \_/.  \  |  /\  ___/|  | \/  \  ___/ \___ \
# \_____\ \_/____/  \___  >__|  |__|\___  >____  >
#        \__>           \/              \/     \/

async def db_get_related_tongo_badge_trades(user_discord_id, selected_user_badges):
  instance_ids = [b["badge_instance_id"] for b in selected_user_badges]
  placeholders = ", ".join(["%s"] * len(instance_ids))
  async with AgimusDB(dictionary=True) as query:
    await query.execute(f"""
      SELECT t.* FROM badge_instance_trades t
      WHERE t.status IN ('pending', 'active')
        AND (t.requestor_id = %s OR t.requestee_id = %s)
        AND (EXISTS (
          SELECT 1 FROM trade_offered_badge_instances o
          WHERE o.trade_id = t.id AND o.badge_instance_id IN ({placeholders})
        ) OR EXISTS (
          SELECT 1 FROM trade_requested_badge_instances r
          WHERE r.trade_id = t.id AND r.badge_instance_id IN ({placeholders})
        ))
    """, (str(user_discord_id), str(user_discord_id), *instance_ids, *instance_ids))
    return await query.fetchall()


# _________                __  .__                           .___
# \_   ___ \  ____   _____/  |_|__| ____  __ __ __ __  _____ |   | _____ _____     ____   ____   ______
# /    \  \/ /  _ \ /    \   __\  |/    \|  |  \  |  \/     \|   |/     \\__  \   / ___\_/ __ \ /  ___/
# \     \___(  <_> )   |  \  | |  |   |  \  |  /  |  /  Y Y  \   |  Y Y  \/ __ \_/ /_/  >  ___/ \___ \
#  \______  /\____/|___|  /__| |__|___|  /____/|____/|__|_|  /___|__|_|  (____  /\___  / \___  >____  >
#         \/            \/             \/                  \/          \/     \//_____/      \/     \/
async def generate_paginated_continuum_images(continuum_badges):
  from rendering.badges.layout import _get_badge_slot_dimensions
  from rendering.badges.slots import compose_badge_slot
  from rendering.shared import buffer_image_to_discord_file

  dims = _get_badge_slot_dimensions()
  margin = 20
  items_per_page = 12
  pages = [continuum_badges[i:i + items_per_page] for i in range(0, len(continuum_badges), items_per_page)]
  total_pages = len(pages)
  total_badges = len(continuum_badges)
  results = []

  fonts = load_fonts(general_size=50)
  text_font = fonts.general

  slot_height = int(dims.slot_height // 2)
  slot_width = dims.slot_height

  for page_index, page_badges in enumerate(pages):
    canvas_w = 800
    canvas_h = 100 + ((slot_height + 10) * math.ceil(len(page_badges) / 4)) + 115
    base_image = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0))

    # Load header/footer/bg
    header = await threaded_image_open("./images/templates/tongo/continuum_header.png")
    row_bg = await threaded_image_open("./images/templates/tongo/continuum_bg.png")
    footer = await threaded_image_open("./images/templates/tongo/continuum_footer.png")

    base_image.paste(header, (0, 0))

    row_y = 100
    row_h = slot_height + 10
    rows = math.ceil(len(page_badges) / 4)
    for i in range(rows):
      base_image.paste(row_bg, (0, row_y + i * row_h))

    base_image.paste(footer, (0, row_y + rows * row_h))

    # Build slots
    badge_slots = []
    for badge in page_badges:
      badge_image = await get_cached_base_badge_canvas(badge['badge_filename'])
      slot_frames = compose_badge_slot(badge, get_theme_colors('gold'), badge_image, disable_overlays=True, resize=True)
      badge_slots.append(slot_frames[0])

    current_y = row_y + 5
    index = 0
    for row in range(rows):
      row_badges = badge_slots[index:index+4]
      total_row_w = len(row_badges) * (slot_width // 2) + (len(row_badges) - 1) * margin
      x = (canvas_w - total_row_w) // 2
      for slot in row_badges:
        base_image.paste(slot, (x, current_y), slot)
        x += (slot_width // 2) + margin
      current_y += row_h
      index += 4

    # Footer text
    footer_text = f"{total_badges} TOTAL"
    if total_pages > 1:
      footer_text += f" -- PAGE {page_index + 1:02} OF {total_pages:02}"

    draw = ImageDraw.Draw(base_image)
    draw.text((canvas_w // 2, canvas_h - 50), footer_text, font=text_font, fill="#FCCE67", anchor="mm")

    results.append(buffer_image_to_discord_file(base_image, f"continuum_page_{page_index + 1}.png"))

  return results
