"""Section menus and the channel checks shared with public reports and trades."""
from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

import discord

from views.shared.announcements import announcement_channel
from common.channel_utils import get_channel_id
from common.config_utils import config
from queries.trade import db_get_active_requestee_trades, db_get_active_requestor_trade
from queries.trade import db_get_trade_offered_badge_instances, db_get_trade_requested_badge_instances
from queries.wishlist_trades import MAX_BADGES_PER_SIDE
from utils.check_channel_access import perform_channel_check
from .components import button

if TYPE_CHECKING:
  from views.badges.hub import BadgeHubView


ACTION_ROWS = (
  (("collection", "View Collection"), ("unowned", "Missing Badges")),
  (("sets", "Browse a Set"), ("completion", "Set Progress")),
  (("lookup", "Look Up a Badge"), ("spotlight", "Spotlight a Badge")),
)
ACTION_NAMES = {action: label for row in ACTION_ROWS for action, label in row}
SECTIONS = {"hub": "Badge Hub", "my_badges": "Collection", "tagging": "Tagging", "trading": "Badge Trading", "wishlist": "Wishlist"}
TAG_ROWS = (
  (("tag", "Tag a Badge"), ("carousel", "Tagging Carousel"), ("tagged", "Tagged Collection")),
  (("create", "Create Tag"), ("rename", "Rename Tag"), ("delete", "Delete Tag")),
)
TRADE_ROWS = (
  (("start", "Start a Trade"), ("propose", "Add Badges to Trade")),
  (("send", "Outgoing Trade"), ("incoming", "Incoming Trades")),
)
ACTION_NAMES.update({action: label for row in (*TAG_ROWS, *TRADE_ROWS) for action, label in row})
WISH_ROWS = (
  (("display", "View Wishlist"), ("matches", "Wishlist Matches"), ("dismissals", "Dismissed Matches")),
  (("add", "Add Badge"), ("remove", "Remove Badge"), ("add_set", "Add Set"), ("remove_set", "Remove Set")),
  (("lock", "Lock Badge"), ("unlock", "Unlock Badge"), ("lock_set", "Lock Set"), ("unlock_set", "Unlock Set")),
  (("opt_out", "Match Preferences"), ("clear", "Clear Wishlist")),
)
ACTION_NAMES.update({f"wish_{key}": label for row in WISH_ROWS for key, label in row})
SECTION_HELP = {
  "my_badges": "Browse your collection, check set progress, or put a badge in the spotlight.",
  "tagging": "Organize badges with your own tags, one at a time or by carousel.",
  "trading": "Offer badges to a crewmate and review incoming trades.",
  "wishlist": "Track the badges you want and find crewmates with a match.",
}
BANNERS = Path("./images/badge_hub")


def trading_here(interaction):
  return announcement_channel(interaction, "bahrats-bazaar") is not None


async def destination_for(interaction, command, *, posting):
  """Prefer the current allowed channel or thread, then the configured channels in order."""
  guild = interaction.guild
  if not guild:
    return None
  settings = config["commands"].get(command, {})
  if not settings.get("enabled", True):
    return None
  if command in ("trade start", "trade propose", "trade send", "trade incoming", "trade cancel"):
    return announcement_channel(interaction, "bahrats-bazaar")
  if command.startswith("badges ") and not posting:
    settings = {**settings, "blocked_channels": []}
  allowed = settings.get("channels", [])
  allowed_ids = [cid for name in allowed if (cid := get_channel_id(name))]
  here = interaction.channel
  designated = not allowed or here.id in allowed_ids or getattr(here, "parent_id", None) in allowed_ids
  candidates = []
  if (not posting or designated) and await perform_channel_check(interaction, settings, command):
    candidates.append(here)
  # Private access checks and trading directions can consult other allowed channels.
  if not posting or command.startswith("trade "):
    candidates.extend(guild.get_channel(cid) for cid in allowed_ids)
  for channel in candidates:
    if channel is None or not hasattr(channel, "send"):
      continue
    member_access = channel.permissions_for(interaction.user)
    if not member_access.view_channel or not member_access.read_message_history:
      continue
    if posting:
      bot_access = channel.permissions_for(guild.me)
      permission = "send_messages_in_threads" if isinstance(channel, discord.Thread) else "send_messages"
      if not (getattr(member_access, permission) and getattr(bot_access, permission)
              and bot_access.view_channel and bot_access.embed_links and bot_access.attach_files):
        continue
    return channel
  return None


SECTION_INTRO = {
  "my_badges": "Pick a prestige tier to view your collection or see what's missing. Use `Browse a Set` to see its badges, or check `Set Progress` to see how close you are. `Look Up a Badge` opens its catalog entry. `Spotlight a Badge` lets you do a little show-and-tell.",
  "tagging": "Create your own collections with custom tags! Tag a single badge, or open the carousel to work through the catalog at your own pace. `Tagged Collection` shows the results. You can rename or delete a tag here, too.",
  "trading": "Pick a crewmate or open `Wishlist Matches` to find a swap. Use `Outgoing Trade` to review your draft, remove badges from either side, or send it. Open `Incoming Trades` to respond to offers.",
  "wishlist": "Add the badges you're chasing one at a time or by the set. Lock the keepers so they stay out of wishlist matches. `Wishlist Matches` finds crewmates with something to swap, and `Dismissed Matches` lets you give a trade a second look.",
}


async def home(view: BadgeHubView, interaction):
  view.heading()
  view.card.add_text("Welcome to the Badge Hub! Choose a station below to browse your badges, get them organized, or find a crewmate who's up for a trade.")
  view.card.add_separator()
  buttons = []
  reasons = {}
  for section, help_text in SECTION_HELP.items():
    view.card.add_text(f"### {SECTIONS[section]}\n{help_text}")
    blocked = False
    if section == "trading":
      channel = await destination_for(interaction, "trade start", posting=True)
      blocked = not channel
      if blocked:
        reasons["Badge Trading"] = "Badge Trading requires access to #bahrats-bazaar."
    label = SECTIONS[section]
    buttons.append(button(label, partial(view.open_section, section=section), style=discord.ButtonStyle.primary, disabled=blocked))
  view.card.add_row(*buttons)
  view.card.add_disabled_help(reasons)
  view.card.add_hub_links(view, view.user_id, home=True, prestige=view.request.prestige)
  view.card.add_row(button("Close", view.close))


async def collection(view: BadgeHubView, interaction):
  view.heading(tier=True)
  view.card.add_text(SECTION_INTRO["my_badges"])
  view.tier_picker()
  view.card.add_separator()
  view.action_rows(ACTION_ROWS, view.open_action)


async def tagging(view: BadgeHubView, interaction):
  view.heading()
  view.card.add_text(SECTION_INTRO["tagging"])
  view.action_rows(TAG_ROWS, view.open_action)


async def wishlist(view: BadgeHubView, interaction):
  view.heading()
  view.card.add_text(SECTION_INTRO["wishlist"])
  has_matches, has_dismissals = await view.cog.bot.get_cog("Wishlist").hub_match_availability(view.user_id, view.tiers)
  review = []
  if has_dismissals:
    review.append(button("Dismissed Matches", partial(view.open_action, action="wish_dismissals")))
  if has_matches:
    review.append(button("Wishlist Matches", partial(view.open_action, action="wish_matches"), style=discord.ButtonStyle.primary))
  if review:
    view.card.add_row(*review)
  view.action_rows([[(f"wish_{key}", label) for key, label in row] for row in WISH_ROWS[1:]], view.open_action)
  view.card.add_row(button("View Wishlist", partial(view.open_action, action="wish_display"),
                           style=discord.ButtonStyle.secondary if has_matches else discord.ButtonStyle.primary))


async def trading(view: BadgeHubView, interaction):
  view.heading()
  view.card.add_text(SECTION_INTRO["trading"])
  draft = await db_get_active_requestor_trade(view.user_id)
  incoming = await db_get_active_requestee_trades(view.user_id)
  visible = {
    "start": True,
    "propose": bool(draft and draft["status"] == "pending"),
    "send": bool(draft),
    "incoming": bool(incoming),
  }
  full = visible["propose"] and (
    len(await db_get_trade_offered_badge_instances(draft)) >= MAX_BADGES_PER_SIDE and
    len(await db_get_trade_requested_badge_instances(draft)) >= MAX_BADGES_PER_SIDE
  )
  for row in TRADE_ROWS:
    controls = []
    for key, label in row:
      if visible[key]:
        style = discord.ButtonStyle.primary if key == "start" else discord.ButtonStyle.secondary
        controls.append(button(label, partial(view.open_trade, action=key), style=style,
                               disabled=(key == "start" and bool(draft)) or (key == "propose" and full)))
    if controls:
      view.card.add_row(*controls)
  matches, _ = await view.cog.bot.get_cog("Wishlist").hub_match_availability(view.user_id, view.tiers)
  view.card.add_row(button("Wishlist Matches", partial(view.open_action, action="wish_matches"),
                           disabled=not matches))
