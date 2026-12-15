import random

from queries.trade_transactions import TradeConflict, lock_trade_users, placeholders, trade_transaction
from utils.database import AgimusDB


MAX_BADGES_PER_SIDE = 6
MAX_INCOMING_BADGE_TRADES = 10
BADGE_SIDES = {"offer": "trade_offered_badge_instances", "request": "trade_requested_badge_instances"}


async def badge_draft(db, actor):
  await db.execute("""
    SELECT * FROM badge_instance_trades WHERE requestor_id = %s
    AND status IN ('pending', 'active') ORDER BY id LIMIT 1
  """, (str(actor),))
  return await db.fetchone()


async def check_badge_inbox(db, partner):
  await db.execute("SELECT COUNT(*) AS n FROM badge_instance_trades WHERE requestee_id = %s AND status = 'active'", (str(partner),))
  if (await db.fetchone())["n"] >= MAX_INCOMING_BADGE_TRADES:
    raise TradeConflict("That partner already has the maximum number of incoming badge offers.")


async def insert_badge_draft(db, actor, partner, tier):
  await db.execute("""
    INSERT INTO badge_instance_trades (requestor_id, requestee_id, prestige_level)
    VALUES (%s, %s, %s)
  """, (str(actor), str(partner), tier))
  return db.cursor.lastrowid


async def _eligible(db, actor, partner, tier, side, visible, draft):
  if draft:
    if draft["status"] != "pending":
      raise TradeConflict("Your badge offer has already been sent. Resolve it before drafting another trade.")
    if draft["requestee_id"] != partner or draft["prestige_level"] != tier:
      raise TradeConflict("Your open badge draft is for a different partner or Prestige Tier. Review it with `Badge Trading` → `Outgoing Trade`.")
  else:
    await check_badge_inbox(db, partner)
  await db.execute("""
    SELECT u.discord_id, u.xp_enabled, COALESCE(e.current_prestige_tier, 0) AS tier,
      EXISTS (SELECT 1 FROM wishlist_match_opt_outs o WHERE o.user_discord_id = u.discord_id AND o.prestige_level = %s) AS opted_out
    FROM users u LEFT JOIN echelon_progress e ON e.user_discord_id = u.discord_id
    WHERE u.discord_id IN (%s, %s)
  """, (tier, actor, partner))
  users = await db.fetchall()
  if actor == partner or len(users) != 2 or any(r["tier"] < tier or r["opted_out"] for r in users):
    raise TradeConflict("Both traders need to be eligible for wishlist matching at this Prestige Tier.")
  if any(r["discord_id"] == partner and not r["xp_enabled"] for r in users):
    raise TradeConflict("That partner has XP participation disabled.")

  table = BADGE_SIDES[side]
  draft_id = draft["id"] if draft else 0
  donor, receiver, role = (actor, partner, "has") if side == "offer" else (partner, actor, "wants")
  await db.execute(f"""
    SELECT (SELECT COUNT(*) FROM {table} WHERE trade_id = %s) AS in_draft,
      (SELECT COUNT(*) FROM badge_info) -
      (SELECT COUNT(*) FROM badge_instances WHERE owner_discord_id = %s AND prestige_level = %s AND active) AS capacity
  """, (draft_id, receiver, tier))
  counts = await db.fetchone()
  room = min(MAX_BADGES_PER_SIDE, counts["capacity"]) - counts["in_draft"]
  if room <= 0:
    raise TradeConflict("This side of the badge draft is full.")
  if not visible:
    return [], 0
  await db.execute(f"""
    SELECT b.id, bi.badge_name FROM badge_instances b JOIN badge_info bi ON bi.id = b.badge_info_id
    JOIN badge_instances_wishlists w ON w.badge_info_id = bi.id AND w.user_discord_id = %s
    WHERE b.owner_discord_id = %s AND b.prestige_level = %s AND b.active AND NOT b.locked
      AND NOT bi.special AND b.badge_info_id IN ({placeholders(visible)})
      AND NOT EXISTS (SELECT 1 FROM badge_instances owned WHERE owned.owner_discord_id = %s
        AND owned.prestige_level = %s AND owned.active AND owned.badge_info_id = bi.id)
      AND NOT EXISTS (SELECT 1 FROM badge_instances_wishlists_dismissals d WHERE d.user_discord_id = %s
        AND d.match_discord_id = %s AND d.prestige_level = %s AND d.role = %s AND d.badge_info_id = bi.id)
      AND NOT EXISTS (SELECT 1 FROM {table} line JOIN badge_instances added ON added.id = line.badge_instance_id
        WHERE line.trade_id = %s AND added.badge_info_id = bi.id)
    ORDER BY b.id
  """, (receiver, donor, tier, *visible, receiver, tier, actor, partner, tier, role, draft_id))
  rows = await db.fetchall()
  return rows, min(room, len(rows))


async def wishlist_pick_limit(actor, partner, tier, side, visible):
  async with AgimusDB(dictionary=True) as db:
    draft = await badge_draft(db, actor)
    _, count = await _eligible(db, str(actor), str(partner), tier, side, visible, draft)
    return count


async def pick_wishlist_badges(actor, partner, tier, side, visible, quantity):
  actor, partner = str(actor), str(partner)
  if side not in BADGE_SIDES or not 1 <= quantity <= MAX_BADGES_PER_SIDE:
    raise TradeConflict("Choose a quantity from the wishlist dropdown.")
  async with trade_transaction() as db:
    await lock_trade_users(db, actor, partner)
    draft = await badge_draft(db, actor)
    if draft:
      await db.execute("SELECT * FROM badge_instance_trades WHERE id = %s FOR UPDATE", (draft["id"],))
      draft = await db.fetchone()
    candidates, limit = await _eligible(db, actor, partner, tier, side, visible, draft)
    if quantity > limit:
      raise TradeConflict(f"Only {limit} eligible picks remain on this side. Your draft has not changed.")
    picked = random.sample(list(candidates), quantity)
    # Lock the selected instances before rechecking eligibility against the latest inventory.
    picked_ids = [row["id"] for row in picked]
    await db.execute(f"SELECT id FROM badge_instances WHERE id IN ({placeholders(picked_ids)}) ORDER BY id FOR UPDATE", picked_ids)
    candidates, limit = await _eligible(db, actor, partner, tier, side, visible, draft)
    eligible_ids = {r["id"] for r in candidates}
    if quantity > limit or any(r["id"] not in eligible_ids for r in picked):
      raise TradeConflict("The matching inventory changed. Choose a quantity again.")
    trade_id = draft["id"] if draft else await insert_badge_draft(db, actor, partner, tier)
    table = BADGE_SIDES[side]
    await db.executemany(f"INSERT INTO {table} (trade_id, badge_instance_id) VALUES (%s, %s)",
                         [(trade_id, r["id"]) for r in picked])
    return trade_id, draft is None, sorted(r["badge_name"] for r in picked)
