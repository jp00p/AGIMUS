"""Shared replication rolls for Pattern Buffers and Tongo Dividends."""
import random
from dataclasses import dataclass

from queries.crystal_instances import (
  MAX_REPLICATION_QUANTITY,
  db_get_crystal_rarity_weights,
  db_replicate_crystal_instances,
  db_get_replication_type_by_name,
  db_select_random_crystal_type_by_rarity_rank,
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
