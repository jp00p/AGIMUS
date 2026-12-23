from queries.common import BADGE_INSTANCE_COLUMNS
from queries.trade_transactions import TradeConflict, lock_trade_users, trade_transaction
from queries.wishlist_trades import BADGE_SIDES, MAX_BADGES_PER_SIDE, badge_draft, check_badge_inbox, insert_badge_draft
from utils.database import AgimusDB


# queries.trade

# Offered
async def db_get_trade_offered_badge_instances(trade):
  trade_id = trade['id']
  async with AgimusDB(dictionary=True) as query:
    sql = f'''
      SELECT {BADGE_INSTANCE_COLUMNS}
      FROM badge_instances AS b
      JOIN badge_info AS b_i ON b.badge_info_id = b_i.id
      LEFT JOIN badge_crystals AS c ON b.active_crystal_id = c.id
      LEFT JOIN crystal_instances AS ci ON c.crystal_instance_id = ci.id
      LEFT JOIN crystal_types AS t ON ci.crystal_type_id = t.id
      JOIN trade_offered_badge_instances AS t_o ON t_o.badge_instance_id = b.id
      WHERE t_o.trade_id = %s
    '''
    await query.execute(sql, (trade_id,))
    return await query.fetchall()

async def db_add_offered_instance(trade_id, badge_instance_id):
  return await _add_badge_line(trade_id, badge_instance_id, "offer")

async def db_remove_offered_instance(trade_id, badge_instance_id):
  async with AgimusDB() as query:
    sql = '''
      DELETE FROM trade_offered_badge_instances
      WHERE trade_id = %s AND badge_instance_id = %s
    '''
    await query.execute(sql, (trade_id, badge_instance_id))

# Requested
async def db_get_trade_requested_badge_instances(trade):
  trade_id = trade['id']
  async with AgimusDB(dictionary=True) as query:
    sql = f'''
      SELECT {BADGE_INSTANCE_COLUMNS}
      FROM badge_instances AS b
      JOIN badge_info AS b_i ON b.badge_info_id = b_i.id
      LEFT JOIN badge_crystals AS c ON b.active_crystal_id = c.id
      LEFT JOIN crystal_instances AS ci ON c.crystal_instance_id = ci.id
      LEFT JOIN crystal_types AS t ON ci.crystal_type_id = t.id
      JOIN trade_requested_badge_instances AS t_r ON t_r.badge_instance_id = b.id
      WHERE t_r.trade_id = %s
    '''
    await query.execute(sql, (trade_id,))
    return await query.fetchall()

async def db_add_requested_instance(trade_id, badge_instance_id):
  return await _add_badge_line(trade_id, badge_instance_id, "request")

async def db_remove_requested_instance(trade_id, badge_instance_id):
  async with AgimusDB() as query:
    sql = '''
      DELETE FROM trade_requested_badge_instances
      WHERE trade_id = %s AND badge_instance_id = %s
    '''
    await query.execute(sql, (trade_id, badge_instance_id))


# Trade Lifecycle
async def db_get_active_requestor_trade(requestor_id):
  async with AgimusDB(dictionary=True) as query:
    sql = """
      SELECT * FROM badge_instance_trades
      WHERE requestor_id = %s AND (status = 'active' OR status = 'pending')
      LIMIT 1
    """
    await query.execute(sql, (requestor_id,))
    return await query.fetchone()


async def db_get_active_requestee_trades(requestee_id):
  async with AgimusDB(dictionary=True) as query:
    sql = """
      SELECT * FROM badge_instance_trades
      WHERE requestee_id = %s AND status = 'active'
    """
    await query.execute(sql, (requestee_id,))
    return await query.fetchall()


async def db_get_active_trade_between_requestor_and_requestee(requestor_id, requestee_id):
  async with AgimusDB(dictionary=True) as query:
    sql = """
      SELECT * FROM badge_instance_trades
      WHERE requestor_id = %s AND requestee_id = %s AND status = 'active'
      LIMIT 1
    """
    await query.execute(sql, (requestor_id, requestee_id))
    return await query.fetchone()

async def _add_badge_line(trade_id, instance_id, side):
  table = BADGE_SIDES[side]
  async with trade_transaction() as db:
    await db.execute("SELECT status FROM badge_instance_trades WHERE id = %s FOR UPDATE", (trade_id,))
    header = await db.fetchone()
    if not header or header["status"] != "pending":
      raise TradeConflict("Only an unsent badge draft can be edited.")
    await db.execute(f"SELECT badge_instance_id FROM {table} WHERE trade_id = %s", (trade_id,))
    ids = [r["badge_instance_id"] for r in await db.fetchall()]
    if len(ids) >= MAX_BADGES_PER_SIDE or instance_id in ids:
      raise TradeConflict("This badge is already in the draft or this side is full. Review it with `Badge Trading` → `Outgoing Trade`.")
    await db.execute(f"INSERT INTO {table} (trade_id, badge_instance_id) VALUES (%s, %s)", (trade_id, instance_id))


async def db_initiate_trade(requestor_id: int, requestee_id: int, prestige_level: int,
                            offer_instance_id=None, request_instance_id=None) -> int:
  async with trade_transaction() as db:
    await lock_trade_users(db, requestor_id, requestee_id)
    if await badge_draft(db, requestor_id):
      raise TradeConflict("You already have an outgoing badge draft or offer. Open it with `Badge Trading` → `Outgoing Trade`.")
    await check_badge_inbox(db, requestee_id)
    trade_id = await insert_badge_draft(db, requestor_id, requestee_id, prestige_level)
    for side, instance_id, owner in (("offer", offer_instance_id, requestor_id), ("request", request_instance_id, requestee_id)):
      if instance_id is None:
        continue
      await db.execute("SELECT id FROM badge_instances WHERE id = %s AND owner_discord_id = %s AND prestige_level = %s AND active FOR UPDATE",
                       (instance_id, str(owner), prestige_level))
      if not await db.fetchone():
        raise TradeConflict("One of the selected badges changed ownership or is no longer available.")
      table = BADGE_SIDES[side]
      await db.execute(f"INSERT INTO {table} (trade_id, badge_instance_id) VALUES (%s, %s)", (trade_id, instance_id))
    return trade_id


async def db_activate_trade(active_trade):
  async with trade_transaction() as db:
    await lock_trade_users(db, active_trade["requestor_id"], active_trade["requestee_id"])
    await db.execute("SELECT status FROM badge_instance_trades WHERE id = %s FOR UPDATE", (active_trade["id"],))
    header = await db.fetchone()
    if not header or header["status"] != "pending":
      raise TradeConflict("This badge draft has already been sent or closed.")
    actual = []
    for side, table in BADGE_SIDES.items():
      await db.execute(f"SELECT badge_instance_id FROM {table} WHERE trade_id = %s ORDER BY badge_instance_id", (active_trade["id"],))
      actual.extend((side, r["badge_instance_id"]) for r in await db.fetchall())
    if not actual or tuple(actual) != active_trade["reviewed_terms"]:
      raise TradeConflict("Your badge draft changed. Reopen `Badge Trading` → `Outgoing Trade` to review its current contents.")
    await check_badge_inbox(db, active_trade["requestee_id"])
    await db.execute("UPDATE badge_instance_trades SET status = 'active' WHERE id = %s", (active_trade["id"],))


async def db_cancel_trade(trade):
  async with AgimusDB() as query:
    sql = "UPDATE badge_instance_trades SET status = 'canceled' WHERE id = %s AND status IN ('active','pending')"
    await query.execute(sql, (trade['id'],))


async def db_decline_trade(active_trade):
  async with AgimusDB() as query:
    sql = "UPDATE badge_instance_trades SET status = 'declined' WHERE id = %s AND status = 'active'"
    await query.execute(sql, (active_trade['id'],))

# Transfer
async def db_perform_badge_transfer(active_trade):
  """Move both sides in place so every attachment and activation follows the badge."""
  tid = active_trade["id"]
  sender, recipient = str(active_trade["requestor_id"]), str(active_trade["requestee_id"])
  tier = active_trade["prestige_level"]
  async with trade_transaction() as db:
    await lock_trade_users(db, sender, recipient)
    await db.execute("""
      SELECT status FROM badge_instance_trades WHERE id=%s AND requestor_id=%s AND requestee_id=%s
        AND prestige_level=%s FOR UPDATE
    """, (tid, sender, recipient, tier))
    header = await db.fetchone()
    if not header or header["status"] != "active":
      raise TradeConflict("This offer is no longer active.")
    moves = {}
    terms = []
    for side, table in BADGE_SIDES.items():
      await db.execute(f"SELECT badge_instance_id FROM {table} WHERE trade_id=%s ORDER BY badge_instance_id FOR UPDATE", (tid,))
      for line in await db.fetchall():
        bid = line["badge_instance_id"]
        moves[bid] = (sender, recipient) if side == "offer" else (recipient, sender)
        terms.append((side, bid))
    if not moves or len(moves) != len(terms) or tuple(terms) != active_trade.get("reviewed_terms", tuple(terms)):
      raise TradeConflict("The offer has changed. Please review it again.")
    for bid, (owner, target) in sorted(moves.items()):
      await db.execute("""
        SELECT b.badge_info_id,i.special FROM badge_instances b JOIN badge_info i ON i.id=b.badge_info_id
        WHERE b.id=%s AND b.owner_discord_id=%s AND b.prestige_level=%s AND b.active FOR UPDATE
      """, (bid, owner, tier))
      row = await db.fetchone()
      if not row or row["special"]:
        raise TradeConflict("A badge in this trade is no longer available.")
      info = row["badge_info_id"]
      await db.execute("SELECT id FROM badge_instances WHERE owner_discord_id=%s AND badge_info_id=%s AND prestige_level=%s AND active FOR UPDATE",
                       (target, info, tier))
      if await db.fetchone():
        raise TradeConflict("A recipient already owns a badge in this trade.")
      await db.execute("""
        UPDATE badge_instances SET owner_discord_id=%s, locked=EXISTS(
          SELECT 1 FROM badge_instances_wishlists WHERE user_discord_id=%s AND badge_info_id=%s
        ) WHERE id=%s
      """, (target, target, info, bid))
      await db.execute("""
        INSERT INTO badge_instance_history (badge_instance_id,from_user_id,to_user_id,event_type)
        VALUES (%s,%s,%s,'trade')
      """, (bid,owner,target))
      await db.execute("""
        UPDATE crystal_instances SET owner_discord_id=%s
        WHERE id IN (SELECT live_copy FROM badge_crystals WHERE badge_instance_id=%s AND live_copy IS NOT NULL)
      """, (target,bid))
    await db.execute("UPDATE badge_instance_trades SET status='complete' WHERE id=%s", (tid,))


# Related
async def db_get_related_badge_instance_trades(active_trade):
  trade_id = active_trade['id']
  requestor_id = active_trade['requestor_id']
  requestee_id = active_trade['requestee_id']

  async with AgimusDB(dictionary=True) as query:
    sql = """
      SELECT t.*
      FROM badge_instance_trades AS t

      LEFT JOIN trade_offered_badge_instances AS TOF ON t.id = TOF.trade_id
      LEFT JOIN trade_requested_badge_instances AS TRQ ON t.id = TRQ.trade_id

      INNER JOIN (
        SELECT badge_instance_id
        FROM trade_offered_badge_instances
        WHERE trade_id = %s
        UNION ALL
        SELECT badge_instance_id
        FROM trade_requested_badge_instances
        WHERE trade_id = %s
      ) AS active_badges ON active_badges.badge_instance_id IN (
        TOF.badge_instance_id, TRQ.badge_instance_id
      )

      WHERE t.id != %s
        AND t.status IN ('pending', 'active')
        AND (
          t.requestor_id IN (%s, %s)
          OR t.requestee_id IN (%s, %s)
        )

      GROUP BY t.id
    """
    await query.execute(sql, (
      trade_id, trade_id,
      trade_id,
      requestor_id, requestee_id,
      requestor_id, requestee_id
    ))
    return await query.fetchall()

async def db_get_global_in_progress_trade_instance_ids() -> set[int]:
  sql = """
    SELECT badge_instance_id
    FROM trade_offered_badge_instances
    JOIN badge_instance_trades ON trade_offered_badge_instances.trade_id = badge_instance_trades.id
    WHERE badge_instance_trades.status = 'pending' OR badge_instance_trades.status = 'active'
    UNION
    SELECT badge_instance_id
    FROM trade_requested_badge_instances
    JOIN badge_instance_trades ON trade_requested_badge_instances.trade_id = badge_instance_trades.id
    WHERE badge_instance_trades.status = 'pending' OR badge_instance_trades.status = 'active'
  """
  async with AgimusDB(dictionary=True) as db:
    await db.execute(sql)
    rows = await db.fetchall()
    return {row['badge_instance_id'] for row in rows}

async def save_badge_selections(actor, partner, tier, selections, expected_id=None):
  """Commit both sides of an explicitly selected trade draft together."""
  actor, partner = str(actor), str(partner)
  async with trade_transaction() as db:
    users = await lock_trade_users(db, actor, partner)
    if actor == partner or not users[partner]["xp_enabled"]:
      raise TradeConflict("This trading partner is unavailable.")
    await db.execute("SELECT current_prestige_tier FROM echelon_progress WHERE user_discord_id IN (%s,%s)", (actor, partner))
    levels = await db.fetchall()
    if tier and (len(levels) != 2 or any(row["current_prestige_tier"] < tier for row in levels)):
      raise TradeConflict("This tier is no longer available to both traders.")
    draft = await badge_draft(db, actor)
    if (draft and (draft["id"] != expected_id or draft["status"] != "pending" or str(draft["requestee_id"]) != partner or draft["prestige_level"] != tier)) or (not draft and expected_id is not None):
      raise TradeConflict("Your draft has changed. Reopen it to review the current terms.")
    if not draft:
      if not selections["offer"]:
        raise TradeConflict("Choose at least one badge to offer.")
      await check_badge_inbox(db, partner)
    trade_id = draft["id"] if draft else await insert_badge_draft(db, actor, partner, tier)
    await db.execute("SELECT status FROM badge_instance_trades WHERE id=%s FOR UPDATE", (trade_id,))
    if (await db.fetchone())["status"] != "pending":
      raise TradeConflict("This draft has already been sent.")
    for side, table in BADGE_SIDES.items():
      owner, recipient = (actor, partner) if side == "offer" else (partner, actor)
      await db.execute(f"SELECT badge_instance_id FROM {table} WHERE trade_id=%s", (trade_id,))
      existing = {row["badge_instance_id"] for row in await db.fetchall()}
      ids = selections[side]
      if len(existing) + len(ids) > MAX_BADGES_PER_SIDE or existing.intersection(ids) or len(set(ids)) != len(ids):
        raise TradeConflict("The draft changed or this side is full. Review your selections.")
      if ids:
        await db.execute("""
          SELECT COUNT(*) AS owned, (SELECT COUNT(*) FROM badge_info) AS capacity
          FROM badge_instances
          WHERE owner_discord_id=%s AND prestige_level=%s AND active
        """, (recipient, tier))
        inventory = await db.fetchone()
        if inventory["owned"] + len(existing) + len(ids) > inventory["capacity"]:
          raise TradeConflict("Adding these badges would exceed the recipient's inventory capacity at this tier.")
      for instance in ids:
        await db.execute("""SELECT b.id FROM badge_instances b JOIN badge_info i ON i.id=b.badge_info_id
          WHERE b.id=%s AND b.owner_discord_id=%s AND b.prestige_level=%s AND b.active AND NOT i.special
          AND NOT EXISTS (SELECT 1 FROM badge_instances x WHERE x.badge_info_id=b.badge_info_id
            AND x.owner_discord_id=%s AND x.prestige_level=%s AND x.active) FOR UPDATE""",
          (instance, owner, tier, recipient, tier))
        if not await db.fetchone():
          raise TradeConflict("A selected badge is no longer available. Review the draft again.")
        await db.execute(f"INSERT INTO {table} (trade_id,badge_instance_id) VALUES (%s,%s)", (trade_id,instance))


async def remove_draft_badge(actor, trade, side, instance):
  """Remove a single pending line under the same locks used to send a trade."""
  async with trade_transaction() as db:
    await lock_trade_users(db, actor, trade["requestee_id"])
    await db.execute("""SELECT id FROM badge_instance_trades
                        WHERE id=%s AND requestor_id=%s AND status='pending' FOR UPDATE""",
                     (trade["id"], str(actor)))
    if not await db.fetchone():
      raise TradeConflict("This draft has already been sent or closed.")
    table = BADGE_SIDES[side]
    await db.execute(f"DELETE FROM {table} WHERE trade_id=%s AND badge_instance_id=%s", (trade["id"], instance))
    if not db.cursor.rowcount:
      raise TradeConflict("That badge is no longer in this draft.")
