from views.shared import notification_dms as dms
from views.shared.notification_dms import send_notification
import json
import random

import discord

from common.channel_utils import get_channel_id
from common.config_utils import config
from common.db import get_user
from common.discord_bot import bot
from common.emoji_utils import get_emoji
from common.logs import logger
from queries.user_settings import db_flip_badge_pings
from services.badges.prestige import PRESTIGE_TIERS, PRESTIGE_THEMES
from rendering.badges.slots import generate_badge_preview
from views.shared.components import BadgeContainer, badge_metadata
from views.crystals.components import OpenCrystalHub
from views.holodeck.public import OpenHolodeck, location, level_section, introduce
from views.echelon.orchid import orchid_details, orchid_note
from views.badges.public import AddToWishlist, OpenBadgeHub


# Load level up messages
with open("./data/level_up_messages.json") as f:
  random_level_up_messages = json.load(f)


def _reward_username(member: discord.abc.User) -> str:
  return f"**{discord.utils.escape_markdown(discord.utils.escape_mentions(member.display_name))}**"


async def _resolve_badge_ping_target(member: discord.abc.User) -> str:
  user_details = await get_user(member.id)
  if user_details.get("ping_on_badge", True):
    return member.mention
  return discord.utils.escape_markdown(discord.utils.escape_mentions(member.display_name))


class ToggleLevelPings(discord.ui.Button):
  def __init__(self):
    super().__init__(label="Enable/Disable These Pings", emoji="🔘",
                     style=discord.ButtonStyle.secondary, custom_id="agimus:echelon:toggle_pings")

  async def callback(self, interaction):
    await interaction.response.defer(ephemeral=True, invisible=False)
    enabled = await db_flip_badge_pings(str(interaction.user.id))
    if enabled is None:
      await interaction.edit_original_response(
        embed=discord.Embed(description="No AGIMUS profile found.", color=discord.Color.red())
      )
      return
    status = "enabled" if enabled else "disabled"
    await interaction.edit_original_response(
      embed=discord.Embed(
        description=f"Your Echelon Level Up pings are now **{status}**.",
        color=discord.Color.green() if enabled else discord.Color.red()
      )
    )


class ManageNotifications(discord.ui.Button):
  def __init__(self):
    super().__init__(label="Manage DMs & Settings", style=discord.ButtonStyle.secondary,
                     custom_id="agimus:echelon:notifications")

  async def callback(self, interaction):
    from views.settings import SettingsView

    await interaction.response.defer(ephemeral=True, invisible=False)
    cog = interaction.client.get_cog("Settings")
    if cog is None:
      await interaction.edit_original_response(
        embed=discord.Embed(description="Settings are temporarily unavailable.", color=discord.Color.red())
      )
      return
    details = await get_user(interaction.user.id)
    if not details:
      await interaction.edit_original_response(
        embed=discord.Embed(description="No AGIMUS profile found.", color=discord.Color.red())
      )
      return
    view = SettingsView(cog, interaction.user, details)
    view.category = "notifications"
    view.dm_state = await dms.preferences(view.user_discord_id)
    await view.render_initial()
    view._message = await interaction.edit_original_response(view=view)


async def _send_level_card(member, title, flavor, badge_data, source_details, *, color, level, buffers, orchid_levels, holos=(), details="", footer="", settings_controls=False):
  card = BadgeContainer(color=color)
  card.add_text(f"# {title}")
  if settings_controls:
    card.add_row(ToggleLevelPings(), ManageNotifications())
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
    card.add_text("# 🛡️ Badge Details")
    card.add_text(badge_metadata(badge_data["badge_name"], tier, url=badge_data.get("badge_url")))
    if badge_data.get("was_on_wishlist"):
      card.add_text(f"It was on their ✨ **wishlist** ✨! {get_emoji('picard_yes_happy_celebrate')}")
    card.add_badge_preview(discord.MediaGalleryItem(url=url, description=badge_data["badge_name"]))
    if not badge_data["special"]:
      badge_wish = AddToWishlist(badge_data["badge_info_id"])
      badge_wish.label = "Add Badge to Wishlist"
      badge_wish.emoji = "🛡️"
      controls.append(badge_wish)
  else:
    card.add_gallery(discord.MediaGalleryItem(url="https://i.imgur.com/3ALMc8V.png"))

  await level_section(card, holos, files, controls, member)
  if source_details:
    card.add_separator()
    card.add_text(f"**Echelon Level Source:** {source_details}")
  channel = bot.get_channel(get_channel_id(config["handlers"]["xp"]["notification_channel"]))
  if buffers or orchid_levels:
    card.add_separator()
    pages = []
    username = _reward_username(channel.guild.get_member(member.id) or member)
    if buffers:
      page = RewardPage("buffer")
      card.add_text(f"{username} received **{buffers} Pattern Buffer** at Echelon {level}!", id=page.note_id)
      pages.append(page)
    if orchid_levels:
      page = RewardPage("orchid")
      card.add_text(orchid_note(username, orchid_levels), id=page.note_id)
      pages.append(page)
    card.add_row(*pages)
  if settings_controls:
    card.add_separator()
  else:
    card.add_notices(footer, "-# Manage XP and notifications with `/settings`.")
  if controls:
    card.add_row(*controls)
  hubs = [OpenBadgeHub()]
  if holos:
    hubs.append(OpenHolodeck())
  card.add_row(*hubs)
  mentions = discord.AllowedMentions.none()
  if (await get_user(member.id)).get("ping_on_badge", True):
    mentions.users = [member]
  await channel.send(
    view=discord.ui.DesignerView(card, timeout=None, store=False),
    files=files, allowed_mentions=mentions
  )
  if any(item["program"] == "welcome" for item in holos):
    await introduce(channel, member, OpenCrystalHub())
    await buffer_dm(member, 3)


async def post_level_up_embed(member: discord.User, level: int, badge_data: dict, source_details=None, *, holos=(), buffers=0, orchid_levels=()):
  flavor = random.choice(random_level_up_messages["messages"]).format(
    user=member.mention, level=level, prev_level=level - 1
  )
  tier = badge_data["prestige_level"]
  color = discord.Color.from_rgb(*PRESTIGE_THEMES[tier]["primary"][:3]) if tier else discord.Color.teal()
  await _send_level_card(member, "Echelon Level Up!", flavor, badge_data, source_details, settings_controls=True, holos=holos, buffers=buffers, orchid_levels=orchid_levels, level=level, color=color)


async def post_prestige_advancement_embed(member: discord.Member, level: int, new_prestige: int, badge_data: dict, source_details=None, *, holos=(), buffers=0, orchid_levels=()):
  tier = PRESTIGE_TIERS[new_prestige]
  previous = PRESTIGE_TIERS[new_prestige - 1]
  await _send_level_card(
    member, f"Echelon {level} and {tier} Tier Unlocked!",
    f"**STRANGE ENERGIES AFOOT!** {member.mention} has entered boundary-space and earned their first **{tier}** Badge!",
    badge_data, source_details, holos=holos, buffers=buffers, orchid_levels=orchid_levels, level=level, color=discord.Color.from_rgb(*PRESTIGE_THEMES[new_prestige]["primary"][:3]),
    details=(
      f"Inside the *Prestige Quantum Improbability Field*, every level makes **{tier}** badges more likely "
      f"and **{previous}** badges less likely."
    ),
    footer="-# Echoes of their past have carried forward. Their special badges have ascended alongside them!"
  )


async def post_first_level_welcome_embed(member, badge_data, source_details=None, *, holos=(), buffers=0, orchid_levels=()):
  if badge_data:
    flavor = f"**TRANSPORTER SIGNAL INBOUND!** Welcome aboard The Hood, {member.mention}!"
    details = "Your activity aboard The Hood earns you XP and Badges you can collect and trade with other crew members."
  else:
    channel = bot.get_channel(get_channel_id(config["agimus_announcement_channel"]))
    flavor = f"**TRANSPORTER SIGNAL CONVERSION COMPLETE!** Welcome to the Echelon System, {member.mention}!"
    details = (
      "Your Legacy XP is still available in `/profile` for bragging rights. Your existing badges remain at the "
      f"Standard Prestige Tier. Read about the new system in {channel.mention}."
    )
  await _send_level_card(
    member, "Echelon 1!", flavor, badge_data, source_details, holos=holos, buffers=buffers, orchid_levels=orchid_levels, level=1, color=discord.Color.green(),
    details=details, footer="-# Participation in the Echelon System is optional."
  )


class RewardPage(discord.ui.Button):
  """Read the original reward note from the public card, including after a restart."""
  def __init__(self, kind):
    self.kind = kind
    self.note_id = 4000001 if kind == "buffer" else 4000002
    label = "View Pattern Buffer" if kind == "buffer" else "View Tuvix Orchids"
    super().__init__(label=label, custom_id=f"agimus:echelon:{kind}")

  async def callback(self, interaction):
    note = interaction.message.get_component(self.note_id).content
    if self.kind == "orchid":
      view, art = orchid_details(note)
      files = [art] if art else []
    else:
      card = BadgeContainer(color=discord.Color.teal())
      card.add_text("# Pattern Buffer Acquired!")
      card.add_separator()
      username, _, reward = note.rpartition(" received ")
      if reward.startswith("**1 Pattern Buffer**"):
        reward = reward.removeprefix("**1 Pattern Buffer**")
        note = f"{username} {random.choice(BUFFER_PATTERN_AQUISITION_REASONS)} **Pattern Buffer**{reward}"
      card.add_text(note)
      card.add_gallery(discord.MediaGalleryItem(url=random.choice(BUFFER_PATTERN_AQUISITION_GIFS)))
      card.add_notices(buffer_help())
      card.add_row(OpenCrystalHub(), OpenHolodeck())
      view = discord.ui.DesignerView(card, timeout=None, store=False)
      files = []
    await interaction.response.send_message(view=view, files=files, ephemeral=True,
                                            allowed_mentions=discord.AllowedMentions.none())


def buffer_help():
  return (f"Generate Holos with **The Arch** in {location('holodeck-4')} "
          f"or replicate Crystals in {location('gelrak-v')}.")


async def buffer_dm(member, count):
  if (await get_user(member.id))["pattern_buffer"]:
    dm = BadgeContainer(color=discord.Color.teal())
    dm.add_text(f"# {count} Pattern Buffer{'s' if count != 1 else ''} Acquired!")
    dm.add_gallery(discord.MediaGalleryItem(url=random.choice(BUFFER_PATTERN_AQUISITION_GIFS)))
    dm.add_notices(buffer_help())
    try:
      await send_notification(member, "buffers", view=discord.ui.DesignerView(dm, timeout=None, store=False))
    except discord.Forbidden:
      logger.info(f"Unable to send a Pattern Buffer notification to {member.display_name}.")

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
