from views.shared.notification_dms import send_notification
import asyncio
import logging
import json

import discord
from discord.ext import commands, tasks
from pymysql.err import OperationalError

from queries import away_missions, holodeck as db
from utils.database import AgimusDB
from common.channel_utils import get_channel_id
from views.holodeck.diagnostics import report_missed_dispatch
from views.holodeck.hub import DECK, Hub, Screen
from views.holodeck.missions import reminder_message, report_message
from views.holodeck.public import OpenHolodeck, persistent_controls
from views.holodeck.achievements import deliver


class Holodeck(commands.Cog):
  def __init__(self, bot):
    self.bot = bot
    self.launcher = None

  @discord.slash_command(name="holodeck", description="Collect Holos, run Programs, trade, and assemble your crew.")
  async def hub(self, ctx: discord.ApplicationContext):
    await ctx.defer(ephemeral=True)
    await self.open_hub(ctx.interaction)

  async def open_hub(self, interaction, key=None):
    screen = Screen()
    if key:
      screen = screen.child("detail", key=key)
    timer = asyncio.get_running_loop().call_later(
      8, logging.warning, "HoloLauncher still opening after 8s click=%s type=%s", interaction.id, interaction.type)
    try:
      view = await Hub(interaction, screen).build()
      await view.display(interaction)
    finally:
      timer.cancel()

  def register_launcher(self):
    # Public messages use store=False and share one persistent set of routes.
    if self.launcher is None or self.launcher.is_finished():
      self.launcher = persistent_controls()
    self.bot.add_view(self.launcher)

  @commands.Cog.listener()
  async def on_interaction(self, interaction):
    report_missed_dispatch(interaction)
    if interaction.type != discord.InteractionType.component or self.launcher is None:
      return
    custom_id = interaction.data.get("custom_id") or ""
    if not custom_id.startswith("agimus:holodeck:"):
      return
    # Pycord assigns interaction.view before scheduling a matched callback.
    if interaction.view is not None or interaction.response.is_done():
      return
    component_type = interaction.data.get("component_type")
    control = next((item for item in self.launcher.walk_children()
                    if isinstance(item, (discord.ui.Button, discord.ui.Select))
                    and item.custom_id == custom_id and item.type.value == component_type), None)
    if control is None:
      return
    logging.warning("HoloLauncher missed dispatch control=%s click=%s msg=%s finished=%s",
                    custom_id, interaction.id, interaction.message.id, self.launcher.is_finished())
    self.register_launcher()
    # Only the read-only launcher can be recovered directly. Never replay a mutation.
    if isinstance(control, OpenHolodeck):
      await interaction.response.defer(ephemeral=True, invisible=False)
      await self.open_hub(interaction)
    else:
      await interaction.response.send_message(
        "Holodeck controls restored. Please try that selection again.", ephemeral=True)

  @commands.Cog.listener()
  async def on_resumed(self):
    self.register_launcher()

  @commands.Cog.listener()
  async def on_ready(self):
    self.register_launcher()
    if not self.returns.is_running():
      self.returns.start()
    if not self.trade_cancellations.is_running():
      self.trade_cancellations.start()
    if not self.history.is_running():
      self.history.start()
    if not self.announcements.is_running():
      self.announcements.start()

  def cog_unload(self):
    self.returns.cancel()
    self.trade_cancellations.cancel()
    self.history.cancel()
    self.announcements.cancel()
    if self.launcher:
      self.launcher.stop()

  @tasks.loop(seconds=30)
  async def trade_cancellations(self):
    try:
      await db.sweep_trades()
      for event in await db.cancellation_notices():
        if await db.claim_cancellation(event["id"]):
          await self.notify_cancellation(event)
    except OperationalError as error:
      if error.args[0] not in (1205, 1213, 2002, 2003, 2006, 2013):
        raise
      logging.warning("Holo trade cancellations will retry after a database interruption: %s", error)

  async def notify_cancellation(self, event):
    owner = str(event["owner_id"])
    details = json.loads(event["details"])
    partner = details["partner"]
    outcome = "muted"
    if owner in await db.trade_notifications(owner, partner):
      noun = "Gift" if details["gift"] else "Trade"
      action = details.get("action")
      if action == "declined":
        description = f"<@{partner}> declined your {noun.lower()} offer."
      elif action == "cancelled":
        description = f"<@{partner}> cancelled the {noun.lower()} offer they sent you."
      else:
        description = (f"Your {noun.lower()} with <@{partner}> was automatically cancelled.\n\n"
                       f"## Reason\n{details['reason']}")
      status = "Declined" if action == "declined" else "Cancelled"
      card = discord.Embed(title=f"Holo {noun} {status}", color=0xFF9955, description=description)
      card.set_footer(text="No Holos were transferred.")
      try:
        user = self.bot.get_user(int(owner)) or await self.bot.fetch_user(int(owner))
        await send_notification(user, "trade_dms", embed=card)
        outcome = "sent"
      except (discord.Forbidden, discord.NotFound):
        outcome = "unreachable"
      except discord.HTTPException:
        logging.exception("Holo cancellation DM failed for %s. Delivery will be retried.", owner)
        return
    await db.finish_cancellation(event["id"], details["trade"], outcome)

  @tasks.loop(hours=24)
  async def history(self):
    """Resume unfinished historical scans after a restart."""
    for owner in await db.history_owners():
      await db.backfill_achievements(owner)
      await asyncio.sleep(0.25)

  @tasks.loop(seconds=15)
  async def announcements(self):
    async with AgimusDB(dictionary=True) as cursor:
      try:
        await deliver(cursor, self.bot)
      except discord.HTTPException:
        logging.exception("Holodeck achievement delivery failed. The batch remains queued.")

  @tasks.loop(seconds=30)
  async def returns(self):
    try:
      await self.process_returns()
    except OperationalError as error:
      if error.args[0] not in (1205, 1213, 2002, 2003, 2006, 2013):
        raise
      logging.warning("Away Missions will retry after a database interruption: %s", error)

  async def process_returns(self):
    for owner in await away_missions.due():
      try:
        await away_missions.settle(owner)
      except Exception:
        # Isolate one failed transaction so other teams can still return.
        logging.exception("Away Mission settlement failed for %s. The mission remains pending.", owner)

    await away_missions.expire_checkpoints()
    for _ in range(20):
      reminder = await away_missions.claim_reminder()
      if not reminder:
        break
      if not reminder["enabled"]:
        continue
      owner = int(reminder["owner_id"])
      try:
        user = self.bot.get_user(owner) or await self.bot.fetch_user(owner)
        await send_notification(user, "checkpoint_dms", **reminder_message(reminder))
      except (discord.Forbidden, discord.NotFound):
        logging.info("Checkpoint DMs unavailable for %s.", owner)
      except discord.HTTPException:
        logging.exception("Checkpoint reminder failed for %s. Retrying within the window.", owner)
        continue
      await away_missions.finish_reminder(reminder["id"])

    for _ in range(20):
      notice = await away_missions.claim_notice()
      if not notice:
        break
      owner = int(notice["owner_id"])
      row = await away_missions.read(owner, notice["id"])
      result = row["result"]
      announcement = result.get("announcement")
      if not announcement:
        channel = self.bot.get_channel(get_channel_id(DECK))
        if channel is None:
          logging.error("Cannot deliver Away Mission reports to #%s. Check channel configuration.", DECK)
          break
        try:
          message = await channel.send(**await report_message(row))
        except discord.HTTPException:
          logging.exception("Away Mission announcement failed for %s. Delivery will be retried.", owner)
          continue
        await away_missions.save_announcement(notice["id"], message)
        announcement = message.jump_url
      if notice["enabled"] and result.get("dm_requested", True):
        try:
          user = self.bot.get_user(owner) or await self.bot.fetch_user(owner)
          await send_notification(user, "mission_dms", **await report_message(row, announcement=announcement))
        except (discord.Forbidden, discord.NotFound):
          # Closed DMs and deleted accounts are terminal delivery outcomes.
          pass
        except discord.HTTPException:
          logging.exception("Away Mission DM failed for %s. Delivery will be retried.", owner)
          continue
      await away_missions.finish_notice(notice["id"])
