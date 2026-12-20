# cogs/crystals.py
from __future__ import annotations

from collections import Counter

import discord
from colorama import Style
from discord.ext import commands, tasks
from pymysql.err import OperationalError

from common.logs import logger
from queries import crystal_auto_attach as auto
from queries.trade_transactions import TradeConflict
from views.crystals import rules as auto_views
from views.crystals import trade_review
from views.crystals.hub import CrystalHubView, Screen
from services.crystals.replication import replicate_crystals
from rendering.crystals.replicator import generate_crystal_replicator_confirmation_frames
from rendering.rematerialization import get_bulk_replication_animation
from views.crystals.replication_results import single_replication_result, bulk_replication_results
from views.crystals.components import persistent_launcher
from views.crystals.replication_results import replication_progress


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
      self.hub_launcher = persistent_launcher()
      self.bot.add_view(self.hub_launcher)
    if self.public_offer_view is None:
      self.public_offer_view = trade_review.PublicOfferReview()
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
        uid = int(notice["user_discord_id"])
        try:
          target = self.bot.get_user(uid) or await self.bot.fetch_user(uid)
          await target.send(view=auto_views.waiting_notice(notice))
        except (discord.Forbidden, discord.NotFound):
          logger.info("Auto Attach waiting DM unavailable for %s", uid)
        except discord.HTTPException:
          logger.exception("Auto Attach waiting DM will retry for %s", uid)
          continue
      await auto.finish_notice(notice["notice_id"])

  @commands.Cog.listener()
  async def on_crystal_trades_unavailable(self, canceled_trades):
    await trade_review.notify_unavailable(self.bot, canceled_trades)

  # __________              .__  .__               __
  # \______   \ ____ ______ |  | |__| ____ _____ _/  |_  ____
  #  |       _// __ \\____ \|  | |  |/ ___\\__  \\   __\/ __ \
  #  |    |   \  ___/|  |_> >  |_|  \  \___ / __ \|  | \  ___/
  #  |____|_  /\___  >   __/|____/__|\___  >____  /__|  \___  >
  #         \/     \/|__|                \/     \/          \/
  async def replicate(self, interaction, gelrak_v, quantity):
    user = interaction.user
    user_id = user.id
    # Show in-progress animation on the ephemeral message and clear controls
    progress = replication_progress(self.REPLICATION_ENGAGE_VERBIAGES)
    await interaction.edit_original_response(view=progress, attachments=[])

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
      replicator_confirmation_filename = None
      try:
        discord_file, replicator_confirmation_filename = await generate_crystal_replicator_confirmation_frames(crystal)
      except Exception:
        logger.exception("Crystal Replicator animation generation failed")
      payload = single_replication_result(crystal, user.mention, discord_file, replicator_confirmation_filename)

    else:
      animation = None
      try:
        animation = await get_bulk_replication_animation(crystals)
      except Exception:
        logger.exception("Bulk Crystal Replicator animation generation failed")
      public_view, files = bulk_replication_results(crystals, user.mention, animation)
      payload = dict(view=public_view, files=files)

    counts = Counter(c["crystal_name"] for c in crystals)
    summary = " · ".join(f"{name} ×{number}" for name, number in counts.items())
    try:
      announcement = await gelrak_v.send(**payload)
      link = ""
      if interaction.channel_id != gelrak_v.id:
        link = f"View the replication results at [#{gelrak_v.name}]({announcement.jump_url})."
    except discord.HTTPException:
      logger.exception("Discord rejected the replication announcement")
      link = "The Crystals were replicated, but AGIMUS couldn't post the result."
    placed = [c["auto_attach"] for c in crystals if c.get("auto_attach")]
    receipt = ""
    if placed:
      receipt = f"Auto Attach placed **{len(placed)}** newly replicated Crystal{'s' if len(placed) != 1 else ''}."
      waiting = sorted({name for name, full in placed if full})
      if waiting:
        receipt += " Waiting for more Badges in **" + ", ".join(waiting) + "**."
    return "\n\n".join(filter(None, (summary, receipt, link)))
