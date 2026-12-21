"""Private trade menu, partner selection and inbox."""
from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

import discord

from queries import crystal_trades as trades
from queries.trade_transactions import TradeConflict
from views.crystals import trade_review
from views.crystals.components import PRIMARY, button, destination, directions
from .common import INCOMING, OUTGOING

if TYPE_CHECKING:
  from views.crystals.hub import CrystalHubView


async def menu(view: CrystalHubView, interaction, notice):
  screen, panel = view.screen, view.panel
  outgoing = await destination(interaction, OUTGOING)
  incoming = await destination(interaction, INCOMING)
  view.heading("Crystal Trading", "trading", notice=notice)
  if not (outgoing or incoming):
    panel.add_notices(directions(OUTGOING, interaction))
    return
  panel.add_text("Choose `Offer` for your Crystals and `Request` for your partner's. "
                 "Leave one side empty for a gift. Review both sides before you send.")
  current = await trades.outgoing_id(view.user.id) if outgoing else None
  offers = await trades.incoming(view.user.id) if incoming else []
  controls = []
  if current:
    controls.append(button("Outgoing Trade", partial(open_trade, view, value=current), PRIMARY))
  elif outgoing:
    controls.append(view.link("Start a Trade", screen.child("partner"), PRIMARY))
  if offers:
    controls.append(view.link("Incoming Trades", screen.child("inbox")))
    panel.add_text(f"**Incoming offers** · {len(offers)}")
  if controls:
    panel.add_row(*controls)
  notes = []
  for allowed, exists, received in ((outgoing, current, False), (incoming, offers, True)):
    if not allowed:
      command = INCOMING if received else OUTGOING
      notes.append(directions(command))
    elif not exists:
      notes.append(await trades.last_unavailable(view.user.id, received=received))
  panel.add_notices(*notes)


async def partner(view: CrystalHubView, interaction, notice):
  if not await destination(interaction, OUTGOING):
    return await menu(view, interaction, notice)
  view.heading("Start a Trade", "partner", notice=notice)
  view.panel.add_text("Choose a crewmate to open a private draft. Nothing is posted until you select `Send Trade`.")
  partner = discord.ui.UserSelect(placeholder="Choose a Crewmate")
  partner.callback = partial(start_trade, view, partner=partner)
  view.panel.add_row(partner)


async def inbox(view: CrystalHubView, interaction, notice):
  if not await destination(interaction, INCOMING):
    return await menu(view, interaction, notice)
  view.heading("Incoming Trades", "inbox", notice=notice)
  offers = await trades.incoming(view.user.id)
  if offers:
    view.select("Choose a Crystal Offer", [discord.SelectOption(label=(o["name"] or "Crewmember")[:100],
                value=str(o["id"])) for o in offers], partial(open_trade, view))
  else:
    view.panel.add_notices(await trades.last_unavailable(view.user.id, received=True) or "No incoming offers.")


async def start_trade(view: CrystalHubView, interaction, *, partner):
  member = partner.values[0]
  await interaction.response.defer()
  if (not isinstance(member, discord.Member) or member.bot or member.id == view.user.id
      or str(member.id) != interaction.data["values"][0]):
    await view.move(interaction, view.screen, "Choose another crewmate. Bots can't receive offers.")
    return
  if not await destination(interaction, OUTGOING):
    await view.return_to(interaction, "hub")
    return
  try:
    trade_id = await trades.start_trade(view.user.id, member.id)
  except TradeConflict as exc:
    await view.return_to(interaction, "trading", notice=str(exc))
    return
  await open_trade(view, interaction, trade_id)


async def open_trade(view: CrystalHubView, interaction, value):
  if not interaction.response.is_done():
    await interaction.response.defer()
  command = INCOMING if view.screen.name == "inbox" else OUTGOING
  if not await destination(interaction, command):
    await view.return_to(interaction, "hub")
    return
  trade, rows = await trades.get_trade(int(value), view.user.id)
  if trade["status"] not in ("pending", "active"):
    await view.return_to(interaction, "trading", notice=trades.closed_reason(trade))
    return
  picks = {"inbox": view.screen} if view.screen.name == "inbox" else None
  await view.swap(interaction, await trade_review.build_review(view.user.id, trade, rows, picks=picks))
