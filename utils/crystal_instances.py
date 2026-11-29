import random
from datetime import datetime

from queries.crystal_instances import (
  MAX_REPLICATION_QUANTITY,
  db_get_crystal_by_id,
  db_get_crystal_rarity_weights,
  db_replicate_crystal_instances,
  db_select_random_crystal_type_by_rarity_rank,
)
from utils.database import AgimusDB

async def create_new_crystal_instance(user_discord_id: str, crystal_type_id: int, event_type: str = 'replicated') -> dict:
  """
  Creates a new available crystal_instance, logs the history, and returns the enriched instance.

  Args:
    user_discord_id (str): Discord user ID receiving the crystal
    crystal_type_id (int): ID from crystal_types
    event_type (str): One of the valid crystal_instance_history types

  Returns:
    dict: Full enriched crystal_instance joined with crystal_types and crystal_ranks
  """
  sql = """
    INSERT INTO crystal_instances (crystal_type_id, owner_discord_id, status)
    VALUES (%s, %s, 'available')
  """
  async with AgimusDB() as db:
    await db.execute(sql, (crystal_type_id, user_discord_id))
    instance_id = db.lastrowid

    sql = """
      INSERT INTO crystal_instance_history (crystal_instance_id, event_type, to_user_id)
      VALUES (%s, %s, %s)
    """
    await db.execute(sql, (instance_id, event_type, user_discord_id))

  return await db_get_crystal_by_id(instance_id)

async def attune_crystal_to_badge(crystal_instance_id: int, badge_instance_id: int):
  """
  Attaches a crystal_instance to a badge_instance permanently.

  Args:
    crystal_instance_id (int): The ID of the crystal_instance.
    badge_instance_id (int): The ID of the badge_instance to attune to.
  """
  async with AgimusDB() as db:
    sql = """
      INSERT INTO badge_crystals (badge_instance_id, crystal_instance_id)
      VALUES (%s, %s)
    """
    await db.execute(sql, (badge_instance_id, crystal_instance_id))

    sql = """
      UPDATE crystal_instances
      SET status = 'attuned',
        attached_to_instance_id = %s
      WHERE id = %s
    """
    await db.execute(sql, (badge_instance_id, crystal_instance_id))

    sql = """
      INSERT INTO crystal_instance_history (crystal_instance_id, event_type, to_user_id)
      VALUES (
        %s,
        'attuned',
        (SELECT owner_discord_id FROM badge_instances WHERE id = %s)
      )
    """
    await db.execute(sql, (crystal_instance_id, badge_instance_id))

async def transfer_crystal_instance(crystal_instance_id: int, to_user_discord_id: str, event_type: str = 'trade'):
  """
  Transfers a crystal_instance to a new user and logs the transfer in history.

  Args:
    crystal_instance_id (int): ID of the crystal_instances row.
    to_user_discord_id (str): Discord user ID receiving the crystal.
    event_type (str): One of the valid crystal_instance_history event types.
  """
  sql = """
    SELECT owner_discord_id
    FROM crystal_instances
    WHERE id = %s
  """
  async with AgimusDB(dictionary=True) as db:
    await db.execute(sql, (crystal_instance_id,))
    row = await db.fetchone()
    from_user_discord_id = row['owner_discord_id'] if row else None

  async with AgimusDB() as db:
    sql = """
      UPDATE crystal_instances
      SET owner_discord_id = %s
      WHERE id = %s
    """
    await db.execute(sql, (to_user_discord_id, crystal_instance_id))

    sql = """
      INSERT INTO crystal_instance_history (
        crystal_instance_id,
        from_user_id,
        to_user_id,
        event_type
      )
      VALUES (%s, %s, %s, %s)
    """
    await db.execute(sql, (crystal_instance_id, from_user_discord_id, to_user_discord_id, event_type))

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

# Used by cogs.crystals and cogs.tongo to reward Crystals based on Rarity Drop Chances
def weighted_random_choice(weight_map: dict[str, float]) -> str:
  """
  Returns a single key from the dict based on its weight.
  Keys are possible values, values are weights (drop chances).
  """
  choices = list(weight_map.keys())
  weights = list(weight_map.values())
  return random.choices(choices, weights=weights, k=1)[0]


async def replicate_crystals(user_discord_id: str, quantity: int) -> list[dict] | None:
  """Roll each crystal independently and redeem the batch in one transaction."""
  if not 1 <= quantity <= MAX_REPLICATION_QUANTITY:
    raise ValueError(f"Replication requires between 1 and {MAX_REPLICATION_QUANTITY} crystals.")

  ranks = await db_get_crystal_rarity_weights()
  weights = {r['rarity_rank']: float(r['drop_chance']) for r in ranks}
  crystal_type_ids = []
  for _ in range(quantity):
    rolled_rank = weighted_random_choice(weights)
    crystal_type = await db_select_random_crystal_type_by_rarity_rank(rolled_rank)
    if crystal_type is None:
      raise RuntimeError(f"No crystal types found for rarity rank {rolled_rank}.")
    crystal_type_ids.append(crystal_type['id'])

  return await db_replicate_crystal_instances(user_discord_id, crystal_type_ids)
