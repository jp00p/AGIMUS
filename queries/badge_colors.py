from utils.database import AgimusDB, AgimusTransactionDB


# ________                      .__
# \_____  \  __ __   ___________|__| ____   ______
#  /  / \  \|  |  \_/ __ \_  __ \  |/ __ \ /  ___/
# /   \_/.  \  |  /\  ___/|  | \/  \  ___/ \___ \
# \_____\ \_/____/  \___  >__|  |__|\___  >____  >
#        \__>           \/              \/     \/
BADGE_COLOR_COLUMNS = {"collection": "badge_showcase_color", "sets": "badge_sets_color"}


async def db_set_user_badge_page_color_preference(user_id, type, color):
  column = BADGE_COLOR_COLUMNS[type]
  async with AgimusTransactionDB() as db:
    await db.begin()
    # The preferences table has no unique key on the user. Serialize first-time writes per account.
    await db.execute("SELECT discord_id FROM users WHERE discord_id = %s FOR UPDATE", (user_id,))
    await db.fetchone()
    await db.execute("SELECT id FROM user_preferences WHERE user_discord_id = %s LIMIT 1", (user_id,))
    if await db.fetchone():
      await db.execute(f"UPDATE user_preferences SET {column} = %s WHERE user_discord_id = %s", (color, user_id))
    else:
      await db.execute(f"INSERT INTO user_preferences (user_discord_id, {column}) VALUES (%s, %s)", (user_id, color))
    await db.commit()


async def db_get_user_badge_page_color_preference(user_id, type="collection"):
  column = BADGE_COLOR_COLUMNS[type]
  async with AgimusDB(dictionary=True) as query:
    await query.execute(f"SELECT {column} AS color FROM user_preferences WHERE user_discord_id = %s ORDER BY id LIMIT 1", (user_id,))
    row = await query.fetchone()
  return row["color"] if row else {"collection": "orange", "sets": "teal"}[type]
