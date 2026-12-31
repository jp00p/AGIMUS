"""Private, owner-serialized collection corrections for Zed Ops."""
import json
import os

import discord

from queries import admin_ops as queries, away_missions
from utils.admin_access import permitted
from queries import holodeck as db
from queries.echelon_xp import xp_transaction
from queries.trade_transactions import lock_trade_users
from services.holodeck.catalog import CAPTAIN, CARDS, PROGRAMS, family, name


# Keep autocomplete catalog searches independent of the inventory database.
HOLO_OPTIONS = sorted(
  (name(k).casefold(), k, f"{name(k)} • {card['series']} • {card['rarity']}",
   f"{family(k)} {name(k)} {card['series']} {card['rarity']}".casefold())
  for k, card in CARDS.items()
)


async def choices(ctx):
  command = f"zed_ops {ctx.command.name}"
  if not ctx.interaction.guild or not permitted(command, ctx.interaction.user.id):
    return []
  owner = ctx.options.get("user")
  roster = None
  if command == "zed_ops remove_holo":
    if not owner:
      return []
    roster = await db.read(getattr(owner, "id", owner))
  query = (ctx.value or "").casefold().strip()
  terms = query.split()
  matches = []
  for title, key, label, search in HOLO_OPTIONS:
    if key == CAPTAIN and command not in ("zed_ops inspect_holo", "zed_ops holo_history"):
      continue
    if roster and not roster.spendable(key):
      continue
    if terms and not all(term in search for term in terms):
      continue
    if roster:
      label += f" ×{roster.count(key)}"
    matches.append((title != query, not title.startswith(query), title, key, label))
    if not query and len(matches) == 25:
      break
  return [discord.OptionChoice(name=row[-1][:100], value=row[-2]) for row in sorted(matches)[:25]]


async def checkpoint_choices(ctx):
  return await _mission_choices(ctx, "zed_ops trigger_checkpoint")


async def mission_choices(ctx):
  return await _mission_choices(ctx, "zed_ops complete_mission")


async def _mission_choices(ctx, command):
  guild = ctx.interaction.guild
  if not guild or not permitted(command, ctx.interaction.user.id):
    return []
  query = (ctx.value or "").casefold().strip()
  options = []
  for row in await away_missions.active_teams():
    member = guild.get_member(int(row["active_owner"]))
    if not member or member.bot:
      continue
    label = f"{member.display_name} (@{member.name})"
    if query in label.casefold():
      options.append(discord.OptionChoice(name=label[:100], value=f"{member.id}:{row['id']}"))
    if len(options) == 25:
      break
  return options


def require_mission_testing():
  db.require(os.getenv("AGIMUS_MISSION_TESTING") == "1", "Mission testing is disabled.")


async def clear_recovery(owner):
  require_mission_testing()
  async with xp_transaction() as cursor:
    await lock_trade_users(cursor, owner)
    roster = await db.load(cursor, owner)
    active = [injured for key, (_, injured) in roster.recovery.items() if roster.recovery_until(key)]
    if not active:
      return "No active Away Mission cooldowns."
    roster.recovery.clear()
    await roster.save(cursor)
    injured = sum(active)
    return f"Recovery cleared • Resting: **{len(active) - injured}** • Injured: **{injured}**"


async def trigger_checkpoint(member, deployment, actor, checkpoint=None, trait_interaction=None):
  require_mission_testing()
  await away_missions.trigger_checkpoint(member.id, deployment, actor, checkpoint, trait_interaction)
  if checkpoint is not None:
    return f"Checkpoint confirmed • **{checkpoint}**. The mission is still active."
  return "Checkpoint open for 15 minutes. Open Away Missions to choose a route."


async def complete_mission(member, deployment, actor, overrides=None):
  require_mission_testing()
  await away_missions.settle(member.id, expedited_id=deployment, admin=actor, overrides=overrides)
  return "Mission complete. The report is available in **Away Missions**."


def history_line(row):
  data = json.loads(row["details"])
  key = data["symbol"]
  title = name(key) if key in CARDS else key
  incoming = row["event_type"] == "received"
  quantity = 1 if incoming else len(data["ids"])
  source = data.get("source")
  if source == "admin":
    detail = f"{'Granted' if incoming else 'Removed'} by <@{data['admin']}>"
  elif source == "away_mission":
    detail = "Recovered on an Away Mission" if incoming else "Lost on an Away Mission"
  elif source == "enhancement":
    detail = "Consumed for Holo Enhancement"
  elif data.get("partner"):
    kind = "Gift" if data.get("gift") else "Trade"
    detail = f"{kind} {'from' if incoming else 'to'} <@{data['partner']}>"
  elif source == "level":
    detail = f"Echelon level {data['level']}"
  elif source == "arch":
    program = data["program"]
    title_text = PROGRAMS[program][0] if program in PROGRAMS else program
    detail = f"The Arch • `{title_text}`"
  else:
    detail = "Received" if incoming else "Sent"
  return f"<t:{int(row['stamp'])}:f> **{'+' if incoming else '-'}{quantity} {title}** • {detail}"


async def history(cursor, owner, key, page):
  db.require(key is None or key in CARDS, "Select a Holo from autocomplete.")
  db.require(page >= 1, "Choose a page starting at 1.")
  size = 8
  rows = await queries.history_rows(cursor, owner, key, page, size)
  title = f"Holo History • {name(key)}" if key else "Holo History"
  lines = [f"**{title}** • Page {page}"]
  lines.extend(history_line(row) for row in rows[:size])
  if not rows:
    lines.append("No matching history on this page." if page > 1 else "No matching Holo history.")
  if len(rows) > size:
    lines.append(f"\n-# For older entries, run the command with page set to {page+1}.")
  return "\n".join(lines)


async def change(owner, actor, interaction_id, action, key, confirm=False, page=1, copies=1):
  async with xp_transaction() as cursor:
    if action == "history":
      return await history(cursor, owner, key, page)
    await lock_trade_users(cursor, owner)
    db.require(key in CARDS, "Select a Holo from autocomplete.")
    db.require(key != CAPTAIN or action == "inspect", "Captain DeSoto is managed by the welcome package.")
    r = await db.load(cursor, owner)
    count = r.count(key)
    group = family(key)
    title = f"**{name(key)}**"
    if action == "inspect":
      prime = r.prime.get(group)
      seats = [f"{db.lineup_title(t)} • {slot}" for t in sorted(r.teams) if (slot := r.assigned_slot(t, key))]
      summary = ", ".join(seats[:8]) or "None"
      if len(seats) > 8:
        summary += f" and {len(seats)-8} more"
      return (f"{title} • {count} owned • {r.available(key)} requestable\n"
              f"Prime: {name(prime) if prime else 'None'} • Wishlist match: {'Yes' if r.wants(key) else 'No'}\n"
              f"Assignments: {summary}")

    for trade in await queries.active_terms(cursor, owner):
      db.require(not any(line["key"] == key for side in json.loads(trade["terms"]) for line in side),
                 "Resolve the active trade involving this Holo first.")
    receipt = f"admin:{interaction_id}"
    db.require(not await queries.has_receipt(cursor, owner, receipt), "Already processed.")
    if action == "grant":
      db.require(1 <= copies <= 100, "Grant between 1 and 100 copies.")
      for _ in range(copies):
        await r.receive(cursor, key, "admin", admin=actor)
      await r.save(cursor)
      await r.log(cursor, "admin_grant", dict(symbol=key, admin=actor, copies=copies), receipt)
      return f"Granted {title}. Copies: {count} → {r.count(key)}."

    db.require(action == "remove" and count, "This member does not own that Holo.")
    before = {team: r.lineup(team) for team in r.teams}
    prime = r.prime.get(group)
    db.require(r.spendable(key), "This copy is reserved until the Away Mission ends.")
    instance = r.spendable(key)[-1]
    r.remove_copy(key, instance)
    impact = f"{title} • Copies: {count} → {count-1}."
    if prime != r.prime.get(group):
      impact += f"\nNew Prime: {name(r.prime[group]) if group in r.prime else 'None'}."
    changes = []
    for team, previous in before.items():
      for slot, old, new in zip(db.TEAMS[db.lineup_kind(team)], previous, r.lineup(team)):
        if old != new:
          changes.append(f"{db.lineup_title(team)} • {slot}: {name(new) if new else 'Empty'}")
    if changes:
      impact += "\n" + "\n".join(changes[:12])
      if len(changes) > 12:
        impact += f"\nand {len(changes)-12} more affected positions."
    if not confirm:
      return f"Preview only. {impact}\nRun again with confirm set to True to remove one copy."
    db.require(await queries.delete_copy(cursor, instance, owner, key), "Inventory changed. Review the collection again.")
    await r.save(cursor)
    # Historical achievement replay subtracts instances recorded by sent events.
    await r.log(cursor, "sent", dict(symbol=key, ids=[instance], source="admin", admin=actor,
                                    teams=r.teams, prime=r.prime.get(group), gift=False), receipt)
    return f"Removed one copy. {impact}"


async def grant_random_holos(owner, actor, interaction_id, number):
  db.require(1 <= number <= 100, "Grant between 1 and 100 Holos.")
  async with xp_transaction() as cursor:
    await lock_trade_users(cursor, owner)
    receipt = f"admin:{interaction_id}"
    db.require(not await queries.has_receipt(cursor, owner, receipt), "Already processed.")
    roster = await db.load(cursor, owner)
    prior = len(roster.archive)
    symbols = []
    for _ in range(number):
      key = db.roll("all", roster.archive)
      await roster.receive(cursor, key, "admin", admin=actor, program="all", batch=str(interaction_id))
      symbols.append(key)
    await roster.save(cursor)
    await roster.log(cursor, "admin_grant", dict(admin=actor, program="all", copies=number, symbols=symbols), receipt)
    return (f"Granted {number} {'Holo' if number == 1 else 'Holos'} from **To Boldly Go**. "
            f"New to the Lifetime Archive: {len(roster.archive) - prior}.")


async def grant_enhancements(owner, actor, interaction_id, amount):
  db.require(1 <= amount <= 1000000, "Choose a positive amount up to 1,000,000.")
  async with xp_transaction() as cursor:
    await lock_trade_users(cursor, owner)
    receipt = f"admin:{interaction_id}"
    db.require(not await queries.has_receipt(cursor, owner, receipt), "Already processed.")
    r = await db.load(cursor, owner)
    r.universal_enhancements += amount
    await r.save(cursor)
    await r.log(cursor, "enhancement_grant", dict(admin=actor, amount=amount,
                                                balance=r.universal_enhancements), receipt)
    return f"Granted {amount:,} Universal Upgrade Unit{'s' if amount != 1 else ''}. Balance: {r.universal_enhancements:,}."
