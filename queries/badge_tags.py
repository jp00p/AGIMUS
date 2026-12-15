from contextlib import asynccontextmanager

from queries.common import BADGE_INSTANCE_COLUMNS
from utils.database import AgimusDB, AgimusTransactionDB


# ________                      .__
# \_____  \  __ __   ___________|__| ____   ______
#  /  / \  \|  |  \_/ __ \_  __ \  |/ __ \ /  ___/
# /   \_/.  \  |  /\  ___/|  | \/  \  ___/ \___ \
# \_____\ \_/____/  \___  >__|  |__|\___  >____  >
#        \__>           \/              \/     \/

# Tags themselves
async def db_get_user_badge_tags(user_discord_id) -> list:
  """
  returns a list of the users's current custom badge tags
  """
  async with AgimusDB(dictionary=True) as query:
    sql = "SELECT * FROM badge_tags WHERE user_discord_id = %s ORDER BY tag_name ASC"
    vals = (user_discord_id,)
    await query.execute(sql, vals)
    results = await query.fetchall()
  return results

MAX_BADGE_TAGS = 25


@asynccontextmanager
async def locked_user_tags(user_id):
  # The account lock serializes tag creation, renaming, and deletion across open menus.
  async with AgimusTransactionDB(dictionary=True) as db:
    await db.begin()
    await db.execute("SELECT discord_id FROM users WHERE discord_id = %s FOR UPDATE", (user_id,))
    await db.fetchone()
    yield db
    await db.commit()


async def db_create_user_badge_tag(user_discord_id, tag):
  """Create a tag if its name and a select-menu slot are still available."""
  async with locked_user_tags(user_discord_id) as db:
    await db.execute("SELECT tag_name FROM badge_tags WHERE user_discord_id = %s", (user_discord_id,))
    tags = await db.fetchall()
    if any(row["tag_name"].casefold() == tag.casefold() for row in tags):
      return "exists"
    if len(tags) >= MAX_BADGE_TAGS:
      return "full"
    await db.execute("INSERT INTO badge_tags (user_discord_id, tag_name) VALUES (%s, %s)", (user_discord_id, tag))


async def db_delete_user_badge_tag(user_discord_id, tag):
  """Delete the user's tag and its cascading badge associations."""
  async with locked_user_tags(user_discord_id) as db:
    await db.execute("DELETE FROM badge_tags WHERE user_discord_id = %s AND tag_name = %s", (user_discord_id, tag))
    return db.cursor.rowcount > 0


async def db_rename_user_badge_tag(user_discord_id, tag, new_name):
  """Rename the selected tag while keeping its badge associations."""
  async with locked_user_tags(user_discord_id) as db:
    await db.execute("SELECT id, tag_name FROM badge_tags WHERE user_discord_id = %s", (user_discord_id,))
    tags = await db.fetchall()
    current = next((row for row in tags if row["tag_name"] == tag), None)
    if not current:
      return "missing"
    if new_name == tag or any(row["id"] != current["id"] and row["tag_name"].casefold() == new_name.casefold() for row in tags):
      return "exists"
    await db.execute("UPDATE badge_tags SET tag_name = %s WHERE id = %s", (new_name, current["id"]))


# Tags to `badge_info` Associations
async def db_get_associated_user_badge_tags_by_info_id(user_discord_id, badge_info_id) -> list:
  async with AgimusDB(dictionary=True) as query:
    sql = '''
      SELECT t.*
      FROM badge_tags AS t
      JOIN badge_info_tags_associations AS a ON a.badge_tags_id = t.id
      WHERE a.user_discord_id = %s AND a.badge_info_id = %s
    '''
    await query.execute(sql, (user_discord_id, badge_info_id))
    return await query.fetchall()

async def db_create_user_badge_info_tags_associations(user_discord_id, badge_info_id, tag_ids):
  async with AgimusDB() as query:
    await query.executemany(
      '''
        INSERT IGNORE INTO badge_info_tags_associations (user_discord_id, badge_info_id, badge_tags_id)
        VALUES (%s, %s, %s)
      ''',
      [(user_discord_id, badge_info_id, tag_id) for tag_id in tag_ids]
    )

async def db_delete_user_badge_info_tags_associations(user_discord_id, tag_ids, badge_info_id):
  async with AgimusDB() as query:
    await query.executemany(
      '''
        DELETE FROM badge_info_tags_associations
        WHERE user_discord_id = %s AND badge_info_id = %s AND badge_tags_id = %s
      ''',
      [(user_discord_id, badge_info_id, tag_id) for tag_id in tag_ids]
    )

async def db_get_user_tagged_badge_instances_by_prestige(user_discord_id, tag_name, prestige_level):
  async with AgimusDB(dictionary=True) as query:
    sql = f"""
      SELECT {BADGE_INSTANCE_COLUMNS}
      FROM badge_instances AS b
      JOIN badge_info AS b_i ON b.badge_info_id = b_i.id
      LEFT JOIN badge_crystals AS c ON b.active_crystal_id = c.id
      LEFT JOIN crystal_instances AS ci ON c.crystal_instance_id = ci.id
      LEFT JOIN crystal_types AS t ON ci.crystal_type_id = t.id
      JOIN badge_info_tags_associations AS assoc ON b.badge_info_id = assoc.badge_info_id
      JOIN badge_tags AS tag ON assoc.badge_tags_id = tag.id
      WHERE b.owner_discord_id = %s
        AND b.prestige_level = %s
        AND assoc.user_discord_id = %s
        AND tag.tag_name = %s
        AND b.active = TRUE
      ORDER BY b_i.badge_name ASC
    """
    await query.execute(sql, (user_discord_id, prestige_level, user_discord_id, tag_name))
    return await query.fetchall()


# Carousel
async def db_get_last_carousel_badge_info(user_discord_id):
  async with AgimusDB(dictionary=True) as query:
    sql = '''
      SELECT b.id, b.badge_name, b.badge_filename, b.special
      FROM badge_info_tags_carousel_state AS s
      JOIN badge_info AS b ON s.last_viewed_badge_info_id = b.id
      WHERE s.user_discord_id = %s
    '''
    await query.execute(sql, (user_discord_id,))
    return await query.fetchone()


async def db_upsert_last_carousel_badge_info(user_discord_id, badge_info_id):
  async with AgimusDB() as query:
    sql = '''
      INSERT INTO badge_info_tags_carousel_state (user_discord_id, last_viewed_badge_info_id)
      VALUES (%s, %s) AS new
      ON DUPLICATE KEY UPDATE
        last_viewed_badge_info_id = new.last_viewed_badge_info_id,
        last_modified = CURRENT_TIMESTAMP
    '''
    await query.execute(sql, (user_discord_id, badge_info_id))


async def db_clear_last_carousel_badge_info(user_discord_id):
  async with AgimusDB() as query:
    sql = '''
      DELETE FROM badge_info_tags_carousel_state WHERE user_discord_id = %s
    '''
    await query.execute(sql, (user_discord_id,))
