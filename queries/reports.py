from utils.database import AgimusDB


async def db_get_xp_report():
  """
  Returns a dictionary of overall top XP users using Echelon XP data.
  """
  async with AgimusDB(dictionary=True) as query:
    sql = """
      SELECT e.user_discord_id, e.current_level AS level, e.current_xp AS xp
      FROM echelon_progress e
      JOIN users u ON e.user_discord_id = u.discord_id
      ORDER BY e.current_xp DESC
      LIMIT 25
    """
    await query.execute(sql)
    return await query.fetchall()


async def db_get_scores_report():
  """
  returns a dictionary of users sorted by top scores
  """
  async with AgimusDB(dictionary=True) as query:
    sql = "SELECT discord_id AS user_discord_id, score FROM users ORDER BY score DESC LIMIT 25"
    await query.execute(sql)
    results = await query.fetchall()
  return results

async def db_get_channel_activity_report():
  async with AgimusDB(dictionary=True) as query:
    sql = "SELECT SUM(amount) as xp_amount, channel_id FROM xp_history WHERE time_created > NOW() - INTERVAL 1 DAY GROUP BY channel_id ORDER BY SUM(amount) DESC LIMIT 15"
    await query.execute(sql)
    results = await query.fetchall()
  return results

async def db_get_gainers_report():
  """
  Returns a dictionary of users who gained the most XP in the last hour from Echelon XP history.
  """
  async with AgimusDB(dictionary=True) as query:
    sql = """
      SELECT h.user_discord_id, SUM(h.xp_gained) AS amt
      FROM echelon_progress_history h
      WHERE h.created_at > NOW() - INTERVAL 1 HOUR
      GROUP BY h.user_discord_id
      ORDER BY amt DESC
      LIMIT 25
    """
    await query.execute(sql)
    return await query.fetchall()


async def db_get_num_users():
  """
  get number of users registered to the database
  """
  async with AgimusDB(dictionary=True) as query:
    sql = "select count(id) as `num_users` from users;"
    await query.execute(sql)
    results = await query.fetchall()
  return results
