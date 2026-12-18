from dataclasses import dataclass

from queries.crystal_trades import LOOSE
from queries.trade_transactions import TradeConflict, lock_trade_users, placeholders, trade_transaction
from utils.database import AgimusDB


SET_FILTERS = {
  "affiliation": "EXISTS (SELECT 1 FROM badge_affiliation a WHERE a.badge_filename = i.badge_filename AND a.affiliation_name = %s)",
  "franchise": "i.franchise = %s",
  "time_period": "i.time_period = %s",
  "type": "EXISTS (SELECT 1 FROM badge_type bt WHERE bt.badge_filename = i.badge_filename AND bt.type_name = %s)",
}

RESERVED = """
  EXISTS (SELECT 1 FROM trade_offered_crystal_instances line
    JOIN crystal_instance_trades t ON t.id = line.trade_id
    WHERE line.crystal_instance_id = ci.id AND t.status IN ('pending','active'))
  OR EXISTS (SELECT 1 FROM trade_requested_crystal_instances line
    JOIN crystal_instance_trades t ON t.id = line.trade_id
    WHERE line.crystal_instance_id = ci.id AND t.status IN ('pending','active'))
  OR EXISTS (SELECT 1 FROM crystal_rematerialization_items line
    JOIN crystal_rematerializations s ON s.id = line.rematerialization_id
    WHERE line.crystal_instance_id = ci.id AND s.status = 'active')
"""


@dataclass(frozen=True)
class BadgeSet:
  prestige: int
  category: str
  selection: str

  @classmethod
  def from_rule(cls, rule):
    return cls(rule["prestige_level"], rule["category"], rule["selection"])


async def set_rows(db, owner, scope, type_id=None):
  await db.execute(f"""
    SELECT i.id AS badge_info_id, i.badge_name, i.badge_filename, i.special,
      b.id AS badge_instance_id, b.id IS NOT NULL AS in_user_collection,
      b.locked, b.active_crystal_id AS crystal_id, b.active_crystalix_id,
      IF(b.active_crystalix_id IS NULL, ct.effect, (SELECT x.effect FROM crystalix_display x WHERE x.id=b.active_crystalix_id)) AS crystal_effect,
      %s AS prestige_level,
      (SELECT IF(a.status='attached',a.id,0) FROM badge_crystals a JOIN crystal_instances ci ON ci.id = a.crystal_instance_id
        WHERE a.badge_instance_id = b.id AND a.status <> 'detached' AND ci.crystal_type_id = %s ORDER BY a.id LIMIT 1) AS attached
    FROM badge_info i
    LEFT JOIN badge_instances b ON b.badge_info_id = i.id AND b.owner_discord_id = %s
      AND b.active AND b.prestige_level = %s
    LEFT JOIN badge_crystals current_link ON current_link.id = b.active_crystal_id
    LEFT JOIN crystal_instances current_ci ON current_ci.id = current_link.crystal_instance_id
    LEFT JOIN crystal_types ct ON ct.id = current_ci.crystal_type_id
    WHERE {SET_FILTERS[scope.category]} ORDER BY i.badge_name, i.id
  """, (scope.prestige, type_id, owner, scope.prestige, scope.selection))
  rows = list(await db.fetchall())
  for row in rows:
    row["in_user_collection"] = bool(row["in_user_collection"])
  return rows


async def catalog(owner):
  async with AgimusDB(dictionary=True) as db:
    await db.execute(f"""
      SELECT t.id, t.name, t.effect, t.icon, t.description, r.emoji, r.name AS rarity, r.rarity_rank AS rank_value,
        (SELECT COUNT(*) FROM crystal_instances ci WHERE ci.crystal_type_id = t.id
          AND ci.owner_discord_id = %s AND {LOOSE} AND NOT ({RESERVED})) AS copies
      FROM crystal_types t JOIN crystal_ranks r ON r.rarity_rank = t.rarity_rank
      ORDER BY r.rarity_rank DESC, t.name
    """, (owner,))
    return list(await db.fetchall())


async def rules_for(db, owner):
  await db.execute("""
    SELECT r.*, t.name FROM crystal_auto_attach_rules r JOIN crystal_types t ON t.id = r.crystal_type_id
    WHERE r.user_discord_id = %s ORDER BY r.id
  """, (owner,))
  return list(await db.fetchall())


async def loose_copies(db, owner, type_id):
  await db.execute(f"""
    SELECT ci.id, ({RESERVED}) AS reserved FROM crystal_instances ci
    WHERE ci.owner_discord_id = %s AND ci.crystal_type_id = %s AND {LOOSE} ORDER BY ci.id
  """, (owner, type_id))
  return list(await db.fetchall())


@dataclass
class Plan:
  rows: list
  pairs: list
  switches: list
  available: int
  reserved: int
  targets: int
  prior: dict | None

  def signature(self):
    return (self.pairs, self.switches, (self.prior["id"], self.prior["harmonize"]) if self.prior else None)


def make_plan(rows, copies, prior, *, bulk, existing, harmonize):
  loose = [c["id"] for c in copies if not c["reserved"]]
  targets = [b for b in rows if b["in_user_collection"] and b["attached"] is None]
  pairs = [(c, b["badge_instance_id"], b["crystal_id"] if harmonize else None)
           for c, b in zip(loose, targets)] if bulk else []
  switches = [(b["badge_instance_id"], b["attached"], b["crystal_id"]) for b in rows
              if existing and not b.get("active_crystalix_id") and b["attached"] and b["crystal_id"] != b["attached"]]
  return Plan(rows, pairs, switches, len(loose), len(copies) - len(loose), len(targets), prior)


async def read_plan(db, owner, scope, type_id, *, bulk, existing, harmonize):
  rules = await rules_for(db, owner)
  prior = next((r for r in rules if r["crystal_type_id"] == type_id), None)
  return make_plan(await set_rows(db, owner, scope, type_id), await loose_copies(db, owner, type_id),
                   prior, bulk=bulk, existing=existing, harmonize=harmonize)


async def lock_instances(db, table, ids):
  ids = sorted(set(ids))
  if ids:
    await db.execute(f"SELECT id FROM {table} WHERE id IN ({placeholders(ids)}) ORDER BY id FOR UPDATE", ids)
    await db.fetchall()


async def lock_plan(db, plan):
  await lock_instances(db, "badge_instances", [b for _, b, _ in plan.pairs] + [b for b, _, _ in plan.switches])
  await lock_instances(db, "crystal_instances", [c for c, _, _ in plan.pairs])


async def insert_attachment(db, owner, crystal, badge, harmonize):
  """The caller holds the badge and crystal locks and has checked ownership and eligibility."""
  await db.execute("INSERT INTO badge_crystals (badge_instance_id, crystal_instance_id) VALUES (%s, %s)", (badge, crystal))
  link = db.lastrowid
  await db.execute("UPDATE crystal_instances SET status = 'attuned', attached_to_instance_id = %s WHERE id = %s", (badge, crystal))
  await db.execute("INSERT INTO crystal_instance_history (crystal_instance_id, event_type, to_user_id) VALUES (%s, 'attuned', %s)", (crystal, owner))
  if harmonize:
    await db.execute("UPDATE badge_instances SET active_crystal_id = %s WHERE id = %s AND active_crystalix_id IS NULL", (link, badge))
  return link


async def set_waiting(db, rule, waiting, *, filled=False):
  if bool(rule["waiting"]) != waiting:
    await db.execute("UPDATE crystal_auto_attach_rules SET waiting = %s WHERE id = %s", (waiting, rule["id"]))
  if waiting and (not rule["waiting"] or filled):
    await db.execute("INSERT INTO crystal_auto_attach_notices (rule_id) VALUES (%s)", (rule["id"],))


async def apply_review(owner, scope, type_id, expected, *, bulk, existing, harmonize, save):
  options = dict(bulk=bulk, existing=existing, harmonize=harmonize)
  async with trade_transaction() as tx:
    await lock_trade_users(tx, owner)
    db = tx.cursor
    await lock_plan(db, expected)
    plan = await read_plan(db, owner, scope, type_id, **options)
    if plan.signature() != expected.signature() or not plan.rows:
      raise TradeConflict("Your inventory, displayed effects, or rule changed. Review the refreshed counts and confirm again.")
    for crystal, badge, _ in plan.pairs:
      await insert_attachment(db, owner, crystal, badge, harmonize)
    for badge, link, _ in plan.switches:
      await db.execute("UPDATE badge_instances SET active_crystal_id = %s WHERE id = %s AND active_crystalix_id IS NULL", (link, badge))
    prior = plan.prior
    if save and prior and BadgeSet.from_rule(prior) == scope:
      await db.execute("UPDATE crystal_auto_attach_rules SET harmonize = %s WHERE id = %s", (harmonize, prior["id"]))
    elif save:
      if prior:
        await db.execute("DELETE FROM crystal_auto_attach_rules WHERE id = %s", (prior["id"],))
      await db.execute("""
        INSERT INTO crystal_auto_attach_rules (user_discord_id, crystal_type_id, prestige_level, category, selection, harmonize)
        VALUES (%s,%s,%s,%s,%s,%s)
      """, (owner, type_id, scope.prestige, scope.category, scope.selection, harmonize))
      prior = {"id": db.lastrowid, "waiting": False}
    if prior and (save or BadgeSet.from_rule(prior) == scope):
      await set_waiting(db, prior, plan.targets == len(plan.pairs), filled=bool(plan.pairs))
    return plan


async def stop_rule(owner, rule_id):
  async with trade_transaction() as tx:
    await lock_trade_users(tx, owner)
    await tx.execute("DELETE FROM crystal_auto_attach_rules WHERE user_discord_id = %s AND id = %s", (owner, rule_id))
    return bool(tx.cursor.rowcount)


def event_pairs(rows, copies, arrivals, gained):
  loose = [c["id"] for c in copies if not c["reserved"]]
  targets = [r["badge_instance_id"] for r in rows if r["in_user_collection"] and r["attached"] is None]
  # Incoming copies fill any eligible badge. Existing copies fill newly acquired badges.
  pairs = list(zip((c for c in loose if c in arrivals), targets))
  used = {c for c, _ in pairs}
  pairs.extend(zip((c for c in loose if c not in used), (b for b in targets[len(pairs):] if b in gained)))
  return pairs, len(targets)


async def process_inventory(owner, *, limit=200):
  async with trade_transaction() as tx:
    # Inventory events can include historical owners no longer registered.
    await tx.execute("SELECT discord_id FROM users WHERE discord_id = %s FOR UPDATE", (owner,))
    await tx.fetchone()
    db = tx.cursor
    await db.execute("""
      SELECT * FROM crystal_auto_attach_events WHERE user_discord_id = %s ORDER BY id LIMIT %s FOR UPDATE
    """, (owner, limit))
    events = list(await db.fetchall())
    return await consume_events(db, owner, events)


async def consume_events(db, owner, events):
  destinations = {}
  if not events:
    return destinations
  for rule in await rules_for(db, owner):
    relevant = [e for e in events if e["occurred_at"] >= rule["enabled_at"]]
    if not relevant:
      continue
    arrivals = {e["instance_id"] for e in relevant if e["kind"] == "crystal"}
    gained = {e["instance_id"] for e in relevant if e["kind"] == "badge"}
    scope = BadgeSet.from_rule(rule)
    type_id = rule["crystal_type_id"]
    async def candidates():
      return event_pairs(await set_rows(db, owner, scope, type_id), await loose_copies(db, owner, type_id), arrivals, gained)
    pairs, targets = await candidates()
    if pairs:
      await lock_instances(db, "badge_instances", [b for _, b in pairs])
      await lock_instances(db, "crystal_instances", [c for c, _ in pairs])
      current, targets = await candidates()
      # A concurrent ownership change produces its own durable badge event.
      # Only apply pairs whose badge and crystal were locked above.
      locked = set(pairs)
      if any(pair not in locked for pair in current):
        raise TradeConflict("Badge ownership changed during Auto Attach. Retry this inventory batch.")
      pairs = current
    for crystal, badge in pairs:
      await insert_attachment(db, owner, crystal, badge, rule["harmonize"])
      destinations[crystal] = (scope.selection, len(pairs) == targets)
    await set_waiting(db, rule, len(pairs) == targets, filled=bool(pairs))
  ids = [e["id"] for e in events]
  await db.execute(f"DELETE FROM crystal_auto_attach_events WHERE id IN ({placeholders(ids)})", ids)
  return destinations


async def pending_owners():
  async with AgimusDB(dictionary=True) as db:
    await db.execute("SELECT user_discord_id FROM crystal_auto_attach_events GROUP BY user_discord_id ORDER BY MIN(id) LIMIT 80")
    return [r["user_discord_id"] for r in await db.fetchall()]


async def claim_notice():
  async with trade_transaction() as tx:
    await tx.execute("""
      SELECT id, rule_id FROM crystal_auto_attach_notices WHERE available_at <= NOW()
      ORDER BY available_at, id LIMIT 1 FOR UPDATE SKIP LOCKED
    """)
    notice = await tx.fetchone()
    if not notice:
      return None
    await tx.execute("UPDATE crystal_auto_attach_notices SET available_at = NOW() + INTERVAL 5 MINUTE WHERE id = %s", (notice["id"],))
    await tx.execute("""
      SELECT r.*, t.name, u.receive_notifications FROM crystal_auto_attach_rules r
      JOIN crystal_types t ON t.id = r.crystal_type_id JOIN users u ON u.discord_id = r.user_discord_id
      WHERE r.id = %s
    """, (notice["rule_id"],))
    return {**await tx.fetchone(), "notice_id": notice["id"]}


async def finish_notice(notice_id):
  async with AgimusDB() as db:
    await db.execute("DELETE FROM crystal_auto_attach_notices WHERE id = %s", (notice_id,))
