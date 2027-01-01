from utils.database import AgimusDB, AgimusTransactionDB


async def db_toggle_xp(user_id: str, value: bool):
  sql = "UPDATE users SET xp_enabled = %s WHERE discord_id = %s"
  vals = (value, user_id)
  async with AgimusDB(dictionary=True) as db:
    await db.execute(sql, vals)


async def db_toggle_tagging(user_id: str, value: bool):
  sql = "UPDATE users SET tagging_enabled = %s WHERE discord_id = %s"
  vals = (value, user_id)
  async with AgimusDB(dictionary=True) as db:
    await db.execute(sql, vals)


async def db_toggle_notifications(user_id: str, toggle: bool):
  sql = "UPDATE users SET receive_notifications = %s WHERE discord_id = %s"
  vals = (toggle, user_id)
  async with AgimusDB(dictionary=True) as db:
    await db.execute(sql, vals)

async def db_flip_badge_pings(user_id: str):
  """Return the caller's new preference while holding the update lock."""
  async with AgimusTransactionDB(dictionary=True) as db:
    await db.begin()
    await db.execute("UPDATE users SET ping_on_badge = NOT ping_on_badge WHERE discord_id = %s", (user_id,))
    await db.execute("SELECT ping_on_badge FROM users WHERE discord_id = %s", (user_id,))
    row = await db.fetchone()
    await db.commit()
  return bool(row["ping_on_badge"]) if row else None


async def db_toggle_badge_pings(user_id: str, toggle: bool):
  sql = "UPDATE users SET ping_on_badge = %s WHERE discord_id = %s"
  vals = (toggle, user_id)
  async with AgimusDB(dictionary=True) as db:
    await db.execute(sql, vals)


async def db_toggle_wordcloud_flag(user_id: str, toggle: bool):
  async with AgimusTransactionDB() as db:
    await db.begin()
    await db.execute("UPDATE users SET log_messages = %s WHERE discord_id = %s", (toggle, user_id))
    if not toggle:
      await db.execute("DELETE FROM message_history WHERE user_discord_id = %s", (user_id,))
      await db.execute("UPDATE wrapped_recaps SET translator = NULL, word_anchor = NULL WHERE user_id = %s", (user_id,))
      await db.execute("DELETE FROM wrapped_card_images WHERE user_id = %s AND card = 'translator'", (user_id,))
    await db.commit()


async def db_toggle_loudbot_flag(user_id: str, toggle: bool):
  sql = "UPDATE users SET loudbot_enabled = %s WHERE discord_id = %s"
  vals = (toggle, user_id)
  async with AgimusDB(dictionary=True) as db:
    await db.execute(sql, vals)


async def db_purge_loudbot_shouts(user_id: str):
  sql = "DELETE FROM shouts WHERE user_discord_id = %s"
  vals = (user_id,)
  async with AgimusDB(dictionary=True) as db:
    await db.execute(sql, vals)


async def db_set_crystal_autoharmonize(user_id: str, autoharmonize: bool):
  sql = "UPDATE users SET crystal_autoharmonize = %s WHERE discord_id = %s"
  vals = (autoharmonize, user_id)
  async with AgimusDB(dictionary=True) as db:
    await db.execute(sql, vals)


async def db_toggle_pattern_buffer(user_id: str, toggle: bool):
  sql = "UPDATE users SET pattern_buffer = %s WHERE discord_id = %s"
  vals = (toggle, user_id)
  async with AgimusDB(dictionary=True) as db:
    await db.execute(sql, vals)
