from contextlib import asynccontextmanager

from utils.database import AgimusTransactionDB


def placeholders(values):
  return ", ".join(["%s"] * len(values))


class TradeConflict(ValueError):
  """The requested action no longer matches the current trade or inventory."""


@asynccontextmanager
async def trade_transaction():
  conflict = None
  async with AgimusTransactionDB(dictionary=True) as db:
    await db.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
    await db.begin()
    try:
      yield db
    except TradeConflict as exc:
      await db.rollback()
      conflict = exc
    else:
      await db.commit()
  if conflict is not None:
    raise conflict


async def lock_trade_users(db, *user_ids):
  """Serialize inventory and draft changes involving the same Discord accounts."""
  users = {}
  for user_id in sorted({str(user_id) for user_id in user_ids}):
    await db.execute("SELECT discord_id, xp_enabled FROM users WHERE discord_id = %s FOR UPDATE", (user_id,))
    user = await db.fetchone()
    if not user:
      raise TradeConflict("Both traders need to be registered with AGIMUS.")
    users[user_id] = user
  return users
