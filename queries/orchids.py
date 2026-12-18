"""Persistent Orchid balances and Echelon reward rolls."""
import secrets

from utils.database import AgimusTransactionDB


ORCHID_PRICE = 5
MAX_ORCHID_BALANCE = 2**32 - 1  # crystal_orchids.balance is an unsigned INT.
STARTER_ORCHIDS = 3
STARTER_GRANT = "v4.1.0-first-echelon-orchids"


def orchid_won(misses):
  # Same 20% quadratic starting curve as buffers, reaching certainty at five misses.
  return misses >= 5 or secrets.randbelow(1000) < 200 + 32 * misses ** 2


async def credit(db, owner, amount):
  await db.execute("""
    INSERT INTO crystal_orchids (user_discord_id, balance) VALUES (%s,%s)
    ON DUPLICATE KEY UPDATE balance = balance + %s
  """, (owner, amount, amount))


async def db_grant_tuvix_orchids(owner: str, amount: int, interaction_id: int):
  """Record a manual grant separately from Echelon rolls and Tongo purchases."""
  if amount < 1:
    return None, "Grant at least one Tuvix Orchid."

  grant_key = f"admin-orchids:{interaction_id}"
  async with AgimusTransactionDB(dictionary=True) as db:
    await db.begin()
    await db.execute("SELECT discord_id FROM users WHERE discord_id = %s FOR UPDATE", (owner,))
    if not await db.fetchone():
      await db.rollback()
      return None, "That user isn't registered with AGIMUS yet."

    await db.execute("""
      SELECT 1 FROM crystal_grant_receipts WHERE grant_key = %s AND user_discord_id = %s
    """, (grant_key, owner))
    if await db.fetchone():
      await db.rollback()
      return None, "This grant has already been applied."

    await db.execute("SELECT balance FROM crystal_orchids WHERE user_discord_id = %s FOR UPDATE", (owner,))
    wallet = await db.fetchone()
    total = (wallet["balance"] if wallet else 0) + amount
    if total > MAX_ORCHID_BALANCE:
      await db.rollback()
      return None, "That grant would exceed the maximum Tuvix Orchid balance."

    await credit(db, owner, amount)
    await db.execute("""
      INSERT INTO crystal_grant_receipts (grant_key, user_discord_id, granted_at)
      VALUES (%s, %s, CURRENT_TIMESTAMP)
    """, (grant_key, owner))
    await db.commit()
    return total, None


async def grant_starter_orchids(db, owner):
  """Claim the same one-time receipt as the v4.1.0 backfill inside the XP transaction."""
  await db.execute("""
    INSERT INTO crystal_grant_receipts (grant_key, user_discord_id)
    VALUES (%s, %s) ON DUPLICATE KEY UPDATE grant_key = %s
  """, (STARTER_GRANT, owner, STARTER_GRANT))
  await db.execute("""
    UPDATE crystal_grant_receipts SET granted_at = CURRENT_TIMESTAMP
    WHERE grant_key = %s AND user_discord_id = %s AND granted_at IS NULL
  """, (STARTER_GRANT, owner))
  if db.rowcount == 0:
    return
  await credit(db, owner, STARTER_ORCHIDS)
  # Only ordinary rolls have an echelon and contribute to the six-level guarantee.
  await db.execute("""
    INSERT INTO crystalix_events (user_discord_id, event_type, orchid_delta, echelon)
    VALUES (%s, 'level', %s, NULL)
  """, (owner, STARTER_ORCHIDS))


async def level_rolls(db, owner, first, last):
  """The XP transaction holds the owner lock across streak lookup, rolls and credit."""
  if first <= 1 <= last:
    await grant_starter_orchids(db, owner)
    first = 2
  if first > last:
    return []
  await db.execute("SELECT 1 FROM crystalix_catalog LIMIT 1")
  if not await db.fetchone():
    return []
  await db.execute("""
    SELECT echelon, orchid_delta FROM crystalix_events
    WHERE user_discord_id = %s AND echelon IS NOT NULL
    ORDER BY echelon DESC LIMIT 5
  """, (owner,))
  history = await db.fetchall()
  if history:
    first = max(first, history[0]["echelon"] + 1)
  misses = 0
  for row in history:
    if row["orchid_delta"]:
      break
    misses += 1
  rolls, wins = [], []
  for level in range(first, last + 1):
    won = orchid_won(misses)
    rolls.append((owner, level, int(won)))
    if won:
      wins.append(level)
    misses = 0 if won else misses + 1
  if rolls:
    await db.executemany("""
      INSERT INTO crystalix_events (user_discord_id, event_type, echelon, orchid_delta)
      VALUES (%s,'level',%s,%s)
    """, rolls)
  if wins:
    await credit(db, owner, len(wins))
  return wins
