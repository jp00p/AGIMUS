"""Private Rematerializer screens inside the Crystals Hub."""
from collections import Counter
from dataclasses import replace
from functools import partial

import discord

from queries import rematerialization as exchanges
from queries.rematerialization import BUFFER_PAYOUTS, REQUIRED, buffer_label
from queries.trade_transactions import TradeConflict
from views.crystals.common import REMATERIALIZE
from views.crystals.components import PRIMARY, button, destination, directions, rarity_label
from views.crystals.rematerialization_results import crystal_detail, summary


async def render(view, interaction, notice):
  target = await destination(interaction, REMATERIALIZE)
  if not target:
    view.heading("Rematerializer", notice=directions(REMATERIALIZE, interaction))
    return

  session = await exchanges.active(view.actor)
  if not session:
    await choose_rarity(view, notice)
    return

  if not notice and not view.screen.step:
    notice = "Resumed your saved selection."
  items = session["items"]
  if any(not item["usable"] for item in items):
    view.heading("Inventory Changed")
    view.panel.add_notices("A selected Crystal is no longer available. Cancel this selection to start over.")
    view.panel.add_row(cancel_button(view, session))
    return

  full = len(items) == REQUIRED
  if full and view.screen.step != "edit":
    review(view, session, target, notice)
    return

  choices = await exchanges.choices(view.actor, session) if not full else []
  if view.screen.step == "quantity" and not full:
    choice = next((row for row in choices if row["crystal_type_id"] == view.screen.type_id), None)
    if choice and session["id"] == view.screen.instance:
      choose_quantity(view, session, choice, notice)
      return
    notice = "Your selection changed. Choose an available Crystal."
  choose_type(view, session, choices, notice)


async def choose_rarity(view, notice):
  view.heading("Rematerializer", notice=notice)
  panel = view.panel
  panel.add_separator()
  panel.add_gallery(discord.MediaGalleryItem(url="https://i.imgur.com/jcuSkeT.gif", description="Crystal Rematerialization"))
  panel.add_notices(f"Choose **{REQUIRED} unattuned Crystals** of one rarity. Mix Crystal types, then choose **Pattern Buffers** or **1 random Crystal** of the next rarity. Unobtanium only returns Buffers.")
  names = ("Common", "Uncommon", "Rare", "Legendary", "Mythic", "Unobtanium")
  rates = [f"{name} {BUFFER_PAYOUTS[rank]}" for rank, name in enumerate(names, 1)]
  panel.add_text("**Pattern Buffers per batch**\n" + " · ".join(rates[:3]) + "\n" + " · ".join(rates[3:]))
  rows = await exchanges.tiers(view.actor)
  if not rows:
    panel.add_notices("You don't have enough eligible Crystals in any rarity yet.")
    return
  options = [
    discord.SelectOption(label=f"{rarity_label(row['name'])} · {row['available']:,} available",
                         value=str(row["rarity_rank"]), emoji=row["emoji"],
                         description=buffer_label(BUFFER_PAYOUTS[row["rarity_rank"]]) +
                         (f" or 1 {rarity_label(row['target_name'])} Crystal" if row["target_name"] else ""))
    for row in rows
  ]

  async def select(interaction, value):
    await change(view, exchanges.start, (int(value),), interaction)

  view.select("Choose a Rarity", options, select)


def heading(view, session, title, notice):
  view.heading(title)
  source = f"`{session['source_emoji']} {rarity_label(session['source_name'])}`"
  reward = buffer_label(BUFFER_PAYOUTS[session["rarity_rank"]])
  if session["target_rank"] == session["rarity_rank"] + 1:
    reward += f" or 1 random {rarity_label(session['target_name'])} Crystal"
  view.panel.add_notices(f"**{REQUIRED} {source} → {reward}**")
  view.panel.add_notices(notice)


def selected(view, session):
  panel = view.panel
  items = session["items"]
  panel.add_separator()
  panel.add_text(f"## Selected Crystals ({len(items)}/{REQUIRED})")
  if not items:
    panel.add_gallery(discord.MediaGalleryItem(url="https://i.imgur.com/emkySDR.gif", description="No Crystals selected"))
    return

  # Each thumbnail section uses three components. Reserve space for editing and navigation.
  by_type = {item["crystal_type_id"]: item for item in items}
  if len(by_type) > 4:
    panel.add_text(summary(items))
    return
  counts = Counter(item["crystal_type_id"] for item in items)
  for item in sorted(by_type.values(), key=lambda row: row["crystal_name"].casefold()):
    crystal_detail(panel, view.files, item, item["emoji"], item["rarity_name"], count=counts[item["crystal_type_id"]])


def cancel_button(view, session):
  return button("Cancel Selection", partial(change, view, exchanges.cancel, (session,)), discord.ButtonStyle.danger)


def choose_type(view, session, choices, notice):
  heading(view, session, "Rematerializer", notice)
  selected(view, session)
  remaining = REQUIRED - len(session["items"])
  if not remaining:
    view.panel.add_row(view.link("Review Exchange", replace(view.screen, step="review"), PRIMARY))
  elif choices:
    view.panel.add_notices("Your selection is saved if you leave. Cancel it to release these Crystals for Auto Attach.")
    options = [(row["crystal_name"], row, f"{row['available']:,} available") for row in choices]
    view.picker("Choose a Crystal", options, partial(pick_type, view, session), "", compact=True)
  else:
    view.panel.add_notices("No more Crystals of this rarity are available. Return when you have more or cancel to start over.")
  controls = [cancel_button(view, session)]
  if session["items"]:
    controls.insert(0, button("Remove Last Batch", partial(change, view, exchanges.undo, (session,))))
  view.panel.add_row(*controls)


async def pick_type(view, session, interaction, choice):
  type_id = choice["crystal_type_id"]
  if min(choice["available"], REQUIRED - len(session["items"])) == 1:
    await change(view, exchanges.add, (session, type_id, 1), interaction)
    return
  screen = view.screen.child("rematerialize", step="quantity", instance=session["id"], type_id=type_id)
  await view.move(interaction, screen)


def choose_quantity(view, session, choice, notice):
  heading(view, session, "Choose Quantity", notice)
  maximum = min(choice["available"], REQUIRED - len(session["items"]))
  view.panel.add_separator()
  crystal_detail(view.panel, view.files, choice, session["source_emoji"], session["source_name"])
  view.panel.add_notices(f"**{choice['available']:,}** available · **{len(session['items'])}/{REQUIRED}** selected")
  options = [discord.SelectOption(label=f"Add {n}", value=str(n)) for n in range(1, maximum + 1)]

  async def select(interaction, value):
    await change(view, exchanges.add, (session, choice["crystal_type_id"], int(value)), interaction)

  view.select("Choose a Quantity to Add", options, select)
  view.panel.add_row(cancel_button(view, session))


def review(view, session, target, notice):
  # Back returns to the completed selection so the latest batch can still be removed.
  edit = replace(view.screen, step="edit", type_id=None, query="", page=0)
  view.screen = edit.child("rematerialize", step="review")
  heading(view, session, "Confirm Rematerialization", notice)
  selected(view, session)
  view.panel.add_notices(
    f"⚠️ Choosing a reward permanently consumes these {REQUIRED} Crystals and cancels any open trades involving them.\n\n"
    f"Results post in {target.mention}."
  )
  payout = BUFFER_PAYOUTS[session["rarity_rank"]]
  rewards = [button(f"Get {buffer_label(payout)}", partial(confirm, view, session, target.id, True), PRIMARY)]
  if session["target_rank"] == session["rarity_rank"] + 1:
    rewards.insert(0, button(f"Get 1 {rarity_label(session['target_name'])} Crystal",
                             partial(confirm, view, session, target.id, False), PRIMARY))
  view.panel.add_row(*rewards)
  view.panel.add_row(cancel_button(view, session))


async def refresh(view, interaction, notice=""):
  await view.return_to(interaction, "rematerialize", prestige=view.prestige, notice=notice)


async def change(view, operation, args, interaction):
  await interaction.response.defer()
  if not await destination(interaction, REMATERIALIZE):
    await refresh(view, interaction)
    return
  try:
    await operation(view.actor, *args)
  except TradeConflict as exc:
    await refresh(view, interaction, str(exc))
    return
  if operation is exchanges.cancel:
    await refresh(view, interaction, "Selection canceled. No Crystals were consumed.")
    return
  selection = replace(view.screen, step="select", previous=None, instance=None, type_id=None, query="", page=0)
  await view.move(interaction, selection)


async def confirm(view, session, target_id, buffers, interaction):
  await interaction.response.defer()
  target = await destination(interaction, REMATERIALIZE)
  if not target or target.id != target_id:
    await refresh(view, interaction, "The posting destination changed. No Crystals were spent.")
    return
  cog = interaction.client.get_cog("Rematerialization")
  try:
    result = await cog.exchange(interaction, target, session, buffers=buffers)
  except TradeConflict as exc:
    await refresh(view, interaction, str(exc))
    return
  await view.receipt(interaction, "Rematerialization Complete", result, section="rematerialize")
