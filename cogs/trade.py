from views.shared.notification_dms import add_controls, notification_panel, send_notification
import random
import traceback
from pathlib import Path

from views.badges.hub import send_badge_confirmation
from views.badges.public import OpenBadgeHub
import discord
from discord.ext import commands

from common.db import get_user
from common.logs import logger
from queries.badge_instances import (
  db_get_user_badge_instances,
)
from queries.crystal_instances import db_get_attuned_crystals
from queries.echelon_xp import db_get_echelon_progress
from queries.trade_transactions import TradeConflict, trade_transaction
from queries.wishlist_trades import MAX_BADGES_PER_SIDE, MAX_INCOMING_BADGE_TRADES
from queries.trade import (
  db_activate_trade,
  db_cancel_trade,
  db_decline_trade,
  db_get_active_requestee_trades,
  db_get_active_requestor_trade,
  db_get_active_trade_between_requestor_and_requestee,
  db_get_related_badge_instance_trades,
  db_get_trade_offered_badge_instances,
  db_get_trade_requested_badge_instances,
  db_perform_badge_transfer,
)
from services.badges.trading import get_offered_and_requested_badge_names
from views.badges.trading import TradeChannelView, TradeDraftView
from views.badges.hub import (
  destination_for,
  fresh_private_message,
)
from services.badges.prestige import PRESTIGE_TIERS
from views.badges.trade_review import (
  _trade_color_ok,
  _trade_color_error,
  TradeStatusView,
  TradeIncomingSelectView,
)
from views.badges.trade_public import public_summary


# cogs.trade

with open("./data/rules_of_acquisition.txt", "r") as f:
  rules_of_acquisition = [line.strip() for line in f if line.strip()]


def public_trade_card(embed, image):
  """Render the public offer or receipt with the persistent hub control."""
  panel = notification_panel(None, embed)
  add_controls(panel, [OpenBadgeHub()])
  payload = {
    "view": discord.ui.DesignerView(panel, timeout=None, store=False),
    "allowed_mentions": discord.AllowedMentions.none()
  }
  if image is not None:
    payload["file"] = image
  return payload


async def trade_has_attuned_crystals(active_trade: dict) -> bool:
  """
  Returns True if any badge instance in the trade has 1+ attuned crystals.
  """
  if not active_trade:
    return False

  try:
    offered = await db_get_trade_offered_badge_instances(active_trade)
  except Exception:
    offered = []

  try:
    requested = await db_get_trade_requested_badge_instances(active_trade)
  except Exception:
    requested = []

  for b in (offered or []) + (requested or []):
    try:
      badge_instance_id = int(b.get("badge_instance_id") or 0)
    except Exception:
      badge_instance_id = 0

    if not badge_instance_id:
      continue

    try:
      crystals = await db_get_attuned_crystals(badge_instance_id, include_mixed=True)
    except Exception:
      crystals = []

    if crystals:
      return True

  return False


class Trade(commands.Cog):
  def __init__(self, bot):
    self.bot = bot
    self.pending_sends = set()
    self.max_trades = MAX_INCOMING_BADGE_TRADES
    self.max_badges_per_trade = MAX_BADGES_PER_SIDE


  async def launch_from_hub(self, interaction, action):
    await interaction.response.defer()
    destination = await destination_for(interaction, f"trade {action}", posting=True)
    if not destination:
      await fresh_private_message(interaction, embed=discord.Embed(title="Badge Trading is unavailable. Check access to #bahrats-bazaar."))
      return
    if action == "start":
      entry = TradeChannelView(self, interaction.user.id)
      entry.private_message = await fresh_private_message(interaction, view=entry, file=entry.banner)
      return
    if action == "propose":
      await TradeDraftView.open_pending(self, interaction)
    elif action == "incoming":
      await self.show_incoming(interaction)
    else:
      await self.show_outgoing(interaction)
    await interaction.delete_original_response()


  async def show_incoming(self, interaction):
    incoming_trades = await db_get_active_requestee_trades(interaction.user.id)

    if not incoming_trades:
      await send_badge_confirmation(interaction, "trading", discord.Embed(
          title="No Incoming Trade Requests",
          description="You have no incoming badge offers.",
          color=_trade_color_ok()
        ))
      return

    incoming_requestor_ids = [int(t["requestor_id"]) for t in incoming_trades]
    view = TradeIncomingSelectView(cog=self, requestor_ids=incoming_requestor_ids)
    await view.start(interaction)

  async def _send_pending_trade_interface(self, interaction: discord.Interaction, requestor_id: int):
    requestee_id = interaction.user.id
    active_trade = await db_get_active_trade_between_requestor_and_requestee(requestor_id, requestee_id)

    if not active_trade:
      embed = discord.Embed(
        title="Trade Not Found",
        description="There doesn't appear to be an active trade between you and this user.",
        color=_trade_color_error()
      )
      await send_badge_confirmation(interaction, "trading", embed)
      return

    view = TradeStatusView(cog=self, active_trade=active_trade, mode="incoming")
    await view.start(interaction)


  async def _is_trade_initialization_valid(self, interaction: discord.Interaction, requestee: discord.User):
    requestor_id = interaction.user.id
    requestee_id = requestee.id

    if requestor_id == requestee_id:
      await send_badge_confirmation(interaction, "trading", discord.Embed(
          title="Don't be silly!",
          description="You can't request a trade from yourself!",
          color=_trade_color_error()
        ))
      return False

    if requestee_id == self.bot.user.id:
      await send_badge_confirmation(interaction, "trading", discord.Embed(
          title="Nope",
          description="AGIMUS has no badges to trade!",
          color=_trade_color_error()
        ))
      return False

    requestee_details = await get_user(requestee_id)
    if not requestee_details or not requestee_details["xp_enabled"]:
      await send_badge_confirmation(interaction, "trading", discord.Embed(
          title="This user is not participating.",
          description=f"Sorry, **{requestee.display_name}** has opted out of the XP system and is not available for trading.",
          color=_trade_color_error()
        ))
      return False

    active_trade = await db_get_active_requestor_trade(requestor_id)
    if active_trade:
      active_trade_requestee = await self.bot.current_guild.fetch_member(active_trade["requestee_id"])
      await send_badge_confirmation(interaction, "trading", discord.Embed(
          title="You already have an active trade!",
          description=(
            f"You have an outgoing trade open with **{active_trade_requestee.display_name}**.\n\n"
            "Use `Badge Trading` → `Outgoing Trade` to check the status and cancel the current trade if desired.\n\n"
            "This must be resolved before you can open another request."
          ),
          color=_trade_color_error()
        ))
      return False

    requestee_trades = await db_get_active_requestee_trades(requestee_id)
    if len(requestee_trades) >= self.max_trades:
      await send_badge_confirmation(interaction, "trading", discord.Embed(
          title=f"{requestee.display_name} has too many pending trades!",
          description=(
            f"Sorry, the person you've requested a trade from already has the maximum number "
            f"of incoming trade requests pending ({self.max_trades})."
          ),
          color=_trade_color_error()
        ))
      return False

    return True


  async def show_outgoing(self, interaction):
    active_trade = await self.check_for_active_trade(interaction)
    if not active_trade:
      return

    mode = self._get_requestor_status_mode(active_trade)
    view = TradeStatusView(cog=self, active_trade=active_trade, mode=mode)
    await view.start(interaction)

  def _get_requestor_status_mode(self, active_trade: dict) -> str:
    if active_trade['status'] == 'active':
      return 'view_only'
    return 'outgoing'


  async def check_for_active_trade(self, interaction: discord.Interaction):
    active_trade = await db_get_active_requestor_trade(interaction.user.id)
    if not active_trade:
      await send_badge_confirmation(interaction, "trading", discord.Embed(
          title="You don't have a pending or active trade open!",
          description="You can start a new trade with `Badge Trading` → `Start a Trade`.",
          color=_trade_color_error()
        ))
    return active_trade

  async def _cancel_trade_callback(self, interaction, active_trade):
    try:
      await db_cancel_trade(active_trade)
      requestor = await self.bot.current_guild.fetch_member(active_trade["requestor_id"])
      requestee = await self.bot.current_guild.fetch_member(active_trade["requestee_id"])
      prestige_tier = PRESTIGE_TIERS[active_trade["prestige_level"]]

      embed = discord.Embed(
        title="Trade Canceled!",
        description=f"Your {prestige_tier} trade with **{requestee.display_name}** has been canceled.",
        color=discord.Color.dark_red()
      )

      if active_trade.get("status") == "active":
        embed.set_footer(text="Your active trade has been canceled.")

        user_settings = await get_user(requestee.id)
        if user_settings and user_settings.get("receive_notifications"):
          try:
            offered_badge_names, requested_badge_names = await get_offered_and_requested_badge_names(active_trade)

            notification = discord.Embed(
              title="Trade Canceled!",
              description=f"Heads up! **{requestor.display_name}** canceled their pending {prestige_tier} trade request with you.",
              color=_trade_color_ok()
            )
            notification.add_field(
              name=f"{prestige_tier} badges offered by {requestor.display_name}",
              value=offered_badge_names
            )
            notification.add_field(
              name=f"{prestige_tier} badges requested from {requestee.display_name}",
              value=requested_badge_names
            )
            notification.add_field(name="\u200b", inline=False, value="Note: You can use `/settings` to enable or disable these messages, or use the toggles below..")
            await send_notification(requestee, "badge_trade", embed=notification)
          except discord.Forbidden:
            pass

      await send_badge_confirmation(interaction, "trading", embed)

    except Exception:
      logger.info(traceback.format_exc())

  async def _send_trade_callback(self, interaction, active_trade):
    if str(interaction.user.id) != str(active_trade["requestor_id"]):
      raise TradeConflict("Only the sender can publish this offer.")
    channel = await destination_for(interaction, "trade send", posting=True)
    if not channel:
      await send_badge_confirmation(interaction, "trading", discord.Embed(
        title="Trade Unavailable", description="Cannot announce this trade in #bahrats-bazaar."))
      return
    first_message = None
    try:
      # Activation locks the draft and rejects an already-sent offer, including stale button clicks.
      await db_activate_trade(active_trade)
      active_trade["status"] = "active"
      home_id = None
      for step in range(3):
        if step == 0:
          embed, image = await self._generate_home_embed_and_image(active_trade)
          payload = public_trade_card(embed, image)
        else:
          side = "offered" if step == 1 else "requested"
          view, files = await public_summary(self.bot.current_guild, self.max_badges_per_trade, active_trade, mode=side)
          payload = {"view": view, "files": files}

        async with trade_transaction() as db:
          await db.execute("SELECT status, announcement_step, announcement_channel_id FROM badge_instance_trades WHERE id = %s FOR UPDATE", (active_trade["id"],))
          row = await db.fetchone()
          if not row or row["status"] != "active" or row["announcement_step"] != step:
            raise TradeConflict("The trade changed or another send is in progress. Reopen `Badge Trading` → `Outgoing Trade` for its current status.")
          if row["announcement_channel_id"] and row["announcement_channel_id"] != channel.id:
            raise TradeConflict("This trade is already being announced in another channel.")
          message = await channel.send(**payload, nonce=f"badge-{active_trade['id']}-{step}", enforce_nonce=True)
          if step == 0:
            home_id = message.id
            first_message = message
          await db.execute("""UPDATE badge_instance_trades SET announcement_step = %s,
            announcement_channel_id = %s, announcement_home_id = %s WHERE id = %s""",
            (step + 1, channel.id, home_id, active_trade["id"]))
    except TradeConflict as exc:
      await send_badge_confirmation(interaction, "trading", discord.Embed(title="Badge Trade", description=str(exc)))
      return
    except Exception:
      logger.exception("Badge trade announcement failed for trade %s", active_trade["id"])
      detail = "Use `Badge Trading` → `Outgoing Trade` to check the trade's status."
      if first_message:
        detail += f"\nYour offer was posted at {first_message.jump_url}"
      await send_badge_confirmation(interaction, "trading", discord.Embed(title="Trade announcement interrupted",
        description=detail, color=_trade_color_error()))
      return

    prestige_tier = PRESTIGE_TIERS[active_trade["prestige_level"]]
    jump_url = first_message.jump_url
    await send_badge_confirmation(interaction, "trading", discord.Embed(title="Trade Sent!",
      description=f"**Prestige Tier:** {prestige_tier}\nYour offer was posted at {jump_url}", color=_trade_color_ok()))
    requestor = interaction.user
    requestee = await self.bot.current_guild.fetch_member(int(active_trade["requestee_id"]))
    user = await get_user(requestee.id)
    if user and user.get("receive_notifications"):
      try:
        offered_badge_names, requested_badge_names = await get_offered_and_requested_badge_names(active_trade)

        description = (
          f"Hey there - **{requestor.display_name}** has offered you a {prestige_tier} trade on The USS Hood.\n\n"
          "Use `Badge Trading` → `Incoming Trades` to review and either accept or decline.\n\n"
          f"You can jump to their offer here: {jump_url}"
        )

        requestee_embed = discord.Embed(
          title="Trade Offered",
          description=description,
          color=_trade_color_ok()
        )
        requestee_embed.add_field(
          name=f"{prestige_tier} badges offered by {requestor.display_name}",
          value=offered_badge_names
        )
        requestee_embed.add_field(
          name=f"{prestige_tier} badges requested from {requestee.display_name}",
          value=requested_badge_names
        )
        requestee_embed.add_field(name="\u200b", inline=False, value="Note: You can use `/settings` to enable or disable these messages, or use the toggles below..")
        await send_notification(requestee, "badge_trade", embed=requestee_embed)
      except discord.Forbidden:
        pass


  async def _accept_trade_callback(self, interaction, active_trade):
    channel = await destination_for(interaction, "trade incoming", posting=True)
    if not channel:
      await send_badge_confirmation(interaction, "trading", discord.Embed(
        title="Trade Unavailable", description="Cannot announce this trade in #bahrats-bazaar."))
      return
    await self._cancel_invalid_related_trades(active_trade)

    requestor = await self.bot.current_guild.fetch_member(active_trade["requestor_id"])
    requestee = await self.bot.current_guild.fetch_member(active_trade["requestee_id"])
    prestige_tier = PRESTIGE_TIERS[active_trade["prestige_level"]]

    offered_instances = await db_get_trade_offered_badge_instances(active_trade)
    requested_instances = await db_get_trade_requested_badge_instances(active_trade)

    requestor_echelon_progress = await db_get_echelon_progress(active_trade["requestor_id"])
    requestee_echelon_progress = await db_get_echelon_progress(active_trade["requestee_id"])

    active_trade_prestige = active_trade["prestige_level"]

    if requestor_echelon_progress["current_prestige_tier"] < active_trade_prestige:
      await db_cancel_trade(active_trade)
      await send_badge_confirmation(interaction, "trading", discord.Embed(
          title="Invalid Trade",
          description=f"{requestor.display_name} is not eligible to send {PRESTIGE_TIERS[active_trade_prestige]} badges.\n\nTrade Canceled.",
          color=_trade_color_error()
        ))
      return

    if requestee_echelon_progress["current_prestige_tier"] < active_trade_prestige:
      await db_cancel_trade(active_trade)
      await send_badge_confirmation(interaction, "trading", discord.Embed(
          title="Invalid Trade",
          description=f"{requestee.display_name} is not eligible to receive {PRESTIGE_TIERS[active_trade_prestige]} badges.\n\nTrade Canceled.",
          color=_trade_color_error()
        ))
      return

    if await self._requestor_already_has_badges(interaction, active_trade, requestor, requestee):
      return
    if await self._requestee_already_has_badges(interaction, active_trade, requestor, requestee):
      return
    if not await self._requestor_still_has_badges(interaction, active_trade, requestor, requestee):
      return
    if not await self._requestee_still_has_badges(interaction, active_trade, requestor, requestee):
      return

    try:
      await db_perform_badge_transfer(active_trade)
    except TradeConflict as error:
      await send_badge_confirmation(interaction, "trading", discord.Embed(
        title="Trade Unavailable", description=str(error), color=_trade_color_error()
      ))
      return

    offered_names = "\n".join([f"* {b['badge_name']}" for b in offered_instances]) or "None"
    requested_names = "\n".join([f"* {b['badge_name']}" for b in requested_instances]) or "None"

    success_embed = discord.Embed(
      title="Successful Trade!",
      description=(
        f"**{requestor.display_name}** and **{requestee.display_name}** completed a {prestige_tier} trade!\n\n"
        f"{prestige_tier} badges transferred successfully!"
      ),
      color=_trade_color_ok()
    )
    success_embed.add_field(name=f"{requestor.display_name} received", value=requested_names)
    success_embed.add_field(name=f"{requestee.display_name} received", value=offered_names)
    success_embed.set_footer(
      text=f"Ferengi Rule of Acquisition {random.choice(rules_of_acquisition)}",
      icon_url="https://i.imgur.com/GTN4gQG.jpg"
    )

    success_image = discord.File(fp="./images/trades/assets/trade_successful.jpg", filename="trade_successful.jpg")
    success_embed.set_image(url="attachment://trade_successful.jpg")

    message = await channel.send(**public_trade_card(success_embed, success_image))
    await send_badge_confirmation(interaction, "trading", discord.Embed(title="Trade Complete",
      description=f"Your trade receipt was posted at {message.jump_url}", color=_trade_color_ok()))

    requestor_user = await get_user(requestor.id)
    if requestor_user and requestor_user.get("receive_notifications"):
      try:
        dm_embed = success_embed.copy()
        # Reattach the receipt art if the public gallery has no returned attachment.
        image_url = next((a.url for a in message.attachments if a.filename == "trade_successful.jpg"), None)
        dm_files = {}
        if image_url:
          dm_embed.set_image(url=image_url)
        else:
          dm_files["file"] = discord.File("./images/trades/assets/trade_successful.jpg")
        dm_embed.add_field(name="View Confirmation", value=message.jump_url, inline=False)
        dm_embed.add_field(name="\u200b", inline=False, value="Note: You can use `/settings` to enable or disable these messages, or use the toggles below..")
        await send_notification(requestor, "badge_trade", embed=dm_embed, **dm_files)
      except discord.Forbidden:
        pass

  async def _decline_trade_callback(self, interaction, active_trade):
    requestor = await self.bot.current_guild.fetch_member(active_trade["requestor_id"])
    requestee = await self.bot.current_guild.fetch_member(active_trade["requestee_id"])
    prestige_tier = PRESTIGE_TIERS[active_trade["prestige_level"]]

    await db_decline_trade(active_trade)

    await send_badge_confirmation(interaction, "trading", discord.Embed(
        title="Trade Declined",
        description=f"You declined the proposed {prestige_tier} trade with **{requestor.display_name}**.",
        color=_trade_color_ok()
      ))

    offered_badge_names, requested_badge_names = await get_offered_and_requested_badge_names(active_trade)

    user = await get_user(requestor.id)
    if user and user.get("receive_notifications"):
      try:
        embed = discord.Embed(
          title="Trade Declined",
          description=f"Your {prestige_tier} offer to **{requestee.display_name}** was declined.",
          color=_trade_color_ok()
        )
        embed.add_field(name=f"Offered by {requestor.display_name}", value=offered_badge_names)
        embed.add_field(name=f"Requested from {requestee.display_name}", value=requested_badge_names)
        embed.set_footer(text="Thank you and have a nice day!")
        await send_notification(requestor, "badge_trade", embed=embed)
      except discord.Forbidden:
        pass

  async def _cancel_invalid_related_trades(self, active_trade):
    related_trades = await db_get_related_badge_instance_trades(active_trade)
    trades_to_cancel = [t for t in related_trades if t["id"] != active_trade["id"]]

    for trade in trades_to_cancel:
      await db_cancel_trade(trade)

      requestor = await self.bot.current_guild.fetch_member(trade["requestor_id"])
      requestee = await self.bot.current_guild.fetch_member(trade["requestee_id"])
      prestige_tier = PRESTIGE_TIERS[trade["prestige_level"]]

      offered_badge_names, requested_badge_names = await get_offered_and_requested_badge_names(trade)

      requestee_user = await get_user(requestee.id)
      if trade.get("status") == "active" and requestee_user and requestee_user.get("receive_notifications"):
        try:
          embed = discord.Embed(
            title="Trade Canceled",
            description=(
              f"Your {prestige_tier} trade with **{requestor.display_name}** was canceled "
              "because one or more badges were traded to someone else."
            ),
            color=_trade_color_ok()
          )
          embed.add_field(name=f"Offered by {requestor.display_name}", value=offered_badge_names)
          embed.add_field(name=f"Requested from {requestee.display_name}", value=requested_badge_names)
          embed.add_field(name="\u200b", inline=False, value="Note: You can use `/settings` to enable or disable these messages, or use the toggles below..")
          await send_notification(requestee, "badge_trade", embed=embed)
        except discord.Forbidden:
          pass

      requestor_user = await get_user(requestor.id)
      if requestor_user and requestor_user.get("receive_notifications"):
        try:
          embed = discord.Embed(
            title="Trade Canceled",
            description=(
              f"Your {prestige_tier} trade with **{requestee.display_name}** was canceled "
              "because one or more badges were traded to someone else."
            ),
            color=_trade_color_ok()
          )
          embed.add_field(name=f"Offered by {requestor.display_name}", value=offered_badge_names)
          embed.add_field(name=f"Requested from {requestee.display_name}", value=requested_badge_names)
          embed.add_field(name="\u200b", inline=False, value="Note: You can use `/settings` to enable or disable these messages, or use the toggles below..")
          await send_notification(requestor, "badge_trade", embed=embed)
        except discord.Forbidden:
          pass

  async def _dm_trade_canceled(self, *, requestor, requestee, active_trade, reason: str):
    user = await get_user(requestor.id)
    if not user or not user.get("receive_notifications"):
      return
    try:
      prestige_tier = PRESTIGE_TIERS[active_trade["prestige_level"]]
      offered_badge_names, requested_badge_names = await get_offered_and_requested_badge_names(active_trade)

      embed = discord.Embed(
        title="Trade Canceled",
        description=(
          f"Just a heads up - your {prestige_tier} trade with **{requestee.display_name}** "
          f"was canceled because {reason}."
        ),
        color=_trade_color_ok()
      )
      embed.add_field(name=f"{prestige_tier} badges offered by {requestor.display_name}", value=offered_badge_names)
      embed.add_field(name=f"{prestige_tier} badges requested from {requestee.display_name}", value=requested_badge_names)
      embed.add_field(name="\u200b", inline=False, value="Note: You can use `/settings` to enable or disable these messages, or use the toggles below..")
      await send_notification(requestor, "badge_trade", embed=embed)
    except discord.Forbidden:
      pass

  async def _requestor_already_has_badges(self, interaction, active_trade, requestor, requestee):
    requestor_instances = await db_get_user_badge_instances(active_trade["requestor_id"], prestige=active_trade["prestige_level"])
    requestor_filenames = {b["badge_filename"] for b in requestor_instances}

    requested_instances = await db_get_trade_requested_badge_instances(active_trade)
    requested_filenames = {b["badge_filename"] for b in requested_instances}

    overlap = requestor_filenames & requested_filenames

    if overlap:
      prestige_tier = PRESTIGE_TIERS[active_trade["prestige_level"]]
      await db_cancel_trade(active_trade)
      await send_badge_confirmation(interaction, "trading", discord.Embed(
          title="Invalid Trade",
          description=f"**Prestige Tier:** {prestige_tier}\n**{requestor.display_name}** already owns one or more badges they requested from you.\n\nThe trade has been canceled.",
          color=_trade_color_error()
        ))
      await self._dm_trade_canceled(
        requestor=requestor,
        requestee=requestee,
        active_trade=active_trade,
        reason="you already own one or more of the badges requested"
      )
      return True

    return False

  async def _requestee_already_has_badges(self, interaction, active_trade, requestor, requestee):
    requestee_instances = await db_get_user_badge_instances(active_trade["requestee_id"], prestige=active_trade["prestige_level"])
    requestee_filenames = {b["badge_filename"] for b in requestee_instances}

    offered_instances = await db_get_trade_offered_badge_instances(active_trade)
    offered_filenames = {b["badge_filename"] for b in offered_instances}

    overlap = requestee_filenames & offered_filenames

    if overlap:
      prestige_tier = PRESTIGE_TIERS[active_trade["prestige_level"]]
      await db_cancel_trade(active_trade)
      await send_badge_confirmation(interaction, "trading", discord.Embed(
          title="Invalid Trade",
          description=f"**Prestige Tier:** {prestige_tier}\nYou already received some of the badges that were offered while this trade was pending.\n\nThe trade has been canceled.",
          color=_trade_color_error()
        ))
      await self._dm_trade_canceled(
        requestor=requestor,
        requestee=requestee,
        active_trade=active_trade,
        reason=f"{requestee.display_name} already owns one or more of the badges offered"
      )
      return True

    return False

  async def _requestor_still_has_badges(self, interaction, active_trade, requestor, requestee):
    user_instances = await db_get_user_badge_instances(requestor.id, prestige=active_trade["prestige_level"])
    current_ids = {b["badge_instance_id"] for b in user_instances}

    offered_instances = await db_get_trade_offered_badge_instances(active_trade)
    offered_ids = {b["badge_instance_id"] for b in offered_instances}

    if not offered_ids.issubset(current_ids):
      prestige_tier = PRESTIGE_TIERS[active_trade["prestige_level"]]
      await db_cancel_trade(active_trade)
      await send_badge_confirmation(interaction, "trading", discord.Embed(
          title="Invalid Trade",
          description=f"**Prestige Tier:** {prestige_tier}\n**{requestor.display_name}** no longer owns one or more badges they offered.\n\nThe trade has been canceled.",
          color=_trade_color_error()
        ))
      await self._dm_trade_canceled(
        requestor=requestor,
        requestee=requestee,
        active_trade=active_trade,
        reason="you no longer have one or more of the badges you offered"
      )
      return False

    return True

  async def _requestee_still_has_badges(self, interaction, active_trade, requestor, requestee):
    user_instances = await db_get_user_badge_instances(requestee.id, prestige=active_trade["prestige_level"])
    current_ids = {b["badge_instance_id"] for b in user_instances}

    requested_instances = await db_get_trade_requested_badge_instances(active_trade)
    requested_ids = {b["badge_instance_id"] for b in requested_instances}

    if not requested_ids.issubset(current_ids):
      prestige_tier = PRESTIGE_TIERS[active_trade["prestige_level"]]
      await db_cancel_trade(active_trade)
      await send_badge_confirmation(interaction, "trading", discord.Embed(
          title="Invalid Trade",
          description=f"**Prestige Tier:** {prestige_tier}\nYou no longer have some of the badges they requested.\n\nThe trade has been canceled.",
          color=_trade_color_error()
        ))
      await self._dm_trade_canceled(
        requestor=requestor,
        requestee=requestee,
        active_trade=active_trade,
        reason=f"{requestee.display_name} no longer has one or more of the badges requested"
      )
      return False

    return True

  async def _generate_home_embed_and_image(self, active_trade):
    requestor = await self.bot.current_guild.fetch_member(active_trade["requestor_id"])
    requestee = await self.bot.current_guild.fetch_member(active_trade["requestee_id"])
    prestige_tier = PRESTIGE_TIERS[active_trade["prestige_level"]]

    offered_badge_names, requested_badge_names = await get_offered_and_requested_badge_names(active_trade)

    if active_trade.get("status") == "active":
      title = "Trade Offered!"
      description = (
        "Get that, get that, gold pressed latinum!\n\n"
        f"**{requestor.display_name}** has offered a {prestige_tier} trade to **{requestee.display_name}**!"
      )
      image_filename = "trade_offer.png"
    else:
      title = "Trade Pending..."
      description = (
        f"Ready to send?\n\nThis is your pending {prestige_tier} trade with **{requestee.display_name}**.\n\n"
        "Press **Send** if it looks good to go!"
      )
      image_filename = "trade_pending.png"

    if await trade_has_attuned_crystals(active_trade):
      description += "\n\n⚠️ One or more badges in this trade have Crystals attached to them."

    home_embed = discord.Embed(
      title=title,
      description=description,
      color=_trade_color_ok()
    )
    home_embed.add_field(
      name=f"{prestige_tier} badges offered by {requestor.display_name}",
      value=offered_badge_names
    )
    home_embed.add_field(
      name=f"{prestige_tier} badges requested from {requestee.display_name}",
      value=requested_badge_names
    )
    home_embed.set_footer(
      text=f"Ferengi Rule of Acquisition {random.choice(rules_of_acquisition)}",
      icon_url="https://i.imgur.com/GTN4gQG.jpg"
    )

    art = Path("./images/trades/assets") / image_filename
    home_image = None
    if art.is_file():
      home_image = discord.File(art, filename=image_filename)
      home_embed.set_image(url=f"attachment://{image_filename}")

    return home_embed, home_image
