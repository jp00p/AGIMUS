# queries.rematerialization
from queries.crystal_instances import db_select_random_crystal_type_by_rarity_rank
from queries.crystal_trades import LOOSE, cancel_trades_using_crystals
from queries.trade_transactions import TradeConflict, lock_trade_users, placeholders, trade_transaction
from utils.crystal_instances import create_new_crystal_instance
from utils.database import AgimusDB


async def db_get_active_rematerialization(user_discord_id: str) -> dict | None:
  sql = """
    SELECT *
    FROM crystal_rematerializations
    WHERE user_discord_id = %s
      AND status = 'active'
    ORDER BY id DESC
    LIMIT 1
  """
  async with AgimusDB(dictionary=True) as db:
    await db.execute(sql, (user_discord_id,))
    return await db.fetchone()

async def db_create_rematerialization(user_discord_id: str, source_rank_id: int, target_rank_id: int) -> int:
  sql = """
    INSERT INTO crystal_rematerializations (
      user_discord_id,
      source_rank_id,
      target_rank_id
    )
    VALUES (%s, %s, %s)
  """
  async with AgimusDB() as db:
    await db.execute(sql, (user_discord_id, source_rank_id, target_rank_id))
    return db.lastrowid

async def db_cancel_rematerialization(rematerialization_id: int):
  sql = """
    UPDATE crystal_rematerializations
    SET status = 'cancelled',
      completed_at = CURRENT_TIMESTAMP
    WHERE id = %s AND status = 'active'
  """
  async with AgimusDB() as db:
    await db.execute(sql, (rematerialization_id,))

async def db_add_crystals_to_rematerialization(session_id, owner_id, instance_ids, expected_ids, capacity):
  owner = str(owner_id)
  async with trade_transaction() as db:
    await lock_trade_users(db, owner)
    await db.execute("SELECT source_rank_id FROM crystal_rematerializations WHERE id = %s AND user_discord_id = %s AND status = 'active' FOR UPDATE", (session_id, owner))
    session = await db.fetchone()
    if not session or not instance_ids:
      return False
    await db.execute("SELECT crystal_instance_id FROM crystal_rematerialization_items WHERE rematerialization_id = %s", (session_id,))
    existing = {row["crystal_instance_id"] for row in await db.fetchall()}
    if existing != set(expected_ids) or existing.intersection(instance_ids) or len(existing) + len(instance_ids) > capacity:
      return False
    await db.execute(f"""
      SELECT ci.id FROM crystal_instances ci JOIN crystal_types ct ON ct.id = ci.crystal_type_id
      WHERE ci.id IN ({placeholders(instance_ids)}) AND ci.owner_discord_id = %s AND ct.rarity_rank = %s AND {LOOSE}
    """, (*instance_ids, owner, session["source_rank_id"]))
    if len(await db.fetchall()) != len(instance_ids):
      return False
    await db.executemany("INSERT INTO crystal_rematerialization_items (rematerialization_id, crystal_instance_id) VALUES (%s, %s)",
                         [(session_id, instance_id) for instance_id in instance_ids])
    return True


async def db_get_rematerialization_items(rematerialization_id: int) -> list[dict]:
  sql = """
    SELECT
      ri.id AS rematerialization_item_id,

      ci.id AS crystal_instance_id,
      ci.owner_discord_id,
      ci.status AS crystal_status,
      ci.created_at AS crystal_created_at,

      ct.id AS crystal_type_id,
      ct.name AS crystal_name,
      ct.effect,
      ct.description,
      ct.icon,
      ct.rarity_rank,

      cr.name AS rarity_name,
      cr.emoji,
      cr.drop_chance,
      cr.sort_order

    FROM crystal_rematerialization_items ri
    JOIN crystal_instances ci ON ri.crystal_instance_id = ci.id
    JOIN crystal_types ct ON ci.crystal_type_id = ct.id
    JOIN crystal_ranks cr ON ct.rarity_rank = cr.rarity_rank
    WHERE ri.rematerialization_id = %s
    ORDER BY ri.id ASC
  """
  async with AgimusDB(dictionary=True) as db:
    await db.execute(sql, (rematerialization_id,))
    return await db.fetchall()

async def db_complete_rematerialization(session_id, owner_id, expected_ids, required_count):
  owner = str(owner_id)
  async with trade_transaction() as db:
    await lock_trade_users(db, owner)
    await db.execute("SELECT * FROM crystal_rematerializations WHERE id = %s AND user_discord_id = %s FOR UPDATE",
                     (session_id, owner))
    session = await db.fetchone()
    if not session or session["status"] != "active":
      raise TradeConflict("This rematerialization session has already closed.")
    await db.execute("SELECT crystal_instance_id FROM crystal_rematerialization_items WHERE rematerialization_id = %s ORDER BY crystal_instance_id FOR UPDATE", (session_id,))
    ids = tuple(row["crystal_instance_id"] for row in await db.fetchall())
    if len(ids) != required_count or ids != tuple(sorted(expected_ids)):
      raise TradeConflict("The selected Crystals changed. Start a new rematerialization session.")
    await db.execute(f"""
      SELECT ci.id FROM crystal_instances ci
      WHERE ci.id IN ({placeholders(ids)}) AND ci.owner_discord_id = %s
        AND EXISTS (SELECT 1 FROM crystal_types ct WHERE ct.id = ci.crystal_type_id AND ct.rarity_rank = %s)
        AND {LOOSE} ORDER BY ci.id FOR UPDATE
    """, (*ids, owner, session["source_rank_id"]))
    if len(await db.fetchall()) != len(ids):
      raise TradeConflict("A selected Crystal is no longer available in your inventory. Start a new rematerialization session.")
    reward = await db_select_random_crystal_type_by_rarity_rank(session["target_rank_id"], cursor=db)
    if not reward:
      raise TradeConflict("No Crystal types exist for the target rarity.")
    await db.execute(f"UPDATE crystal_instances SET status = 'dematerialized' WHERE id IN ({placeholders(ids)})", ids)
    await db.executemany("INSERT INTO crystal_instance_history (crystal_instance_id, event_type, to_user_id) VALUES (%s, 'dematerialized', %s)",
                         [(instance_id, owner) for instance_id in ids])
    canceled_trades = await cancel_trades_using_crystals(db, ids)
    crystal = await create_new_crystal_instance(owner, reward["id"], "rematerialization", cursor=db.cursor)
    await db.execute("UPDATE crystal_rematerializations SET status = 'completed', completed_at = CURRENT_TIMESTAMP WHERE id = %s", (session_id,))
    return crystal, canceled_trades


async def db_remove_last_rematerialization_item(rematerialization_id: int) -> dict | None:
  sql = """
    SELECT
      ri.id AS rematerialization_item_id,
      ci.id AS crystal_instance_id,
      ct.id AS crystal_type_id
    FROM crystal_rematerialization_items ri
    JOIN crystal_instances ci ON ri.crystal_instance_id = ci.id
    JOIN crystal_types ct ON ci.crystal_type_id = ct.id
    WHERE ri.rematerialization_id = %s
    ORDER BY ri.id DESC
    LIMIT 1
  """
  async with AgimusDB(dictionary=True) as db:
    await db.execute(sql, (rematerialization_id,))
    row = await db.fetchone()

  if not row:
    return None

  sql = """
    DELETE FROM crystal_rematerialization_items
    WHERE id = %s AND EXISTS (SELECT 1 FROM crystal_rematerializations s
      WHERE s.id = crystal_rematerialization_items.rematerialization_id AND s.status = 'active')
    LIMIT 1
  """
  async with AgimusDB() as db:
    await db.execute(sql, (row['rematerialization_item_id'],))
    if not db.rowcount:
      return None

  return row

async def db_remove_last_rematerialization_type_batch(rematerialization_id: int) -> list[dict]:
  # Removes the contiguous tail of items that share the same crystal_type_id as the most recent item.
  # Returns the removed rows (crystal_instance_id, crystal_type_id) in the order they were removed.
  sql = """
    SELECT
      ri.id AS rematerialization_item_id,
      ci.id AS crystal_instance_id,
      ct.id AS crystal_type_id
    FROM crystal_rematerialization_items ri
    JOIN crystal_instances ci ON ri.crystal_instance_id = ci.id
    JOIN crystal_types ct ON ci.crystal_type_id = ct.id
    WHERE ri.rematerialization_id = %s
    ORDER BY ri.id DESC
  """
  async with AgimusDB(dictionary=True) as db:
    await db.execute(sql, (rematerialization_id,))
    rows = await db.fetchall()

  if not rows:
    return []

  last_type_id = rows[0]['crystal_type_id']

  # Only remove the contiguous tail matching last_type_id
  to_remove = []
  for row in rows:
    if row['crystal_type_id'] != last_type_id:
      break
    to_remove.append(row)

  if not to_remove:
    return []

  placeholders = ', '.join(['%s'] * len(to_remove))
  ids = [r['rematerialization_item_id'] for r in to_remove]

  sql = f"""
    DELETE FROM crystal_rematerialization_items
    WHERE id IN ({placeholders}) AND EXISTS (SELECT 1 FROM crystal_rematerializations s
      WHERE s.id = crystal_rematerialization_items.rematerialization_id AND s.status = 'active')
  """
  async with AgimusDB() as db:
    await db.execute(sql, ids)
    if not db.rowcount:
      return []

  return to_remove
