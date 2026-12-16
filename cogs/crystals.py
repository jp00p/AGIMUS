# cogs/crystals.py
from __future__ import annotations

import random
from collections import Counter
from io import BytesIO
from pathlib import Path

import discord
from colorama import Style
from discord.ext import commands, tasks
from pymysql.err import OperationalError

from common.emoji_utils import get_emoji
from common.logs import logger
from queries import crystal_auto_attach as auto
from queries.trade_transactions import TradeConflict
from utils import crystal_auto_attach_views as auto_views
from utils import crystal_trade_views
from utils.component_layout import BadgeContainer
from utils.crystal_hub_views import CrystalHubView, Screen
from utils.crystal_instances import replicate_crystals
from utils.crystal_ui import OpenCrystalHub
from utils.image_utils import generate_crystal_replicator_confirmation_frames, get_bulk_replication_animation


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
    "Sparkly! Ordered that Crystal medium-rare it seems!",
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
  footer = '-# Open `/crystals` → **Crystal Lab** → **Crystal First** to attach or harmonize your Crystals.'
  if placed:
    transaction_text += f"\n-# Auto Attach placed {placed} of these Crystals on your badges."
  if placed or len(grouped) == 9:
    footer = ""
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
  # Keep nine thumbnail sections, the animation and the launcher within 40 components.
  container.add_text(f"> **{success}**\n## REPLICATED")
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
  if footer:
    container.add_notices(footer)
  container.add_row(OpenCrystalHub())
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
    self.hub_launcher = None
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

  # _________                                           .___
  # \_   ___ \  ____   _____   _____ _____    ____    __| _/______
  # /    \  \/ /  _ \ /     \ /     \\__  \  /    \  / __ |/  ___/
  # \     \___(  <_> )  Y Y  \  Y Y  \/ __ \|   |  \/ /_/ |\___ \
  #  \______  /\____/|__|_|  /__|_|  (____  /___|  /\____ /____  >
  #         \/             \/      \/     \/     \/      \/    \/
  @discord.slash_command(name="crystals", description="Manage, replicate, and trade Crystals from your private Crystals Hub.")
  async def hub(self, ctx: discord.ApplicationContext):
    await ctx.defer(ephemeral=True)
    await self.open_hub(ctx.interaction)

  async def open_hub(self, interaction, section="hub", prestige=None, notice=""):
    view = await CrystalHubView.build(interaction, Screen(section, prestige), notice)
    await view.display(interaction)

  @commands.Cog.listener()
  async def on_ready(self):
    if self.hub_launcher is None:
      self.hub_launcher = discord.ui.DesignerView(discord.ui.ActionRow(OpenCrystalHub()), timeout=None)
      self.bot.add_view(self.hub_launcher)
    if self.public_offer_view is None:
      self.public_offer_view = crystal_trade_views.PublicOfferReview()
      self.bot.add_view(self.public_offer_view)

    if not self.auto_attach_worker.is_running():
      self.auto_attach_worker.start()

  def cog_unload(self):
    self.auto_attach_worker.cancel()
    for view in (self.hub_launcher, self.public_offer_view):
      if view is not None:
        view.stop()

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
                      "\n-# Manage this rule with `/crystals` → **Auto Attach** → **My Rules**.", color=discord.Color.teal())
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

  @commands.Cog.listener()
  async def on_crystal_trades_unavailable(self, canceled_trades):
    await crystal_trade_views.notify_unavailable(self.bot, canceled_trades)

  # __________              .__  .__               __
  # \______   \ ____ ______ |  | |__| ____ _____ _/  |_  ____
  #  |       _// __ \\____ \|  | |  |/ ___\\__  \\   __\/ __ \
  #  |    |   \  ___/|  |_> >  |_|  \  \___ / __ \|  | \  ___/
  #  |____|_  /\___  >   __/|____/__|\___  >____  /__|  \___  >
  #         \/     \/|__|                \/     \/          \/
  def single_messages(self):
    return {
      'common': [
        "Another day, another Crystal for {user}.",
        "One more for {user}.",
        "That's a decent one {user}.",
        "A decent *Crystal* for {user}, but an incredible *member* of The Hood!",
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
        "Whoa!!! Legen-dairy! Is this some kind of milk-based Crystal {user}!?",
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

  async def replicate(self, interaction, gelrak_v, quantity):
    user = interaction.user
    user_id = user.id
    # Show in-progress animation on the ephemeral message and clear controls
    lcars_slider_gifs = [
      "https://i.imgur.com/jQBRK9N.gif",
      "https://i.imgur.com/sVaOYLs.gif",
      "https://i.imgur.com/IaC8ovb.gif"
    ]
    progress = BadgeContainer(color=discord.Color.teal().value)
    progress.add_text(f"## Crystal Replication in Progress!\n{random.choice(self.REPLICATION_ENGAGE_VERBIAGES)}…")
    progress.add_separator()
    progress.add_gallery(discord.MediaGalleryItem(url=random.choice(lcars_slider_gifs)))
    await interaction.edit_original_response(view=discord.ui.DesignerView(progress, timeout=None, store=False), attachments=[])

    role_ids = frozenset(role.id for role in interaction.user.roles) if isinstance(interaction.user, discord.Member) else frozenset()
    crystals = await replicate_crystals(user_id, quantity, role_ids=role_ids)
    if crystals is None:
      return None

    for crystal in crystals:
      logger.info(f"{user.display_name} received the {Style.BRIGHT}{crystal['crystal_name']}{Style.RESET_ALL} Crystal from the {Style.BRIGHT}Crystal Replicator{Style.RESET_ALL}!")

    if quantity == 1:
      crystal = crystals[0]
      # Build and post the public completion message in #gelrak-v
      discord_file = None
      try:
        discord_file, replicator_confirmation_filename = await generate_crystal_replicator_confirmation_frames(crystal)
      except Exception:
        logger.exception("Crystal Replicator animation generation failed")
      success_message = random.choice(self.single_messages()[crystal['rarity_name'].lower()]).format(user=user.mention)

      panel = BadgeContainer(color=discord.Color.teal().value)
      panel.add_text("# CRYSTAL MATERIALIZATION COMPLETE")
      panel.add_separator()
      panel.add_text("A fresh Crystal Pattern Buffer shunts into the replicator, the familiar hum fills the air, and the result is...\n\n"
                     f"> **{crystal['crystal_name']}**!\n\n{success_message}")
      panel.add_text(f"**Rank**\n> {crystal['emoji']} {crystal['rarity_name']}\n"
                     f"**Description**\n> {crystal['description']}")
      if discord_file is not None:
        panel.add_gallery(discord.MediaGalleryItem(
          url=f"attachment://{replicator_confirmation_filename}", description="Crystal Materialization"))
      if crystal.get("auto_attach"):
        panel.add_notices("-# Auto Attach placed this Crystal on a badge.")
      else:
        panel.add_notices("-# Open `/crystals` → **Crystal Lab** → **Crystal First** to attach or harmonize your Crystal.")
      panel.add_row(OpenCrystalHub())
      payload = dict(view=discord.ui.DesignerView(panel, timeout=None, store=False),
                     files=[discord_file] if discord_file else [], allowed_mentions=discord.AllowedMentions.none())

    else:
      animation = None
      try:
        animation = await get_bulk_replication_animation(crystals)
      except Exception:
        logger.exception("Bulk Crystal Replicator animation generation failed")
      public_view, files = _bulk_replication_results(crystals, user.mention, animation)
      payload = dict(view=public_view, files=files)

    counts = Counter(c["crystal_name"] for c in crystals)
    summary = " · ".join(f"{name} ×{number}" for name, number in counts.items())
    try:
      announcement = await gelrak_v.send(**payload)
      link = f"[View the replication]({announcement.jump_url}) in {gelrak_v.mention}."
    except discord.HTTPException:
      logger.exception("Discord rejected the replication announcement")
      link = "The Crystals were replicated, but AGIMUS couldn’t post the result."
    placed = [c["auto_attach"] for c in crystals if c.get("auto_attach")]
    receipt = ""
    if placed:
      receipt = f"Auto Attach placed **{len(placed)}** newly replicated Crystal{'s' if len(placed) != 1 else ''}."
      waiting = sorted({name for name, full in placed if full})
      if waiting:
        receipt += " Waiting for more badges in **" + ", ".join(waiting) + "**."
    return "\n".join(filter(None, (summary, receipt, link)))
