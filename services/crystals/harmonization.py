"""Validate a reviewed attachment or effect before applying it to the owned badge."""
from queries.crystal_auto_attach import insert_attachment
from queries.crystal_trades import LOOSE, cancel_trades_using_crystals
from queries.trade_transactions import lock_trade_users, trade_transaction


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
