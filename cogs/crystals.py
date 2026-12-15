# cogs/crystals.py
from __future__ import annotations

import asyncio
import random
from collections import Counter, defaultdict
from io import BytesIO
from pathlib import Path

from utils.component_layout import BadgeContainer
import discord
from colorama import Style
from discord import option
from discord.ext import commands, tasks
from pymysql.err import OperationalError

from common.channel_utils import get_channel_id
from common.db import get_user
from common.emoji_utils import get_emoji
from common.logs import logger
from queries.badge_instances import (
  db_get_badge_instance_by_id,
  db_get_badge_instances_with_attuned_crystals,
  db_get_badge_instances_without_crystal_type,
  db_get_user_badge_instances,
)
from queries import crystal_auto_attach as auto
from queries import crystal_trades
from queries.trade_transactions import TradeConflict
from queries.crystal_instances import (
  MAX_REPLICATION_QUANTITY,
  db_get_attuned_crystal_type_ids,
  db_get_attuned_crystals,
  db_get_crystal_by_id,
  db_get_unattuned_crystals_by_rarity,
  db_get_unattuned_crystals_by_type,
  db_get_user_attuned_badge_count,
  db_get_user_crystal_buffer_count,
  db_get_user_unattuned_crystal_count,
  db_get_user_unattuned_crystal_rarities,
  db_get_user_unattuned_crystals,
  db_set_harmonized_crystal,
)
from utils import crystal_auto_attach_views as auto_views
from utils import crystal_trade_views
from utils.badge_utils import autocomplete_selections, set_selections
from utils.check_channel_access import access_check
from utils.crystal_instances import (
  attune_crystal_to_badge,
  replicate_crystals,
)
from utils.image_utils import (
  generate_badge_preview,
  generate_crystal_manifest_images,
  generate_crystal_replicator_confirmation_frames,
  get_bulk_replication_animation,
)
from utils.prestige import PRESTIGE_TIERS, autocomplete_prestige_tiers, is_prestige_valid, parse_prestige_tier
from utils.string_utils import strip_bullshit


BULK_RARITY_SUCCESS_MESSAGES = {
  'common': [
    "Well, that's certainly a uh, pile of Crystals, {user}.",
    "Quantity over quality! That's the spirit, {user}!",
    "Behold! An abundance of adequacy!",
    "Keep stackin' 'em, {user}! Maybe just some fuel for the Rematerializer."
  ],
  'uncommon': [
    "Heyyy! A little extra shimmer in that batch, {user}!",
    "Not too shabby! Some of those are downright purty!",
    "Uncommonly shiny, not TOO bad {user}..",
    "A little more sparkle for your buck, {user}!"
  ],
  'rare': [
    "Shiny! Some rare crystalline goodness in that batch, {user}!",
    "Sparkly! Ordered that crystal medium-rare it seems!",
    "Well well well! Little background radiation in that pile, eh {user}?",
    "Glittery! Not half bad, not half bad!"
  ],
  'legendary': [
    "Well goddayum!! There's LEGENDARY goodness in that pile, {user}!",
    "Fiyah!! Somebody check the replicator's temperature!",
    "My GOODNESS!! Legendarily good haul!",
    "Hell YEAH! We've got LEGENDARY materialization!!!"
  ],
  'mythic': [
    "HOLY **FUCKING** SHIT!!!!! There's a **MYTHIC** in that pile, {user}!?!?",
    "PELDOR JOI!!!!! **MYTHIC** MATERIALIZATION DETECTED!!!",
    "RED ALERT!!! RED ALERT!!! {user} just pulled a **MYTHIC**!!!",
    "WHAT IN THE NAME OF THE PROPHETS?!?! A **MYTHIC**?! IN A BULK PULL?!"
  ],
  'unobtainium': [
    "∴ [CRITICAL ARRAY ANOMALY] ∷ receipt:{user} ∴",
    "↯↯↯ [PATTERN BUFFER OVERFLOW] ↯↯↯ ",
    "∷⧗∷ [PROBABILITY MATRIX CORRUPTED] ∷⧗∷ replication threshold breach ∷⧗∷"
  ]
}

BULK_MULTI_RARITY_SUCCESS_MESSAGES = {
  'legendary': [
    "**{count} Legendaries**?!?! Who authorized this, {user}?!?",
    "Get the Chief Engineer!!! The replicator's doin that THING again! {count} LEGENDARIES!?!"
  ],
  'mythic': [
    "**{count} MYTHICS**?!?! {user}, STEP AWAY FROM THE REPLICATOR!!!",
    "Computer, run a level-one diagnostic! {user} just materialized **{count} MYTHICS**???"
  ],
  'unobtainium': [
    "↯↯↯ [FATAL PROBABILITY ERROR] ↯↯↯ **{count} UNOBTAINIUM** ∷ receipt:{user} ↯↯↯",
    "∴ [REALITY BREACH] ∷ {count} impossible signatures detected ∷ {user} ∴"
  ],
  'mixed': [
    "**{count} LEGENDARY+**?!? Wow whoa wee wah!!!",
    "Computer, check for corrupt data sectors! {user} just pulled **{count}** Legendary+ Crystals?!?"
  ]
}


def _bulk_replication_results(crystals: list[dict], user_mention: str, animation: BytesIO | None):
  """Build the public results, grouping types without losing individual rarity counts."""
  ordered = sorted(crystals, key=lambda c: (-c['rarity_rank'], c['crystal_name'].casefold(), c['crystal_type_id']))
  rarity_counts = Counter(c['rarity_name'].lower() for c in ordered)
  type_counts = Counter(c['crystal_type_id'] for c in ordered)
  ranks = {c['rarity_name'].lower(): c for c in reversed(ordered)}
  grouped = {c['crystal_type_id']: c for c in ordered}
  highest = ordered[0]['rarity_name'].lower()
  high_count = sum(rarity_counts[r] for r in ('legendary', 'mythic', 'unobtainium'))
  count = rarity_counts[highest]
  messages = BULK_RARITY_SUCCESS_MESSAGES[highest]
  if highest in BULK_MULTI_RARITY_SUCCESS_MESSAGES and count > 1:
    messages = BULK_MULTI_RARITY_SUCCESS_MESSAGES[highest]
  elif high_count > 1 and highest != 'unobtainium':
    messages = BULK_MULTI_RARITY_SUCCESS_MESSAGES['mixed']
    count = high_count
  success = random.choice(messages).format(user=user_mention, count=count)

  header = '# BULK CRYSTAL REPLICATION COMPLETE'
  transaction_text = (
    f'{user_mention} has redeemed **{len(crystals)} Crystal Pattern Buffers** and '
    f'materialized **{len(crystals)} new Crystals!**'
  )
  summary = '## REPLICATION SUMMARY\n' + '\n'.join(
    f"{ranks[rarity]['emoji']} **{ranks[rarity]['rarity_name']}** — **{qty}**"
    for rarity, qty in rarity_counts.items()
  )
  placed = sum(bool(c.get("auto_attach")) for c in ordered)
  footer = '-# Use `/crystals attach` to attune Crystals to your Badges, then `/crystals activate` to harmonize them!'
  if placed:
    footer = f"-# Auto Attach placed {placed} of these Crystals on your badges."
  headings = [f"### {c['emoji']} {c['crystal_name']} (*x{type_counts[tid]}*)" for tid, c in grouped.items()]
  descriptions = [(c['description'] or '').strip() for c in grouped.values()]
  # Preserve all headings and counts if future descriptions exceed the message text budget.
  fixed_length = sum(len(text.encode('utf-16-le')) // 2 for text in [header, transaction_text, success, summary, '## REPLICATED', footer, *headings])
  budget = max(0, 4000 - fixed_length - len(headings) - 2)
  texts = []
  for heading, description in zip(headings, descriptions):
    if len(description.encode('utf-16-le')) // 2 > budget:
      description = description.encode('utf-16-le')[:max(0, budget - 1) * 2].decode('utf-16-le', errors='ignore') + ('…' if budget else '')
    budget -= len(description.encode('utf-16-le')) // 2
    texts.append(f'{heading}\n{description}' if description else heading)

  view = discord.ui.DesignerView(timeout=None, store=False)
  container = BadgeContainer(color=discord.Color.green().value)
  files = []
  container.add_item(discord.ui.TextDisplay(header))
  container.add_separator()
  container.add_text(transaction_text)
  if animation is not None:
    filename = 'bulk_replication.webp'
    files.append(discord.File(animation, filename=filename))
    container.add_gallery(discord.MediaGalleryItem(url=f'attachment://{filename}', description='Bulk Replication Sequence'))
  container.add_item(discord.ui.Separator())
  container.add_item(discord.ui.TextDisplay(summary))
  container.add_item(discord.ui.Separator())
  container.add_item(discord.ui.TextDisplay(f'> **{success}**'))
  container.add_item(discord.ui.TextDisplay('## REPLICATED'))
  container.add_separator()

  # The replication limit reserves one attachment for the animation.
  for (tid, crystal), text in zip(grouped.items(), texts):
    icon = crystal['icon']
    if icon:
      icon_path = Path('./images/templates/crystals/icons') / icon
    else:
      icon_path = None
    if icon_path is not None and icon_path.is_file():
      filename = f'crystal_type_{tid}.png'
      files.append(discord.File(icon_path, filename=filename))
      thumb = discord.ui.Thumbnail(url=f'attachment://{filename}', description=crystal['crystal_name'])
      container.add_item(discord.ui.Section(discord.ui.TextDisplay(text), accessory=thumb))
    else:
      container.add_item(discord.ui.TextDisplay(text))
  container.add_item(discord.ui.Separator())
  container.add_item(discord.ui.TextDisplay(footer))
  view.add_item(container)
  return view, files


# _________
# \_   ___ \  ____   ____
# /    \  \/ /  _ \ / ___\
# \     \___(  <_> ) /_/  >
#  \______  /\____/\___  /
#         \/      /_____/
class Crystals(commands.Cog):
  def __init__(self, bot):
    self.bot = bot
    self.public_offer_view = None
    self.REPLICATION_ENGAGE_VERBIAGES = [
      "Discharging the Enerjons",
      "Overloading the EPS conduits",
      "Transfering all power from the Life Support Systems",
      "Ejecting the Warp Core",
      "Placing something dangerous in the middle of Main Engineering",
      "Diverting power from the Holodeck Safety Protocol Enforcer",
      "Flooding the Jefferies Tubes with Omicron Radiation",
      "Disabling that uh, Level 10 Force Field",
      "Destabilizing a localized pocket of subspace",
      "Injecting way too much Trilithium resin into the Reaction Chamber",
      "Overriding all Safety Containment Recommendations",
      "Deactivating the Heisenberg Compensators",
      "Shunting main power through the Deflector Dish... again...",
      "Venting plasma through the Bussard Collectors",
    ]

  #    _____          __                                     .__          __
  #   /  _  \  __ ___/  |_  ____   ____  ____   _____ ______ |  |   _____/  |_  ____   ______
  #  /  /_\  \|  |  \   __\/  _ \_/ ___\/  _ \ /     \\____ \|  | _/ __ \   __\/ __ \ /  ___/
  # /    |    \  |  /|  | (  <_> )  \__(  <_> )  Y Y  \  |_> >  |_\  ___/|  | \  ___/ \___ \
  # \____|__  /____/ |__|  \____/ \___  >____/|__|_|  /   __/|____/\___  >__|  \___  >____  >
  #         \/                        \/            \/|__|             \/          \/     \/
  async def autocomplete_harmonizable_user_badges(ctx: discord.AutocompleteContext):
    user_id = ctx.interaction.user.id

    prestige = ctx.options['prestige']
    if not prestige or not prestige.isdigit():
      return [discord.OptionChoice(name="🔒 Invalid prestige tier", value='none')]

    badge_records = await db_get_badge_instances_with_attuned_crystals(user_id, prestige=prestige)

    if not badge_records:
      return [discord.OptionChoice(name="🔒 You don't appear to have any Badges that have any Crystals currently attuned to them!", value='none')]

    choices = [
      discord.OptionChoice(
        name=b['badge_name'],
        value=str(b['badge_instance_id'])
      )
      for b in badge_records if strip_bullshit(ctx.value.lower()) in strip_bullshit(b['badge_name'].lower())
    ]
    return choices

  async def autocomplete_badges_without_crystal_type(ctx: discord.AutocompleteContext):
    user_id = ctx.interaction.user.id

    crystal_instance_id = ctx.options.get('crystal')
    if not crystal_instance_id or not crystal_instance_id.isdigit():
      return [discord.OptionChoice(name="🔒 You must select a Crystal!", value='none')]
    crystal_instance = await db_get_crystal_by_id(crystal_instance_id)

    prestige = ctx.options.get('prestige')
    if not prestige or not prestige.isdigit():
      return [discord.OptionChoice(name="🔒 Invalid prestige tier", value='none')]

    badge_instances = await db_get_badge_instances_without_crystal_type(user_id, crystal_instance['crystal_type_id'], prestige=prestige)
    if not badge_instances:
      return [discord.OptionChoice(name="🔒 You don't possess any valid Badges for this Crystal Type!", value='none')]

    return [
      discord.OptionChoice(
        name=b['badge_name'],
        value=str(b['badge_instance_id'])
      )
      for b in badge_instances if strip_bullshit(ctx.value.lower()) in strip_bullshit(b['badge_name'].lower())
    ]

  async def autocomplete_user_badge_crystals(ctx: discord.AutocompleteContext):
    badge_instance_id = ctx.options.get('badge')
    if not badge_instance_id or not badge_instance_id.isdigit():
      return [discord.OptionChoice(name="🔒 Invalid badge input.", value='none')]

    badge_instance = await db_get_badge_instance_by_id(badge_instance_id)
    if not badge_instance:
      return [discord.OptionChoice(name="🔒 That Badge does not exist or is not in your collection.", value='none')]

    active_crystal_type_id = badge_instance.get('crystal_type_id')
    crystals = await db_get_attuned_crystals(badge_instance['badge_instance_id'])

    none_option = discord.OptionChoice(name="[None]", value='none')
    choices = [
      discord.OptionChoice(
        name=f"{c['emoji']}  {c['crystal_name']}",
        value=str(c['crystal_instance_id'])
      )
      for c in crystals
      if c['crystal_type_id'] != active_crystal_type_id
      and strip_bullshit(ctx.value.lower()) in strip_bullshit(c['crystal_name'].lower())
    ]

    return [none_option] + choices

  async def autocomplete_user_crystal_rarities(ctx: discord.AutocompleteContext):
    user_id = ctx.interaction.user.id
    rarities = await db_get_user_unattuned_crystal_rarities(user_id)

    if not rarities:
      return [discord.OptionChoice(name="🔒 You don't possess any unattuned Crystals", value='none')]

    return [
      discord.OptionChoice(
        name=f"{r['emoji']}  {r['name']}" if r.get('emoji') else r['name'],
        value=r['name']
      )
      for r in rarities
    ]

  async def autocomplete_user_crystals_by_rarity(ctx: discord.AutocompleteContext):
    user_id = ctx.interaction.user.id
    rarity = ctx.options.get('rarity')
    if not rarity:
      return [discord.OptionChoice(name="🔒 No valid Rarity selected", value='none')]

    crystals = await db_get_unattuned_crystals_by_rarity(user_id, rarity)
    if not crystals:
      return [discord.OptionChoice(name="🔒 You don't possess any unattuned Crystals", value='none')]

    filtered_crystals = [c for c in crystals if strip_bullshit(ctx.value.lower()) in strip_bullshit(c['crystal_name'].lower())]

    seen = set()
    options = []
    for c in filtered_crystals:
      if c['crystal_type_id'] in seen:
        continue
      seen.add(c['crystal_type_id'])

      emoji = c.get('emoji', '')
      label = f"{emoji}  {c['crystal_name']} (×{c['count']})"
      options.append(discord.OptionChoice(name=label, value=str(c['crystal_instance_id'])))

    return options

  async def autocomplete_previewable_badges(ctx: discord.AutocompleteContext):
    user_id = ctx.interaction.user.id

    prestige = ctx.options.get('prestige')
    if not prestige or not prestige.isdigit():
      return [discord.OptionChoice(name="🔒 Invalid prestige tier.", value='none')]

    user_badge_instances = await db_get_user_badge_instances(user_id, prestige=prestige)

    results = [
      discord.OptionChoice(
        name=b['badge_name'],
        value=str(b['badge_instance_id'])
      )
      for b in user_badge_instances
    ]

    filtered = [r for r in results if strip_bullshit(ctx.value.lower()) in strip_bullshit(r.name.lower())]
    if not filtered:
      filtered = [
        discord.OptionChoice(
          name="🔒 No Valid Badges Found",
          value='none'
        )
      ]
    return filtered

  # _________                                           .___
  # \_   ___ \  ____   _____   _____ _____    ____    __| _/______
  # /    \  \/ /  _ \ /     \ /     \\__  \  /    \  / __ |/  ___/
  # \     \___(  <_> )  Y Y  \  Y Y  \/ __ \|   |  \/ /_/ |\___ \
  #  \______  /\____/|__|_|  /__|_|  (____  /___|  /\____ /____  >
  #         \/             \/      \/     \/     \/      \/    \/
  crystals_group = discord.SlashCommandGroup("crystals", "Crystals Management.")
  crystal_trade_group = crystals_group.create_subgroup("trade", "CRYSTALS! Swap Crystals with another crewmate!")

  @commands.Cog.listener()
  async def on_ready(self):
    if self.public_offer_view is None:
      self.public_offer_view = crystal_trade_views.PublicOfferReview()
      self.bot.add_view(self.public_offer_view)

    if not self.auto_attach_worker.is_running():
      self.auto_attach_worker.start()

  def cog_unload(self):
    self.auto_attach_worker.cancel()

  @tasks.loop(seconds=10)
  async def auto_attach_worker(self):
    try:
      await self.process_auto_attach_queue()
    except OperationalError as exc:
      if exc.args[0] not in (1205, 1213, 2002, 2003, 2006, 2013):
        raise
      logger.warning("Auto Attach queue will retry after database error: %s", exc)

  async def process_auto_attach_queue(self):
    for owner in await auto.pending_owners():
      try:
        await auto.process_inventory(owner)
      except TradeConflict:
        logger.info("Retrying Auto Attach for %s after an inventory change", owner)
      except OperationalError as exc:
        if exc.args[0] not in (1205, 1213):
          raise
        logger.warning("Retrying Auto Attach for %s after database contention", owner)
    for _ in range(25):
      notice = await auto.claim_notice()
      if notice is None:
        break
      if notice["receive_notifications"]:
        scope = auto.BadgeSet.from_rule(notice)
        embed = discord.Embed(title="Auto Attach Crystals · Waiting for more badges",
          description=f"Your **{notice['name']}** rule reached the end of your owned targets in **{auto_views.scope_label(scope)}**. "
                      "The rule stays enabled. New matching badges can use available Crystals from your inventory. "
                      "Manage this rule with `/crystals auto_attach_rules`.", color=discord.Color.teal())
        uid = int(notice["user_discord_id"])
        try:
          target = self.bot.get_user(uid) or await self.bot.fetch_user(uid)
          await target.send(embed=embed)
        except (discord.Forbidden, discord.NotFound):
          logger.info("Auto Attach waiting DM unavailable for %s", uid)
        except discord.HTTPException:
          logger.exception("Auto Attach waiting DM will retry for %s", uid)
          continue
      await auto.finish_notice(notice["notice_id"])

  @crystals_group.command(name="auto_attach", description="Preview a badge set, bulk Attune or Harmonize its Crystals, and configure incoming attachments.")
  @option("prestige", str, description="Prestige tier of the set", autocomplete=autocomplete_prestige_tiers, required=True)
  @option("category", str, description="Badge set category", required=True,
          choices=[discord.OptionChoice(name=k.replace("_", " ").title(), value=k) for k in auto.SET_FILTERS])
  @option("selection", str, description="Search the sets in this category", autocomplete=autocomplete_selections, required=True)
  @commands.check(access_check)
  async def auto_attach(self, ctx, prestige: str, category: str, selection: str):
    if not await is_prestige_valid(ctx, prestige):
      return
    await ctx.defer(ephemeral=True)
    names = await set_selections(category)
    name = next((n for n in names if n.casefold() == selection.strip().casefold()), None)
    if name is None:
      await ctx.followup.send(embed=discord.Embed(title="Set not found",
        description="Choose a set from the selected category’s autocomplete.", color=discord.Color.orange()), ephemeral=True)
      return
    user = await get_user(ctx.author.id)
    if user is None:
      await ctx.followup.send(embed=discord.Embed(title="Badge inventory unavailable", description="Your user record has not been created yet."), ephemeral=True)
      return
    scope = auto.BadgeSet(parse_prestige_tier(prestige), category, name)
    view = await auto_views.build(ctx.author, auto_views.Screen(scope=scope, harmonize=bool(user.get("crystal_autoharmonize"))))
    view.message = await ctx.followup.send(view=view, files=view.files, ephemeral=True, wait=True)

  @crystals_group.command(name="auto_attach_rules", description="View, edit, or stop your saved Auto Attach Crystals rules.")
  @commands.check(access_check)
  async def auto_attach_rules(self, ctx):
    await ctx.defer(ephemeral=True)
    view = await auto_views.build(ctx.author, auto_views.Screen(name="rules"))
    view.message = await ctx.followup.send(view=view, ephemeral=True, wait=True)

  @commands.Cog.listener()
  async def on_crystal_trades_unavailable(self, canceled_trades):
    await crystal_trade_views.notify_unavailable(self.bot, canceled_trades)

  @crystal_trade_group.command(name="outgoing", description="Start a Crystal Trade or reopen your outgoing trade.")
  @option("partner", discord.Member, description="Crewmember to trade with (optional when reopening a trade)", required=False)
  @commands.check(access_check)
  async def crystal_trade_outgoing(self, ctx, partner: discord.Member = None):
    await ctx.defer(ephemeral=True)
    if partner is None:
      await self.show_outgoing_trade(ctx)
      return
    if partner.bot:
      await ctx.followup.send(embed=crystal_trade_views.trade_notice("Choose a Crewmember to trade with. Bots can’t receive Crystal Offers."), ephemeral=True)
      return
    current = await crystal_trades.outgoing_id(ctx.author.id)
    if current is not None:
      trade, rows = await crystal_trades.get_trade(current, ctx.author.id)
      if trade["status"] in ("pending", "active"):
        if trade["requestee_id"] != str(partner.id):
          await ctx.followup.send(embed=crystal_trade_views.trade_notice(
            f"Your current trade is with <@{trade['requestee_id']}>. Finish or cancel it before starting another."
          ), ephemeral=True)
        await crystal_trade_views.show_trade(ctx, trade, rows)
        return
    try:
      trade_id = await crystal_trades.start_trade(ctx.author.id, partner.id)
    except TradeConflict as exc:
      await ctx.followup.send(embed=crystal_trade_views.trade_notice(str(exc)), ephemeral=True)
      return
    await crystal_trade_views.show_trade(ctx, *await crystal_trades.get_trade(trade_id, ctx.author.id))

  async def show_outgoing_trade(self, ctx):
    trade_id = await crystal_trades.outgoing_id(ctx.author.id)
    if trade_id is not None:
      trade, rows = await crystal_trades.get_trade(trade_id, ctx.author.id)
      await crystal_trade_views.show_trade(ctx, trade, rows)
      return
    message = await crystal_trades.last_unavailable(ctx.author.id) or "You have no outgoing Crystal Trade."
    prompt = "Choose a partner with `/crystals trade outgoing` to begin a new trade."
    await ctx.followup.send(embed=crystal_trade_views.trade_notice(f"{message}\n\n{prompt}"), ephemeral=True)

  @crystal_trade_group.command(name="incoming", description="Review, accept, or decline Crystal Offers.")
  @commands.check(access_check)
  async def crystal_trade_incoming(self, ctx):
    await ctx.defer(ephemeral=True)
    offers = await crystal_trades.incoming(ctx.author.id)
    if not offers:
      message = await crystal_trades.last_unavailable(ctx.author.id, received=True) or "You have no incoming Crystal Offers."
      await ctx.followup.send(embed=crystal_trade_views.trade_notice(message), ephemeral=True)
      return
    view = crystal_trade_views.CrystalInbox(ctx.author.id, offers)
    view.message = await ctx.followup.send(view=view, ephemeral=True, wait=True)


  # __________              .__  .__               __
  # \______   \ ____ ______ |  | |__| ____ _____ _/  |_  ____
  #  |       _// __ \\____ \|  | |  |/ ___\\__  \\   __\/ __ \
  #  |    |   \  ___/|  |_> >  |_|  \  \___ / __ \|  | \  ___/
  #  |____|_  /\___  >   __/|____/__|\___  >____  /__|  \___  >
  #         \/     \/|__|                \/     \/          \/
  @crystals_group.command(name='replicate', description=f'Redeem up to {MAX_REPLICATION_QUANTITY} Crystal Pattern Buffers for randomized Crystals!')
  @commands.check(access_check)
  async def replicate(self, ctx: discord.ApplicationContext):
    await ctx.defer(ephemeral=True)
    cog = self
    user = ctx.user
    user_id = user.id

    logger.info(f"{ctx.user.display_name} is using the {Style.BRIGHT}Crystal Pattern Buffer Replicator{Style.RESET_ALL} with {Style.BRIGHT}`/crystals replicate`{Style.RESET_ALL}!")

    def build_inventory_text(buffers, unattuned, attuned):
      return (
        '## Crystal Inventory\n'
        f'**{buffers:,}** Crystal Pattern Buffer{"s" if buffers != 1 else ""} available to redeem\n'
        f'**{unattuned:,}** Unattuned Crystal{"s" if unattuned != 1 else ""}\n'
        f'**{attuned:,}** Badge{"s" if attuned != 1 else ""} with attuned Crystals'
      )

    def build_status_view(title, description, color, *, image=None, inventory=None, footer=None):
      view = discord.ui.DesignerView(timeout=None, store=False)
      container = BadgeContainer(color=color.value)
      container.add_item(discord.ui.TextDisplay(f'# {title}\n{description}'))
      if image:
        container.add_item(discord.ui.Separator())
        container.add_gallery(discord.MediaGalleryItem(url=image, description=title))
      if inventory:
        container.add_item(discord.ui.Separator())
        container.add_item(discord.ui.TextDisplay(inventory))
      if footer:
        container.add_item(discord.ui.Separator())
        container.add_item(discord.ui.TextDisplay(f'-# {footer}'))
      view.add_item(container)
      return view

    def build_no_buffers_view(unattuned, attuned, *, exhausted=False, insufficient=False, receipt=""):
      if exhausted:
        title = 'No Pattern Buffers Left!'
        description = (
          f"Welp {user.mention}, you've run out of Crystal Pattern Buffers to redeem... {get_emoji('beverly_frustrated')}\n\n"
          'Better go get some more!'
        )
        color = discord.Color.from_rgb(0, 77, 77)
        image = 'https://i.imgur.com/rtlG2aV.gif'
      else:
        title = 'No Pattern Buffers!'
        description = (
          f"Sorry {user.mention}, you don't currently possess any Crystal Pattern Buffers to redeem!\n\n"
          f"Better get out of here before O'Brien calls security... {get_emoji('obrien_omg_jaysus')}"
        )
        color = discord.Color.orange()
        image = 'https://i.imgur.com/q6Wls8n.gif'
      if insufficient:
        description = '**Your Pattern Buffer balance has changed. No Crystals were replicated.**\n\n' + description
      if receipt:
        description += f"\n\n{receipt}"
      return build_status_view(
        title, description, color,
        image=image,
        inventory=build_inventory_text(0, unattuned, attuned),
        footer='You can earn more buffer credits through leveling up!'
      )

    #  __   ___
    #  \ \ / (_)_____ __ __
    #   \ V /| / -_) V  V /
    #    \_/ |_\___|\_/\_/
    class ConfirmCancelView(discord.ui.DesignerView):
      def __init__(self, available_buffers, unattuned, attuned, *, insufficient=False, receipt=""):
        super().__init__(timeout=120)
        self.message = None
        self.available_buffers = available_buffers
        self.quantity = 1
        self.max_quantity = min(MAX_REPLICATION_QUANTITY, available_buffers)
        self.finished = False
        self.lock = asyncio.Lock()

        container = BadgeContainer(color=discord.Color.teal().value)
        description = (
          f'You may redeem up to **{MAX_REPLICATION_QUANTITY}** Pattern Buffers in exchange for randomized Crystals.'
        )
        if insufficient:
          description = (
            '**Your Pattern Buffer balance has changed. No Crystals were replicated.**\n'
            'Please select a new quantity.\n\n' + description
          )
        if receipt:
          description += f"\n\n{receipt}"
        container.add_item(discord.ui.TextDisplay(f'# Crystallization Replication Station!\n{description}'))
        container.add_item(discord.ui.Separator())
        container.add_gallery(discord.MediaGalleryItem(
          url='https://i.imgur.com/bbdDUfo.gif',
          description='Crystal Replicator'
        ))
        container.add_item(discord.ui.Separator())
        container.add_item(discord.ui.TextDisplay(build_inventory_text(available_buffers, unattuned, attuned)))
        container.add_item(discord.ui.Separator())
        self.selection_details = discord.ui.TextDisplay(self._selection_text())
        container.add_item(self.selection_details)

        self.quantity_select = discord.ui.Select(
          placeholder='Select replication quantity',
          min_values=1,
          max_values=1,
          options=[
            discord.SelectOption(label=f"{n} Crystal{'s' if n != 1 else ''}", value=str(n), default=n == 1)
            for n in range(1, self.max_quantity + 1)
          ]
        )
        self.quantity_select.callback = self.select_quantity
        select_row = discord.ui.ActionRow()
        select_row.add_item(self.quantity_select)
        container.add_item(select_row)

        self.cancel_button = discord.ui.Button(label='Cancel', style=discord.ButtonStyle.gray)
        self.engage_button = discord.ui.Button(label='Engage', style=discord.ButtonStyle.blurple)
        self.cancel_button.callback = self.cancel
        self.engage_button.callback = self.engage
        button_row = discord.ui.ActionRow()
        button_row.add_item(self.cancel_button)
        button_row.add_item(self.engage_button)
        container.add_item(button_row)
        container.add_item(discord.ui.Separator())
        container.add_item(discord.ui.TextDisplay(
          '-# Use `/crystals manifest` to view your currently unattuned Crystals.\n'
          '-# Use `/crystals attach` to attach them to your Badges!'
        ))
        self.add_item(container)

        self.RARITY_SUCCESS_MESSAGES = {
          'common': [
            "Another day, another Crystal for {user}.",
            "One more for {user}.",
            "That's a decent one {user}.",
            "A decent *crystal* for {user}, but an incredible *member* of The Hood!",
            "A fresh steaming Crystal for {user}!",
            "I'd rate that a 3.6... Not great, not terrible {user}.",
            "Routine extraction complete. Crystal secured, {user}.",
            "That's a Crystal alright, {user}.",
            "Wouldn't write home about it, but it *is* shiny, {user}.",
            "Keep stackin' 'em, {user}!",
            "{user}, it's not much, but it is *yours*.",
            "A humble addition to your manifest, {user}.",
            "Could be worse {user}!",
            "Catalogued and stored. Good hustle, {user}."
          ],
          'uncommon': [
            "Heyyy! Lookin pretty good {user}.",
            "Oo, not bad {user}!",
            "Sweet {user}! Purty.",
            "Not too shabby, {user}!",
            "That's a little something special, {user}!",
            "Ooooh, now *that's* got some shimmer {user}!",
            "Subtle. Sleek. Stylish. Just like {user}.",
            "This one's got a vibe. Good grab, {user}.",
            "Not gonna lie, that one's hella cute. Well done, {user}.",
            "{user}, you pulled a classy one!",
            "Respectable find, {user}!",
            "Almost Rare, definitely Rad. Nice {user}!",
            "Decent, decent, {user}."
          ],
          'rare': [
            "SHINY! Congrats {user}! Hold onto that one!",
            "SPARKLY! {user}'s in rare Form!",
            "GLITTERY! Spectacular too, very nice {user}!",
            "FLASHY! And it's a beaut, {user}.",
            "GLIMMERY! You see that sparkle? That's *taste*, {user}.",
            "GLEAMY! You've got the touch, {user}!",
            "GLOWY! Rare, refined, and ready to radiate {user}!",
            "FLASHY! That one's sharp. Lookin' good, {user}."
          ],
          'legendary': [
            "Whoa!!! Legen-dairy! Is this some kind of milk-based crystal {user}!?",
            "Well GOTDAYUM!!! That's some shiny shiny shiny {user}!",
            "FIYAH!!! Crystalline Goodness for {user}!",
            "LORD HAVE MERCY!!! That's a LEGENDARY for {user}!!!",
            "BEJESUS!!! This one's burnin' with glory {user}!",
            "Hooo MAMA! The replicator paused for a sec, it knew this was a big one, {user}!",
            "Heyyyyo! Everyone stand back! {user}'s got a hot one!!!",
            "WHA WHA WHA!?! Legendary stuff, {user}."
          ],
          'mythic': [
            "HOLY **FUCKING** SHIT!!!!! {user} got a ***MYTHIC*** Crystal!?! INCREDIBLE! " + f"{get_emoji('drunk_shimoda_smile_happy')}",
            "SWEET JESUS!!!!! Are you kiddin me {user}, *MYTHIC*!? " + f"{get_emoji('zephram_sweet_jesus_wow_whoa')}",
            "OH DEAR LORD!!!!!! One freshly minted **MYTHIC** Crystal for {user}!? " + f"{get_emoji('barclay_omg_wow_shock')}",
            "PELDOR JOI!!! {user} got a MYTHIC!?!?! " + f"{get_emoji('kira_smile_lol_happy')}",
            "OMFG!!!!! A **MYTHIC** just materialized and it's in {user}'s inventory. " + f"{get_emoji('kira_omg_headexplode')}",
            "CHRIKEY ON A CRACKER!!! The latest **MYTHIC** on the server is here, {user}'s got a sick Crystal! " + f"{get_emoji('jadzia_happy_smile')}"
          ],
          'unobtainium': [
            "∴ [anomaly detected] ∷→∷ {user} receives pattern buffer overflow ∴",
            "∷⧗∷ [symmetry broken] ∷⧗∷ receipt:{user} ∷⧗∷",
            "↯↯↯ [core leak] ↯↯↯ placement target: {user} ↯↯↯"
          ]
        }

      def _selection_text(self):
        remaining = self.available_buffers - self.quantity
        return (
          '## Replication Controls\n'
          f'**{self.quantity}** Pattern Buffer{"s" if self.quantity != 1 else ""} to redeem → '
          f'**{self.quantity}** Crystal{"s" if self.quantity != 1 else ""}\n'
          f'-# Pattern Buffers remaining after replication: **{remaining:,}**'
        )

      async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return interaction.user.id == user_id

      async def on_timeout(self):
        async with self.lock:
          if self.finished:
            return
          self.finished = True
          self.disable_all_items()
          if self.message:
            try:
              await self.message.edit(view=self)
            except discord.errors.NotFound:
              pass

      async def select_quantity(self, interaction: discord.Interaction):
        quantity = int(interaction.data['values'][0])
        async with self.lock:
          if self.finished:
            await interaction.response.defer()
            return
          if not 1 <= quantity <= self.max_quantity:
            await interaction.response.send_message('Invalid replication quantity.', ephemeral=True)
            return
          self.quantity = quantity
          for option in self.quantity_select.options:
            option.default = int(option.value) == quantity
          self.engage_button.label = 'Engage' if quantity == 1 else f'Engage ({quantity})'
          self.selection_details.content = self._selection_text()
          await interaction.response.edit_message(view=self)

      async def cancel(self, interaction: discord.Interaction):
        async with self.lock:
          if self.finished:
            await interaction.response.defer()
            return
          self.finished = True
          self.stop()
          canceled_view = build_status_view(
            'Replication Canceled', 'No Pattern Buffers expended.', discord.Color.orange()
          )
          await interaction.response.edit_message(view=canceled_view)

      async def engage(self, interaction: discord.Interaction):
        async with self.lock:
          if self.finished:
            await interaction.response.defer()
            return
          self.finished = True
          quantity = self.quantity
          self.stop()

        # Show in-progress animation on the ephemeral message and clear controls
        lcars_slider_gifs = [
          "https://i.imgur.com/jQBRK9N.gif",
          "https://i.imgur.com/sVaOYLs.gif",
          "https://i.imgur.com/IaC8ovb.gif"
        ]
        confirmation_view = build_status_view(
          'Crystal Replication In Progress!',
          f"{random.choice(cog.REPLICATION_ENGAGE_VERBIAGES)}, results incoming momentarily!",
          discord.Color.teal(),
          image=random.choice(lcars_slider_gifs)
        )
        await interaction.response.edit_message(view=confirmation_view)

        role_ids = frozenset(role.id for role in interaction.user.roles) if isinstance(interaction.user, discord.Member) else frozenset()
        crystals = await replicate_crystals(user_id, quantity, role_ids=role_ids)
        if crystals is None:
          await self.refresh_panel(interaction, insufficient=True)
          return

        for crystal in crystals:
          logger.info(f"{ctx.user.display_name} received the {Style.BRIGHT}{crystal['crystal_name']}{Style.RESET_ALL} Crystal from the {Style.BRIGHT}Crystal Replicator{Style.RESET_ALL}!")

        gelrak_v = await cog.bot.fetch_channel(get_channel_id('gelrak-v'))
        if quantity == 1:
          crystal = crystals[0]
          # Build and post the public completion message in #gelrak-v
          discord_file = None
          try:
            discord_file, replicator_confirmation_filename = await generate_crystal_replicator_confirmation_frames(crystal)
          except Exception:
            logger.exception("Crystal Replicator animation generation failed")
          success_message = random.choice(self.RARITY_SUCCESS_MESSAGES[crystal['rarity_name'].lower()]).format(user=user.mention)

          channel_embed = discord.Embed(
            title='CRYSTAL MATERIALIZATION COMPLETE',
            description=(
              "A fresh Crystal Pattern Buffer shunts into the replicator, the familiar hum fills the air, and the result is...\n\n"
              f"> **{crystal['crystal_name']}**!\n\n{success_message}"
            ),
            color=discord.Color.teal()
          )
          channel_embed.add_field(name='Rank', value=f"> {crystal['emoji']}  {crystal['rarity_name']}", inline=False)
          channel_embed.add_field(name='Description', value=f"> {crystal['description']}", inline=False)
          if discord_file is not None:
            channel_embed.set_image(url=f"attachment://{replicator_confirmation_filename}")
          channel_embed.set_footer(text="Use `/crystals attach` to attune it to one of your Badges, then `/crystals activate` to harmonize it!")

          if crystal.get("auto_attach"):
            channel_embed.set_footer(text="Your Auto Attach rule attached this Crystal to a badge.")
          announcement = await gelrak_v.send(embed=channel_embed, files=[discord_file] if discord_file is not None else [])

        else:
          animation = None
          try:
            animation = await get_bulk_replication_animation(crystals)
          except Exception:
            logger.exception("Bulk Crystal Replicator animation generation failed")
          public_view, files = _bulk_replication_results(crystals, user.mention, animation)
          announcement = await gelrak_v.send(view=public_view, files=files)

        placed = [c["auto_attach"] for c in crystals if c.get("auto_attach")]
        receipt = ""
        if placed:
          receipt = f"Auto Attach placed **{len(placed)}** newly replicated Crystal{'s' if len(placed) != 1 else ''}."
          waiting = sorted({name for name, full in placed if full})
          if waiting:
            receipt += " Waiting for more badges in **" + ", ".join(waiting) + "**."
        link = f"[View the replication]({announcement.jump_url}) in {gelrak_v.mention}."
        await self.refresh_panel(interaction, receipt="\n".join(filter(None, (receipt, link))))

      async def refresh_panel(self, interaction, *, insufficient=False, receipt=""):
        # Recompute counts and either re-open Replicator or show No Buffers
        remaining_buffers = await db_get_user_crystal_buffer_count(user_id)
        unattuned_crystal_count = await db_get_user_unattuned_crystal_count(user_id)
        attuned_badges_count = await db_get_user_attuned_badge_count(user_id)

        if remaining_buffers:
          # Fresh Replicator panel so the user can immediately roll again
          new_view = ConfirmCancelView(
            remaining_buffers, unattuned_crystal_count, attuned_badges_count,
            insufficient=insufficient, receipt=receipt
          )
          new_view.message = await interaction.edit_original_response(view=new_view)
        else:
          # No buffers left - show a final "No Pattern Buffers Left!" panel
          no_buffer_view = build_no_buffers_view(
            unattuned_crystal_count, attuned_badges_count,
            exhausted=True, insufficient=insufficient, receipt=receipt
          )
          await interaction.edit_original_response(view=no_buffer_view)

    #   ___                          _
    #  | _ \___ ____ __  ___ _ _  __| |
    #  |   / -_|_-< '_ \/ _ \ ' \/ _` |
    #  |_|_\___/__/ .__/\___/_||_\__,_|
    #             |_|
    unattuned_crystal_count = await db_get_user_unattuned_crystal_count(user_id)
    attuned_badges_count = await db_get_user_attuned_badge_count(user_id)
    buffer_credits = await db_get_user_crystal_buffer_count(user_id)
    if not buffer_credits:
      view = build_no_buffers_view(unattuned_crystal_count, attuned_badges_count)
      await ctx.respond(view=view, ephemeral=True)
      return

    view = ConfirmCancelView(buffer_credits, unattuned_crystal_count, attuned_badges_count)
    await ctx.respond(view=view, ephemeral=True)
    view.message = await ctx.interaction.original_response()


  #    _____                .__  _____                __
  #   /     \ _____    ____ |__|/ ____\____   _______/  |_
  #  /  \ /  \\__  \  /    \|  \   __\/ __ \ /  ___/\   __\
  # /    Y    \/ __ \|   |  \  ||  | \  ___/ \___ \  |  |
  # \____|__  (____  /___|  /__||__|  \___  >____  > |__|
  #         \/     \/     \/              \/     \/
  @crystals_group.command(name="manifest", description="Review your unattuned Crystal Manifest.")
  @option(
    "prestige",
    str,
    description="Which Prestige Tier of preview Badge?",
    required=False,
    autocomplete=autocomplete_prestige_tiers
  )
  @option(
    "badge",
    str,
    required=False,
    description="Badge to preview Crystal effects on",
    autocomplete=autocomplete_previewable_badges
  )
  async def manifest(self, ctx: discord.ApplicationContext, prestige=None, badge=None):
    await ctx.defer(ephemeral=True)
    user_id = ctx.user.id

    logger.info(f"{ctx.user.display_name} is pulling up their {Style.BRIGHT}Crystal Manifest{Style.RESET_ALL} with {Style.BRIGHT}`/crystals manifest`{Style.RESET_ALL}!")

    crystals = await db_get_user_unattuned_crystals(user_id)

    if not crystals:
      embed = discord.Embed(
        title="Crystal Manifest",
        description="You currently have no unattuned crystals in your manifest!",
        color=discord.Color.dark_teal()
      )
      await ctx.respond(embed=embed, ephemeral=True)
      return

    badge_instance = None
    if prestige:
      if not await is_prestige_valid(ctx, prestige):
        return
      prestige_int = int(prestige)

      if not badge or badge == "none":
        await ctx.respond(
          embed=discord.Embed(
            title="Invalid Preview Badge!",
            description="Please select a Badge to preview Crystal effects on.",
            color=discord.Color.red()
          ),
          ephemeral=True
        )
        return

      badge_instance = await db_get_badge_instance_by_id(badge)
      if not badge_instance:
        await ctx.respond(
          embed=discord.Embed(
            title="Invalid Preview Badge!",
            description=f"You don't appear to have that Badge in your {PRESTIGE_TIERS[prestige_int]} inventory!",
            color=discord.Color.red()
          ),
          ephemeral=True
        )
        return

    music_types = [
      "Jazzy",
      "Defiant Jazz",
      "Smooth and Sultry",
      "Bossa Nova",
      "Easy Listening",
      "Lo-Fi Hip Hop",
      "Chillwave",
      "Saxxy",
      "Soft Rock"
    ]
    await ctx.respond(
      embed=discord.Embed(
        title="Pulling up your Crystal Manifest...",
        description=f"🎶 {random.choice(music_types)} Hold Music 🎶",
        color=discord.Color.teal()
      ),
      ephemeral=True
    )
    pending_message = await ctx.interaction.original_response()

    grouped = defaultdict(list)
    for c in crystals:
      grouped[c['rarity_rank']].append(c)

    manifest_groups: list[dict] = []

    for rarity_rank in sorted(grouped):
      rarity_name = grouped[rarity_rank][0].get('rarity_name') or f'Rank {rarity_rank}'
      rarity_emoji = grouped[rarity_rank][0].get('emoji')

      # Collapse by crystal_type_id, keep instance_count
      collapsed: dict[int, dict] = {}
      for c in grouped[rarity_rank]:
        type_id = c['crystal_type_id']
        if type_id not in collapsed:
          collapsed[type_id] = dict(c)
          collapsed[type_id]['instance_count'] = 1
        else:
          collapsed[type_id]['instance_count'] += 1

      sorted_crystals = sorted(collapsed.values(), key=lambda r: (r.get('crystal_name') or '').lower())

      # Generate page images for this rarity
      crystal_rank_manifest_images = await generate_crystal_manifest_images(
        ctx.user,
        sorted_crystals,
        rarity_name,
        rarity_emoji,
        preview_badge=badge_instance,
        discord_message=pending_message
      )

      pages: list[dict] = []
      for buffer, filename in crystal_rank_manifest_images:
        try:
          buffer.seek(0)
        except Exception:
          pass

        # IMPORTANT: store raw bytes so the view can recreate discord.File safely
        try:
          data = buffer.getvalue()
        except Exception:
          data = buffer.read()

        pages.append({
          'filename': filename,
          'data': data,
          # for the attach dropdown, this must match what _sync_attach_options() expects
          'page_crystals': []  # filled below
        })

      # Map crystals -> pages (7 per page)
      per_page = 7
      for i in range(len(pages)):
        pages[i]['page_crystals'] = sorted_crystals[i * per_page:(i + 1) * per_page]

      # This is the shape CrystalManifestView expects.
      manifest_groups.append({
        'rarity_rank': rarity_rank,
        'label': rarity_name,
        'emoji': rarity_emoji,
        'description': f'{len(sorted_crystals)} types',
        'pages': pages
      })

    view = CrystalManifestView(
      cog=self,
      user=ctx.user,
      user_id=user_id,
      manifest_groups=manifest_groups,
      preview_badge=badge_instance,
      pending_message=pending_message
    )

    await view.start(ctx)

  #    _____   __    __
  #   /  _  \_/  |__/  |_ __ __  ____   ____
  #  /  /_\  \   __\   __\  |  \/    \_/ __ \
  # /    |    \  |  |  | |  |  /   |  \  ___/
  # \____|__  /__|  |__| |____/|___|  /\___  >
  #         \/                      \/     \/
  @crystals_group.command(name="attach", description="Attune (attach) a Crystal to a Badges. (Will ask for confirmation!)")
  @option(
    'rarity',
    str,
    required=True,
    description="Rarity of the Crystal to attune",
    autocomplete=autocomplete_user_crystal_rarities
  )
  @option(
    'crystal',
    str,
    required=True,
    description="Crystal to Attune",
    autocomplete=autocomplete_user_crystals_by_rarity
  )
  @option(
    'prestige',
    str,
    description="Which Prestige Tier of Badge?",
    required=True,
    autocomplete=autocomplete_prestige_tiers
  )
  @option(
    'badge',
    str,
    required=True,
    description="Badge to Attune to",
    autocomplete=autocomplete_badges_without_crystal_type
  )
  async def attach(self, ctx: discord.ApplicationContext, rarity: str, crystal: str, prestige: str, badge: str):
    await ctx.defer(ephemeral=True)
    user_id = ctx.user.id

    if not await is_prestige_valid(ctx, prestige):
      return
    prestige_int = int(prestige)

    if rarity == 'none' or crystal == 'none' or badge == 'none':
      await ctx.respond(
        embed=discord.Embed(
          title="Invalid Selection!",
          description="You don't appear to be entering authorized Command options. Someone call the Dustbuster Club!",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    badge_instance = await db_get_badge_instance_by_id(badge)
    if not badge_instance:
      await ctx.respond(
        embed=discord.Embed(
          title="Badge Not Owned!",
          description=f"You don't appear to have that Badge in your {PRESTIGE_TIERS[prestige_int]} inventory!",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    crystal_instance = await db_get_crystal_by_id(crystal)

    if not crystal_instance:
      await ctx.respond(
        embed=discord.Embed(
          title="Crystal Not Owned!",
          description="You don't appear to have that Crystal in your unattuned inventory.",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    logger.info(f"{ctx.user.display_name} is {Style.BRIGHT}Attuning{Style.RESET_ALL} the Crystal {Style.BRIGHT}{crystal_instance['crystal_name']}{Style.RESET_ALL} to {Style.BRIGHT}{badge_instance['badge_name']}{Style.RESET_ALL} with {Style.BRIGHT}`/crystals attach`{Style.RESET_ALL}!")

    already_attuned_type_ids = await db_get_attuned_crystal_type_ids(badge_instance['badge_instance_id'])

    if crystal_instance['crystal_type_id'] in already_attuned_type_ids:
      await ctx.respond(
        embed=discord.Embed(
          title="Whoops!",
          description=f"This Badge already has a {crystal_instance['crystal_name']} Crystal attuned to it!",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    discord_file, attachment_url = await generate_badge_preview(user_id, badge_instance, crystal=crystal_instance)

    landing_embed = discord.Embed(
      title="Crystal Attunement",
      description=f"Are you sure you want to **attach** *{crystal_instance['crystal_name']}* to your **{badge_instance['badge_name']} [{PRESTIGE_TIERS[prestige_int]}]** badge?\n"
                  "### ⚠️ THIS CANNOT BE UNDONE! ⚠️\n\n"
                  "-# You can have multiple crystals attached to a badge, but once an individual crystal is attuned to a badge it cannot be attached to a *different* badge!",
      color=discord.Color.teal()
    )
    landing_embed.add_field(name="Rank", value=f"{crystal_instance['emoji']} {crystal_instance['rarity_name']}", inline=False)
    landing_embed.add_field(name=f"{crystal_instance['crystal_name']}", value=crystal_instance['description'], inline=False)
    landing_embed.set_image(url="https://i.imgur.com/Pu6H9ep.gif")

    preview_embed = discord.Embed(
      title="Attachment Preview",
      description=f"Here's what **{badge_instance['badge_name']} [{PRESTIGE_TIERS[prestige_int]}]** would look like with *{crystal_instance['crystal_name']}* applied to it *once Harmonized.*",
      color=discord.Color.teal()
    )
    preview_embed.set_footer(text="Click Confirm to Attune this Crystal, or Cancel.")
    preview_embed.set_image(url=attachment_url)

    class ConfirmCancelView(discord.ui.View):
      def __init__(self):
        super().__init__(timeout=240)
        self.message = None
        self.RARITY_SUCCESS_MESSAGES = { ... }

      async def on_timeout(self):
        for child in self.children:
          child.disabled = True
        if self.message:
          try:
            await self.message.edit(view=self)
          except discord.errors.NotFound:
            pass

      @discord.ui.button(label="Cancel", style=discord.ButtonStyle.gray)
      async def cancel(self, button, interaction):
        embed = discord.Embed(
          title='Canceled',
          description="No changes made to your Badge.",
          color=discord.Color.orange()
        )
        await interaction.response.edit_message(embed=embed, attachments=[], view=None)

      @discord.ui.button(label="Confirm", style=discord.ButtonStyle.green)
      async def confirm(self, button, interaction):
        canceled_trades = await attune_crystal_to_badge(crystal_instance["crystal_instance_id"], badge_instance["badge_instance_id"], interaction.user.id)
        if canceled_trades is None:
          embed = discord.Embed(title="Inventory Changed", description="This crystal or badge is no longer available for that attunement.", color=discord.Color.orange())
          await interaction.response.edit_message(embed=embed, attachments=[], view=None)
          return

        if canceled_trades:
          interaction.client.dispatch("crystal_trades_unavailable", canceled_trades)

        embed_description = f"You have successfully attuned **{crystal_instance['crystal_name']}** to your **{badge_instance['badge_name']}** [{PRESTIGE_TIERS[prestige_int]}] Badge!"

        user_data = await get_user(user_id)
        auto_harmonize_enabled = user_data.get('crystal_autoharmonize', False)

        if auto_harmonize_enabled:
          badge_crystals = await db_get_attuned_crystals(badge_instance['badge_instance_id'])
          matching = next((c for c in badge_crystals if c['crystal_instance_id'] == crystal_instance['crystal_instance_id']), None)
          if matching:
            await db_set_harmonized_crystal(badge_instance['badge_instance_id'], matching['badge_crystal_id'])
            embed_description += "\n\n-# `Crystallization Auto-Harmonize` is enabled so it has now been activated as well! (Note that you can change this behavior with `/settings` if so desired)"

        embed = discord.Embed(
          title='Crystal Attuned!',
          description=embed_description,
          color=discord.Color.teal()
        )
        embed.set_image(url="https://i.imgur.com/lP883bg.gif")
        embed.set_footer(text="Now you can use `/crystals activate` to select your harmonized Crystal at any time!")
        await interaction.response.edit_message(embed=embed, attachments=[], view=None)

    view = ConfirmCancelView()
    await ctx.respond(embeds=[landing_embed, preview_embed], file=discord_file, view=view, ephemeral=True)
    view.message = await ctx.interaction.original_response()

  #   ___ ___                                    .__
  #  /   |   \_____ _______  _____   ____   ____ |__|_______ ____
  # /    ~    \__  \\_  __ \/     \ /  _ \ /    \|  \___   // __ \
  # \    Y    // __ \|  | \/  Y Y  (  <_> )   |  \  |/    /\  ___/
  #  \___|_  /(____  /__|  |__|_|  /\____/|___|  /__/_____ \\___  >
  #        \/      \/            \/            \/         \/    \/
  @crystals_group.command(name='activate', description='Select which Crystal to Harmonize (activate) for display on a Badge.')
  @option(
    'prestige',
    str,
    description="Which Prestige Tier of Badge?",
    required=True,
    autocomplete=autocomplete_prestige_tiers
  )
  @option(
    'badge',
    str,
    description='Choose a badge from your collection',
    autocomplete=autocomplete_harmonizable_user_badges,
    required=True
  )
  @option(
    'crystal',
    str,
    description="Select an attuned Crystal to harmonize (activate)",
    autocomplete=autocomplete_user_badge_crystals,
    required=True
  )
  @commands.check(access_check)
  async def activate(self, ctx: discord.ApplicationContext, prestige: str, badge: str, crystal: str):
    await ctx.defer(ephemeral=True)
    user_id = ctx.user.id

    if not await is_prestige_valid(ctx, prestige):
      return
    prestige_int = int(prestige)

    badge_instance = await db_get_badge_instance_by_id(badge)
    crystals = await db_get_attuned_crystals(badge_instance['badge_instance_id'])

    if crystal == 'none':
      if badge_instance.get('active_crystal_id') is None:
        embed = discord.Embed(
          title='Already Deactivated!',
          description=f"No Crystal is currently harmonized to **{badge_instance['badge_name']}** [{PRESTIGE_TIERS[prestige_int]}].",
          color=discord.Color.orange()
        )
        await ctx.respond(embed=embed, ephemeral=True)
        return

      previous = next((c for c in crystals if c['badge_crystal_id'] == badge_instance['active_crystal_id']), None)
      prev_label = f"{previous['emoji']} {previous['crystal_name']}" if previous else "Unknown Crystal"

      await db_set_harmonized_crystal(badge_instance['badge_instance_id'], None)
      embed = discord.Embed(
        title='Crystal Removed',
        description=f"Deactivated **{prev_label}** on **{badge_instance['badge_name']}** [{PRESTIGE_TIERS[prestige_int]}].",
        color=discord.Color.green()
      )
      await ctx.respond(embed=embed, ephemeral=True)
      return

    try:
      crystal_id = int(crystal)
    except ValueError:
      await ctx.respond(
        embed=discord.Embed(
          title='Invalid Crystal',
          description='That does not appear to be a valid Crystal selection.',
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    crystal_instance = next((c for c in crystals if c['crystal_instance_id'] == crystal_id), None)

    if crystal_instance is None:
      await ctx.respond(
        embed=discord.Embed(
          title='Crystal Not Found',
          description='That Crystal is not attuned to the selected Badge.',
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    logger.info(f"{ctx.user.display_name} is {Style.BRIGHT}Harmonizing{Style.RESET_ALL} the Crystal {Style.BRIGHT}{crystal_instance['crystal_name']}{Style.RESET_ALL} to {Style.BRIGHT}{badge_instance['badge_name']}{Style.RESET_ALL} with {Style.BRIGHT}`/crystals activate`{Style.RESET_ALL}!")

    if badge_instance.get('active_crystal_id') == crystal_instance.get('crystal_instance_id'):
      embed = discord.Embed(
        title='Already Harmonized!',
        description=f"**{crystal_instance['crystal_name']}** is already the harmonized Crystal on **{badge_instance['badge_name']}** [{PRESTIGE_TIERS[prestige_int]}].",
        color=discord.Color.orange()
      )
      await ctx.respond(embed=embed, ephemeral=True)
      return

    discord_file, attachment_url = await generate_badge_preview(user_id, badge_instance, crystal=crystal_instance)

    preview_embed = discord.Embed(
      title="Activation Preview",
      description=f"Here's what **{badge_instance['badge_name']} [{PRESTIGE_TIERS[prestige_int]}]** would look like with *{crystal_instance['crystal_name']}* applied.",
      color=discord.Color.teal()
    )
    preview_embed.add_field(name=f"{crystal_instance['crystal_name']}", value=crystal_instance['description'], inline=False)
    preview_embed.add_field(name="Rank", value=f"{crystal_instance['emoji']} {crystal_instance['rarity_name']}", inline=False)
    preview_embed.set_footer(text="Click Confirm to Harmonize this Crystal, or Cancel.")
    preview_embed.set_image(url=attachment_url)

    class ConfirmCancelView(discord.ui.View):
      def __init__(self):
        super().__init__(timeout=240)
        self.message = None

      async def on_timeout(self):
        for child in self.children:
          child.disabled = True
        if self.message:
          try:
            await self.message.edit(view=self)
          except discord.errors.NotFound:
            pass

      @discord.ui.button(label="Confirm", style=discord.ButtonStyle.green)
      async def confirm(self, button, interaction):
        await db_set_harmonized_crystal(badge_instance['badge_instance_id'], crystal_instance['badge_crystal_id'])
        embed = discord.Embed(
          title='Crystal Harmonized!',
          description=f"Harmonized **{crystal_instance['crystal_name']}**! It is now the active Crystal for your **{badge_instance['badge_name']} [{PRESTIGE_TIERS[badge_instance['prestige_level']]}]** badge.",
          color=discord.Color.teal()
        )
        embed.set_image(url="https://i.imgur.com/cr2m5It.gif")
        embed.set_footer(text="CRYSTALS!")
        await interaction.response.edit_message(embed=embed, attachments=[], view=None)

      @discord.ui.button(label="Cancel", style=discord.ButtonStyle.gray)
      async def cancel(self, button, interaction):
        embed = discord.Embed(
          title='Canceled',
          description="No changes made to your Badge.",
          color=discord.Color.orange()
        )
        await interaction.response.edit_message(embed=embed, attachments=[], view=None)

    view = ConfirmCancelView()
    await ctx.respond(embed=preview_embed, file=discord_file, view=view, ephemeral=True)
    view.message = await ctx.interaction.original_response()

# _________                         __         .__      _____                .__  _____                __ ____   ____.__
# \_   ___ \_______ ___.__. _______/  |______  |  |    /     \ _____    ____ |__|/ ____\____   _______/  |\   \ /   /|__| ______  _  __
# /    \  \/\_  __ <   |  |/  ___/\   __\__  \ |  |   /  \ /  \\__  \  /    \|  \   __\/ __ \ /  ___/\   __\   Y   / |  |/ __ \ \/ \/ /
# \     \____|  | \/\___  |\___ \  |  |  / __ \|  |__/    Y    \/ __ \|   |  \  ||  | \  ___/ \___ \  |  |  \     /  |  \  ___/\     /
#  \______  /|__|   / ____/____  > |__| (____  /____/\____|__  (____  /___|  /__||__|  \___  >____  > |__|   \___/   |__|\___  >\/\_/
#         \/        \/         \/            \/              \/     \/     \/              \/     \/                         \/
class CrystalManifestView(discord.ui.DesignerView):
  def __init__(
    self,
    *,
    cog: "Crystals",
    user: discord.User,
    user_id: int,
    manifest_groups: list[dict],
    preview_badge: dict | None,
    pending_message: discord.Message | None = None
  ):
    super().__init__(timeout=300)

    self.cog = cog
    self.user = user
    self.user_id = user_id

    self.manifest_groups = manifest_groups
    self.preview_badge = preview_badge
    self.pending_message = pending_message

    self.message: discord.Message | None = None

    self.state = "MANIFEST"  # MANIFEST | ATTACH_CONFIRM | SUCCESS

    self.group_index = 0
    self.page_index = 0

    self.selected_crystal_type_id: int | None = None

    self._interaction_lock = asyncio.Lock()
    self._ack = False

    self._attach_target_crystal_instance: dict | None = None
    self._attach_preview_bytes: bytes | None = None
    self._attach_preview_filename: str | None = None

    self._unavailable_attach_labels: list[str] = []

  async def interaction_check(self, interaction: discord.Interaction) -> bool:
    return interaction.user.id == self.user.id

  def _is_component_interaction(self, interaction: discord.Interaction | None) -> bool:
    return bool(interaction and getattr(interaction, "message", None))

  async def _ack_interaction(self, interaction: discord.Interaction):
    if self._ack:
      return
    if interaction.response.is_done():
      self._ack = True
      return

    if self._is_component_interaction(interaction):
      await interaction.response.defer(invisible=True)
      self._ack = True
      return

    await interaction.response.defer(ephemeral=True)
    self._ack = True

  async def _delete_pending_message(self):
    if not self.pending_message:
      return
    try:
      await self.pending_message.delete()
    except discord.errors.NotFound:
      pass
    self.pending_message = None

  async def _delete_old_message(self, interaction: discord.Interaction, old_msg: discord.Message | None):
    if not old_msg:
      return

    if self._is_component_interaction(interaction):
      try:
        await interaction.delete_original_response()
      except discord.errors.NotFound:
        pass
      return

    try:
      await old_msg.delete()
    except discord.errors.NotFound:
      pass

  def _wrap_indices(self):
    if not self.manifest_groups:
      self.group_index = 0
      self.page_index = 0
      return

    if self.group_index < 0:
      self.group_index = len(self.manifest_groups) - 1
    if self.group_index >= len(self.manifest_groups):
      self.group_index = 0

    pages = self._current_pages()
    if not pages:
      self.page_index = 0
      return

    if self.page_index < 0:
      self.page_index = len(pages) - 1
    if self.page_index >= len(pages):
      self.page_index = 0

  def _current_group(self) -> dict:
    return self.manifest_groups[self.group_index]

  def _current_pages(self) -> list[dict]:
    return self._current_group().get("pages") or []

  def _current_page(self) -> dict | None:
    pages = self._current_pages()
    if not pages:
      return None
    return pages[self.page_index]

  def _page_total(self) -> int:
    total = len(self._current_pages())
    return total if total > 0 else 1

  def _page_label(self) -> str:
    return f"Page {self.page_index + 1}/{self._page_total()}"

  def _rarity_label(self) -> str:
    g = self._current_group()
    emoji = g.get("emoji") or ""
    name = g.get("label") or "Unknown"
    return f"{emoji} {name}".strip()

  def _build_manifest_rarity_select(self) -> discord.ui.Select | None:
    if len(self.manifest_groups) <= 1:
      return None

    options: list[discord.SelectOption] = []
    for i, g in enumerate(self.manifest_groups):
      label = g.get("label") or f"Rank {g.get('rarity_rank')}"
      emoji = g.get("emoji")
      desc = g.get("description") or ""
      options.append(discord.SelectOption(
        label=str(label),
        value=str(i),
        description=str(desc)[:100] if desc else None,
        emoji=emoji
      ))

    select = discord.ui.Select(
      placeholder="Select a Crystal Rarity Tier",
      min_values=1,
      max_values=1,
      options=options[:25]
    )
    select.callback = self._on_select_rarity
    return select

  async def _compute_already_attuned_type_ids(self) -> set[int]:
    if not self.preview_badge:
      return set()

    already_type_ids = await db_get_attuned_crystal_type_ids(self.preview_badge['badge_instance_id'])
    return set(already_type_ids or [])

  async def _compute_unavailable_attach_labels(self) -> list[str]:
    already_type_ids = await self._compute_already_attuned_type_ids()
    page = self._current_page() or {}
    labels: list[str] = []

    for c in (page.get("page_crystals") or []):
      if c.get("crystal_type_id") in already_type_ids:
        emoji = c.get("emoji") or ""
        name = c.get("crystal_name") or "Unknown"
        labels.append(f"{emoji} {name}".strip())

    return sorted(set(labels), key=lambda s: s.lower())

  async def _build_manifest_crystal_select(self) -> discord.ui.Select | None:
    if not self.preview_badge:
      return None

    already_type_ids = await self._compute_already_attuned_type_ids()
    self._unavailable_attach_labels = await self._compute_unavailable_attach_labels()

    page = self._current_page()
    options: list[discord.SelectOption] = []

    if page:
      for c in (page.get("page_crystals") or []):
        type_id = c.get("crystal_type_id")
        if type_id in already_type_ids:
          continue

        label = f"{c.get('crystal_name', 'Unknown')} (x{c.get('instance_count', 1)})"
        options.append(discord.SelectOption(
          label=label,
          value=str(type_id),
          emoji=c.get("emoji")
        ))

    if not options:
      options = [discord.SelectOption(label="No valid crystals on this page", value="none")]

    select = discord.ui.Select(
      placeholder="Select a Crystal to Attach",
      min_values=1,
      max_values=1,
      options=options[:25]
    )
    select.callback = self._on_select_crystal
    return select

  def _build_manifest_nav_row(self) -> discord.ui.ActionRow:
    row = discord.ui.ActionRow()

    prev_btn = discord.ui.Button(label="⬅", style=discord.ButtonStyle.primary)
    next_btn = discord.ui.Button(label="➡", style=discord.ButtonStyle.primary)
    close_btn = discord.ui.Button(label="Close", style=discord.ButtonStyle.danger)

    prev_btn.callback = self._on_prev
    next_btn.callback = self._on_next
    close_btn.callback = self._on_close

    row.add_item(prev_btn)

    page_label_btn = discord.ui.Button(
      label=self._page_label(),
      style=discord.ButtonStyle.secondary,
      disabled=True
    )
    row.add_item(page_label_btn)

    row.add_item(next_btn)
    row.add_item(close_btn)
    return row

  def _bytes_from_discord_file(self, discord_file: discord.File | None) -> tuple[bytes | None, str | None]:
    if not discord_file:
      return None, None

    fp = getattr(discord_file, "fp", None)
    filename = getattr(discord_file, "filename", None)

    if not fp:
      return None, filename

    if hasattr(fp, "getvalue"):
      return fp.getvalue(), filename

    if hasattr(fp, "read"):
      fp.seek(0)
      return fp.read(), filename

    return None, filename

  def _build_manifest_container(
    self,
    *,
    unavailable_note: str | None = None
  ) -> tuple[discord.ui.Container, list[discord.File]]:
    files: list[discord.File] = []
    container = BadgeContainer(color=discord.Color.teal().value)

    container.add_item(discord.ui.TextDisplay("# Crystal Manifest"))
    container.add_item(discord.ui.Separator())
    container.add_item(discord.ui.TextDisplay(
      f"### Rarity Tier\n-# {self._rarity_label()}"
    ))
    container.add_item(discord.ui.Separator())

    page = self._current_page()
    if page:
      filename = page.get("filename") or f"manifest_{self.group_index}_{self.page_index}.png"
      data = page.get("data")
      if data:
        buf = BytesIO(data)
        buf.seek(0)
        files.append(discord.File(buf, filename=filename))
        container.add_gallery(
          discord.MediaGalleryItem(
            url=f"attachment://{filename}",
            description="Crystal Manifest"
          )
        )

    if self.preview_badge:
      container.add_item(discord.ui.Separator())
      badge_name = self.preview_badge.get("badge_name") or "Selected Badge"
      prestige_level = self.preview_badge.get("prestige_level", 0)
      prestige_label = PRESTIGE_TIERS.get(prestige_level, "Standard")
      container.add_item(discord.ui.TextDisplay(
        f"## Preview Badge\n`{badge_name} [{prestige_label}]`"
      ))

    if unavailable_note:
      container.add_item(discord.ui.Separator())
      container.add_item(discord.ui.TextDisplay(unavailable_note))

    return container, files

  def _build_attach_confirm_container(self) -> tuple[discord.ui.Container, list[discord.File]]:
    files: list[discord.File] = []
    container = BadgeContainer(color=discord.Color.teal().value)

    container.add_item(discord.ui.TextDisplay("# Crystal Attunement"))
    container.add_item(discord.ui.Separator())
    container.add_item(discord.ui.TextDisplay(
      "## WARNING!\n"
      "### ⚠️ This cannot be undone! ⚠️"
    ))
    container.add_item(discord.ui.Separator())
    container.add_item(discord.ui.TextDisplay(
      "-# You can have multiple crystals attached to a badge, but once a crystal is attached to a badge it cannot be attached to a different badge!"
    ))
    container.add_item(discord.ui.Separator())

    container.add_gallery(
      discord.MediaGalleryItem(
        url="https://i.imgur.com/Pu6H9ep.gif",
        description="Crystal Attunement"
      )
    )

    if self._attach_preview_bytes and self._attach_preview_filename:
      container.add_item(discord.ui.Separator())
      container.add_item(discord.ui.TextDisplay("## Crystal Preview"))
      container.add_item(discord.ui.Separator())

      buf = BytesIO(self._attach_preview_bytes)
      buf.seek(0)
      files.append(discord.File(buf, filename=self._attach_preview_filename))
      container.add_gallery(
        discord.MediaGalleryItem(
          url=f"attachment://{self._attach_preview_filename}",
          description="Attachment Preview"
        )
      )

    if self._attach_target_crystal_instance and self.preview_badge:
      crystal_name = self._attach_target_crystal_instance.get("crystal_name") or "Unknown Crystal"
      crystal_emoji = self._attach_target_crystal_instance.get("emoji") or ""
      badge_name = self.preview_badge.get("badge_name") or "Selected Badge"
      prestige_level = self.preview_badge.get("prestige_level", 0)
      prestige_label = PRESTIGE_TIERS.get(prestige_level, "Standard")

      container.add_item(discord.ui.Separator())
      container.add_item(discord.ui.TextDisplay(
        f"## Confirm\nAttach `{crystal_emoji} {crystal_name}` to `{badge_name} [{prestige_label}]`?"
      ))

    container.add_item(discord.ui.Separator())

    row = discord.ui.ActionRow()

    back_btn = discord.ui.Button(label="❮ Back", style=discord.ButtonStyle.secondary)
    confirm_btn = discord.ui.Button(label="Confirm", style=discord.ButtonStyle.primary)

    back_btn.callback = self._on_back_to_manifest
    confirm_btn.callback = self._on_confirm_attach

    row.add_item(back_btn)
    row.add_item(confirm_btn)

    container.add_item(row)
    return container, files

  def _build_success_container(self, text: str) -> discord.ui.Container:
    container = BadgeContainer(color=discord.Color.green().value)
    container.add_item(discord.ui.TextDisplay("# Crystal Attuned!"))
    container.add_item(discord.ui.Separator())
    container.add_item(discord.ui.TextDisplay(text))
    container.add_item(discord.ui.Separator())
    container.add_gallery(
      discord.MediaGalleryItem(
        url="https://i.imgur.com/lP883bg.gif",
        description="Crystal Attuned"
      )
    )
    container.add_item(discord.ui.Separator())
    container.add_item(discord.ui.TextDisplay("-# Session Ended"))
    return container

  async def _rebuild_async(self) -> list[discord.File]:
    self.clear_items()
    self._wrap_indices()

    if self.state == "MANIFEST":
      self._unavailable_attach_labels = []
      if self.preview_badge:
        self._unavailable_attach_labels = await self._compute_unavailable_attach_labels()

      unavailable_note = None
      if self.preview_badge and self._unavailable_attach_labels:
        shown_lines = "".join([f"* {label}\n" for label in self._unavailable_attach_labels[:12]])
        more_line = ""
        if len(self._unavailable_attach_labels) > 12:
          more_line = f"-# (+{len(self._unavailable_attach_labels) - 12} more)"

        unavailable_note = (
          "### Unavailable\n"
          "-# The following are unavailable for attachment because your Badge already has one of the same type attuned:\n"
          f"{shown_lines}{more_line}".rstrip()
        )

      container, files = self._build_manifest_container(unavailable_note=unavailable_note)

      rarity_select = self._build_manifest_rarity_select()
      if rarity_select:
        r = discord.ui.ActionRow()
        r.add_item(rarity_select)
        container.add_item(r)

      crystal_select = await self._build_manifest_crystal_select()
      if crystal_select:
        r2 = discord.ui.ActionRow()
        r2.add_item(crystal_select)
        container.add_item(r2)

      container.add_item(self._build_manifest_nav_row())
      self.add_item(container)
      return files

    if self.state == "ATTACH_CONFIRM":
      container, files = self._build_attach_confirm_container()
      self.add_item(container)
      return files

    if self.state == "SUCCESS":
      self.add_item(self._build_success_container("Attunement complete.\n\n-# Session ended."))
      return []

    container, files = self._build_manifest_container()
    container.add_item(self._build_manifest_nav_row())
    self.add_item(container)
    return files

  async def _send_new_and_delete_old(self, interaction: discord.Interaction, files: list[discord.File]):
    old_msg = interaction.message if self._is_component_interaction(interaction) else self.message

    send_kwargs = {
      'view': self,
      'ephemeral': True
    }
    if files:
      send_kwargs['files'] = files

    if interaction.response.is_done():
      new_msg = await interaction.followup.send(**send_kwargs)
      self.message = new_msg

      if self._is_component_interaction(interaction):
        try:
          await interaction.delete_original_response()
        except discord.errors.NotFound:
          pass
      else:
        if old_msg:
          try:
            await old_msg.delete()
          except discord.errors.NotFound:
            pass

      return

    await interaction.response.send_message(**send_kwargs)
    self.message = await interaction.original_response()
    if old_msg:
      try:
        await old_msg.delete()
      except discord.errors.NotFound:
        pass

  async def _render(self, interaction: discord.Interaction):
    self._ack = False
    try:
      await self._ack_interaction(interaction)
      files = await self._rebuild_async()
      await self._send_new_and_delete_old(interaction, files)
    finally:
      self._ack = False

  async def start(self, ctx: discord.ApplicationContext):
    files = await self._rebuild_async()

    send_kwargs = {
      "view": self,
      "ephemeral": True
    }
    if files:
      send_kwargs["files"] = files

    already_done = bool(ctx.interaction and ctx.interaction.response and ctx.interaction.response.is_done())
    if already_done:
      self.message = await ctx.followup.send(**send_kwargs)
    else:
      await ctx.respond(**send_kwargs)
      self.message = await ctx.interaction.original_response()

    await self._delete_pending_message()

  async def on_timeout(self):
    self.disable_all_items()
    if self.message:
      try:
        await self.message.edit(view=self)
      except discord.errors.NotFound:
        pass
    await self._delete_pending_message()

    if self.manifest_groups:
      for g in self.manifest_groups:
        pages = g.get("pages") or []
        for p in pages:
          if "data" in p:
            p["data"] = None

    self.stop()

  def _normalize_rows(self, rows):
    if rows is None:
      return []
    if isinstance(rows, list):
      return rows
    if isinstance(rows, dict):
      if "crystal_instance_id" in rows:
        return [rows]
      return list(rows.values())
    raise TypeError("Unexpected result shape for crystal rows")

  async def _prepare_attach_state(self, interaction: discord.Interaction, crystal_type_id: int) -> bool:
    if not self.preview_badge:
      return False

    raw = await db_get_unattuned_crystals_by_type(self.user_id, crystal_type_id)
    crystals = self._normalize_rows(raw)
    if not crystals:
      await interaction.followup.send(
        embed=discord.Embed(
          title="No Crystals Available",
          description="You no longer have any unattuned crystals of that type available.",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return False

    crystal_instance = crystals[0]

    already_attuned_type_ids = await self._compute_already_attuned_type_ids()
    if crystal_instance.get("crystal_type_id") in already_attuned_type_ids:
      await interaction.followup.send(
        embed=discord.Embed(
          title="Unavailable",
          description="That crystal type is already attuned to this Badge.",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return False

    self._attach_target_crystal_instance = crystal_instance

    discord_file, _attachment_url = await generate_badge_preview(
      self.user_id,
      self.preview_badge,
      crystal=crystal_instance
    )

    data, filename = self._bytes_from_discord_file(discord_file)
    if data:
      self._attach_preview_bytes = data
      self._attach_preview_filename = filename or "attachment_preview.png"
    else:
      self._attach_preview_bytes = None
      self._attach_preview_filename = None

    return True

  async def _on_select_rarity(self, interaction: discord.Interaction):
    async with self._interaction_lock:
      if self.is_finished():
        return

      vals = (interaction.data or {}).get("values") or []
      self.group_index = int(vals[0])
      self.page_index = 0
      self.selected_crystal_type_id = None
      await self._render(interaction)

  async def _on_select_crystal(self, interaction: discord.Interaction):
    async with self._interaction_lock:
      if self.is_finished():
        return

      await self._ack_interaction(interaction)

      vals = (interaction.data or {}).get("values") or []
      val = vals[0] if vals else None

      if not val or val == "none":
        self.selected_crystal_type_id = None
        await self._render(interaction)
        return

      self.selected_crystal_type_id = int(val)
      if not self.preview_badge:
        await self._render(interaction)
        return

      ok = await self._prepare_attach_state(interaction, self.selected_crystal_type_id)
      if not ok:
        self.selected_crystal_type_id = None
        await self._render(interaction)
        return

      self.state = "ATTACH_CONFIRM"
      await self._render(interaction)


  async def _on_prev(self, interaction: discord.Interaction):
    async with self._interaction_lock:
      if self.is_finished():
        return

      self.page_index -= 1
      if self.page_index < 0:
        self.page_index = self._page_total() - 1
      self.selected_crystal_type_id = None
      await self._render(interaction)

  async def _on_next(self, interaction: discord.Interaction):
    async with self._interaction_lock:
      if self.is_finished():
        return

      self.page_index += 1
      if self.page_index >= self._page_total():
        self.page_index = 0
      self.selected_crystal_type_id = None
      await self._render(interaction)

  async def _on_close(self, interaction: discord.Interaction):
    async with self._interaction_lock:
      if self.is_finished():
        return

      await self._ack_interaction(interaction)
      await self._delete_old_message(interaction, interaction.message or self.message)
      await self._delete_pending_message()
      self.stop()

  async def _on_back_to_manifest(self, interaction: discord.Interaction):
    async with self._interaction_lock:
      if self.is_finished():
        return

      self.state = "MANIFEST"
      self._attach_target_crystal_instance = None
      self._attach_preview_bytes = None
      self._attach_preview_filename = None
      await self._render(interaction)

  async def _on_confirm_attach(self, interaction: discord.Interaction):
    async with self._interaction_lock:
      if self.is_finished():
        return

      await self._ack_interaction(interaction)

      if not self.preview_badge or not self._attach_target_crystal_instance:
        self.state = "MANIFEST"
        await self._render(interaction)
        return

      crystal_instance = self._attach_target_crystal_instance
      badge_instance = self.preview_badge

      canceled_trades = await attune_crystal_to_badge(crystal_instance["crystal_instance_id"], badge_instance["badge_instance_id"], self.user_id)
      if canceled_trades is None:
        await interaction.followup.send(embed=discord.Embed(title="Inventory Changed", description="This crystal or badge is no longer available for that attunement. Reopen `/crystals manifest` for your current inventory.", color=discord.Color.orange()), ephemeral=True)
        await self._delete_old_message(interaction, interaction.message or self.message)
        self.stop()
        return

      if canceled_trades:
        interaction.client.dispatch("crystal_trades_unavailable", canceled_trades)

      user_data = await get_user(self.user_id)
      auto_harmonize_enabled = user_data.get("crystal_autoharmonize", False)

      extra = ""
      if auto_harmonize_enabled:
        badge_crystals = await db_get_attuned_crystals(badge_instance['badge_instance_id'])
        matching = next(
          (c for c in (badge_crystals or []) if c.get("crystal_instance_id") == crystal_instance.get("crystal_instance_id")),
          None
        )
        if matching:
          await db_set_harmonized_crystal(badge_instance['badge_instance_id'], matching['badge_crystal_id'])
          extra = "\n\n-# `Crystallization Auto-Harmonize` is enabled so it has now been activated as well!"

      self.state = "SUCCESS"
      self._attach_target_crystal_instance = None
      self._attach_preview_bytes = None
      self._attach_preview_filename = None

      self.clear_items()
      self.add_item(self._build_success_container(f"### Attuned successfully.{extra}"))

      await self._send_new_and_delete_old(interaction, [])
      self.stop()
