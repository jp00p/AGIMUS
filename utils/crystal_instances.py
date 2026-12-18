import random
from dataclasses import dataclass
from datetime import datetime

from queries.crystal_instances import (
  MAX_REPLICATION_QUANTITY,
  db_get_crystal_by_id,
  db_get_crystal_rarity_weights,
  db_replicate_crystal_instances,
  db_get_replication_type_by_name,
  db_select_random_crystal_type_by_rarity_rank,
)
from queries.crystal_auto_attach import insert_attachment
from queries.crystal_trades import LOOSE, cancel_trades_using_crystals, move_crystal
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


async def attune_crystal_to_badge(crystal_instance_id: int, badge_instance_id: int, owner_id, *,
                                  harmonize=False, expected_active=None, prestige=None, expected_mix=None):
  """Return the affected trades after attunement, or None when the selection is stale."""
  owner = str(owner_id)
  async with trade_transaction() as db:
    await lock_trade_users(db, owner)
    await db.execute("SELECT active_crystal_id, active_crystalix_id, prestige_level FROM badge_instances WHERE id = %s AND owner_discord_id = %s AND active FOR UPDATE",
                     (badge_instance_id, owner))
    badge = await db.fetchone()
    if not badge:
      return None
    if prestige is not None:
      if badge["active_crystalix_id"] != expected_mix or badge["prestige_level"] != prestige or badge["active_crystal_id"] != expected_active:
        return None
      await db.execute("SELECT crystal_autoharmonize FROM users WHERE discord_id = %s", (owner,))
      if bool((await db.fetchone())["crystal_autoharmonize"]) != harmonize:
        return None
    await db.execute(f"""
      SELECT ci.crystal_type_id FROM crystal_instances ci
      WHERE ci.id = %s AND ci.owner_discord_id = %s AND {LOOSE} FOR UPDATE
    """, (crystal_instance_id, owner))
    crystal = await db.fetchone()
    if not crystal:
      return None
    await db.execute("""
      SELECT bc.id FROM badge_crystals bc JOIN crystal_instances ci ON ci.id = bc.crystal_instance_id
      WHERE bc.badge_instance_id = %s AND bc.status <> 'detached' AND ci.crystal_type_id = %s LIMIT 1
    """, (badge_instance_id, crystal["crystal_type_id"]))
    if await db.fetchone():
      return None
    await insert_attachment(db.cursor, owner, crystal_instance_id, badge_instance_id, harmonize=harmonize)
    return await cancel_trades_using_crystals(db, [crystal_instance_id])


async def change_harmonization(owner_id, badge_id, prestige, expected_active, link_id, *, expected_mix=None):
  """Change only the reviewed badge, and only to one of its current attachments."""
  async with trade_transaction() as db:
    await lock_trade_users(db, owner_id)
    await db.execute("""
      UPDATE badge_instances b
      LEFT JOIN badge_crystals bc ON bc.badge_instance_id = b.id AND bc.id = %s AND bc.status='attached'
      SET b.active_crystal_id = %s, b.active_crystalix_id = NULL
      WHERE b.id = %s AND b.active AND b.owner_discord_id = %s AND b.prestige_level = %s
        AND b.active_crystalix_id <=> %s AND b.active_crystal_id <=> %s AND (%s IS NULL OR bc.id IS NOT NULL)
    """, (link_id, link_id, badge_id, str(owner_id), prestige, expected_mix, expected_active, link_id))
    return db.cursor.rowcount == 1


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

# Used by cogs.crystals and cogs.tongo to reward Crystals based on Rarity Drop Chances
def weighted_random_choice(weight_map: dict[str, float]) -> str:
  """
  Returns a single key from the dict based on its weight.
  Keys are possible values, values are weights (drop chances).
  """
  choices = list(weight_map.keys())
  weights = list(weight_map.values())
  return random.choices(choices, weights=weights, k=1)[0]


@dataclass(frozen=True)
class ReplicationOverride:
  crystal_name: str
  chance: float
  user_ids: frozenset[str] = frozenset()
  role_ids: frozenset[int] = frozenset()

  def matches(self, user_id: str, member_role_ids: frozenset[int]) -> bool:
    return user_id in self.user_ids or not self.role_ids.isdisjoint(member_role_ids)


# The first matching rule reserves its exact probability. Rules do not stack.
REPLICATION_OVERRIDES = (
  ReplicationOverride("Cronchy Crystal", 0.10, user_ids=frozenset({"681142740679000082"})),
)


async def roll_replicated_crystal(user_discord_id: str, rarity_weights: dict, *, role_ids: frozenset[int] = frozenset(), cursor=None) -> dict:
  excluded_name = None
  rule = next((r for r in REPLICATION_OVERRIDES if r.matches(str(user_discord_id), role_ids)), None)
  if rule is not None:
    name, chance = rule.crystal_name, rule.chance
    if random.random() < chance:
      crystal = await db_get_replication_type_by_name(name, cursor=cursor)
      if crystal is None:
        raise RuntimeError(f"Missing configured replication crystal: {name}.")
      return crystal
    excluded_name = name

  rank = weighted_random_choice(rarity_weights)
  crystal = await db_select_random_crystal_type_by_rarity_rank(rank, cursor=cursor, exclude_name=excluded_name)
  if crystal is None:
    raise RuntimeError(f"No eligible crystal types found for rarity rank {rank}.")
  return crystal


async def replicate_crystals(user_discord_id: str, quantity: int, *, role_ids: frozenset[int] = frozenset()) -> list[dict] | None:
  """Roll each crystal independently and redeem the batch in one transaction."""
  if not 1 <= quantity <= MAX_REPLICATION_QUANTITY:
    raise ValueError(f"Replication requires between 1 and {MAX_REPLICATION_QUANTITY} Crystals.")

  ranks = await db_get_crystal_rarity_weights()
  weights = {r['rarity_rank']: float(r['drop_chance']) for r in ranks}
  crystal_type_ids = []
  for _ in range(quantity):
    crystal_type = await roll_replicated_crystal(user_discord_id, weights, role_ids=role_ids)
    crystal_type_ids.append(crystal_type['id'])

  return await db_replicate_crystal_instances(user_discord_id, crystal_type_ids)
