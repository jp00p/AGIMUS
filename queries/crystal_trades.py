from collections import Counter

from queries.trade_transactions import TradeConflict, lock_trade_users, placeholders, trade_transaction
from utils.database import AgimusDB


SIDES = {
  "offer": ("trade_offered_crystal_instances", "requestor_id"),
  "request": ("trade_requested_crystal_instances", "requestee_id"),
}
MAX_TYPES_PER_SIDE = 5
MAX_COPIES_PER_TYPE = 10
INCOMING_LIMIT = 10
LOOSE = """
  ci.status = 'available' AND ci.attached_to_instance_id IS NULL
  AND NOT EXISTS (SELECT 1 FROM badge_crystals bc WHERE bc.crystal_instance_id = ci.id)
"""
HEADER = """
  SELECT t.*, ct.name AS unavailable_name FROM crystal_instance_trades t
  LEFT JOIN crystal_instances ci ON ci.id = t.unavailable_crystal_id
  LEFT JOIN crystal_types ct ON ct.id = ci.crystal_type_id
"""


def terms(rows):
  return tuple(sorted((row["side"], row["instance_id"]) for row in rows))


def closed_reason(trade):
  if trade.get("unavailable_crystal_id"):
    return (f"This trade was canceled because the owner can no longer trade {trade['unavailable_name']}.")
  return f"This trade is already {trade['status']}."


async def _header(db, trade_id, actor):
  await db.execute("SELECT requestor_id, requestee_id FROM crystal_instance_trades WHERE id = %s", (trade_id,))
  pair = await db.fetchone()
  if not pair or str(actor) not in pair.values():
    raise TradeConflict("Only the two traders can open this Crystal Offer.")
  await lock_trade_users(db, pair["requestor_id"], pair["requestee_id"])
  await db.execute("SELECT id FROM crystal_instance_trades WHERE id = %s FOR UPDATE", (trade_id,))
  await db.execute(HEADER + " WHERE t.id = %s", (trade_id,))
  return await db.fetchone()


async def _rows(db, trade_id):
  selects = []
  for side, (table, _) in SIDES.items():
    selects.append(f"""
      SELECT '{side}' AS side, ci.id AS instance_id, ci.owner_discord_id, ci.crystal_type_id,
        ct.name, ct.icon, ct.description, ct.rarity_rank, cr.name AS rarity, cr.emoji, ({LOOSE}) AS loose
      FROM {table} line
      JOIN crystal_instances ci ON ci.id = line.crystal_instance_id
      JOIN crystal_types ct ON ct.id = ci.crystal_type_id
      JOIN crystal_ranks cr ON cr.rarity_rank = ct.rarity_rank
      WHERE line.trade_id = %s
    """)
  await db.execute(" UNION ALL ".join(selects) + " ORDER BY rarity_rank DESC, name, instance_id", (trade_id, trade_id))
  return await db.fetchall()


async def cancel_trades_using_crystals(db, instance_ids):
  """Record the first unavailable copy on each affected open trade, inside the inventory transaction."""
  if not instance_ids:
    return []
  ids = tuple(instance_ids)
  params = placeholders(ids)
  await db.execute(f"""
    SELECT affected.trade_id, affected.instance_id, t.requestor_id, t.requestee_id, t.status, ct.name
    FROM (
      SELECT changed_items.trade_id, MIN(changed_items.crystal_instance_id) AS instance_id
      FROM (
        SELECT trade_id, crystal_instance_id FROM trade_offered_crystal_instances WHERE crystal_instance_id IN ({params})
        UNION ALL
        SELECT trade_id, crystal_instance_id FROM trade_requested_crystal_instances WHERE crystal_instance_id IN ({params})
      ) AS changed_items GROUP BY changed_items.trade_id
    ) AS affected
    JOIN crystal_instance_trades t ON t.id = affected.trade_id
    JOIN crystal_instances ci ON ci.id = affected.instance_id
    JOIN crystal_types ct ON ct.id = ci.crystal_type_id
    WHERE t.status IN ('pending', 'active')
    ORDER BY affected.trade_id
  """, ids + ids)
  canceled = []
  for row in await db.fetchall():
    await db.execute("""
      UPDATE crystal_instance_trades SET status = 'canceled', unavailable_crystal_id = %s
      WHERE id = %s AND status IN ('pending', 'active')
    """, (row["instance_id"], row["trade_id"]))
    if db.cursor.rowcount:
      canceled.append(row)
  return canceled


async def _checked_rows(db, trade):
  rows = await _rows(db, trade["id"])
  if trade["status"] in ("pending", "active"):
    for row in rows:
      owner = trade[SIDES[row["side"]][1]]
      if not row["loose"] or row["owner_discord_id"] != owner:
        await db.execute("UPDATE crystal_instance_trades SET status = 'canceled', unavailable_crystal_id = %s WHERE id = %s",
                         (row["instance_id"], trade["id"]))
        trade.update(status="canceled", unavailable_crystal_id=row["instance_id"], unavailable_name=row["name"])
        break
  return rows


async def get_trade(trade_id, actor):
  async with trade_transaction() as db:
    trade = await _header(db, trade_id, actor)
    return trade, await _checked_rows(db, trade)


async def outgoing_id(actor):
  async with AgimusDB(dictionary=True) as db:
    await db.execute("SELECT id FROM crystal_instance_trades WHERE requestor_id = %s AND status IN ('pending', 'active') ORDER BY id DESC LIMIT 1", (str(actor),))
    row = await db.fetchone()
  return row["id"] if row else None


async def incoming(actor):
  async with AgimusDB(dictionary=True) as db:
    await db.execute("""
      SELECT t.id, t.requestor_id, u.name FROM crystal_instance_trades t
      JOIN users u ON u.discord_id = t.requestor_id
      WHERE t.requestee_id = %s AND t.status = 'active' ORDER BY t.id
    """, (str(actor),))
    return await db.fetchall()


async def last_unavailable(actor, *, received=False):
  column = "requestee_id" if received else "requestor_id"
  async with AgimusDB(dictionary=True) as db:
    await db.execute(HEADER + f" WHERE t.{column} = %s ORDER BY t.id DESC LIMIT 1", (str(actor),))
    row = await db.fetchone()
  return closed_reason(row) if row and row["unavailable_crystal_id"] else None


async def _check_inbox(db, partner):
  await db.execute("SELECT COUNT(*) AS n FROM crystal_instance_trades WHERE requestee_id = %s AND status = 'active'", (str(partner),))
  if (await db.fetchone())["n"] >= INCOMING_LIMIT:
    raise TradeConflict(f"That trader already has {INCOMING_LIMIT} incoming Crystal Offers.")


async def start_trade(actor, partner):
  actor, partner = str(actor), str(partner)
  if actor == partner:
    raise TradeConflict("Choose another trader.")
  async with trade_transaction() as db:
    users = await lock_trade_users(db, actor, partner)
    if not users[partner]["xp_enabled"]:
      raise TradeConflict("That trader has XP participation disabled.")
    await db.execute("SELECT id FROM crystal_instance_trades WHERE requestor_id = %s AND status IN ('pending', 'active') LIMIT 1", (actor,))
    if await db.fetchone():
      raise TradeConflict("You already have an outgoing Crystal Trade. Open it with `/crystals` → **Crystal Trading** → **Outgoing Trade**.")
    await _check_inbox(db, partner)
    await db.execute("INSERT INTO crystal_instance_trades (requestor_id, requestee_id) VALUES (%s, %s)", (actor, partner))
    return db.cursor.lastrowid


async def draft_inventory(trade_id, actor):
  """Eligible type counts in each participant's inventory, scoped to the sender's draft."""
  async with AgimusDB(dictionary=True) as db:
    await db.execute(f"""
      SELECT CASE WHEN ci.owner_discord_id = t.requestor_id THEN 'offer' ELSE 'request' END AS side,
        ct.id, ct.name, ct.rarity_rank, cr.name AS tier, COUNT(*) AS quantity
      FROM crystal_instance_trades t
      JOIN crystal_instances ci ON ci.owner_discord_id IN (t.requestor_id, t.requestee_id)
      JOIN crystal_types ct ON ct.id = ci.crystal_type_id
      JOIN crystal_ranks cr ON cr.rarity_rank = ct.rarity_rank
      WHERE t.id = %s AND t.requestor_id = %s AND t.status = 'pending' AND {LOOSE}
      GROUP BY side, ct.id, ct.name, ct.rarity_rank, cr.name
      ORDER BY side, ct.rarity_rank DESC, ct.name
    """, (trade_id, str(actor)))
    return await db.fetchall()


async def set_quantity(trade_id, actor, side, type_id, quantity, *, reviewed_ids=None):
  if not 1 <= quantity <= MAX_COPIES_PER_TYPE:
    raise TradeConflict(f"Choose between 1 and {MAX_COPIES_PER_TYPE} copies.")
  return await _update_quantity(trade_id, actor, side, type_id, quantity, reviewed_ids=reviewed_ids)


async def remove_type(trade_id, actor, side, type_id, reviewed_ids):
  return await _update_quantity(trade_id, actor, side, type_id, 0, reviewed_ids=tuple(sorted(reviewed_ids)))


async def _update_quantity(trade_id, actor, side, type_id, quantity, *, reviewed_ids=None):
  if side not in SIDES:
    raise TradeConflict("Choose the offered or requested side.")
  table, owner_column = SIDES[side]
  async with trade_transaction() as db:
    trade = await _header(db, trade_id, actor)
    if str(actor) != trade["requestor_id"]:
      raise TradeConflict("Only the sender can edit this draft.")
    rows = await _checked_rows(db, trade)
    if trade["status"] != "pending":
      if trade["status"] == "active":
        raise TradeConflict("This offer has already been sent. Its terms are final.")
      return trade, rows
    current = sorted(r["instance_id"] for r in rows if r["side"] == side and r["crystal_type_id"] == type_id)
    if reviewed_ids is not None and (tuple(current) != reviewed_ids or (quantity == 0 and not current)):
      raise TradeConflict("This entry changed since you opened the draft. Review the refreshed quantities.")
    if quantity and not current:
      types = {r["crystal_type_id"] for r in rows if r["side"] == side}
      if len(types) >= MAX_TYPES_PER_SIDE:
        raise TradeConflict(f"This side already has {MAX_TYPES_PER_SIDE} types. Remove one to add another.")
    if quantity > len(current):
      await db.execute(f"""
        SELECT ci.id FROM crystal_instances ci
        WHERE ci.owner_discord_id = %s AND ci.crystal_type_id = %s AND {LOOSE}
          AND NOT EXISTS (SELECT 1 FROM {table} line WHERE line.trade_id = %s AND line.crystal_instance_id = ci.id)
        ORDER BY ci.id LIMIT %s
      """, (trade[owner_column], type_id, trade_id, quantity - len(current)))
      extra = [r["id"] for r in await db.fetchall()]
      if len(current) + len(extra) != quantity:
        raise TradeConflict(f"Only {len(current) + len(extra)} copies of that Crystal are available on this side.")
      await db.executemany(f"INSERT INTO {table} (trade_id, crystal_instance_id) VALUES (%s, %s)", [(trade_id, i) for i in extra])
    elif quantity < len(current):
      removed = current[quantity:]
      await db.execute(f"DELETE FROM {table} WHERE trade_id = %s AND crystal_instance_id IN ({placeholders(removed)})",
                       (trade_id, *removed))
    return trade, await _rows(db, trade_id)


async def move_crystal(db, instance_id, previous_owner, new_owner, event_type):
  """Move one copy and record its provenance on the caller's transaction."""
  conditions = f" AND {LOOSE}" if event_type == "trade" else ""
  await db.execute(f"""
    UPDATE crystal_instances ci SET owner_discord_id = %s
    WHERE ci.id = %s AND ci.owner_discord_id <=> %s{conditions}
  """, (new_owner, instance_id, previous_owner))
  if db.cursor.rowcount != 1:
    raise TradeConflict("That Crystal is no longer available from its original owner.")
  await db.execute("""
    INSERT INTO crystal_instance_history (crystal_instance_id, event_type, from_user_id, to_user_id)
    VALUES (%s, %s, %s, %s)
  """, (instance_id, event_type, previous_owner, new_owner))


async def act_on_trade(trade_id, actor, action, reviewed_terms):
  async with trade_transaction() as db:
    trade = await _header(db, trade_id, actor)
    sender = str(actor) == trade["requestor_id"]
    allowed = {"send", "cancel"} if sender else {"accept", "decline"}
    if action not in allowed:
      raise TradeConflict("That action belongs to the other trader.")
    if not sender and trade["status"] == "pending":
      raise TradeConflict("This draft has not been sent yet.")
    rows = await _checked_rows(db, trade)
    if trade["status"] not in ("pending", "active"):
      return trade, rows, False
    if action == "send":
      if trade["status"] != "pending":
        raise TradeConflict("This offer has already been sent.")
      if not rows:
        raise TradeConflict("Add at least one offered or requested Crystal first.")
      if terms(rows) != reviewed_terms:
        raise TradeConflict("The draft changed. Reopen `/crystals` → **Crystal Trading** → **Outgoing Trade** to review the updated quantities.")
      for side in SIDES:
        counts = Counter(row["crystal_type_id"] for row in rows if row["side"] == side)
        if len(counts) > MAX_TYPES_PER_SIDE or any(n > MAX_COPIES_PER_TYPE for n in counts.values()):
          raise TradeConflict(f"Edit the {side} before sending: up to {MAX_TYPES_PER_SIDE} types and {MAX_COPIES_PER_TYPE} copies of each.")
      await _check_inbox(db, trade["requestee_id"])
    elif action == "accept" and (not rows or terms(rows) != reviewed_terms):
      raise TradeConflict("The terms do not match this review. Reopen `/crystals` → **Crystal Trading** → **Incoming Trades** to see the current offer.")

    status = {"send": "active", "cancel": "canceled", "accept": "complete", "decline": "declined"}[action]
    await db.execute("UPDATE crystal_instance_trades SET status = %s WHERE id = %s", (status, trade_id))
    if action == "accept":
      for row in sorted(rows, key=lambda r: r["instance_id"]):
        old = row["owner_discord_id"]
        new = trade["requestee_id"] if row["side"] == "offer" else trade["requestor_id"]
        await move_crystal(db, row["instance_id"], old, new, "trade")
      trade["canceled_trades"] = await cancel_trades_using_crystals(db, [r["instance_id"] for r in rows])
    trade["previous_status"] = trade["status"]
    trade["status"] = status
    return trade, rows, True
