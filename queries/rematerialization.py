"""Inventory and saved selections for the Crystal Rematerializer."""
from contextlib import asynccontextmanager

from queries import pattern_buffers
from queries.crystal_instances import db_select_random_crystal_type_by_rarity_rank
from queries.crystal_trades import LOOSE, cancel_trades_using_crystals
from queries.trade_transactions import TradeConflict, lock_trade_users, placeholders, trade_transaction
from services.crystals.instances import create_new_crystal_instance
from utils.database import AgimusDB


REQUIRED = 10
BUFFER_PAYOUTS = {1: 5, 2: 7, 3: 10, 4: 14, 5: 21, 6: 32}


def buffer_label(amount):
  return f"{amount} Pattern Buffer{'s' if amount != 1 else ''}"


CHANGED = "Your selection changed. Review it before continuing."
SESSION = """
  SELECT s.id, s.status, src.rarity_rank, src.name AS source_name, src.emoji AS source_emoji,
         dst.rarity_rank AS target_rank, dst.name AS target_name, dst.emoji AS target_emoji
  FROM crystal_rematerializations s
  JOIN crystal_ranks src ON src.id = s.source_rank_id
  JOIN crystal_ranks dst ON dst.id = s.target_rank_id
"""
TIERS = f"""
  SELECT src.id AS source_id, COALESCE(dst.id, src.id) AS target_id, src.rarity_rank, src.name, src.emoji,
         dst.name AS target_name, COUNT(*) AS available
  FROM crystal_instances ci
  JOIN crystal_types ct ON ct.id = ci.crystal_type_id
  JOIN crystal_ranks src ON src.rarity_rank = ct.rarity_rank
  LEFT JOIN crystal_ranks dst ON dst.rarity_rank = src.rarity_rank + 1
    AND EXISTS (SELECT 1 FROM crystal_types reward WHERE reward.rarity_rank = dst.rarity_rank)
  WHERE ci.owner_discord_id = %s AND {LOOSE}
    AND src.rarity_rank IN ({placeholders(BUFFER_PAYOUTS)})
  GROUP BY src.id, dst.id, src.rarity_rank, src.name, src.emoji, dst.name
  HAVING COUNT(*) >= %s ORDER BY src.rarity_rank
"""


async def tiers(owner):
  async with AgimusDB(dictionary=True) as db:
    await db.execute(TIERS, (owner, *BUFFER_PAYOUTS, REQUIRED))
    return await db.fetchall()


async def start(owner, rank):
  async with trade_transaction() as db:
    await lock_trade_users(db, owner)
    await db.execute("SELECT id FROM crystal_rematerializations WHERE user_discord_id = %s AND status = 'active'", (owner,))
    if await db.fetchone():
      raise TradeConflict("You already have a saved selection. Review it below.")
    await db.execute(TIERS, (owner, *BUFFER_PAYOUTS, REQUIRED))
    tier = next((r for r in await db.fetchall() if r["rarity_rank"] == rank), None)
    if not tier:
      raise TradeConflict("Your inventory changed. Choose an available rarity.")
    await db.execute("""
      INSERT INTO crystal_rematerializations (user_discord_id, source_rank_id, target_rank_id)
      VALUES (%s, %s, %s)
    """, (owner, tier["source_id"], tier["target_id"]))


async def active(owner):
  async with AgimusDB(dictionary=True) as db:
    await db.execute(SESSION + " WHERE s.user_discord_id = %s AND s.status = 'active'", (owner,))
    session = await db.fetchone()
    if not session:
      return None
    await db.execute(f"""
      SELECT ci.id AS crystal_instance_id, ct.id AS crystal_type_id, ct.name AS crystal_name,
             ct.icon, ct.description, ct.rarity_rank, cr.emoji, cr.name AS rarity_name,
             (ci.owner_discord_id = %s AND ct.rarity_rank = %s AND {LOOSE}) AS usable
      FROM crystal_rematerialization_items line
      JOIN crystal_instances ci ON ci.id = line.crystal_instance_id
      JOIN crystal_types ct ON ct.id = ci.crystal_type_id
      JOIN crystal_ranks cr ON cr.rarity_rank = ct.rarity_rank
      WHERE line.rematerialization_id = %s ORDER BY line.id
    """, (owner, session["rarity_rank"], session["id"]))
    session["items"] = await db.fetchall()
    return session


async def choices(owner, session):
  async with AgimusDB(dictionary=True) as db:
    await db.execute(f"""
      SELECT ct.id AS crystal_type_id, ct.name AS crystal_name, ct.icon, ct.description, COUNT(*) AS available
      FROM crystal_instances ci JOIN crystal_types ct ON ct.id = ci.crystal_type_id
      WHERE ci.owner_discord_id = %s AND ct.rarity_rank = %s AND {LOOSE}
        AND NOT EXISTS (SELECT 1 FROM crystal_rematerialization_items line
          WHERE line.rematerialization_id = %s AND line.crystal_instance_id = ci.id)
      GROUP BY ct.id, ct.name, ct.icon, ct.description ORDER BY ct.name
    """, (owner, session["rarity_rank"], session["id"]))
    return await db.fetchall()


def copies(items):
  return [(item["crystal_instance_id"], item["crystal_type_id"]) for item in items]


@asynccontextmanager
async def checked(owner, selection):
  """Serialize changes and reject callbacks from an older copy of the selection."""
  async with trade_transaction() as db:
    await lock_trade_users(db, owner)
    await db.execute(SESSION + " WHERE s.id = %s AND s.user_discord_id = %s FOR UPDATE", (selection["id"], owner))
    current = await db.fetchone()
    if not current or current["status"] != "active":
      raise TradeConflict("That exchange has already closed. Check your inventory before starting another.")
    await db.execute("""
      SELECT line.id, line.crystal_instance_id, ci.crystal_type_id
      FROM crystal_rematerialization_items line JOIN crystal_instances ci ON ci.id = line.crystal_instance_id
      WHERE line.rematerialization_id = %s ORDER BY line.id FOR UPDATE
    """, (selection["id"],))
    rows = await db.fetchall()
    if any(current[key] != selection[key] for key in ("rarity_rank", "target_rank")):
      raise TradeConflict(CHANGED)
    if copies(rows) != copies(selection["items"]):
      raise TradeConflict(CHANGED)
    yield db, rows


async def cancel(owner, selection):
  async with checked(owner, selection) as (db, _):
    await db.execute("""
      UPDATE crystal_rematerializations SET status = 'cancelled', completed_at = CURRENT_TIMESTAMP WHERE id = %s
    """, (selection["id"],))


async def undo(owner, selection):
  """Remove the most recent contiguous batch of the same Crystal type."""
  async with checked(owner, selection) as (db, rows):
    if not rows:
      raise TradeConflict(CHANGED)
    batch = []
    for row in reversed(rows):
      if row["crystal_type_id"] != rows[-1]["crystal_type_id"]:
        break
      batch.append(row["id"])
    await db.execute(f"DELETE FROM crystal_rematerialization_items WHERE id IN ({placeholders(batch)})", batch)


async def add(owner, selection, type_id, quantity):
  async with checked(owner, selection) as (db, rows):
    if not 1 <= quantity <= REQUIRED - len(rows):
      raise TradeConflict(CHANGED)
    await db.execute(f"""
      SELECT ci.id FROM crystal_instances ci JOIN crystal_types ct ON ct.id = ci.crystal_type_id
      WHERE ci.owner_discord_id = %s AND ct.rarity_rank = %s AND ct.id = %s AND {LOOSE}
        AND NOT EXISTS (SELECT 1 FROM crystal_rematerialization_items line
          WHERE line.rematerialization_id = %s AND line.crystal_instance_id = ci.id)
      ORDER BY ci.created_at, ci.id LIMIT %s FOR UPDATE
    """, (owner, selection["rarity_rank"], type_id, selection["id"], quantity))
    available = await db.fetchall()
    if len(available) != quantity:
      raise TradeConflict("Your inventory changed. Choose an available Crystal.")
    await db.executemany("""
      INSERT INTO crystal_rematerialization_items (rematerialization_id, crystal_instance_id) VALUES (%s, %s)
    """, [(selection["id"], row["id"]) for row in available])


async def complete(owner, selection, *, buffers=False):
  async with checked(owner, selection) as (db, rows):
    ids = tuple(row["crystal_instance_id"] for row in rows)
    rank = selection["rarity_rank"]
    if len(ids) != REQUIRED or len(set(ids)) != REQUIRED or rank not in BUFFER_PAYOUTS:
      raise TradeConflict(CHANGED)
    if not buffers and selection["target_rank"] != rank + 1:
      raise TradeConflict(CHANGED)
    await db.execute(f"""
      SELECT ci.id FROM crystal_instances ci
      WHERE ci.id IN ({placeholders(ids)}) AND ci.owner_discord_id = %s
        AND EXISTS (SELECT 1 FROM crystal_types ct WHERE ct.id = ci.crystal_type_id AND ct.rarity_rank = %s)
        AND {LOOSE} ORDER BY ci.id FOR UPDATE
    """, (*ids, owner, selection["rarity_rank"]))
    if len(await db.fetchall()) != REQUIRED:
      raise TradeConflict("A selected Crystal is no longer available. Review your selection.")
    if not buffers:
      reward = await db_select_random_crystal_type_by_rarity_rank(selection["target_rank"], cursor=db)
      if not reward:
        raise TradeConflict("There are no Crystals available at the next rarity.")
    await db.execute(f"UPDATE crystal_instances SET status = 'dematerialized' WHERE id IN ({placeholders(ids)})", ids)
    await db.executemany("""
      INSERT INTO crystal_instance_history (crystal_instance_id, event_type, to_user_id)
      VALUES (%s, 'dematerialized', %s)
    """, [(instance_id, owner) for instance_id in ids])
    canceled_trades = await cancel_trades_using_crystals(db, ids)
    if buffers:
      payout = BUFFER_PAYOUTS[rank]
      await pattern_buffers.credit(owner, payout, cursor=db)
      # A completed same-rank exchange identifies a Buffer payout, never a Crystal upgrade.
      await db.execute("UPDATE crystal_rematerializations SET target_rank_id=source_rank_id WHERE id=%s",
                       (selection["id"],))
      result = payout
    else:
      result = await create_new_crystal_instance(owner, reward["id"], "rematerialization", cursor=db.cursor)
    await db.execute("""
      UPDATE crystal_rematerializations SET status = 'completed', completed_at = CURRENT_TIMESTAMP WHERE id = %s
    """, (selection["id"],))
    return result, canceled_trades
