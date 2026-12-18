"""Crystalix inventory, receipts and transactional actions."""
import json
import secrets

from queries.crystal_auto_attach import RESERVED, insert_attachment
from queries.crystal_trades import LOOSE
from queries.trade_transactions import TradeConflict, lock_trade_users, placeholders, trade_transaction
from utils.database import AgimusDB

STALE = "The badge, inventory or selected effect changed. Review your choices again."
EXPIRED = "This selection has expired or was already used. Open `/crystals` to start again."


def compatible(ranks):
  values = sorted(ranks)
  return (1 <= len(values) <= 4 and len(set(values)) == len(values)
          and values[0] >= 1 and values[-1] <= 6
          and (values[-1] <= 4 or len(values) == 1 or values[-2] <= 2))


def starting_ranks(ranks):
  """Keep only rarities with at least one compatible partner on the same badge."""
  return {rank for rank in ranks if any(compatible((rank, other)) for other in ranks)}


async def existing_badges(owner):
  """Include inactive combinations and follow the current badge owner after a trade."""
  async with AgimusDB(dictionary=True) as db:
    await db.execute("""
      SELECT b.id, b.prestige_level, i.badge_name, COUNT(*) AS total
      FROM badge_instances b JOIN badge_info i ON i.id = b.badge_info_id
      JOIN crystalix_instances x ON x.badge_instance_id = b.id AND x.retired_at IS NULL
      WHERE b.owner_discord_id = %s AND b.active
      GROUP BY b.id, b.prestige_level, i.badge_name
      ORDER BY b.prestige_level, i.badge_name, b.id
    """, (str(owner),))
    return await db.fetchall()


async def in_active_trade(bid):
  async with AgimusDB() as db:
    await db.execute("""
      SELECT 1 FROM badge_instance_trades t WHERE t.status = 'active' AND (
        EXISTS (SELECT 1 FROM trade_offered_badge_instances o WHERE o.trade_id=t.id AND o.badge_instance_id=%s)
        OR EXISTS (SELECT 1 FROM trade_requested_badge_instances r WHERE r.trade_id=t.id AND r.badge_instance_id=%s)
      ) LIMIT 1
    """, (bid, bid))
    return bool(await db.fetchone())


async def ready_to_spend(owner, token, seconds):
  """Allow enough time for the animation without holding a database transaction open."""
  async with AgimusDB() as db:
    await db.execute("""
      SELECT 1 FROM crystalix_sessions s JOIN crystal_orchids o ON o.user_discord_id=s.user_discord_id
      WHERE s.token=%s AND s.user_discord_id=%s AND o.balance>0
        AND s.expires_at > NOW() + INTERVAL %s SECOND
    """, (token, str(owner), seconds))
    return bool(await db.fetchone())


async def starting_choices(owner, prestige, selected=None, *, overview=False, badge_first=False):
  """Group eligible badges by unlocked tier, retaining flat results for single-tier callers."""
  single = isinstance(prestige, int)
  tiers = (prestige,) if single else tuple(prestige)
  if not tiers:
    return (False, False, False) if overview else ([], {})
  async with AgimusDB(dictionary=True) as db:
    await db.execute(f"""
      SELECT t.id, t.name, t.icon, t.description, t.rarity_rank, r.emoji, r.name AS rarity,
        EXISTS (
          SELECT 1 FROM crystal_instances ci
          WHERE ci.owner_discord_id = %s AND ci.crystal_type_id = t.id
            AND {LOOSE} AND NOT ({RESERVED})
        ) AS in_inventory
      FROM crystalix_catalog c
      JOIN crystal_types t ON t.id = c.type_id AND t.rarity_rank = c.rarity_rank
      JOIN crystal_ranks r ON r.rarity_rank = t.rarity_rank
      ORDER BY t.rarity_rank, t.name
    """, (str(owner),))
    catalog = {row["id"]: row for row in await db.fetchall()}
    await db.execute(f"""
      SELECT b.id, b.prestige_level, i.badge_name, ci.crystal_type_id,
        (bc.status = 'attached' AND ci.status IN ('attuned','harmonized')
          AND ci.attached_to_instance_id = b.id) AS usable
      FROM badge_instances b JOIN badge_info i ON i.id = b.badge_info_id
      LEFT JOIN badge_crystals bc ON bc.badge_instance_id = b.id AND bc.status <> 'detached'
      LEFT JOIN crystal_instances ci ON ci.id = bc.crystal_instance_id
      WHERE b.owner_discord_id = %s AND b.active AND b.prestige_level IN ({placeholders(tiers)})
        AND NOT EXISTS (
          SELECT 1 FROM trade_offered_badge_instances line JOIN badge_instance_trades t ON t.id = line.trade_id
          WHERE line.badge_instance_id = b.id AND t.status = 'active'
        )
        AND NOT EXISTS (
          SELECT 1 FROM trade_requested_badge_instances line JOIN badge_instance_trades t ON t.id = line.trade_id
          WHERE line.badge_instance_id = b.id AND t.status = 'active'
        )
      ORDER BY i.badge_name, b.id
    """, (str(owner), *tiers))
    badges = {}
    for row in await db.fetchall():
      _, _, links = badges.setdefault(row["id"], (row["prestige_level"], row["badge_name"], {}))
      if row["crystal_type_id"] in catalog:
        links[row["crystal_type_id"]] = bool(row["usable"])

  loose = {key for key, part in catalog.items() if part["in_inventory"]}
  has_pair = False
  starters = set()
  targets = {}
  for bid, (tier, name, links) in badges.items():
    # A live link blocks a second copy of its type, but an attuned Crystal can be a partner.
    inventory = loose - links.keys()
    if selected is not None and selected not in inventory:
      continue
    partners = inventory | {key for key, usable in links.items() if usable}
    ranks = starting_ranks({catalog[key]["rarity_rank"] for key in partners})
    eligible = {key for key in inventory if catalog[key]["rarity_rank"] in ranks}
    if overview:
      has_pair = has_pair or bool(ranks)
      if eligible:
        return True, True, True
      continue
    starters.update(eligible)
    if (badge_first and ranks) or selected in eligible:
      targets.setdefault(tier, []).append((name, bid))
  if overview:
    return bool(badges), has_pair, False
  choices = [part for key, part in catalog.items() if key in starters]
  return choices, targets.get(prestige, []) if single else targets


def key(ids):
  return ":".join(map(str, sorted(ids)))


def effect(parts):
  return "crystalix:" + json.dumps([[p["id"], p["rarity_rank"], p["effect"]] for p in parts])


def signature(parts):
  return [[p["id"], p["copy_id"], p["link_id"], p["rarity_rank"], p["effect"]] for p in parts]


async def names(keys):
  if not keys:
    return {}
  async with AgimusDB(dictionary=True) as db:
    await db.execute(f"""
      SELECT id, name, crystal_type_components FROM crystalix_names
      WHERE crystal_type_components IN ({placeholders(keys)})
    """, tuple(keys))
    return {r["crystal_type_components"]: r for r in await db.fetchall()}


async def wallet(owner):
  async with AgimusDB(dictionary=True) as db:
    await db.execute("""
      SELECT COALESCE(o.balance, 0) AS orchids,
        u.crystal_autoharmonize AS auto, EXISTS(SELECT 1 FROM crystalix_catalog) AS enabled
      FROM users u LEFT JOIN crystal_orchids o ON o.user_discord_id = u.discord_id
      WHERE u.discord_id = %s
    """, (str(owner),))
    return await db.fetchone()


async def ingredients(db, owner, badge_id, *, selected=()):
  """Prefer a live individual attachment. A mixed type blocks another copy on this badge."""
  restriction = f" AND t.id IN ({placeholders(selected)})" if selected else ""
  await db.execute(f"""
    SELECT t.id, t.name, t.effect, t.description, t.icon, t.rarity_rank, r.emoji, r.name AS rarity,
      a.link_id, COALESCE(a.attached_copy, (
        SELECT MIN(ci.id) FROM crystal_instances ci
        WHERE ci.crystal_type_id = t.id AND ci.owner_discord_id = %s AND {LOOSE} AND NOT ({RESERVED})
      )) AS copy_id
    FROM crystalix_catalog published
    JOIN crystal_types t ON t.id = published.type_id AND t.rarity_rank = published.rarity_rank
    JOIN crystal_ranks r ON r.rarity_rank = t.rarity_rank
    LEFT JOIN (
      SELECT bc.id AS link_id, ci.id AS attached_copy, ci.crystal_type_id, bc.status, ci.status AS copy_status,
        ci.attached_to_instance_id
      FROM badge_crystals bc JOIN crystal_instances ci ON ci.id = bc.crystal_instance_id
      WHERE bc.badge_instance_id = %s AND bc.status <> 'detached'
    ) a ON a.crystal_type_id = t.id
    WHERE (a.link_id IS NULL OR (a.status = 'attached' AND a.copy_status IN ('attuned','harmonized')
           AND a.attached_to_instance_id = %s)){restriction}
    HAVING copy_id IS NOT NULL ORDER BY t.rarity_rank,t.name
  """, (str(owner), badge_id, badge_id, *selected))
  return {r["id"]: r for r in await db.fetchall()}


async def available(owner, badge_id):
  async with AgimusDB(dictionary=True) as db:
    return await ingredients(db, owner, badge_id)


async def saved(db, badge_id, instance=None, *, lock=False):
  where = " AND x.id = %s" if instance else ""
  suffix = " FOR UPDATE" if lock else ""
  await db.execute(f"""
    SELECT x.id AS mix_id, n.name AS mix_name, n.crystal_type_components, t.id, t.name, t.effect, t.icon, t.description,
      t.rarity_rank, r.name AS rarity, r.emoji, ci.id AS copy_id, bc.id AS link_id
    FROM crystalix_instances x JOIN crystalix_names n ON n.id=x.name_id
    JOIN crystalix_attachments a ON a.crystalix_id=x.id
    JOIN badge_crystals bc ON bc.id=a.badge_crystal_id AND bc.badge_instance_id=x.badge_instance_id
    JOIN crystal_instances ci ON ci.id=bc.crystal_instance_id AND ci.attached_to_instance_id=x.badge_instance_id
    JOIN crystal_types t ON t.id=ci.crystal_type_id JOIN crystal_ranks r ON r.rarity_rank=t.rarity_rank
    WHERE x.badge_instance_id=%s AND x.retired_at IS NULL AND bc.status='tuvixed'
      AND ci.status IN ('attuned','harmonized'){where}
    ORDER BY n.name,t.rarity_rank{suffix}
  """, (badge_id, instance) if instance else (badge_id,))
  groups = {}
  for row in await db.fetchall():
    groups.setdefault(row["mix_id"], []).append(row)
  for parts in groups.values():
    if key(p["id"] for p in parts) != parts[0]["crystal_type_components"]:
      raise TradeConflict("This Crystalix has an incomplete set of attachments.")
  return groups


async def collection(badge_id):
  async with AgimusDB(dictionary=True) as db:
    return await saved(db, badge_id)


async def session(owner, step, state):
  token = secrets.token_hex(16)
  async with AgimusDB() as db:
    await db.execute("DELETE FROM crystalix_sessions WHERE expires_at <= NOW() LIMIT 50")
    await db.execute("""
      INSERT INTO crystalix_sessions (token,user_discord_id,step,selections,expires_at)
      VALUES (%s,%s,%s,%s,NOW() + INTERVAL 5 MINUTE)
    """, (token, str(owner), step, json.dumps(state)))
  return token


async def _mix(db, owner, badge, state):
  ids = [p[0] for p in state["parts"]]
  if not 2 <= len(ids) <= 4 or len(ids) != len(set(ids)):
    raise TradeConflict(STALE)
  bid = badge["id"]
  copies = sorted(p[1] for p in state["parts"])
  await db.execute(f"SELECT id FROM crystal_instances WHERE id IN ({placeholders(copies)}) ORDER BY id FOR UPDATE", copies)
  await db.fetchall()
  choices = await ingredients(db, owner, bid, selected=ids)
  parts = [choices[i] for i in ids if i in choices]
  if signature(parts) != state["parts"] or not compatible(p["rarity_rank"] for p in parts):
    raise TradeConflict(STALE)
  await db.execute("SELECT id,name FROM crystalix_names WHERE crystal_type_components=%s FOR SHARE", (key(ids),))
  record = await db.fetchone()
  if not record or record["name"] != state["name"] or not state.get("preview"):
    raise TradeConflict(STALE)
  if bool(badge["crystal_autoharmonize"]) != state["auto"]:
    raise TradeConflict("Auto-Harmonize changed. Preview again to confirm the new behavior.")
  await db.execute("INSERT INTO crystalix_instances (badge_instance_id,name_id,creator_id) VALUES (%s,%s,%s)",
                   (bid, record["id"], owner))
  instance = db.cursor.lastrowid
  active = badge["active_crystal_id"]
  for part in parts:
    link = part["link_id"]
    source = "attached" if link else "inventory"
    if not link:
      link = await insert_attachment(db.cursor, owner, part["copy_id"], bid, False)
    await db.execute("UPDATE badge_crystals SET status='tuvixed' WHERE id=%s AND badge_instance_id=%s AND status='attached'",
                     (link, bid))
    if db.cursor.rowcount != 1:
      raise TradeConflict(STALE)
    await db.execute("INSERT INTO crystalix_attachments (crystalix_id,badge_crystal_id,source) VALUES (%s,%s,%s)",
                     (instance, link, source))
    if active == link:
      active = None
  await db.execute("UPDATE badge_instances SET active_crystal_id=%s, active_crystalix_id=%s WHERE id=%s",
                   (None if state["auto"] else active, instance if state["auto"] else badge["active_crystalix_id"], bid))
  return instance


async def _unmix(db, owner, instance, parts):
  for part in parts:
    copy = part["copy_id"]
    await db.execute("UPDATE badge_crystals SET status='detached' WHERE id=%s AND status='tuvixed'", (part["link_id"],))
    if db.cursor.rowcount != 1:
      raise TradeConflict(STALE)
    await db.execute("""
      UPDATE crystal_instances SET status='available', attached_to_instance_id=NULL, owner_discord_id=%s WHERE id=%s
    """, (owner, copy))
    # Refunds stay loose, even when a matching incoming Auto Attach rule exists.
    await db.execute("DELETE FROM crystal_auto_attach_events WHERE kind='crystal' AND instance_id=%s", (copy,))
    await db.execute("""
      INSERT INTO crystal_instance_history (crystal_instance_id,event_type,to_user_id) VALUES (%s,'unmixed',%s)
    """, (copy, owner))
  await db.execute("UPDATE crystalix_instances SET retired_at=NOW() WHERE id=%s AND retired_at IS NULL", (instance,))


async def _badge_action(db, owner, action, state):
  bid = state["badge"]
  await db.execute("""
    SELECT b.id, b.active_crystal_id, b.active_crystalix_id, b.badge_info_id, u.crystal_autoharmonize
    FROM badge_instances b JOIN users u ON u.discord_id=b.owner_discord_id
    LEFT JOIN echelon_progress e ON e.user_discord_id=u.discord_id
    WHERE b.id=%s AND b.owner_discord_id=%s AND b.active AND b.prestige_level=%s
      AND b.prestige_level <= COALESCE(e.current_prestige_tier,0) FOR UPDATE
  """, (bid, owner, state["tier"]))
  badge = await db.fetchone()
  if not badge or [badge[k] for k in ("badge_info_id","active_crystal_id","active_crystalix_id")] != state["appearance"]:
    raise TradeConflict(STALE)
  if action in ("mix", "unmix"):
    for table in ("trade_offered_badge_instances", "trade_requested_badge_instances"):
      await db.execute(f"""
        SELECT 1 FROM {table} line JOIN badge_instance_trades t ON t.id=line.trade_id
        WHERE line.badge_instance_id=%s AND t.status='active' LIMIT 1
      """, (bid,))
      if await db.fetchone():
        raise TradeConflict("Finish or cancel the active badge trade before changing its Crystalix ingredients.")
  if action == "mix":
    return await _mix(db, owner, badge, state)
  instance = state["instance"]
  parts = (await saved(db, bid, instance, lock=True)).get(instance)
  if not parts or signature(parts) != state["parts"] or parts[0]["mix_name"] != state["name"]:
    raise TradeConflict(STALE)
  active = badge["active_crystalix_id"] == instance
  if action == "harmonize" and not active:
    await db.execute("UPDATE badge_instances SET active_crystal_id=NULL,active_crystalix_id=%s WHERE id=%s", (instance,bid))
  elif action == "unmix" or (action == "deactivate" and active):
    if active:
      await db.execute("UPDATE badge_instances SET active_crystalix_id=NULL WHERE id=%s", (bid,))
    if action == "unmix":
      await _unmix(db, owner, instance, parts)
  else:
    raise TradeConflict(STALE)
  return instance


async def commit(owner, token, interaction_id):
  owner = str(owner)
  async with trade_transaction() as db:
    await db.execute("""
      SELECT step,selections FROM crystalix_sessions
      WHERE token=%s AND user_discord_id=%s AND expires_at>NOW() FOR UPDATE
    """, (token, owner))
    row = await db.fetchone()
    if not row or row["step"] not in ("mix", "unmix", "deactivate", "harmonize"):
      raise TradeConflict(EXPIRED)
    action, state = row["step"], json.loads(row["selections"])
    await db.execute("DELETE FROM crystalix_sessions WHERE token=%s", (token,))
    await lock_trade_users(db, owner)
    await db.execute("SELECT 1 FROM crystalix_events WHERE interaction_id=%s", (interaction_id,))
    if await db.fetchone():
      raise TradeConflict(EXPIRED)
    delta = 0
    if action in ("mix", "unmix"):
      delta = -1
      await db.execute("UPDATE crystal_orchids SET balance=balance-1 WHERE user_discord_id=%s AND balance>0", (owner,))
      if db.cursor.rowcount != 1:
        raise TradeConflict("You need one Tuvix Orchid for that action.")
    instance = await _badge_action(db, owner, action, state)
    await db.execute("""
      INSERT INTO crystalix_events (user_discord_id,event_type,orchid_delta,interaction_id,crystalix_id)
      VALUES (%s,%s,%s,%s,%s)
    """, (owner, action, delta, interaction_id, instance))
    return instance
