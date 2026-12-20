# cogs/wishlist.py
import json

from views.badges.hub import send_badge_confirmation
import discord
from colorama import Style
from discord.ext import commands, pages

from common.channel_utils import get_channel_id
from common.db import get_user
from common.discord_bot import bot
from common.logs import logger
from queries.badge_info import (
  db_get_all_affiliation_badges,
  db_get_all_franchise_badges,
  db_get_all_time_period_badges,
  db_get_all_type_badges,
  db_get_badge_info_by_id,
  db_get_badge_info_by_name,
  db_get_special_badge_info,
)
from queries.badge_instances import db_get_user_badge_instances
from queries.echelon_xp import db_get_echelon_progress
from queries.wishlists import (
  db_add_badge_info_id_to_wishlist,
  db_add_badge_info_ids_to_wishlist,
  db_add_prestige_opt_out,
  db_add_wishlist_dismissal,
  db_clear_wishlist,
  db_delete_wishlist_dismissal,
  db_get_active_wants,
  db_get_all_prestige_match_opted_out_user_ids,
  db_get_all_wishlist_dismissals,
  db_get_opted_out_prestiges,
  db_get_simple_wishlist_badges,
  db_get_wishlist_matches,
  db_has_user_opted_out_of_prestige_matches,
  db_is_badge_on_users_wishlist,
  db_lock_badge_instances_by_badge_info_id,
  db_lock_badge_instances_by_badge_info_ids,
  db_remove_badge_info_id_from_wishlist,
  db_remove_badge_info_ids_from_wishlist,
  db_remove_prestige_opt_out,
  db_unlock_badge_instances_by_badge_info_id,
  db_unlock_badge_instances_by_badge_info_ids,
  db_wishlist_and_lock,
)
from services.badges.prestige import unlocked_prestige_tiers
from services.badges.prestige import PRESTIGE_TIERS, is_prestige_valid
from views.badges.wishlist_pages import WishlistPages
from views.badges.wishlist_matches import WishlistPartnerView


paginator_buttons = [
  pages.PaginatorButton("prev", label="    ⬅     ", style=discord.ButtonStyle.primary, row=1),
  pages.PaginatorButton(
    "page_indicator", style=discord.ButtonStyle.gray, disabled=True, row=1
  ),
  pages.PaginatorButton("next", label="     ➡    ", style=discord.ButtonStyle.primary, row=1),
]

def _wishlist_safe_json_load(value):
  if value is None:
    return []

  if isinstance(value, (list, dict)):
    return value

  if isinstance(value, (bytes, bytearray)):
    try:
      value = value.decode("utf-8", errors="ignore")
    except Exception:
      return []

  if isinstance(value, str):
    value = value.strip()
    if not value:
      return []
    try:
      return json.loads(value)
    except Exception:
      return []

  return []


def _wishlist_build_dismissal_index(
  dismissals: list[dict],
  *,
  prestige_level: int
) -> dict[str, dict[str, set[int]]]:
  """
  Returns:
    {
      "partner_id": {
        "has": {badge_info_id, ...},
        "wants": {badge_info_id, ...}
      }
    }

  role meanings (your table):
    - "wants": dismiss items from "badges_you_want_that_they_have" (you want, they have)
    - "has": dismiss items from "badges_they_want_that_you_have" (they want, you have)
  """
  index: dict[str, dict[str, set[int]]] = {}

  for row in dismissals:
    try:
      if int(row.get("prestige_level", -1)) != int(prestige_level):
        continue
    except Exception:
      continue

    partner_id = row.get("match_discord_id")
    role = row.get("role")
    badge_info_id = row.get("badge_info_id")

    if not partner_id or role not in ("has", "wants"):
      continue

    try:
      badge_info_id = int(badge_info_id)
    except Exception:
      continue

    if partner_id not in index:
      index[partner_id] = {
        "has": set(),
        "wants": set()
      }

    index[partner_id][role].add(badge_info_id)

  return index


async def _wishlist_resolve_member(
  *,
  bot: discord.Bot,
  partner_id: str
) -> discord.Member | None:
  guild = bot.current_guild
  if not guild:
    return None

  try:
    member = guild.get_member(int(partner_id))
  except Exception:
    member = None

  if member:
    return member

  try:
    return await guild.fetch_member(int(partner_id))
  except Exception:
    return None


async def _wishlist_build_matches_partner_dataset(
  *,
  bot: discord.Bot,
  user_id: str,
  prestige_level: int,
  matches: list[dict]
) -> list[dict]:
  """
  Builds partner datasets from db_get_wishlist_matches() rows.

  Applies dismissals per-badge (not per-partner) using db_get_all_wishlist_dismissals().
  Keeps the existing WishlistPartnerView contract:
    - has_lines / wants_lines
    - has_ids / wants_ids
  """
  all_dismissals = await db_get_all_wishlist_dismissals(user_id)
  dismissal_index = _wishlist_build_dismissal_index(all_dismissals, prestige_level=prestige_level)

  partners: list[dict] = []

  for m in matches:
    partner_id = str(m.get("match_discord_id") or "")
    if not partner_id:
      continue

    member = await _wishlist_resolve_member(bot=bot, partner_id=partner_id)
    if not member:
      # if they are no longer on server, clear their wishlist and skip.
      await db_clear_wishlist(partner_id)
      continue

    # Parse ids arrays
    has_ids = _wishlist_safe_json_load(m.get("badge_ids_you_want_that_they_have"))
    wants_ids = _wishlist_safe_json_load(m.get("badge_ids_they_want_that_you_have"))

    if not isinstance(has_ids, list):
      has_ids = []
    if not isinstance(wants_ids, list):
      wants_ids = []

    has_ids = [int(v) for v in has_ids if str(v).isdigit()]
    wants_ids = [int(v) for v in wants_ids if str(v).isdigit()]

    if not isinstance(has_ids, list):
      has_ids = []
    if not isinstance(wants_ids, list):
      wants_ids = []

    # Normalize to ints
    norm_has_ids: list[int] = []
    for v in has_ids:
      try:
        norm_has_ids.append(int(v))
      except Exception:
        pass

    norm_wants_ids: list[int] = []
    for v in wants_ids:
      try:
        norm_wants_ids.append(int(v))
      except Exception:
        pass

    # Parse badge objects (now includes id/name/url because of the SQL patch)
    has_badges = _wishlist_safe_json_load(m.get("badges_you_want_that_they_have"))
    wants_badges = _wishlist_safe_json_load(m.get("badges_they_want_that_you_have"))

    if not isinstance(has_badges, list):
      has_badges = []
    if not isinstance(wants_badges, list):
      wants_badges = []

    # Apply dismissals per badge id
    dismissed = dismissal_index.get(partner_id, {"has": set(), "wants": set()})
    dismissed_has = dismissed.get("has", set())
    dismissed_wants = dismissed.get("wants", set())

    # Filter ids
    norm_has_ids = [bid for bid in norm_has_ids if bid not in dismissed_wants]
    norm_wants_ids = [bid for bid in norm_wants_ids if bid not in dismissed_has]

    keep_has = set(norm_has_ids)
    keep_wants = set(norm_wants_ids)

    # Filter badge objects by id (requires the SQL patch that adds "id")
    filtered_has_badges = []
    for b in has_badges:
      if not isinstance(b, dict):
        continue
      try:
        bid = int(b.get("id"))
      except Exception:
        continue
      if bid in keep_has:
        filtered_has_badges.append(b)

    filtered_wants_badges = []
    for b in wants_badges:
      if not isinstance(b, dict):
        continue
      try:
        bid = int(b.get("id"))
      except Exception:
        continue
      if bid in keep_wants:
        filtered_wants_badges.append(b)

    # Sort by name
    filtered_has_badges.sort(key=lambda b: str(b.get("name") or "").casefold())
    filtered_wants_badges.sort(key=lambda b: str(b.get("name") or "").casefold())

    has_lines = [
      f"[{b.get('name')}]({b.get('url')})"
      for b in filtered_has_badges
      if b.get("name") and b.get("url")
    ]
    wants_lines = [
      f"[{b.get('name')}]({b.get('url')})"
      for b in filtered_wants_badges
      if b.get("name") and b.get("url")
    ]

    # Drop partners that end up empty after dismissal filtering
    if not has_lines and not wants_lines:
      continue

    partners.append({
      "partner_id": partner_id,
      "partner_name": member.display_name,
      "is_agimus": member.id == bot.user.id,
      "partner_mention": member.mention,
      "has_lines": has_lines,
      "wants_lines": wants_lines,
      "has_ids": norm_has_ids,
      "wants_ids": norm_wants_ids
    })

  partners.sort(key=lambda p: str(p.get("partner_name") or "").casefold())
  return partners


async def _wishlist_build_dismissals_partner_dataset(
  *,
  bot: discord.Bot,
  groups: dict[str, list[dict]]
) -> list[dict]:
  """
  Builds partner datasets from dismissal rows.

  Keeps the existing WishlistPartnerView contract and uses a local badge_info cache
  to avoid repeated DB calls.
  """
  badge_cache: dict[int, dict] = {}
  partners: list[dict] = []

  async def _get_badge_info_cached(badge_info_id: int) -> dict | None:
    if badge_info_id in badge_cache:
      return badge_cache[badge_info_id]
    info = await db_get_badge_info_by_id(badge_info_id)
    if info:
      badge_cache[badge_info_id] = info
    return info

  for partner_id, rows in groups.items():
    partner_id = str(partner_id)

    member = await _wishlist_resolve_member(bot=bot, partner_id=partner_id)
    if not member:
      await db_clear_wishlist(partner_id)
      continue

    has_ids = []
    wants_ids = []

    for r in rows:
      try:
        bid = int(r.get("badge_info_id"))
      except Exception:
        continue

      if r.get("role") == "has":
        has_ids.append(bid)
      elif r.get("role") == "wants":
        wants_ids.append(bid)

    # Dedup while preserving
    has_ids = list(dict.fromkeys(has_ids))
    wants_ids = list(dict.fromkeys(wants_ids))

    has_infos = []
    for bid in has_ids:
      info = await _get_badge_info_cached(bid)
      if info:
        has_infos.append(info)

    wants_infos = []
    for bid in wants_ids:
      info = await _get_badge_info_cached(bid)
      if info:
        wants_infos.append(info)

    has_infos.sort(key=lambda b: str(b.get("badge_name") or "").casefold())
    wants_infos.sort(key=lambda b: str(b.get("badge_name") or "").casefold())

    has_lines = [
      f"[{b.get('badge_name')}]({b.get('badge_url')})"
      for b in has_infos
      if b.get("badge_name") and b.get("badge_url")
    ]
    wants_lines = [
      f"[{b.get('badge_name')}]({b.get('badge_url')})"
      for b in wants_infos
      if b.get("badge_name") and b.get("badge_url")
    ]

    if not has_lines and not wants_lines:
      continue

    partners.append({
      "partner_id": partner_id,
      "partner_name": member.display_name,
      "partner_mention": member.mention,
      "has_lines": has_lines,
      "wants_lines": wants_lines,
      "has_ids": has_ids,
      "wants_ids": wants_ids
    })

  partners.sort(key=lambda p: str(p.get("partner_name") or "").casefold())
  return partners


class Wishlist(commands.Cog):
  def __init__(self, bot):
    self.bot = bot


  @commands.Cog.listener()
  async def on_raw_reaction_add(self, payload):
    await self.handle_wishlist_reaction_toggle(payload)

  @commands.Cog.listener()
  async def on_raw_reaction_remove(self, payload):
    await self.handle_wishlist_reaction_toggle(payload)

  async def handle_wishlist_reaction_toggle(self, payload):
    if self.bot.user.id == payload.user_id:
      return
    if payload.channel_id != get_channel_id("badgeys-badges") or payload.emoji.name != "✅":
      return

    member = self.bot.current_guild.get_member(payload.user_id)
    if not member or member.bot:
      return

    user = await get_user(payload.user_id)
    wishlist_dms_enabled = bool(user['receive_notifications']) and bool(user.get('wishlist_dm_enabled', True))
    channel = self.bot.get_channel(payload.channel_id)

    message = await channel.fetch_message(payload.message_id)
    if message.author.id != self.bot.user.id or not message.embeds:
      return

    embed = message.embeds[0]
    if embed.title not in ("Badge Correction!", "Badge Grant!") or not embed.fields:
      return

    badge_name = embed.fields[0].name.strip()
    special = [b['badge_name'] for b in await db_get_special_badge_info()]
    if badge_name in special:
      return

    info = await db_get_badge_info_by_name(badge_name)
    wished = [b['badge_name'] for b in await db_get_simple_wishlist_badges(payload.user_id)]

    if payload.event_type == "REACTION_ADD":
      logger.info(f"{Style.BRIGHT}{member.display_name}{Style.RESET_ALL} reacted with ✅ to {Style.BRIGHT}{badge_name}{Style.RESET_ALL}")

      # Add to wishlist if not already there
      if badge_name not in wished:
        logger.info(f"Adding {Style.BRIGHT}{badge_name}{Style.RESET_ALL} to wishlist via react")
        await db_add_badge_info_id_to_wishlist(member.id, info['id'])

      # Always lock the badge (all owned tiers)
      logger.info(f"Locking {Style.BRIGHT}{badge_name}{Style.RESET_ALL} via react")
      await db_lock_badge_instances_by_badge_info_id(member.id, info['id'])

      if wishlist_dms_enabled:
        try:
          # Fresh status
          instances = await db_get_user_badge_instances(payload.user_id, prestige=None)
          owned_tiers = {i['prestige_level'] for i in instances if i['badge_info_id'] == info['id'] and i['active']}
          locked_tiers = {i['prestige_level'] for i in instances if i['badge_info_id'] == info['id'] and i['active'] and i['locked']}
          echelon_progress = await db_get_echelon_progress(payload.user_id)
          current_max_tier = echelon_progress['current_prestige_tier']

          embed = discord.Embed(
            title="Wishlist + Lock Applied",
            description=f"**{badge_name}** has been Added to your Wishlist and Locked (at owned Tiers) via your ✅ react!",
            color=discord.Color.green()
          )
          embed.add_field(name="\u200b", inline=False, value="Note: You can use `/settings` to enable or disable these messages.")

          for tier in range(current_max_tier + 1):
            if tier in owned_tiers:
              symbol = "🔒" if tier in locked_tiers else "🔓"
              note = " (Locked)" if tier in locked_tiers else " (Unlocked)"
            else:
              symbol = "❌"
              note = ""
            embed.add_field(
              name=PRESTIGE_TIERS[tier],
              value=f"Owned: {symbol}{note}",
              inline=False
            )

          await member.send(embed=embed)
        except discord.Forbidden:
          logger.info(f"Unable to DM {member.display_name} about wishlist react update.")
    else:
      logger.info(f"{Style.BRIGHT}{member.display_name}{Style.RESET_ALL} removed a ✅ react from {Style.BRIGHT}{badge_name}{Style.RESET_ALL}")
      if badge_name in wished:
        logger.info(f"Removing {Style.BRIGHT}{badge_name}{Style.RESET_ALL} from wishlist via react")
        await db_remove_badge_info_id_from_wishlist(member.id, info['id'])
        if wishlist_dms_enabled:
          try:
            # Fresh status
            instances = await db_get_user_badge_instances(payload.user_id, prestige=None)
            owned_tiers = {i['prestige_level'] for i in instances if i['badge_info_id'] == info['id'] and i['active']}
            locked_tiers = {i['prestige_level'] for i in instances if i['badge_info_id'] == info['id'] and i['active'] and i['locked']}
            echelon_progress = await db_get_echelon_progress(payload.user_id)
            current_max_tier = echelon_progress['current_prestige_tier']
            embed = discord.Embed(
              title="Badge Removed from Wishlist",
              description=f"**{badge_name}** has been removed from your Wishlist via your removal of the ✅ react!",
              color=discord.Color.green()
            )
            embed.add_field(name="\u200b", inline=False, 
              value="Note: You can use `/settings` to enable or disable these messages."
            )
            for tier in range(current_max_tier + 1):
              if tier in owned_tiers:
                symbol = "🔒" if tier in locked_tiers else "🔓"
                note = " (Locked)" if tier in locked_tiers else " (Unlocked)"
              else:
                symbol = "❌"
                note = ""
              embed.add_field(
                name=PRESTIGE_TIERS[tier],
                value=f"Owned: {symbol}{note}",
                inline=False
              )
            await member.send(embed=embed)
          except discord.Forbidden:
            logger.info(f"Unable to send wishlist remove react confirmation message to {member.display_name}, they have their DMs closed.")

  # ---------------------------------------------------------------------------
  # Cog helpers required by /wishlist matches, /wishlist dismissals, and the view
  # ---------------------------------------------------------------------------
  async def _purge_invalid_wishlist_dismissals(self, user_id: str, prestige_level: int):
    rows = await db_get_all_wishlist_dismissals(user_id)
    if not rows:
      return

    keep_prestige = int(prestige_level)
    wishlist = await db_get_simple_wishlist_badges(user_id)
    wishlist_ids = {int(b['badge_info_id']) for b in (wishlist or []) if str(b.get('badge_info_id', '')).isdigit()}

    # If wishlist is empty, clear all dismissals at this prestige for cleanliness.
    if not wishlist_ids:
      for r in rows:
        try:
          if int(r.get('prestige_level', -1)) != keep_prestige:
            continue
          pid = str(r.get('match_discord_id') or '')
          if not pid:
            continue
          await db_delete_wishlist_dismissal(user_id, pid, keep_prestige)
        except Exception:
          pass
      return

    # Remove rows whose badge_info_id is no longer on wishlist.
    for r in rows:
      try:
        if int(r.get('prestige_level', -1)) != keep_prestige:
          continue
        pid = str(r.get('match_discord_id') or '')
        if not pid:
          continue
        bid = int(r.get('badge_info_id'))
      except Exception:
        continue

      if bid not in wishlist_ids:
        pass

  async def _dismiss_partner_match(
    self,
    *,
    user_id: str,
    partner_id: str,
    prestige_level: int,
    has_ids: list[int],
    wants_ids: list[int]
  ):
    p = int(prestige_level)

    # De-dupe while preserving order
    has_ids = [int(x) for x in dict.fromkeys(has_ids or [])]
    wants_ids = [int(x) for x in dict.fromkeys(wants_ids or [])]

    for bid in has_ids:
      await db_add_wishlist_dismissal(
        user_id,
        partner_id,
        int(bid),
        p,
        'wants'
      )

    for bid in wants_ids:
      await db_add_wishlist_dismissal(
        user_id,
        partner_id,
        int(bid),
        p,
        'has'
      )

  async def _revoke_partner_dismissal(
    self,
    *,
    user_id: str,
    partner_id: str,
    prestige_level: int
  ):
    await db_delete_wishlist_dismissal(user_id, partner_id, int(prestige_level))


  # ________  .__               .__
  # \______ \ |__| ____________ |  | _____  ___.__.
  #  |    |  \|  |/  ___/\____ \|  | \__  \<   |  |
  #  |    `   \  |\___ \ |  |_> >  |__/ __ \\___  |
  # /_______  /__/____  >|   __/|____(____  / ____|
  #         \/        \/ |__|             \/\/

  async def run_display(self, ctx, prestige: str):
    user_id = ctx.author.id

    # Validate the selected prestige tier
    if not await is_prestige_valid(ctx, prestige):
      return
    prestige_level = int(prestige)

    logger.info(f"{ctx.author.display_name} is {Style.BRIGHT}displaying their wishlist{Style.RESET_ALL} for the {Style.BRIGHT}{PRESTIGE_TIERS[prestige_level]}{Style.RESET_ALL} Prestige Tier")

    # Fetch badges the user still needs at this prestige level
    wishes = await db_get_active_wants(user_id, prestige_level)

    # No active wants: user has them all
    if not wishes:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
          title="No Badges Needed",
          description=f"You've already collected all your desired wishlist badges at the {PRESTIGE_TIERS[prestige_level]} tier!",
          color=discord.Color.green()
        ), prestige=int(prestige))
      return

    # Paginate the active wants
    pages_data = []
    page = []
    size = 0
    for badge in wishes:
      line = f"[{badge['badge_name']}]({badge['badge_url']})"
      length = len(line.encode("utf-16-le")) // 2 + 1
      if page and (len(page) == 30 or size + length > 3600):
        pages_data.append(page)
        page = []
        size = 0
      page.append(line)
      size += length
    pages_data.append(page)

    pages_list = []
    for page in pages_data:
      embed = discord.Embed(
        title=f"{ctx.author.display_name}'s Wishlist",
        description=f"**Prestige Tier:** {PRESTIGE_TIERS[prestige_level]}\n" + "\n".join(page),
        color=discord.Color.blurple()
      )
      embed.set_footer(text=f"{len(wishes)} Badges Total")
      pages_list.append(embed)

    view = WishlistPages(user_id, pages_list, self.bot.get_cog("Badges"), prestige_level)
    await ctx.followup.send(view=view, ephemeral=True)


  #    _____          __         .__
  #   /     \ _____ _/  |_  ____ |  |__   ____   ______
  #  /  \ /  \\__  \\   __\/ ___\|  |  \_/ __ \ /  ___/
  # /    Y    \/ __ \|  | \  \___|   Y  \  ___/ \___ \
  # \____|__  (____  /__|  \___  >___|  /\___  >____  >
  #         \/     \/          \/     \/     \/     \/

  async def hub_match_availability(self, user_id, tiers):
    user_id = str(user_id)
    matches = []
    for tier in tiers:
      await self._purge_invalid_wishlist_dismissals(user_id, tier)
      if not await db_has_user_opted_out_of_prestige_matches(user_id, tier) and await self.match_partners(user_id, tier):
        matches.append(tier)
    records = await db_get_all_wishlist_dismissals(user_id)
    dismissed = {int(row["prestige_level"]) for row in records or []}
    return matches, [tier for tier in tiers if tier in dismissed]

  async def match_partners(self, user_id, prestige_level):
    raw_matches = await db_get_wishlist_matches(user_id, prestige_level)

    opted_out_partners = set(await db_get_all_prestige_match_opted_out_user_ids(prestige_level))
    raw_matches = [m for m in (raw_matches or []) if str(m.get('match_discord_id')) not in opted_out_partners]

    return await _wishlist_build_matches_partner_dataset(
      bot=self.bot,
      user_id=user_id,
      prestige_level=prestige_level,
      matches=raw_matches or []
    )

  async def run_matches(self, ctx, prestige: str):
    user_id = str(ctx.author.id)

    if not await is_prestige_valid(ctx, prestige):
      return
    prestige_level = int(prestige)

    await self._purge_invalid_wishlist_dismissals(user_id, prestige_level)

    wants = await db_get_active_wants(user_id, prestige_level)
    if not wants:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
          title='Wishlist Complete',
          description=f"You have no {PRESTIGE_TIERS[prestige_level]} badges missing from your Wishlist.",
          color=discord.Color.green()
        ), prestige=int(prestige))
      return

    if await db_has_user_opted_out_of_prestige_matches(user_id, prestige_level):
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
          title='Matchmaking Disabled',
          description=(
            f"You have opted out of Wishlist matchmaking at the {PRESTIGE_TIERS[prestige_level]} tier.\n\n"
            "You may re-enable it via `Wishlist` → `Match Preferences`."
          ),
          color=discord.Color.orange()
        ), prestige=int(prestige))
      return

    partners = await self.match_partners(user_id, prestige_level)

    if not partners:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
          title="No Matches Found",
          description=f"**Prestige Tier:** {PRESTIGE_TIERS[prestige_level]}\nNo users currently have what you want and want what you have.",
          color=discord.Color.blurple()
        ), prestige=int(prestige))
      return

    view = WishlistPartnerView(
      cog=self,
      author_id=user_id,
      prestige_level=prestige_level,
      mode='matches',
      partners=partners
    )
    await view.start(ctx)


  # ________  .__               .__                      .__
  # \______ \ |__| ______ _____ |__| ______ ___________  |  |   ______
  #  |    |  \|  |/  ___//     \|  |/  ___//  ___/\__  \ |  |  /  ___/
  #  |    `   \  |\___ \|  Y Y  \  |\___ \ \___ \  / __ \|  |__\___ \
  # /_______  /__/____  >__|_|  /__/____  >____  >(____  /____/____  >
  #         \/        \/      \/        \/     \/      \/          \/

  async def run_dismissals(self, ctx, prestige: str):
    user_id = str(ctx.author.id)

    if not await is_prestige_valid(ctx, prestige):
      return
    prestige_level = int(prestige)

    await self._purge_invalid_wishlist_dismissals(user_id, prestige_level)

    records = await db_get_all_wishlist_dismissals(user_id)
    recs = [r for r in (records or []) if int(r.get('prestige_level', -1)) == prestige_level]
    if not recs:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
          title='No Wishlist Dismissals Found',
          description=f"You have no dismissed matches at the {PRESTIGE_TIERS[prestige_level]} tier.",
          color=discord.Color.green()
        ), prestige=int(prestige))
      return

    groups: dict[str, list[dict]] = {}
    for r in recs:
      pid = str(r.get('match_discord_id') or '')
      if not pid:
        continue
      groups.setdefault(pid, []).append(r)

    partners = await _wishlist_build_dismissals_partner_dataset(
      bot=self.bot,
      groups=groups
    )

    if not partners:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
          title='No Active Members',
          description=(
            "You had one or more dismissals but the relevant member(s) are no longer active on the server. "
            "Their wishlist(s) have been cleared."
          ),
          color=discord.Color.orange()
        ), prestige=int(prestige))
      return

    view = WishlistPartnerView(
      cog=self,
      author_id=user_id,
      prestige_level=prestige_level,
      mode='dismissals',
      partners=partners
    )
    await view.start(ctx)


  #    _____       .___  .___
  #   /  _  \    __| _/__| _/
  #  /  /_\  \  / __ |/ __ |
  # /    |    \/ /_/ / /_/ |
  # \____|__  /\____ \____ |
  #         \/      \/    \/

  async def run_add(self, ctx, badge:str):
    user_discord_id = ctx.author.id
    try:
      badge_info_id = int(badge)
    except ValueError:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
        title="Invalid Badge Selection",
        description="Please select a valid badge from the dropdown.",
        color=discord.Color.red()
      ))
      return

    badge_info = await db_get_badge_info_by_id(badge_info_id)
    if not badge_info:
      channel = await bot.current_guild.fetch_channel(get_channel_id("megalomaniacal-computer-storage"))
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
          title="That Badge Doesn't Exist (Yet?)",
          description=f"We don't have that one in our databanks! If you think this is an error please let us know in {channel.mention}!",
          color=discord.Color.red()
        ))
      return

    special_badge_ids = {b['id'] for b in await db_get_special_badge_info()}
    if badge_info_id in special_badge_ids:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
        title="That's a Special Badge",
        description="Special Badges cannot be added to your wishlist!",
        color=discord.Color.red()
      ))
      return

    logger.info(f"{ctx.author.display_name} is attempting to {Style.BRIGHT}add{Style.RESET_ALL} the badge {Style.BRIGHT}{badge_info['badge_name']}{Style.RESET_ALL} to their {Style.BRIGHT}wishlist{Style.RESET_ALL}")

    # Badge exists, so we can retrieve the info now
    badge_name = badge_info['badge_name']

    special_badge_ids = [b['id'] for b in await db_get_special_badge_info()]
    if badge_info_id in special_badge_ids:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
          title="Invalid Badge Selection!",
          description=f"Unable to complete your request, **{badge_name}** is a ✨ *special badge* ✨ and cannot be acquired via trading!",
          color=discord.Color.red()
        ))
      return

    # We're good to actually retrieve the user's wishlist now
    wishlist_badges = await db_get_simple_wishlist_badges(user_discord_id)

    # Check to make sure the badge is not already present in their wishlist
    if badge_info_id in [b['badge_info_id'] for b in wishlist_badges]:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
          title="Badge Already Added!",
          description=f"Unable to complete your request, **{badge_name}** is already present in your Wishlist!",
          color=discord.Color.red()
        ).set_footer(text="Maybe you meant to use `Wishlist` → `Remove Badge`?"))
      return

    # A new wish locks all tiers already owned.
    await db_wishlist_and_lock(str(user_discord_id), badge_info_id)
    discord_file = await ctx.bot.get_cog("Badges").preview_art(user_discord_id, badge_info, (await unlocked_prestige_tiers(user_discord_id))[-1])
    attachment_url = f"attachment://{discord_file.filename}"

    instances = await db_get_user_badge_instances(user_discord_id, prestige=None)
    owned_tiers = {i['prestige_level'] for i in instances if i['badge_info_id'] == badge_info_id and i['active']}
    embed_description = f"You've successfully added **{badge_name}** to your Wishlist."
    if not owned_tiers:
      embed_description += "\n\nYou do not yet own this badge at any of your current unlocked Prestige Tiers."
      embed_description += " It will be used for matching at your current Tier, as well as future Tiers as you continue to progress!"
    else:
      embed_description += "\n\nGood news! You own this badge at some of your unlocked Prestige Tiers! They have been auto-locked now that you have added them to your wishlist."
      embed_description += "\n\nYour new wishlist entry will continue to be used for matching at any existing Tiers you may not have collected it at yet, and will also match at future Tiers as you unlock them!"

    embed = discord.Embed(
      title="Badge Added Successfully",
      description=embed_description,
      color=discord.Color.green()
    )
    embed.set_footer(text="Check `Wishlist` → `Wishlist Matches` periodically to see if you can find some traders!")

    embed.set_image(url=attachment_url)
    await send_badge_confirmation(ctx.interaction, "wishlist", embed, file=discord_file, info_id=badge_info_id)


  #    _____       .___  .____________       __
  #   /  _  \    __| _/__| _/   _____/ _____/  |_
  #  /  /_\  \  / __ |/ __ |\_____  \_/ __ \   __\
  # /    |    \/ /_/ / /_/ |/        \  ___/|  |
  # \____|__  /\____ \____ /_______  /\___  >__|
  #         \/      \/    \/       \/     \/

  async def run_add_set(self, ctx, category:str, selection:str):
    user_discord_id = ctx.author.id

    logger.info(f"{ctx.author.display_name} is attempting to {Style.BRIGHT}add a set{Style.RESET_ALL}, {Style.BRIGHT}{category} - {selection}{Style.RESET_ALL}, to their {Style.BRIGHT}wishlist{Style.RESET_ALL}")

    if category == 'affiliation':
      all_set_badges = await db_get_all_affiliation_badges(selection)
    elif category == 'franchise':
      all_set_badges = await db_get_all_franchise_badges(selection)
    elif category == 'time_period':
      all_set_badges = await db_get_all_time_period_badges(selection)
    elif category == 'type':
      all_set_badges = await db_get_all_type_badges(selection)
    else:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
          title="Invalid Category",
          description=f"The category `{category}` does not match our databanks, please select a valid category from the list!",
          color=discord.Color.red()
        ))
      return

    category_title = category.replace("_", " ").title()

    if not all_set_badges:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
          title=f"Your entry was not in the list of {category_title}s!",
          color=discord.Color.red()
        ))
      return

    wishlist_badges = await db_get_simple_wishlist_badges(user_discord_id)
    wishlist_badge_ids = {b['badge_info_id'] for b in wishlist_badges}
    all_set_badge_ids = {b['id'] for b in all_set_badges}

    # Exclude special badges from being added at all
    special_badge_ids = {b['id'] for b in await db_get_special_badge_info()}
    all_set_badge_ids -= special_badge_ids

    valid_badge_info_ids = [id for id in all_set_badge_ids if id not in wishlist_badge_ids]
    existing_badge_info_ids = [id for id in all_set_badge_ids if id in wishlist_badge_ids]

    # Otherwise go ahead and add them
    await db_add_badge_info_ids_to_wishlist(user_discord_id, valid_badge_info_ids)
    # Auto-lock the new ones
    await db_lock_badge_instances_by_badge_info_ids(user_discord_id, valid_badge_info_ids)
    # Auto-lock existing ones
    await db_lock_badge_instances_by_badge_info_ids(user_discord_id, existing_badge_info_ids)

    embed = discord.Embed(
      title="Badge Set Added Successfully",
      description=f"You've successfully added all of the `{selection}` Badges to your Wishlist that you do not currently possess.\n\n"
                   "They will be used for matching at your current Tier, as well as future Tiers as you continue to progress! "
                   "Any Badges you may already possess from this set have been Locked across all Prestige Tiers.",
      color=discord.Color.green()
    )
    await send_badge_confirmation(ctx.interaction, "wishlist", embed)


  # __________
  # \______   \ ____   _____   _______  __ ____
  #  |       _// __ \ /     \ /  _ \  \/ // __ \
  #  |    |   \  ___/|  Y Y  (  <_> )   /\  ___/
  #  |____|_  /\___  >__|_|  /\____/ \_/  \___  >
  #         \/     \/      \/                 \/

  async def run_remove(self, ctx, badge:str):
    user_discord_id = ctx.author.id
    try:
      badge_info_id = int(badge)
    except ValueError:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
        title="Invalid Badge Selection",
        description="Please select a valid badge from the dropdown.",
        color=discord.Color.red()
      ))
      return

    badge_info = await db_get_badge_info_by_id(badge_info_id)
    badge_name = badge_info['badge_name']

    logger.info(f"{ctx.author.display_name} is attempting to {Style.BRIGHT}remove {Style.RESET_ALL} the badge {Style.BRIGHT}{badge_name} {Style.RESET_ALL} from their {Style.BRIGHT}wishlist{Style.RESET_ALL}")

    # Check to make sure the badges are present in their wishlist
    if not await db_is_badge_on_users_wishlist(user_discord_id, badge_info_id):
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
        title="Badge Not Present in Wishlist!",
        description=f"Unable to complete your request, `{badge_name}` is not present in your Wishlist",
        color=discord.Color.red()
      ))
      return

    # If they are go ahead and remove the badges
    await db_remove_badge_info_id_from_wishlist(user_discord_id, badge_info_id)

    embed = discord.Embed(
      title="Badge Removed Successfully",
      description=f"You've successfully removed `{badge_name}` from your wishlist",
      color=discord.Color.green()
    )

    await send_badge_confirmation(ctx.interaction, "wishlist", embed, info_id=badge_info_id)


  # __________                                    _________       __
  # \______   \ ____   _____   _______  __ ____  /   _____/ _____/  |_
  #  |       _// __ \ /     \ /  _ \  \/ // __ \ \_____  \_/ __ \   __\
  #  |    |   \  ___/|  Y Y  (  <_> )   /\  ___/ /        \  ___/|  |
  #  |____|_  /\___  >__|_|  /\____/ \_/  \___  >_______  /\___  >__|
  #         \/     \/      \/                 \/        \/     \/

  async def run_remove_set(self, ctx, category:str, selection:str):
    user_discord_id = ctx.author.id

    logger.info(f"{ctx.author.display_name} is attempting to {Style.BRIGHT}remove a set{Style.RESET_ALL}, {Style.BRIGHT}{category} - {selection}{Style.RESET_ALL}, from their {Style.BRIGHT}wishlist{Style.RESET_ALL}")

    if category == 'affiliation':
      all_set_badges = await db_get_all_affiliation_badges(selection)
    elif category == 'franchise':
      all_set_badges = await db_get_all_franchise_badges(selection)
    elif category == 'time_period':
      all_set_badges = await db_get_all_time_period_badges(selection)
    elif category == 'type':
      all_set_badges = await db_get_all_type_badges(selection)
    else:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
          title="Invalid Category",
          description=f"The category `{category}` does not match our databanks, please select a valid category from the list!",
          color=discord.Color.red()
        ))
      return

    category_title = category.replace("_", " ").title()

    if not all_set_badges:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
          title=f"Your entry was not in the list of {category_title}s!",
          color=discord.Color.red()
        ))
      return

    wishlist_badges = await db_get_simple_wishlist_badges(user_discord_id)
    wishlist_badge_ids = {b['badge_info_id'] for b in wishlist_badges}
    all_set_badge_ids = {b['id'] for b in all_set_badges}
    valid_badge_info_ids = [id for id in all_set_badge_ids if id in wishlist_badge_ids]

    # Filter out special badges before unlocking
    special_badge_ids = {b['id'] for b in await db_get_special_badge_info()}
    safe_to_unlock_ids = [id for id in valid_badge_info_ids if id not in special_badge_ids]

    # Go ahead and remove from wishlist
    await db_remove_badge_info_ids_from_wishlist(user_discord_id, [id for id in valid_badge_info_ids if id not in special_badge_ids])

    embed = discord.Embed(
      title="Badge Set Removed Successfully",
      description=f"You've successfully removed all of the `{selection}` Badges from your Wishlist.\n\n"
                   "They will no longer used for matching at your current Prestige Tier, as well as future Tiers as you continue to progress.",
      color=discord.Color.green()
    )
    await send_badge_confirmation(ctx.interaction, "wishlist", embed)


  async def run_clear(self, ctx, confirm:str):
    confirmed = bool(confirm == "yes")

    user_discord_id = ctx.author.id

    logger.info(f"{ctx.author.display_name} is attempting to {Style.BRIGHT}clear{Style.RESET_ALL} their {Style.BRIGHT}wishlist{Style.RESET_ALL}")

    if confirmed:
      await db_clear_wishlist(user_discord_id)
      logger.info(f"{ctx.author.display_name} has {Style.BRIGHT}cleared {Style.RESET_ALL} their {Style.BRIGHT}wishlist{Style.RESET_ALL}")

      embed = discord.Embed(
        title="Wishlist Cleared Successfully",
        description=f"You've successfully removed all badges from your Wishlist.",
        color=discord.Color.green()
      )
      await send_badge_confirmation(ctx.interaction, "wishlist", embed)
    else:
      embed = discord.Embed(
        title="No Action Taken",
        description=f"Confirmation was not verified. If you intend to clear your wishlist, please select Yes as your confirmation choice.",
        color=discord.Color.red()
      )
      await send_badge_confirmation(ctx.interaction, "wishlist", embed)


  # .____                  __
  # |    |    ____   ____ |  | __
  # |    |   /  _ \_/ ___\|  |/ /
  # |    |__(  <_> )  \___|    <
  # |_______ \____/ \___  >__|_ \
  #         \/          \/     \/

  async def run_lock(self, ctx, badge: str):
    user_discord_id = ctx.author.id

    try:
      badge_info_id = int(badge)
    except ValueError:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
        title="Invalid Badge Selection",
        description="Please select a valid badge from the dropdown.",
        color=discord.Color.red()
      ))
      return

    logger.info(f"{ctx.author.display_name} is attempting to {Style.BRIGHT}lock{Style.RESET_ALL} the badge {Style.BRIGHT}{badge}{Style.RESET_ALL} from being listed in their {Style.BRIGHT}wishlist{Style.RESET_ALL}")

    badge_info = await db_get_badge_info_by_id(badge_info_id)
    if not badge_info:
      channel = await bot.current_guild.fetch_channel(get_channel_id("megalomaniacal-computer-storage"))
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
        title="That Badge Doesn't Exist (Yet?)",
        description=f"We don't have that one in our databanks! If you think this is an error please let us know in {channel.mention}!",
        color=discord.Color.red()
      ))
      return

    badge_name = badge_info['badge_name']

    # Perform the lock
    await db_lock_badge_instances_by_badge_info_id(user_discord_id, badge_info_id)
    discord_file = await ctx.bot.get_cog("Badges").preview_art(user_discord_id, badge_info, (await unlocked_prestige_tiers(user_discord_id))[-1])
    attachment_url = f"attachment://{discord_file.filename}"

    embed = discord.Embed(
      title="Badge Locked Successfully",
      description=f"You've successfully locked `{badge_name}` from being listed in Wishlist matches (in the Prestige Tiers at which you possess it)!",
      color=discord.Color.green()
    )
    embed.set_image(url=attachment_url)

    await send_badge_confirmation(ctx.interaction, "wishlist", embed, file=discord_file, info_id=badge_info_id)


  # .____                  __      _________       __
  # |    |    ____   ____ |  | __ /   _____/ _____/  |_
  # |    |   /  _ \_/ ___\|  |/ / \_____  \_/ __ \   __\
  # |    |__(  <_> )  \___|    <  /        \  ___/|  |
  # |_______ \____/ \___  >__|_ \/_______  /\___  >__|
  #         \/          \/     \/        \/     \/

  async def run_lock_set(self, ctx, category:str, selection:str):
    user_discord_id = ctx.author.id

    logger.info(f"{ctx.author.display_name} is attempting to {Style.BRIGHT}lock a set{Style.RESET_ALL}, {Style.BRIGHT}{category} - {selection}{Style.RESET_ALL}, from being listed in their {Style.BRIGHT}wishlist{Style.RESET_ALL}")

    if category == 'affiliation':
      all_set_badges = await db_get_all_affiliation_badges(selection)
    elif category == 'franchise':
      all_set_badges = await db_get_all_franchise_badges(selection)
    elif category == 'time_period':
      all_set_badges = await db_get_all_time_period_badges(selection)
    elif category == 'type':
      all_set_badges = await db_get_all_type_badges(selection)
    else:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
          title="Invalid Category",
          description=f"The category `{category}` does not match our databanks, please select a valid category from the list!",
          color=discord.Color.red()
        ))
      return

    category_title = category.replace("_", " ").title()

    if not all_set_badges:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
          title=f"Your entry was not in the list of {category_title}s!",
          color=discord.Color.red()
        ))
      return

    all_set_badge_ids = [b['id'] for b in all_set_badges]
    await db_lock_badge_instances_by_badge_info_ids(user_discord_id, all_set_badge_ids)

    embed = discord.Embed(
      title="Badge Set Locked Successfully",
      description=f"You've successfully locked all of the `{selection}` badges in your inventory from being listed in Wishlist matches (in the Prestige Tiers at which you possess it)!",
      color=discord.Color.green()
    )
    await send_badge_confirmation(ctx.interaction, "wishlist", embed)

  #  ____ ___      .__                 __
  # |    |   \____ |  |   ____   ____ |  | __
  # |    |   /    \|  |  /  _ \_/ ___\|  |/ /
  # |    |  /   |  \  |_(  <_> )  \___|    <
  # |______/|___|  /____/\____/ \___  >__|_ \
  #              \/                 \/     \/

  async def run_unlock(self, ctx, badge: str):
    user_discord_id = ctx.author.id

    try:
      badge_info_id = int(badge)
    except ValueError:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
        title="Invalid Badge Selection",
        description="Please select a valid badge from the dropdown.",
        color=discord.Color.red()
      ))
      return

    logger.info(f"{ctx.author.display_name} is attempting to {Style.BRIGHT}unlock {Style.RESET_ALL} the badge {Style.BRIGHT}{badge}{Style.RESET_ALL} from being listed in their {Style.BRIGHT}wishlist{Style.RESET_ALL}")

    badge_info = await db_get_badge_info_by_id(badge_info_id)
    if not badge_info:
      channel = await bot.current_guild.fetch_channel(get_channel_id("megalomaniacal-computer-storage"))
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
        title="That Badge Doesn't Exist (Yet?)",
        description=f"We don't have that one in our databanks! If you think this is an error please let us know in {channel.mention}!",
        color=discord.Color.red()
      ))
      return

    badge_name = badge_info['badge_name']

    # Perform the unlock
    await db_unlock_badge_instances_by_badge_info_id(user_discord_id, badge_info_id)
    discord_file = await ctx.bot.get_cog("Badges").preview_art(user_discord_id, badge_info, (await unlocked_prestige_tiers(user_discord_id))[-1])
    attachment_url = f"attachment://{discord_file.filename}"

    embed = discord.Embed(
      title="Badge Unlocked Successfully",
      description=f"You've successfully unlocked `{badge_name}` for Wishlist matching (in the Prestige Tiers at which you possess it)!",
      color=discord.Color.green()
    )
    embed.set_image(url=attachment_url)

    await send_badge_confirmation(ctx.interaction, "wishlist", embed, file=discord_file, info_id=badge_info_id)


  #  ____ ___                     __      _________       __
  # |    |   \____   ____   ____ |  | __ /   _____/ _____/  |_
  # |    |   /    \ /  _ \_/ ___\|  |/ / \_____  \_/ __ \   __\
  # |    |  /   |  (  <_> )  \___|    <  /        \  ___/|  |
  # |______/|___|  /\____/ \___  >__|_ \/_______  /\___  >__|
  #              \/            \/     \/        \/     \/

  async def run_unlock_set(self, ctx, category:str, selection:str):
    user_discord_id = ctx.author.id

    logger.info(f"{ctx.author.display_name} is attempting to {Style.BRIGHT}unlock a set{Style.RESET_ALL}, {Style.BRIGHT}{category} - {selection}{Style.RESET_ALL}, from being listed in their {Style.BRIGHT}wishlist{Style.RESET_ALL}")

    if category == 'affiliation':
      all_set_badges = await db_get_all_affiliation_badges(selection)
    elif category == 'franchise':
      all_set_badges = await db_get_all_franchise_badges(selection)
    elif category == 'time_period':
      all_set_badges = await db_get_all_time_period_badges(selection)
    elif category == 'type':
      all_set_badges = await db_get_all_type_badges(selection)
    else:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
          title="Invalid Category",
          description=f"The category `{category}` does not match our databanks, please select a valid category from the list!",
          color=discord.Color.red()
        ))
      return

    category_title = category.replace("_", " ").title()

    if not all_set_badges:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
          title=f"Your entry was not in the list of {category_title}s!",
          color=discord.Color.red()
        ))
      return

    all_set_badge_ids = [b['id'] for b in all_set_badges]
    await db_unlock_badge_instances_by_badge_info_ids(user_discord_id, all_set_badge_ids)

    embed = discord.Embed(
      title="Badge Set Unlocked Successfully",
      description=f"You've successfully unlocked all of the `{selection}` badges in your inventory from being listed in Wishlist matches (in the Prestige Tiers at which you possess it)!",
      color=discord.Color.green()
    )
    await send_badge_confirmation(ctx.interaction, "wishlist", embed)


  async def run_opt_out(self, ctx, prestige: str, opt_out: str):
    user_id = ctx.author.id

    if not await is_prestige_valid(ctx, prestige):
      return
    prestige_level = int(prestige)
    tier_name = PRESTIGE_TIERS[prestige_level]
    is_opt_out = opt_out.lower() == "yes"
    already_opted_out = await db_has_user_opted_out_of_prestige_matches(user_id, prestige_level)

    # Prevent redundant toggle
    if is_opt_out and already_opted_out:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
        title="Already Opted-Out",
        description=f"You're already opted *out* of Wishlist matchmaking at **{tier_name}**.",
        color=discord.Color.orange()
      ), prestige=int(prestige))
      return
    elif not is_opt_out and not already_opted_out:
      await send_badge_confirmation(ctx.interaction, "wishlist", discord.Embed(
        title="Already Opted-In",
        description=f"You're already opted *in* to Wishlist matchmaking at **{tier_name}**.",
        color=discord.Color.orange()
      ), prestige=int(prestige))
      return

    # Perform toggle
    if is_opt_out:
      await db_add_prestige_opt_out(user_id, prestige_level)
      logger.info(f"{ctx.author.display_name} opted OUT of wishlist matching at {tier_name}")
      embed = discord.Embed(
        title="Matchmaking Disabled",
        description=f"You've opted *out* of Wishlist matchmaking at **{tier_name}**.\n\n"
                    "You will no longer appear in matches at this tier, and won't see others who could match with you.",
        color=discord.Color.red()
      )
    else:
      await db_remove_prestige_opt_out(user_id, prestige_level)
      logger.info(f"{ctx.author.display_name} opted IN to wishlist matching at {tier_name}")
      embed = discord.Embed(
        title="Matchmaking Enabled",
        description=f"You've opted back **in** to Wishlist matchmaking at the {tier_name} tier.\n\n"
                    "You may now appear in matches and see others at this tier.",
        color=discord.Color.green()
      )

    # Footer: current opt-outs
    opted_out = await db_get_opted_out_prestiges(user_id)
    if opted_out:
      names = [PRESTIGE_TIERS[t] for t in sorted(opted_out)]
      embed.set_footer(text=f"Currently opted out of: {', '.join(names)}")
    else:
      embed.set_footer(text="You are currently opted-in to all Prestige Tiers.")

    await send_badge_confirmation(ctx.interaction, "wishlist", embed, prestige=int(prestige))
