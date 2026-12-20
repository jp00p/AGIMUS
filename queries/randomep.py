import json

from utils.database import AgimusDB


# ________                      .__
# \_____  \  __ __   ___________|__| ____   ______
#  /  / \  \|  |  \_/ __ \_  __ \  |/ __ \ /  ___/
# /   \_/.  \  |  /\  ___/|  | \/  \  ___/ \___ \
# \_____\ \_/____/  \___  >__|  |__|\___  >____  >
#        \__>           \/              \/     \/
async def db_get_user_randomep_shows(user_discord_id):
  async with AgimusDB(dictionary=True) as query:
    sql = '''
      SELECT shows FROM randomep_selections WHERE user_discord_id = %s;
    '''
    vals = (user_discord_id,)
    await query.execute(sql, vals)
    results = await query.fetchone()

  if results:
    results = json.loads(results['shows'])
  else:
    results = []
  return results

async def db_set_user_randomep_shows(user_discord_id, shows):
  shows = json.dumps(shows)
  async with AgimusDB() as query:
    sql = '''
      INSERT INTO randomep_selections (user_discord_id, shows)
        VALUES (%s, %s)
      ON DUPLICATE KEY UPDATE
        user_discord_id = %s, shows = %s
    '''
    vals = (user_discord_id, shows, user_discord_id, shows)
    await query.execute(sql, vals)
