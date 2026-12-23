import random
from queries.tongo import grant_tongo_badge
from queries.wishlists import db_get_active_wants
from utils.database import AgimusDB, AgimusTransactionDB
from queries.trade_transactions import TradeConflict, lock_trade_users


async def grant_random_badges(user_id, prestige, number):
  """Grant the full requested batch or leave the recipient's inventory untouched."""
  async with AgimusTransactionDB(dictionary=True) as db:
    await db.begin()
    # Serialize concurrent random grants to the same recipient before reading inventory.
    await db.execute("SELECT discord_id FROM users WHERE discord_id = %s FOR UPDATE", (user_id,))
    await db.fetchone()
    await db.execute("""
      SELECT bi.id, bi.badge_name FROM badge_info bi
      WHERE NOT EXISTS (
        SELECT 1 FROM badge_instances b
        WHERE b.badge_info_id = bi.id AND b.owner_discord_id = %s
          AND b.prestige_level = %s AND b.active = TRUE
      )
    """, (user_id, prestige))
    candidates = await db.fetchall()
    if len(candidates) < number:
      await db.rollback()
      return [], len(candidates)

    wants = await db_get_active_wants(user_id, prestige, cursor=db)
    wanted_ids = {row["badge_info_id"] for row in wants}
    grants = []
    for badge in random.sample(candidates, number):
      wanted = badge["id"] in wanted_ids
      instance_id = await grant_tongo_badge(db, user_id, badge["id"], prestige, "admin", locked=wanted)
      grants.append((badge["badge_name"], instance_id, wanted))
    await db.commit()
  return grants, len(candidates)


async def recent_games():
  async with AgimusDB(dictionary=True) as db:
    sql = 'SELECT * FROM tongo_games ORDER BY created_at DESC LIMIT 3'
    await db.execute(sql)
    return await db.fetchall()


async def founder_badge(founders_bucket_filename):
  async with AgimusDB(dictionary=True) as db:
    sql = '''
      SELECT *
      FROM badge_info
      WHERE badge_filename = %s
      LIMIT 1
    '''
    vals = (founders_bucket_filename,)
    await db.execute(sql, vals)
    return await db.fetchone()


async def founder_progress(member_ids, badge_id, founders_bucket_standard_prestige):
  placeholders = ', '.join(['%s'] * len(member_ids))

  async with AgimusDB(dictionary=True) as db:
    sql = f'''
      SELECT
        ep.user_discord_id,
        ep.current_prestige_tier,
        standard_instance.id AS standard_instance_id
      FROM echelon_progress ep
      LEFT JOIN badge_instances standard_instance
        ON standard_instance.owner_discord_id = ep.user_discord_id
        AND standard_instance.badge_info_id = %s
        AND standard_instance.prestige_level = %s
        AND standard_instance.status = 'active'
      WHERE ep.user_discord_id IN ({placeholders})
    '''
    vals = (
      badge_id,
      founders_bucket_standard_prestige,
      *member_ids
    )
    await db.execute(sql, vals)
    return await db.fetchall()


async def grant_founder_rows(grant_rows, badge_id):
  union_rows = []
  vals = []

  for user_discord_id, prestige in grant_rows:
    union_rows.append('SELECT %s AS user_discord_id, %s AS prestige_level')
    vals.extend([user_discord_id, prestige])

  target_sql = '\nUNION ALL\n'.join(union_rows)

  async with AgimusDB(dictionary=True) as db:
    sql = f'''
      INSERT INTO badge_instances (
        badge_info_id,
        owner_discord_id,
        origin_user_id,
        status,
        prestige_level
      )
      SELECT
        %s,
        targets.user_discord_id,
        targets.user_discord_id,
        'active',
        targets.prestige_level
      FROM (
        {target_sql}
      ) targets
      WHERE NOT EXISTS (
        SELECT 1
        FROM badge_instances existing
        WHERE existing.owner_discord_id = targets.user_discord_id
          AND existing.badge_info_id = %s
          AND existing.prestige_level = targets.prestige_level
          AND existing.status = 'active'
      )
    '''
    insert_vals = (
      badge_id,
      *vals,
      badge_id
    )
    await db.execute(sql, insert_vals)

    sql = f'''
      INSERT INTO badge_instance_history (
        badge_instance_id,
        from_user_id,
        to_user_id,
        event_type
      )
      SELECT
        i.id,
        NULL,
        i.owner_discord_id,
        'admin'
      FROM badge_instances i
      JOIN (
        {target_sql}
      ) targets
        ON targets.user_discord_id = i.owner_discord_id
        AND targets.prestige_level = i.prestige_level
      WHERE i.badge_info_id = %s
        AND i.status = 'active'
        AND NOT EXISTS (
          SELECT 1
          FROM badge_instance_history h
          WHERE h.badge_instance_id = i.id
            AND h.event_type = 'admin'
        )
    '''
    history_vals = (
      *vals,
      badge_id
    )
    await db.execute(sql, history_vals)


async def history_rows(cursor, owner, key, page, size):
  sql = """
    SELECT event_type, details, UNIX_TIMESTAMP(created_at) AS stamp
    FROM holo_events WHERE owner_id=%s AND event_type IN ('received','sent')
  """
  params = [owner]
  if key is not None:
    sql += " AND JSON_UNQUOTE(JSON_EXTRACT(details, '$.symbol'))=%s"
    params.append(key)
  await cursor.execute(sql + " ORDER BY id DESC LIMIT %s OFFSET %s", (*params, size+1, (page-1)*size))
  return await cursor.fetchall()


async def active_terms(cursor, owner):
  await cursor.execute("SELECT terms FROM holo_trades WHERE (sender=%s OR recipient=%s) AND status='active'", (owner, owner))
  return await cursor.fetchall()


async def has_receipt(cursor, owner, receipt):
  await cursor.execute("SELECT id FROM holo_events WHERE owner_id=%s AND receipt=%s", (owner, receipt))
  return await cursor.fetchone()


async def delete_copy(cursor, instance, owner, key):
  await cursor.execute("DELETE FROM holo_instances WHERE id=%s AND owner_id=%s AND symbol=%s", (instance, owner, key))
  return cursor.rowcount == 1


async def set_mentions(cursor, owner, enabled):
  await cursor.execute("SELECT ping_on_badge FROM users WHERE discord_id=%s FOR UPDATE", (owner,))
  member = await cursor.fetchone()
  if not member:
    raise TradeConflict("This member is not registered with AGIMUS.")
  if member["ping_on_badge"] == enabled:
    return False
  await cursor.execute("UPDATE users SET ping_on_badge=%s WHERE discord_id=%s", (enabled, owner))
  return True


async def set_xp(cursor, owner, enabled):
  users = await lock_trade_users(cursor, owner)
  if bool(users[owner]["xp_enabled"]) == enabled:
    return False
  await cursor.execute("UPDATE users SET xp_enabled=%s WHERE discord_id=%s", (enabled, owner))
  return True
