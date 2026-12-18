import random
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Optional

from pymysql.constants import ER
from pymysql.err import IntegrityError

from queries.common import BADGE_INSTANCE_COLUMNS
from utils.database import AgimusDB, AgimusTransactionDB


TONGO_DURATION_SECONDS = 6 * 60 * 60
_GAME_SELECT = """
  SELECT g.*, UNIX_TIMESTAMP(g.created_at) AS created_epoch, TIMESTAMPDIFF(SECOND, CURRENT_TIMESTAMP,
    TIMESTAMPADD(SECOND, %s, g.created_at)) AS seconds_remaining
  FROM tongo_games g
"""


# --- Game Lifecycle ---

async def lock_tongo_table(db):
  """Serialize changes to the shared continuum, including refunds from earlier games."""
  await db.execute("SELECT block_new_games FROM tongo_settings WHERE id = 1 FOR UPDATE")
  settings = await db.fetchone()
  if settings is None:
    raise RuntimeError("Tongo settings row 1 is missing.")
  return settings


async def db_has_tongo_payout(game_id: int) -> bool:
  async with AgimusDB() as db:
    await db.execute("SELECT 1 FROM tongo_settlements WHERE game_id = %s", (game_id,))
    return await db.fetchone() is not None


async def _write_game_status(db, sql, params) -> bool:
  """Return False if another game holds the active slot."""
  try:
    await db.execute(sql, params)
  except IntegrityError as exc:
    if exc.args[0] == ER.DUP_ENTRY and "uq_tongo_single_active" in exc.args[1]:
      return False
    raise
  return True


async def db_update_game_status(game_id: int, status: str) -> bool:
  async with AgimusTransactionDB() as db:
    await db.begin()
    await lock_tongo_table(db)
    if status in ("open", "in_progress"):
      await db.execute("SELECT 1 FROM tongo_settlements WHERE game_id = %s", (game_id,))
      if await db.fetchone():
        await db.rollback()
        return False
    updated = await _write_game_status(db, "UPDATE tongo_games SET status = %s WHERE id = %s", (status, game_id))
    await db.commit()
    return updated


async def db_get_active_game() -> dict | None:
  async with AgimusDB(dictionary=True) as db:
    await db.execute(_GAME_SELECT + "WHERE g.active_game_slot = 1", (TONGO_DURATION_SECONDS,))
    return await db.fetchone()


async def db_get_open_game():
  game = await db_get_active_game()
  return game if game and game["status"] == "open" else None

async def db_get_game_by_id(game_id: int) -> dict | None:
  query = "SELECT * FROM tongo_games WHERE id = %s"
  async with AgimusDB(dictionary=True) as db:
    await db.execute(query, (game_id,))
    return await db.fetchone()

# --- Game Players ---

@dataclass
class TongoWagerResult:
  status: Literal["placed", "blocked", "game_active", "game_closed", "already_joined", "insufficient"]
  badges: list[dict] = field(default_factory=list)
  trade_count: int = 0
  game: dict | None = None
  opened: bool = False


# The picker and the locking wager query must agree about eligible inventory.
_WAGER_IN_TRADE = """
(EXISTS (
  SELECT 1 FROM trade_offered_badge_instances o
  JOIN badge_instance_trades t ON t.id = o.trade_id
  WHERE o.badge_instance_id = b.id AND t.status IN ('pending', 'active')
) OR EXISTS (
  SELECT 1 FROM trade_requested_badge_instances r
  JOIN badge_instance_trades t ON t.id = r.trade_id
  WHERE r.badge_instance_id = b.id AND t.status IN ('pending', 'active')
))
"""
_WAGER_INVENTORY = """
FROM badge_instances b
JOIN badge_info bi ON bi.id = b.badge_info_id
WHERE b.owner_discord_id = %s
  AND b.active = TRUE AND b.locked = FALSE AND bi.special IS NOT TRUE
  AND NOT EXISTS (
    SELECT 1 FROM badge_crystals c WHERE c.badge_instance_id = b.id AND c.status <> 'detached'
  )
  AND NOT EXISTS (
    SELECT 1 FROM tongo_continuum tc
    JOIN badge_instances pot ON pot.id = tc.source_instance_id
    WHERE pot.badge_info_id = b.badge_info_id AND pot.prestige_level = b.prestige_level
  )
"""


async def db_get_wagerable_tiers(user_id: int, max_prestige: int) -> dict[int, int]:
  async with AgimusDB(dictionary=True) as db:
    await db.execute(f"""
      SELECT b.prestige_level, COUNT(*) AS eligible
      {_WAGER_INVENTORY}
        AND b.prestige_level BETWEEN 0 AND %s AND NOT {_WAGER_IN_TRADE}
      GROUP BY b.prestige_level HAVING COUNT(*) >= 3
      ORDER BY b.prestige_level
    """, (str(user_id), max_prestige))
    return {row["prestige_level"]: row["eligible"] for row in await db.fetchall()}


async def _get_wager_candidates(db, user_id: str, prestige: int):
  """Lock eligible inventory and flag badges involved in a pending or active trade."""
  await db.execute(f"""
    SELECT b.id AS badge_instance_id, b.prestige_level, bi.badge_name, bi.badge_filename,
      {_WAGER_IN_TRADE} AS in_trade
    {_WAGER_INVENTORY} AND b.prestige_level = %s
    ORDER BY b.id FOR UPDATE OF b
  """, (user_id, prestige))
  return await db.fetchall()


async def db_place_tongo_wager(user_id: int, prestige: int, *, game_id: int | None = None) -> TongoWagerResult:
  """Create or join a game, recording the player, three throws and one dividend atomically."""
  discord_id = str(user_id)
  async with AgimusTransactionDB(dictionary=True) as db:
    await db.begin()
    # The settings row exists even at an empty table. Queue wagers here so a rolled-back
    # opening does not leave several inserts competing for the same unique key.
    settings = await lock_tongo_table(db)
    if settings["block_new_games"]:
      await db.rollback()
      return TongoWagerResult("blocked")

    if game_id is None:
      await db.execute(_GAME_SELECT + "WHERE g.active_game_slot = 1 FOR UPDATE", (TONGO_DURATION_SECONDS,))
    else:
      await db.execute(_GAME_SELECT + "WHERE g.id = %s FOR UPDATE", (TONGO_DURATION_SECONDS, game_id))
    game = await db.fetchone()
    opening = game is None and game_id is None
    if opening:
      created = await _write_game_status(db, """
        INSERT INTO tongo_games (chair_user_id, status) VALUES (%s, 'open')
      """, (discord_id,))
      if not created:
        await db.rollback()
        return TongoWagerResult("game_active")
      game_id = db.cursor.lastrowid
    else:
      if not game or game["status"] != "open" or game["seconds_remaining"] <= 0:
        await db.rollback()
        return TongoWagerResult("game_closed", game=game)
      game_id = game["id"]
      await db.execute("""
        SELECT 1 FROM tongo_game_players WHERE game_id = %s AND user_discord_id = %s
      """, (game_id, discord_id))
      if await db.fetchone():
        await db.rollback()
        return TongoWagerResult("already_joined", game=game)

    candidates = await _get_wager_candidates(db, discord_id, prestige)
    eligible = [badge for badge in candidates if not badge["in_trade"]]
    if len(eligible) < 3:
      await db.rollback()
      return TongoWagerResult("insufficient", eligible, len(candidates) - len(eligible))

    selected = random.sample(eligible, 3)
    instance_ids = tuple(badge["badge_instance_id"] for badge in selected)
    await db.execute("""
      INSERT INTO tongo_game_players (game_id, user_discord_id) VALUES (%s, %s)
    """, (game_id, discord_id))
    await db.execute("""
      UPDATE badge_instances SET owner_discord_id = NULL, locked = FALSE
      WHERE id IN (%s, %s, %s)
    """, instance_ids)
    await db.executemany("""
      INSERT INTO tongo_continuum (source_instance_id, thrown_by_user_id, game_id)
      VALUES (%s, %s, %s)
    """, [(instance_id, discord_id, game_id) for instance_id in instance_ids])
    await db.executemany("""
      INSERT INTO badge_instance_history (badge_instance_id, from_user_id, to_user_id, event_type)
      VALUES (%s, %s, NULL, 'tongo_risk')
    """, [(instance_id, discord_id) for instance_id in instance_ids])
    await credit_tongo_dividends(db, discord_id, 1)
    if opening:
      await db.execute(_GAME_SELECT + "WHERE g.id = %s", (TONGO_DURATION_SECONDS, game_id))
      game = await db.fetchone()
    await db.commit()
    return TongoWagerResult("placed", selected, game=game, opened=opening)


async def db_get_players_for_game(game_id: int):
  query = """
    SELECT user_discord_id FROM tongo_game_players
    WHERE game_id = %s
    ORDER BY joined_at ASC
  """
  async with AgimusDB(dictionary=True) as db:
    await db.execute(query, (game_id,))
    return await db.fetchall()

async def db_is_user_in_game(game_id: int, user_id: int) -> bool:
  query = """
    SELECT 1
    FROM tongo_game_players
    WHERE game_id = %s AND user_discord_id = %s
    LIMIT 1
  """
  async with AgimusDB(dictionary=True) as db:
    await db.execute(query, (game_id, str(user_id)))
    return await db.fetchone() is not None

# --- Continuum ---
async def db_add_to_continuum(source_instance_id: int, user_id: Optional[int], *, game_id: Optional[int] = None, via_consortium: bool = False):
  query = """
    INSERT IGNORE INTO tongo_continuum (source_instance_id, thrown_by_user_id, game_id, added_via_consortium)
    VALUES (%s, %s, %s, %s)
  """
  async with AgimusDB() as db:
    await db.execute(query, (source_instance_id, user_id, game_id, via_consortium))

async def db_get_continuum_badge_info_prestige_pairs() -> set[tuple[int, int]]:
  """
  Returns all (badge_info_id, prestige_level) pairs currently in the continuum.
  """
  query = """
    SELECT b.badge_info_id, b.prestige_level
    FROM tongo_continuum t
    JOIN badge_instances b ON t.source_instance_id = b.id
  """
  async with AgimusDB(dictionary=True) as db:
    await db.execute(query)
    rows = await db.fetchall()
    return {(r['badge_info_id'], r['prestige_level']) for r in rows}


async def db_get_continuum_badge_info_ids_at_prestige(prestige: int | None = None) -> set[int]:
  sql = """
    SELECT DISTINCT b.badge_info_id
    FROM tongo_continuum t
    JOIN badge_instances b ON t.source_instance_id = b.id
  """
  params = []
  if prestige is not None:
    sql += " WHERE b.prestige_level = %s"
    params.append(prestige)

  async with AgimusDB(dictionary=True) as db:
    await db.execute(sql, params)
    rows = await db.fetchall()
    return {row['badge_info_id'] for row in rows}


async def db_get_grouped_continuum_badge_info_ids_by_prestige() -> set[tuple[int, int]]:
  query = """
    SELECT b.badge_info_id, b.prestige_level
    FROM tongo_continuum t
    JOIN badge_instances b ON t.source_instance_id = b.id
  """
  async with AgimusDB(dictionary=True) as db:
    await db.execute(query)
    rows = await db.fetchall()
    return {(row['badge_info_id'], row['prestige_level']) for row in rows}


async def db_remove_from_continuum(source_instance_id: int):
  query = """
    DELETE FROM tongo_continuum WHERE source_instance_id = %s
  """
  async with AgimusDB() as db:
    await db.execute(query, (source_instance_id,))


async def db_get_full_continuum_badges(*, cursor=None):
  """
  Retrieve enriched badge_instance records from the Tongo continuum.
  Includes the badge_info, instance, and crystal data, plus Tongo-specific fields:
    - source_instance_id: the original badge_instance_id thrown into the pot
    - thrown_by_user_id: who threw it in
  """
  query = f"""
    SELECT
      {BADGE_INSTANCE_COLUMNS},
      t_c.source_instance_id,
      t_c.thrown_by_user_id,
      t_c.game_id,
      t_c.added_via_consortium
    FROM tongo_continuum AS t_c
    JOIN badge_instances AS b ON t_c.source_instance_id = b.id
    JOIN badge_info AS b_i ON b.badge_info_id = b_i.id
    LEFT JOIN badge_crystals AS c ON b.active_crystal_id = c.id
    LEFT JOIN crystal_instances AS ci ON c.crystal_instance_id = ci.id
    LEFT JOIN crystal_types AS t ON ci.crystal_type_id = t.id
    ORDER BY b_i.badge_name ASC
  """
  if cursor is not None:
    await cursor.execute(query)
    return await cursor.fetchall()
  async with AgimusDB(dictionary=True) as db:
    await db.execute(query)
    return await db.fetchall()


async def db_get_consortium_tiers_for_game(game_id: int) -> set[int]:
  """
  Returns the set of prestige levels that have already received a Consortium badge
  during the given game.
  """
  query = """
    SELECT DISTINCT b.prestige_level
    FROM tongo_continuum t
    JOIN badge_instances b ON t.source_instance_id = b.id
    WHERE t.game_id = %s AND t.added_via_consortium = TRUE
  """
  async with AgimusDB(dictionary=True) as db:
    await db.execute(query, (game_id,))
    rows = await db.fetchall()
    return {row['prestige_level'] for row in rows}


async def db_get_last_n_game_ids(n: int = 3) -> list[int]:
  query = """
    SELECT id
    FROM tongo_games
    ORDER BY created_at DESC
    LIMIT %s
  """
  async with AgimusDB(dictionary=True) as db:
    await db.execute(query, (n,))
    rows = await db.fetchall()
    return [r['id'] for r in rows]

# -- Liquidation

async def db_liquidate_badge_instance(instance_id: int):
  # Fetch old owner (if any)
  query_owner = """
    SELECT owner_discord_id
    FROM badge_instances
    WHERE id = %s
  """
  async with AgimusDB(dictionary=True) as db:
    await db.execute(query_owner, (instance_id,))
    old = await db.fetchone()
    old_owner = old['owner_discord_id'] if old else None

  # Null ownership + set to 'liquidated'
  query_update = """
    UPDATE badge_instances
    SET owner_discord_id = NULL,
        status = 'liquidated'
    WHERE id = %s
  """
  async with AgimusDB() as db:
    await db.execute(query_update, (instance_id,))

  # Record history
  query_history = """
    INSERT INTO badge_instance_history (badge_instance_id, from_user_id, to_user_id, event_type)
    VALUES (%s, %s, NULL, 'liquidation')
  """
  async with AgimusDB() as db:
    await db.execute(query_history, (instance_id, old_owner))


# --- Rewards ---
async def db_add_game_reward(game_id: int, user_id: int, badge_instance_id: int, crystal_id: Optional[int] = None):
  query = """
    INSERT IGNORE INTO tongo_game_rewards (game_id, user_discord_id, badge_instance_id, crystal_id)
    VALUES (%s, %s, %s, %s)
  """
  async with AgimusDB() as db:
    await db.execute(query, (game_id, user_id, badge_instance_id, crystal_id))


async def db_get_rewards_for_game(game_id: int):
  query = """
    SELECT user_discord_id, badge_instance_id, crystal_id
    FROM tongo_game_rewards
    WHERE game_id = %s
  """
  async with AgimusDB(dictionary=True) as db:
    await db.execute(query, (game_id,))
    return await db.fetchall()


# --- "History" ---
async def db_get_throws_for_game(game_id: int, created_at: datetime) -> list[dict]:
  """
  Returns all badges thrown into the Tongo continuum during a specific game,
  reconstructed by matching `tongo_risk` events from badge_instance_history.

  Args:
    game_id (int): The ID of the Tongo game.
    created_at (datetime): The timestamp when the game was created.

  Returns:
    list[dict]: A list of dicts, each containing:
      - badge_instance_id
      - from_user_id
      - occurred_at
      - badge_name
  """
  query = """
    SELECT
      h.badge_instance_id,
      h.from_user_id,
      h.occurred_at,
      bi.badge_name
    FROM badge_instance_history AS h
    JOIN badge_instances AS b ON h.badge_instance_id = b.id
    JOIN badge_info AS bi ON b.badge_info_id = bi.id
    WHERE h.event_type = 'tongo_risk'
      AND h.occurred_at >= %s
      AND h.from_user_id IN (
        SELECT user_discord_id FROM tongo_game_players WHERE game_id = %s
      )
  """
  async with AgimusDB(dictionary=True) as db:
    await db.execute(query, (created_at, game_id))
    return await db.fetchall()

# --- Dividends ---
async def db_get_tongo_dividends(user_id: int) -> dict | None:
  sql = "SELECT * FROM tongo_dividends WHERE user_discord_id = %s"
  async with AgimusDB(dictionary=True) as db:
    await db.execute(sql, (user_id,))
    return await db.fetchone()

async def credit_tongo_dividends(db, user_id: str, amount: int):
  sql = """
    INSERT INTO tongo_dividends
    SET user_discord_id = %s,
        current_balance = %s,
        lifetime_earned = %s
    ON DUPLICATE KEY UPDATE
      current_balance = current_balance + %s,
      lifetime_earned = lifetime_earned + %s
  """
  await db.execute(sql, (user_id, amount, amount, amount, amount))


async def db_increment_tongo_dividends(user_id: int, amount: int = 1):
  async with AgimusDB() as db:
    await credit_tongo_dividends(db, str(user_id), amount)


# Tongo Admin Settings
async def db_get_tongo_settings() -> dict:
  async with AgimusDB(dictionary=True) as db:
    await db.execute("SELECT * FROM tongo_settings WHERE id = 1")
    return await db.fetchone()

async def db_set_tongo_block_new_games(value: bool):
  async with AgimusDB() as db:
    await db.execute(
      "UPDATE tongo_settings SET block_new_games = %s WHERE id = 1",
      (value,)
    )


async def grant_tongo_badge(db, user_id: str | None, badge_info_id: int, prestige: int, event: str, *, locked: bool) -> int:
  await db.execute("""
    INSERT INTO badge_instances (owner_discord_id, origin_user_id, badge_info_id, prestige_level, locked, status)
    VALUES (%s, %s, %s, %s, %s, 'active')
  """, (user_id, user_id, badge_info_id, prestige, locked))
  instance_id = db.cursor.lastrowid
  await db.execute("""
    INSERT INTO badge_instance_history (badge_instance_id, from_user_id, to_user_id, event_type)
    VALUES (%s, NULL, %s, %s)
  """, (instance_id, user_id, event))
  return instance_id


async def transfer_continuum_badge(db, instance_id: int, user_id: str, event: str, *, locked: bool):
  await db.execute("""
    UPDATE badge_instances SET owner_discord_id = %s, locked = %s
    WHERE id = %s AND active = TRUE AND owner_discord_id IS NULL
  """, (user_id, locked, instance_id))
  if db.cursor.rowcount != 1:
    raise RuntimeError(f"Tongo badge instance {instance_id} is no longer available.")
  await db.execute("DELETE FROM tongo_continuum WHERE source_instance_id = %s", (instance_id,))
  if db.cursor.rowcount != 1:
    raise RuntimeError(f"Badge instance {instance_id} is missing from the Tongo continuum.")
  await db.execute("""
    INSERT INTO badge_instance_history (badge_instance_id, from_user_id, to_user_id, event_type)
    VALUES (%s, NULL, %s, %s)
  """, (instance_id, user_id, event))


async def db_get_tongo_refund_users(game_id: int):
  async with AgimusDB(dictionary=True) as db:
    await db.execute("""
      SELECT user_discord_id FROM tongo_game_players WHERE game_id = %s
      UNION
      SELECT thrown_by_user_id FROM tongo_continuum
      WHERE game_id = %s AND thrown_by_user_id IS NOT NULL AND added_via_consortium = FALSE
      ORDER BY user_discord_id
    """, (game_id, game_id))
    return [row["user_discord_id"] for row in await db.fetchall()]


@dataclass
class TongoRefund:
  status: Literal["refunded", "closed", "conflict"]
  counts: dict[str, int] = field(default_factory=dict)
  conflict_instance: int | None = None


async def db_refund_tongo_players(game_id: int, user_ids: list[str]) -> TongoRefund:
  """Refund only unclaimed throws attributed to this game, including orphaned throws."""
  async with AgimusTransactionDB(dictionary=True) as db:
    await db.begin()
    await lock_tongo_table(db)
    await db.execute("""
      SELECT g.status, s.game_id AS paid FROM tongo_games g
      LEFT JOIN tongo_settlements s ON s.game_id = g.id WHERE g.id = %s FOR UPDATE OF g
    """, (game_id,))
    game = await db.fetchone()
    if not game or game["paid"] is not None or game["status"] in ("resolved", "in_progress"):
      await db.rollback()
      return TongoRefund("closed")

    counts = {}
    for user_id in sorted(set(map(str, user_ids))):
      await db.execute("""
        SELECT b.id, b.active, b.owner_discord_id, (w.badge_info_id IS NOT NULL AND bi.special = FALSE) AS wishlisted,
          EXISTS (SELECT 1 FROM badge_instances owned
            WHERE owned.owner_discord_id = %s AND owned.badge_info_id = b.badge_info_id
              AND owned.prestige_level = b.prestige_level AND owned.active = TRUE) AS already_owned
        FROM tongo_continuum tc
        JOIN badge_instances b ON b.id = tc.source_instance_id
        JOIN badge_info bi ON bi.id = b.badge_info_id
        LEFT JOIN badge_instances_wishlists w ON w.badge_info_id = b.badge_info_id AND w.user_discord_id = %s
        WHERE tc.game_id = %s AND tc.thrown_by_user_id = %s AND tc.added_via_consortium = FALSE
        ORDER BY b.id FOR UPDATE OF b, tc
      """, (user_id, user_id, game_id, user_id))
      badges = await db.fetchall()
      for badge in badges:
        if badge["already_owned"] or badge["owner_discord_id"] is not None or not badge["active"]:
          await db.rollback()
          return TongoRefund("conflict", conflict_instance=badge["id"])
        await transfer_continuum_badge(db, badge["id"], user_id, "admin", locked=bool(badge["wishlisted"]))
      await db.execute("DELETE FROM tongo_game_players WHERE game_id = %s AND user_discord_id = %s", (game_id, user_id))
      if db.cursor.rowcount or badges:
        counts[user_id] = len(badges)
    await db.commit()
    return TongoRefund("refunded", counts)


async def db_make_consortium_investment(game_id: int, badge_info_id: int, prestige: int) -> int | None:
  """Add the investment only while this game's table is accepting wagers."""
  async with AgimusTransactionDB(dictionary=True) as db:
    await db.begin()
    await lock_tongo_table(db)
    await db.execute(_GAME_SELECT + "WHERE g.id = %s FOR UPDATE", (TONGO_DURATION_SECONDS, game_id))
    game = await db.fetchone()
    if not game or game["status"] != "open" or game["seconds_remaining"] <= 0:
      await db.rollback()
      return None
    await db.execute("""
      SELECT 1 FROM tongo_continuum tc JOIN badge_instances b ON b.id = tc.source_instance_id
      WHERE b.prestige_level = %s AND (b.badge_info_id = %s OR (tc.game_id = %s AND tc.added_via_consortium))
      LIMIT 1
    """, (prestige, badge_info_id, game_id))
    if await db.fetchone():
      await db.rollback()
      return None
    instance_id = await grant_tongo_badge(db, None, badge_info_id, prestige, "tongo_consortium_investment", locked=False)
    await db.execute("""
      INSERT INTO tongo_continuum (source_instance_id, game_id, added_via_consortium)
      VALUES (%s, %s, TRUE)
    """, (instance_id, game_id))
    await db.commit()
    return instance_id
