import json
import random

import discord

from common.channel_utils import get_channel_id
from common.config_utils import config
from common.db import get_user
from common.discord_bot import bot
from common.emoji_utils import get_emoji
from common.logs import logger
from services.badges.prestige import PRESTIGE_TIERS, PRESTIGE_THEMES
from rendering.badges.slots import generate_badge_preview
from views.shared.components import BadgeContainer, badge_metadata
from views.crystals.components import OpenCrystalHub
from views.badges.public import AddToWishlist, OpenBadgeHub


# Load level up messages
with open("./data/level_up_messages.json") as f:
  random_level_up_messages = json.load(f)


def _reward_username(member: discord.abc.User) -> str:
  return f"**{discord.utils.escape_markdown(discord.utils.escape_mentions(member.name))}**"


async def _resolve_badge_ping_target(member: discord.abc.User) -> str:
  user_details = await get_user(member.id)
  if user_details.get("ping_on_badge", True):
    return member.mention
  return discord.utils.escape_markdown(discord.utils.escape_mentions(member.display_name))


def _award_mentions(member, mention):
  return discord.AllowedMentions(everyone=False, roles=False, users=[member] if mention == member.mention else False)


async def _send_level_card(member, mention, title, flavor, badge_data, source_details, *, color, details="", footer=""):
  card = BadgeContainer(color=color)
  card.add_text(f"# {title}")
  card.add_separator()
  card.add_section(
    discord.ui.TextDisplay(f"## {flavor}"),
    accessory=discord.ui.Thumbnail(url=random.choice(config["handlers"]["xp"]["celebration_images"]))
  )
  if details:
    card.add_text(details)

  files = []
  controls = []
  if badge_data:
    preview, url = await generate_badge_preview(member.id, badge_data, theme="teal")
    files.append(preview)
    tier = PRESTIGE_TIERS[badge_data["prestige_level"]]
    card.add_separator()
    card.add_text("# Badge Details")
    card.add_notices(badge_metadata(badge_data["badge_name"], tier, url=badge_data.get("badge_url")))
    if badge_data.get("was_on_wishlist"):
      card.add_text(f"It was on their ✨ **wishlist** ✨! {get_emoji('picard_yes_happy_celebrate')}")
    card.add_badge_preview(discord.MediaGalleryItem(url=url, description=badge_data["badge_name"]))
    if not badge_data["special"]:
      controls.append(AddToWishlist(badge_data["badge_info_id"]))
  else:
    card.add_gallery(discord.MediaGalleryItem(url="https://i.imgur.com/3ALMc8V.png"))

  if source_details:
    card.add_text(f"**Echelon Level Source:** {source_details}")
  card.add_notices(footer, "-# Manage XP and notifications with `/settings`.")
  card.add_row(*controls, OpenBadgeHub())
  channel = bot.get_channel(get_channel_id(config["handlers"]["xp"]["notification_channel"]))
  await channel.send(
    view=discord.ui.DesignerView(card, timeout=None, store=False),
    files=files, allowed_mentions=_award_mentions(member, mention)
  )


async def post_level_up_embed(member: discord.User, level: int, badge_data: dict, source_details=None):
  mention = await _resolve_badge_ping_target(member)
  flavor = random.choice(random_level_up_messages["messages"]).format(
    user=mention, level=level, prev_level=level - 1
  )
  tier = badge_data["prestige_level"]
  color = discord.Color.from_rgb(*PRESTIGE_THEMES[tier]["primary"][:3]) if tier else discord.Color.teal()
  await _send_level_card(member, mention, "Echelon Level Up!", flavor, badge_data, source_details, color=color)


async def post_prestige_advancement_embed(member: discord.Member, level: int, new_prestige: int, badge_data: dict, source_details=None):
  mention = await _resolve_badge_ping_target(member)
  tier = PRESTIGE_TIERS[new_prestige]
  previous = PRESTIGE_TIERS[new_prestige - 1]
  await _send_level_card(
    member, mention, f"Echelon {level} and {tier} Tier Unlocked!",
    f"**STRANGE ENERGIES AFOOT!** {mention} has entered boundary-space and earned their first **{tier}** Badge!",
    badge_data, source_details, color=discord.Color.from_rgb(*PRESTIGE_THEMES[new_prestige]["primary"][:3]),
    details=(
      f"Inside the *Prestige Quantum Improbability Field*, every level makes **{tier}** badges more likely "
      f"and **{previous}** badges less likely."
    ),
    footer="-# Echoes of their past have carried forward. Their special badges have ascended alongside them!"
  )


async def post_first_level_welcome_embed(member, badge_data, source_details=None):
  mention = await _resolve_badge_ping_target(member)
  if badge_data:
    flavor = f"**TRANSPORTER SIGNAL INBOUND!** Welcome aboard The Hood, {mention}!"
    details = "Your activity aboard The Hood earns you XP and Badges you can collect and trade with other crew members."
  else:
    channel = bot.get_channel(get_channel_id(config["agimus_announcement_channel"]))
    flavor = f"**TRANSPORTER SIGNAL CONVERSION COMPLETE!** Welcome to the Echelon System, {mention}!"
    details = (
      "Your Legacy XP is still available in `/profile` for bragging rights. Your existing badges remain at the "
      f"Standard Prestige Tier. Read about the new system in {channel.mention}."
    )
  await _send_level_card(
    member, mention, "Echelon 1!", flavor, badge_data, source_details, color=discord.Color.green(),
    details=details, footer="-# Participation in the Echelon System is optional."
  )


async def post_buffer_pattern_acquired_embed(member: discord.Member, level: int, number_of_patterns: int = 1):
  """
  Sends a public card to the XP notification channel announcing that the user
  has acquired a Crystal Pattern Buffer.

  If they received more than one (only currently occurs when they first hit Echelon 1),
  there's a little special messaging instead of the standard.
  """
  username = _reward_username(member)

  gelrak_v = await bot.fetch_channel(get_channel_id("gelrak-v"))

  card = BadgeContainer(color=discord.Color.teal())
  if level > 1:
    card.add_text("# Crystal Pattern Buffer Acquired!")
    card.add_separator()
    card.add_text(f"{username} {random.choice(BUFFER_PATTERN_AQUISITION_REASONS)} **Crystal Pattern Buffer** "
                  f"when they reached Echelon {level}!\n\nThey can now use it to replicate a Crystal from scratch over in {gelrak_v.mention}!")
  else:
    card.add_text("# Crystal Pattern Buffers Acquired!")
    card.add_separator()
    card.add_text(f"{username} materialized onto the transporter pad with **{number_of_patterns} Crystal Pattern Buffers** "
                  f"in their hands when they reached Echelon {level}!\n\n"
                  f"They can now use them to replicate **{number_of_patterns}** Crystals from scratch over in {gelrak_v.mention}!")
  card.add_gallery(discord.MediaGalleryItem(url=random.choice(BUFFER_PATTERN_AQUISITION_GIFS)))
  card.add_notices("-# Use `/crystals` → **Replicator** to materialize a freshly minted Crystal!")
  card.add_row(OpenCrystalHub())
  notification_channel = bot.get_channel(get_channel_id(config['handlers']['xp']['notification_channel']))
  await notification_channel.send(
    view=discord.ui.DesignerView(card, timeout=None, store=False),
    allowed_mentions=discord.AllowedMentions.none()
  )
  buffer_awardee = await get_user(member.id)
  if (buffer_awardee['pattern_buffer']):
    try:
      dm = BadgeContainer(color=discord.Color.teal())
      dm.add_text("# Crystal Pattern Buffer Acquired!")
      dm.add_separator()
      dm.add_text("You have acquired a Crystal Pattern Buffer!")
      dm.add_gallery(discord.MediaGalleryItem(url=random.choice(BUFFER_PATTERN_AQUISITION_GIFS)))
      dm.add_notices(f"-# Go to {gelrak_v.mention} and use `/crystals` → **Replicator** to materialize it.")
      await member.send(view=discord.ui.DesignerView(dm, timeout=None, store=False))
    except discord.Forbidden:
      logger.info(f"Error sending {member.display_name} a message when they received a Crystal Pattern Buffer.")

BUFFER_PATTERN_AQUISITION_REASONS = [
  "was exploring the Jefferies Tubes and stumbled across a",
  "was browsing some weird Holodeck programs and found a",
  "opened a dusty crate in Cargo Bay 4 and was surprised to see a",
  "fucked around and found out, and also found a",
  "made an important scientific discovery, a *fascinating*",
  "was just pressing random LCARS buttons in the Transporter Room and discovered a",
  "hacked the Gibson and downloaded a",
  "was swimming in Cetecean Ops and uncovered a",
  "was scanning for lifeforms and instead scanned a",
  "ordered `Steak, Hot, for their mouth` but instead it spit out a",
  "was eating some snacks in Ten Forward and bit into a lost",
  "was digging up weird dirt but dug up a",
  "overloaded the Deflector Dish and it spat out a",
  "found a mislabeled isolinear chip that contained a fully encoded",
  "asked the replicator for a `BANANA, HOT` and got a glowing",
  "was trying to synthesize raktajino and got a warm",
  "ran a Level-Five Diagnostic and the results came back with one unexpected",
  "was reconfiguring the warp core's resonance frequency and discovered a",
  "asked for a sonic shower and out sprayed a",
  "activated a forgotten TOS-era control panel and found a vintage-looking",
]

BUFFER_PATTERN_AQUISITION_GIFS = [
  "https://i.imgur.com/lgP2miO.gif",
  "https://i.imgur.com/ziLTH4f.gif",
  "https://i.imgur.com/RVEncra.gif",
  "https://i.imgur.com/O8FIb0I.gif"
]
