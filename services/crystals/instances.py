"""Create, transfer and record individual Crystal copies."""
from datetime import datetime

from queries.crystal_instances import db_get_crystal_by_id
from queries.crystal_trades import cancel_trades_using_crystals, move_crystal
from queries.trade_transactions import TradeConflict, lock_trade_users, trade_transaction
from utils.database import AgimusDB


async def create_new_crystal_instance(user_discord_id: str, crystal_type_id: int, event_type: str = 'replicated', *, cursor=None) -> dict:
  """
  Creates a new available crystal_instance, logs the history, and returns the enriched instance.

  Args:
    user_discord_id (str): Discord user ID receiving the crystal
    crystal_type_id (int): ID from crystal_types
    event_type (str): One of the valid crystal_instance_history types

  Returns:
    dict: Full enriched crystal_instance joined with crystal_types and crystal_ranks
  """
  if cursor is None:
    async with trade_transaction() as db:
      return await create_new_crystal_instance(user_discord_id, crystal_type_id, event_type, cursor=db.cursor)
  await cursor.execute("""
    INSERT INTO crystal_instances (crystal_type_id, owner_discord_id, status)
    VALUES (%s, %s, 'available')
  """, (crystal_type_id, user_discord_id))
  instance_id = cursor.lastrowid
  await cursor.execute("""
    INSERT INTO crystal_instance_history (crystal_instance_id, event_type, to_user_id)
    VALUES (%s, %s, %s)
  """, (instance_id, event_type, user_discord_id))
  return await db_get_crystal_by_id(instance_id, cursor=cursor)


async def transfer_crystal_instance(crystal_instance_id: int, to_user_discord_id: str, event_type: str = 'trade'):
  """
  Transfers a crystal_instance to a new user and logs the transfer in history.

  Args:
    crystal_instance_id (int): ID of the crystal_instances row.
    to_user_discord_id (str): Discord user ID receiving the crystal.
    event_type (str): One of the valid crystal_instance_history event types.
  """
  new_owner = str(to_user_discord_id)
  async with trade_transaction() as db:
    await db.execute("SELECT owner_discord_id FROM crystal_instances WHERE id = %s", (crystal_instance_id,))
    row = await db.fetchone()
    if not row:
      raise TradeConflict("That Crystal copy no longer exists.")
    old_owner = row["owner_discord_id"]
    if old_owner == new_owner:
      return
    users = [new_owner] if old_owner is None else [old_owner, new_owner]
    await lock_trade_users(db, *users)
    await move_crystal(db, crystal_instance_id, old_owner, new_owner, event_type)
    await cancel_trades_using_crystals(db, [crystal_instance_id])


async def log_crystal_instance_history(
  crystal_instance_id: int,
  event_type: str,
  to_user_id: str | None = None,
  from_user_id: str | None = None,
  occurred_at: datetime | None = None
):
  """
  Logs an event to crystal_instance_history.

  Args:
    crystal_instance_id (int): ID of the crystal_instances row.
    event_type (str): e.g. 'replicated', 'trade', 'attuned'
    to_user_id (str | None): The user receiving the crystal (if applicable)
    from_user_id (str | None): The user giving the crystal (if applicable)
    occurred_at (datetime | None): Optional manual timestamp
  """
  sql = """
    INSERT INTO crystal_instance_history (
      crystal_instance_id,
      event_type,
      from_user_id,
      to_user_id,
      occurred_at
    )
    VALUES (%s, %s, %s, %s, %s)
  """
  async with AgimusDB() as db:
    await db.execute(
      sql,
      (
        crystal_instance_id,
        event_type,
        from_user_id,
        to_user_id,
        occurred_at or datetime.utcnow()
      )
    )
