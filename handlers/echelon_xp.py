# handlers/echelon_xp.py
import asyncio
import random

import discord
from colorama import Fore, Style, Back
from pymysql.err import OperationalError

from common.channel_utils import get_channel_id, get_channel_ids_list
from common.config_utils import config
from common.discord_bot import bot
from common.emoji_utils import get_emoji
from common.logs import logger

from queries.holodeck import levels as holo_levels
from queries.orchids import level_rolls
from views.echelon.orchid import orchid_card
from queries.trade_transactions import lock_trade_users
from queries.echelon_xp import xp_transaction, db_get_echelon_progress, db_update_echelon_progress, db_insert_echelon_history
from services.echelon.rewards import get_user_prestige_level, award_initial_welcome_package, award_level_up_badge, \
  award_possible_pattern_buffer, award_special_badge_prestige_echoes
from services.badges.prestige import PRESTIGE_TIERS, PRESTIGE_THEMES
from rendering.badges.slots import generate_badge_preview
from views.badges.public import badge_launcher
from views.echelon.level_up import (
  _reward_username,
  _resolve_badge_ping_target,
  post_level_up_embed,
  post_prestige_advancement_embed,
  post_first_level_welcome_embed,
  buffer_dm,
)


blocked_level_up_sources = [
  "Personal Log",
  "Code 47",
  "Classified by Section 31"
]


# ____  _____________     _____                           .___.__
# \   \/  /\______   \   /  _  \__  _  _______ _______  __| _/|__| ____    ____
#  \     /  |     ___/  /  /_\  \ \/ \/ /\__  \\_  __ \/ __ | |  |/    \  / ___\
#  /     \  |    |     /    |    \     /  / __ \|  | \/ /_/ | |  |   |  \/ /_/  >
# /___/\  \ |____|     \____|__  /\/\_/  (____  /__|  \____ | |__|___|  /\___  /
#       \_/                    \/             \/           \/         \//_____/
async def award_xp(user: discord.User, amount: int, reason: str, channel=None, *, grant_level_rewards=False, source=None):
  """
  Award XP to a user, check if they level up, update their record, and log the award.
  NOTE: Use `grant_xp` from `handlers.xp` if you want to give user's xp publically! It handles double xp and level ups, etc!
  """
  user_discord_id = str(user.id)
  channel_id = channel.id if channel else None
  # Retry only transactions MySQL rolled back. Never replay post-commit rewards.
  for attempt in range(3):
    try:
      current, new_level, grant_level_rewards, orchid_levels, holos = await _record_xp(
        user_discord_id, amount, reason, channel_id, grant_level_rewards)
      break
    except OperationalError as error:
      if error.args[:1] != (1213,) or attempt == 2:
        raise
      logger.warning("XP deadlock for %s (%s), retry %d/2", user_discord_id, reason, attempt + 1)
      await asyncio.sleep(random.uniform(0.05, 0.15) * 2 ** attempt)

  console_log_xp_history(user, amount, reason)
  if current and current["current_level"] >= new_level:
    return False

  console_log_level_up(user, new_level)
  if grant_level_rewards and new_level:
    await handle_user_level_up(user, new_level, source=source, holos=holos, orchid_levels=orchid_levels)

  elif orchid_levels:
    view, art = orchid_card(_reward_username(user), orchid_levels)
    notification_channel = bot.get_channel(get_channel_id(config["handlers"]["xp"]["notification_channel"]))
    try:
      await notification_channel.send(view=view, files=[art] if art else [], allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
      logger.exception("Orchid credited but announcement failed for %s", user.id)
  return new_level


async def _record_xp(user_discord_id, amount, reason, channel_id, grant_level_rewards):
  """Read fresh progress and commit the award and transactional rewards together."""
  async with xp_transaction() as db:
    accounts = await lock_trade_users(db, user_discord_id)
    if reason == "intro_message":
      grant_level_rewards = bool(accounts[user_discord_id]["xp_enabled"])
    await db.execute("SELECT current_xp,current_level FROM echelon_progress WHERE user_discord_id=%s FOR UPDATE", (user_discord_id,))
    current = await db.fetchone()
    new_total_xp = (current["current_xp"] if current else 0) + amount
    new_level = level_for_total_xp(new_total_xp)
    await db_update_echelon_progress(user_discord_id, new_total_xp, new_level, cursor=db)
    await db_insert_echelon_history(user_discord_id, amount, new_level, channel_id, reason, cursor=db)
    first = current["current_level"] + 1 if current else 1
    orchid_levels = await level_rolls(db, user_discord_id, first, new_level)
    holos = await holo_levels(db, user_discord_id, first, new_level) if grant_level_rewards else []
  return current, new_level, grant_level_rewards, orchid_levels, holos


async def deduct_xp(user_discord_id: str, amount: int, channel_id, reason: str):
  """
  Deduct XP from a user.
  Only for for admin corrections, etc (hopefully never needed...).
  """
  current = await db_get_echelon_progress(user_discord_id)
  if not current:
    return

  new_total_xp = max(current['current_xp'] - amount, 0)
  new_level = level_for_total_xp(new_total_xp)

  await db_update_echelon_progress(user_discord_id, new_total_xp, new_level)
  await db_insert_echelon_history(user_discord_id, -amount, new_level, channel_id, reason)

async def force_set_xp(user_discord_id: str, new_xp: int, reason: str):
  """
  Manually set a user's XP to a specific value.
  Debugging tool.
  """
  new_level = level_for_total_xp(new_xp)

  await db_update_echelon_progress(user_discord_id, new_xp, new_level)
  await db_insert_echelon_history(user_discord_id, 0, new_level, None, reason)  # 0 xp gained, just admin override


# .____                      .__     ____ ___       ._.
# |    |    _______  __ ____ |  |   |    |   \______| |
# |    |  _/ __ \  \/ // __ \|  |   |    |   /\____ \ |
# |    |__\  ___/\   /\  ___/|  |__ |    |  / |  |_> >|
# |_______ \___  >\_/  \___  >____/ |______/  |   __/__
#         \/   \/          \/                 |__|   \/
async def handle_user_level_up(member: discord.User, level: int, source=None, holos=(), orchid_levels=()):
  # logger.info(f"[DEBUG] Handling user level up: {member.display_name} to level {level}")

  prestige_before = await get_user_prestige_level(member)
  # logger.info(f"prestige_before: {prestige_before}")

  badge_data = None
  source_details = determine_level_up_source_details(member, source)
  if level == 1:
    badge_data = await award_initial_welcome_package(member)
    await post_first_level_welcome_embed(member, badge_data, source_details, holos=holos, orchid_levels=orchid_levels)
    return
  else:
    badge_data = await award_level_up_badge(member)
    awarded_buffer_pattern = await award_possible_pattern_buffer(member)

  prestige_after = await get_user_prestige_level(member)
  # logger.info(f"prestige_after: {prestige_after}")

  rewards = dict(holos=holos, orchid_levels=orchid_levels, buffers=int(awarded_buffer_pattern))
  # Handle Prestige Advancement
  if prestige_after > prestige_before:
    await award_special_badge_prestige_echoes(member, prestige_after)
    await post_prestige_advancement_embed(member, level, prestige_after, badge_data, source_details, **rewards)
  # Handle Standard Level Ups
  else:
    await post_level_up_embed(member, level, badge_data, source_details, **rewards)

  if awarded_buffer_pattern:
    await buffer_dm(member, awarded_buffer_pattern)


async def post_badge_repair_embed(member: discord.User, badge_data: dict, reason: str = None):
  """
  Build and send a badge notification embed to the XP notification channel.
  """
  mention = await _resolve_badge_ping_target(member)

  badge_prestige = badge_data['prestige_level']

  discord_file, attachment_url = await generate_badge_preview(member.id, badge_data, theme='teal')

  embed_description = f"{mention}'s inventory has been corrected with a {PRESTIGE_TIERS[badge_prestige]} Tier **Badge Correction**."
  if reason:
    embed_description = f"\n\nReason: `{reason}`"
  if badge_data.get('was_on_wishlist', False):
    embed_description += f"\n\nIt was also on their ✨ **wishlist** ✨! {get_emoji('picard_yes_happy_celebrate')}"

  embed_color = discord.Color.blurple()
  if badge_prestige > 0:
    prestige_color = PRESTIGE_THEMES[badge_prestige]['primary']
    embed_color = discord.Color.from_rgb(prestige_color[0], prestige_color[1], prestige_color[2])

  embed=discord.Embed(
    title="Badge Correction!",
    description=embed_description,
    color=embed_color
  )
  embed.set_image(url=attachment_url)
  embed.set_thumbnail(url=random.choice(config["handlers"]["xp"]["celebration_images"]))
  embed.add_field(name=badge_data['badge_name'], value=badge_data['badge_url'], inline=False)
  embed.add_field(name="\u200b", inline=False, value="Browse your badges with `/badges` · Manage notifications with `/settings`")

  notification_channel = bot.get_channel(get_channel_id(config["handlers"]["xp"]["notification_channel"]))
  message = await notification_channel.send(content=f"## {mention}: You've Received A Badge Correction", file=discord_file, embed=embed, view=badge_launcher())
  # Add + emoji so that users can add it as well to add the badge to their wishlist
  await message.add_reaction("✅")

async def post_badge_grant_embed(member: discord.User, badge_data: dict, reason: str = None):
  """
  Build and send a badge notification embed to the XP notification channel.
  """
  mention = await _resolve_badge_ping_target(member)

  badge_prestige = badge_data['prestige_level']

  discord_file, attachment_url = await generate_badge_preview(member.id, badge_data)

  embed_description = f"{mention} has received a {PRESTIGE_TIERS[badge_prestige]} Tier **Badge Grant!**."
  if reason:
    embed_description = f"\n\nReason: `{reason}`"
  if badge_data.get('was_on_wishlist', False):
    embed_description += f"\n\nIt was also on their ✨ **wishlist** ✨! {get_emoji('picard_yes_happy_celebrate')}"

  embed_color = discord.Color.blurple()
  if badge_prestige > 0:
    prestige_color = PRESTIGE_THEMES[badge_prestige]['primary']
    embed_color = discord.Color.from_rgb(prestige_color[0], prestige_color[1], prestige_color[2])

  embed=discord.Embed(
    title="Badge Grant!",
    description=embed_description,
    color=embed_color
  )
  embed.set_image(url=attachment_url)
  embed.set_thumbnail(url=random.choice(config["handlers"]["xp"]["celebration_images"]))
  embed.add_field(name=badge_data['badge_name'], value=badge_data['badge_url'], inline=False)
  embed.add_field(name="\u200b", inline=False, value="Browse your badges with `/badges` · Manage notifications with `/settings`")

  notification_channel = bot.get_channel(get_channel_id(config["handlers"]["xp"]["notification_channel"]))
  message = await notification_channel.send(content=f"## {mention}: You've Received A Badge Grant!", file=discord_file, embed=embed, view=badge_launcher())
  # Add + emoji so that users can add it as well to add the badge to their wishlist
  await message.add_reaction("✅")

# .____                      .__             ____ ___           ____ ___   __  .__.__
# |    |    _______  __ ____ |  |           |    |   \______   |    |   \_/  |_|__|  |   ______
# |    |  _/ __ \  \/ // __ \|  |    ______ |    |   /\____ \  |    |   /\   __\  |  |  /  ___/
# |    |__\  ___/\   /\  ___/|  |__ /_____/ |    |  / |  |_> > |    |  /  |  | |  |  |__\___ \
# |_______ \___  >\_/  \___  >____/         |______/  |   __/  |______/   |__| |__|____/____  >
#         \/   \/          \/                         |__|                                  \/
def is_message_channel_unblocked(message: discord.Message) -> bool:
  """Checks whether a message was posted in a non-blocked channel."""
  blocked_channels = get_channel_ids_list(config["handlers"]["starboard"]["blocked_channels"])

  if isinstance(message.channel, discord.Thread):
    return message.channel.parent.id not in blocked_channels
  if isinstance(message.channel, (discord.TextChannel, discord.VoiceChannel, discord.StageChannel)):
    return message.channel.id not in blocked_channels

  return False

def determine_level_up_source_details(user: discord.User, source) -> str:
  # logger.info("Level Up Source:")
  """Returns a short description string about what caused the XP level-up event."""
  if isinstance(source, discord.Message):
    return _message_source_details(source)
  elif isinstance(source, discord.Reaction):
    return _reaction_source_details(user, source)
  elif isinstance(source, discord.ScheduledEvent):
    return _event_source_details(source)
  elif isinstance(source, str):
    return source
  else:
    return random.choice(blocked_level_up_sources)  # fallback

def _message_source_details(message: discord.Message) -> str:
  if is_message_channel_unblocked(message):
    if message.poll:
      return f"Voting in the poll: {message.jump_url}"
    return f"Their message at: {message.jump_url}"
  else:
    return random.choice(blocked_level_up_sources)

def _reaction_source_details(user: discord.User, reaction: discord.Reaction) -> str:
  if is_message_channel_unblocked(reaction.message):
    if user.id == reaction.message.author.id:
      return f"Receiving a {reaction.emoji} reaction on their message: {reaction.message.jump_url}"
    else:
      return f"Reacting with {reaction.emoji} to a message: {reaction.message.jump_url}"
  else:
    return random.choice(blocked_level_up_sources)

def _event_source_details(event: discord.ScheduledEvent) -> str:
  return f"Creating the event: `{event.name}`"

#   ______________________________
#  /  _____/\_   _____/\__    ___/_____
# /   \  ___ |    __)_   |    | /  ___/
# \    \_\  \|        \  |    | \___ \
#  \______  /_______  /  |____|/____  >
#         \/        \/              \/
async def get_user_echelon_progress(user_discord_id: str) -> dict:
  """
  Retrieve the user's full echelon_progress record.
  Intended for internal lookups and validation.
  """
  return await db_get_echelon_progress(user_discord_id)

async def get_xp_summary(user_discord_id: str) -> dict:
  """
  Return a summary dictionary with user's level, XP into level, XP required to next level, and total XP.
  Useful for user-facing displays like profiles or progress bars.
  """
  progress = await db_get_echelon_progress(user_discord_id)

  if not progress:
    return {
      "level": 1,
      "xp_into_level": 0,
      "xp_required": xp_required_for_level(1),
      "total_xp": 0
    }

  total_xp = progress['current_xp']
  level, xp_into_level, xp_required = xp_progress_within_level(total_xp)

  return {
    "level": level,
    "xp_into_level": xp_into_level,
    "xp_required": xp_required,
    "total_xp": total_xp
  }

# ____  _____________  _________
# \   \/  /\______   \ \_   ___ \ __ ____________  __ ____
#  \     /  |     ___/ /    \  \/|  |  \_  __ \  \/ // __ \
#  /     \  |    |     \     \___|  |  /|  | \/\   /\  ___/
# /___/\  \ |____|      \______  /____/ |__|    \_/  \___  >
#       \_/                    \/                        \/
def xp_required_for_level(level: int) -> int:
  """
  Calculate the amount of XP required to level up from the given level.
  Applies cubic ease-in/ease-out curve up to Level 170, then flat 420 XP per level.
  """
  if level <= 0:
    return 0
  if level > 170:
    return 369

  t = (level - 1) / (170 - 1)
  ease = 3 * (t**2) - 2 * (t**3)
  return int(69 + (369 - 69) * ease)

_xp_to_level_170 = None
def total_xp_to_level_170() -> int:
  global _xp_to_level_170
  if _xp_to_level_170 is None:
    _xp_to_level_170 = sum(xp_required_for_level(level) for level in range(1, 170))
  return _xp_to_level_170

def level_for_total_xp(total_xp: int) -> int:
  """
  Calculate the amount of XP required to level up from the given level.
  Applies cubic ease-in/ease-out curve up to Level 170, then flat 420 XP per level.
  """
  xp = 0
  level = 1

  while True:
    needed = xp_required_for_level(level)
    if xp + needed > total_xp:
      break
    xp += needed
    level += 1

  return level

def xp_progress_within_level(total_xp: int) -> tuple[int, int, int]:
  """
  Returns the user's current level, how much XP they have into that level,
  and the XP required to reach the next level.
  Useful for progress bars and UI displays.
  """
  level = level_for_total_xp(total_xp)
  xp_at_level_start = sum(xp_required_for_level(lvl) for lvl in range(1, level))
  xp_into_level = total_xp - xp_at_level_start
  xp_required = xp_required_for_level(level)
  return level, xp_into_level, xp_required

def calculate_next_level_xp_gap(level: int) -> int:
  """
  Shortcut function to return how much XP is needed to level up from a given level.
  """
  return xp_required_for_level(level)


# _________                            .__            ____ ___   __  .__.__
# \_   ___ \  ____   ____   __________ |  |   ____   |    |   \_/  |_|__|  |   ______
# /    \  \/ /  _ \ /    \ /  ___/  _ \|  | _/ __ \  |    |   /\   __\  |  |  /  ___/
# \     \___(  <_> )   |  \\___ (  <_> )  |_\  ___/  |    |  /  |  | |  |  |__\___ \
#  \______  /\____/|___|  /____  >____/|____/\___  > |______/   |__| |__|____/____  >
#         \/            \/     \/                \/                               \/

# XP logging color rotation
current_color = 0
xp_colors = [
  Fore.RED, Fore.LIGHTRED_EX, Fore.YELLOW, Fore.LIGHTYELLOW_EX,
  Fore.GREEN, Fore.LIGHTGREEN_EX, Fore.LIGHTCYAN_EX, Fore.CYAN,
  Fore.LIGHTBLUE_EX, Fore.BLUE, Fore.MAGENTA, Fore.LIGHTMAGENTA_EX
]
# XP logging reasons
reason_descriptions = {
  "posted_message": "posting a message",
  "added_reaction": "adding a reaction",
  "got_single_reaction": "getting a reaction",
  "got_reactions": "getting lots of reactions",
  "intro_message": "posting an introduction in #first-contact",
  "starboard_post": "getting a post sent to the starboard",
  "used_computer": "using the computer",
  "used_wordcloud": "generating a wordcloud",
  "played_zork": "playing zork",
  "created_event": "creating an event",
  "tongo_loss": "losing badges in tongo",
  "poll_vote": "voting in a poll",
}

def console_log_xp_history(user: discord.User, amt: int, reason: str):
  global current_color
  msg_color = xp_colors[current_color]
  reason_text = reason_descriptions.get(reason, reason)
  star = f"{msg_color}{Style.BRIGHT}*{Style.NORMAL}{Fore.RESET}"
  logger.info(f"{star} {msg_color}{user.display_name}{Fore.RESET} earns {msg_color}{amt} XP{Fore.RESET} for {Style.BRIGHT}{reason_text}{Style.RESET_ALL}! {star}")
  current_color = (current_color + 1) % len(xp_colors)

def console_log_level_up(user: discord.User, new_level: int):
  rainbow_l = f"{Back.RESET}{Back.RED} {Back.YELLOW} {Back.GREEN} {Back.CYAN} {Back.BLUE} {Back.MAGENTA}{Back.RESET}"
  rainbow_r = f"{Back.RESET}{Back.MAGENTA} {Back.BLUE} {Back.CYAN} {Back.GREEN} {Back.YELLOW} {Back.RED}{Back.RESET}"
  logger.info(f"{rainbow_l} {Style.BRIGHT}{user.display_name}{Style.RESET_ALL} reached Level {new_level}! {rainbow_r}")
