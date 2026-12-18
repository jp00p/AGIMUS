import random
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Literal

from queries.orchids import ORCHID_PRICE, credit
from queries.crystal_instances import (
  db_increment_user_crystal_buffer,
  db_mint_replicated_crystal,
)
from queries.tongo import (
  TONGO_DURATION_SECONDS,
  credit_tongo_dividends,
  db_get_full_continuum_badges,
  grant_tongo_badge,
  lock_tongo_table,
  transfer_continuum_badge,
)
from queries.wishlists import db_get_active_wants
from utils.crystal_instances import roll_replicated_crystal
from utils.database import AgimusTransactionDB


MINIMUM_AVARICE_QUOTIENT = 21
MINIMUM_LIQUIDATION_CONTINUUM = 25
MINIMUM_LIQUIDATION_PLAYERS = 5
DIVIDEND_REWARDS = {
  "buffer": {"cost": 3, "label": "Crystal Pattern Buffer"},
  "orchid": {"cost": ORCHID_PRICE, "label": "Tuvix Orchid"},
  "wishlist": {"cost": 7, "label": "Guaranteed Wishlist Badge"},
  "replication": {"cost": 11, "label": "Ferengi Crystal Replicator Override"},
}


@dataclass
class TongoRedemption:
  status: Literal["redeemed", "already_redeemed", "insufficient", "no_wants", "too_few_wants"]
  balance: int
  instance_id: int | None = None
  reward_type: str | None = None


async def db_redeem_tongo_dividends(user_id: int, message_id: int, reward_type: str, *, role_ids: frozenset[int] = frozenset()) -> TongoRedemption:
  cost = DIVIDEND_REWARDS[reward_type]["cost"]
  uid = str(user_id)
  async with AgimusTransactionDB(dictionary=True) as db:
    await db.begin()
    # Settlements also credit dividends and change badge ownership. Use the same lock order.
    await lock_tongo_table(db)
    await db.execute("SELECT current_balance FROM tongo_dividends WHERE user_discord_id = %s FOR UPDATE", (uid,))
    record = await db.fetchone()
    balance = record["current_balance"] if record else 0
    await db.execute("SELECT reward_type FROM tongo_dividend_redemptions WHERE message_id = %s", (message_id,))
    previous = await db.fetchone()
    if previous:
      await db.rollback()
      return TongoRedemption("already_redeemed", balance, reward_type=previous["reward_type"])
    if balance < cost:
      await db.rollback()
      return TongoRedemption("insufficient", balance)

    badge_id = crystal_id = None
    if reward_type == "buffer":
      await db_increment_user_crystal_buffer(uid, cursor=db.cursor)
    elif reward_type == "orchid":
      await credit(db, uid, 1)
      await db.execute("""
        INSERT INTO crystalix_events (user_discord_id, event_type, orchid_delta, interaction_id)
        VALUES (%s, 'purchase', 1, %s)
      """, (uid, message_id))
    elif reward_type == "wishlist":
      await db.execute("SELECT current_prestige_tier FROM echelon_progress WHERE user_discord_id = %s FOR UPDATE", (uid,))
      progress = await db.fetchone()
      prestige = progress["current_prestige_tier"] if progress else 0
      wants = await db_get_active_wants(uid, prestige, cursor=db.cursor)
      if len(wants) < MINIMUM_AVARICE_QUOTIENT:
        await db.rollback()
        return TongoRedemption("too_few_wants" if wants else "no_wants", balance)
      badge_id = await grant_tongo_badge(db, uid, random.choice(wants)["badge_info_id"], prestige, "dividend_reward", locked=True)
    else:
      # Ferengi replication uses Rare+ weights for its ordinary rarity roll.
      crystal_type = await roll_replicated_crystal(uid, {3: 60, 4: 25, 5: 12, 6: 3}, role_ids=role_ids, cursor=db.cursor)
      crystal_id = await db_mint_replicated_crystal(db.cursor, uid, crystal_type["id"])

    await db.execute("UPDATE tongo_dividends SET current_balance = current_balance - %s WHERE user_discord_id = %s", (cost, uid))
    await db.execute("""
      INSERT INTO tongo_dividend_redemptions (message_id, user_discord_id, reward_type, cost, badge_instance_id, crystal_instance_id)
      VALUES (%s, %s, %s, %s, %s, %s)
    """, (message_id, uid, reward_type, cost, badge_id, crystal_id))
    await db.commit()
    return TongoRedemption("redeemed", balance - cost, badge_id or crystal_id, reward_type)


@dataclass
class TongoSettlement:
  status: Literal["cancelled", "resolved"]
  # Each player keeps a place in the distribution even if their entire award is dividends.
  badges: dict[int, list[dict]] = field(default_factory=dict)
  wishlists: dict[int, set[str]] = field(default_factory=dict)
  remaining: list[dict] = field(default_factory=list)
  liquidation: dict | None = None


def _distribute_badges(players, inventory, pot):
  """Take turns in shuffled order, awarding at most three eligible badges per player."""
  by_player = {uid: [] for uid in players}
  turns = list(players)
  random.shuffle(turns)
  deck = list(pot)
  random.shuffle(deck)
  # Owned pairs include badges already allocated earlier in this draw.
  for _ in range(3):
    for uid in turns:
      for index, badge in enumerate(deck):
        pair = (badge["badge_info_id"], badge["prestige_level"])
        if pair[1] <= players[uid] and pair not in inventory[uid]:
          by_player[uid].append(deck.pop(index))
          inventory[uid].add(pair)
          break
  return by_player


async def _liquidate(db, game_id, players, remaining):
  if len(remaining) < MINIMUM_LIQUIDATION_CONTINUUM or len(players) < MINIMUM_LIQUIDATION_PLAYERS or random.random() > 0.33:
    return None

  # Protect Consortium investments from the most recent three games.
  await db.execute("SELECT id FROM tongo_games ORDER BY created_at DESC, id DESC LIMIT 3")
  recent = {row["id"] for row in await db.fetchall()}
  available = [b for b in remaining if not (b["added_via_consortium"] and b["game_id"] in recent)]
  if len(available) < 3:
    return None
  candidates = list(players)
  random.shuffle(candidates)
  for uid in candidates:
    wants = await db_get_active_wants(str(uid), players[uid], cursor=db.cursor)
    if len(wants) < MINIMUM_AVARICE_QUOTIENT // 3:
      continue
    reward = random.choice(wants)
    instance_id = await grant_tongo_badge(db, str(uid), reward["badge_info_id"], players[uid], "liquidation_endowment", locked=True)
    await db.execute("""
      INSERT INTO tongo_game_rewards (game_id, user_discord_id, badge_instance_id) VALUES (%s, %s, %s)
    """, (game_id, str(uid), instance_id))
    removed = random.sample(available, 3)
    for badge in removed:
      bid = badge["source_instance_id"]
      await db.execute("""
        UPDATE badge_instances SET status = 'liquidated', owner_discord_id = NULL
        WHERE id = %s AND owner_discord_id IS NULL AND active = TRUE
      """, (bid,))
      if db.cursor.rowcount != 1:
        raise RuntimeError(f"Tongo liquidation badge {bid} is no longer available.")
      await db.execute("DELETE FROM tongo_continuum WHERE source_instance_id = %s", (bid,))
      await db.execute("""
        INSERT INTO badge_instance_history (badge_instance_id, from_user_id, to_user_id, event_type)
        VALUES (%s, NULL, NULL, 'liquidation')
      """, (bid,))
      remaining.remove(badge)
    return {"beneficiary_id": uid, "beneficiary_reward_id": instance_id, "tongo_badges_to_remove": removed}
  return None


async def db_settle_tongo_game(game_id: int, *, force: bool = False) -> TongoSettlement | None:
  """Claim this round and commit all awards and its final state before Discord delivery."""
  async with AgimusTransactionDB(dictionary=True) as db:
    await db.begin()
    await lock_tongo_table(db)
    await db.execute("""
      UPDATE tongo_games g SET status = 'in_progress'
      WHERE id = %s AND status = 'open'
        AND (%s OR TIMESTAMPADD(SECOND, %s, created_at) <= CURRENT_TIMESTAMP)
        AND NOT EXISTS (SELECT 1 FROM tongo_settlements s WHERE s.game_id = g.id)
    """, (game_id, force, TONGO_DURATION_SECONDS))
    if db.cursor.rowcount != 1:
      await db.rollback()
      return None

    await db.execute("""
      SELECT p.user_discord_id, COALESCE(e.current_prestige_tier, 0) AS tier
      FROM tongo_game_players p LEFT JOIN echelon_progress e ON e.user_discord_id = p.user_discord_id
      WHERE p.game_id = %s ORDER BY p.joined_at, p.user_discord_id
    """, (game_id,))
    players = {int(p["user_discord_id"]): p["tier"] for p in await db.fetchall()}
    if not players or (len(players) < 2 and not force):
      await db.execute("UPDATE tongo_games SET status = 'cancelled' WHERE id = %s", (game_id,))
      await db.commit()
      return TongoSettlement("cancelled")

    await db.execute("""
      SELECT b.owner_discord_id, b.badge_info_id, b.prestige_level FROM badge_instances b
      JOIN tongo_game_players p ON p.user_discord_id = b.owner_discord_id
      WHERE p.game_id = %s AND b.active = TRUE
    """, (game_id,))
    inventories = defaultdict(set)
    for b in await db.fetchall():
      inventories[int(b["owner_discord_id"])].add((b["badge_info_id"], b["prestige_level"]))

    # Build wishlist snapshots before any transfers take place.
    await db.execute("""
      SELECT w.user_discord_id, bi.badge_filename FROM badge_instances_wishlists w
      JOIN tongo_game_players p ON p.user_discord_id = w.user_discord_id
      JOIN badge_info bi ON bi.id = w.badge_info_id WHERE p.game_id = %s
    """, (game_id,))
    wishes = defaultdict(set)
    for row in await db.fetchall():
      wishes[int(row["user_discord_id"])].add(row["badge_filename"])

    pot = await db_get_full_continuum_badges(cursor=db.cursor)
    awards = _distribute_badges(players, inventories, pot)
    awarded_ids = set()
    for uid, badges in awards.items():
      for badge in badges:
        bid = badge["source_instance_id"]
        await transfer_continuum_badge(db, bid, str(uid), "tongo_reward", locked=False)
        await db.execute("""
          INSERT INTO tongo_game_rewards (game_id, user_discord_id, badge_instance_id) VALUES (%s, %s, %s)
        """, (game_id, str(uid), bid))
        badge.update(owner_discord_id=str(uid), locked=False)
        awarded_ids.add(bid)
      if len(badges) < 3:
        await credit_tongo_dividends(db, str(uid), 3 - len(badges))

    remaining = [b for b in pot if b["source_instance_id"] not in awarded_ids]
    liquidation = await _liquidate(db, game_id, players, remaining)
    await db.execute("INSERT INTO tongo_settlements (game_id, settled_at) VALUES (%s, CURRENT_TIMESTAMP)", (game_id,))
    await db.execute("UPDATE tongo_games SET status = 'resolved' WHERE id = %s", (game_id,))
    await db.commit()
    return TongoSettlement("resolved", awards, wishes, remaining, liquidation)
