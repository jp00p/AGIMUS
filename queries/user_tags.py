from utils.database import AgimusDB


# ________                      .__
# \_____  \  __ __   ___________|__| ____   ______
#  /  / \  \|  |  \_/ __ \_  __ \  |/ __ \ /  ___/
# /   \_/.  \  |  /\  ___/|  | \/  \  ___/ \___ \
# \_____\ \_/____/  \___  >__|  |__|\___  >____  >
#        \__>           \/              \/     \/
async def db_add_user_tag(target_user_id, tagger_user_id, tag):
  async with AgimusDB() as query:
    sql = "INSERT INTO user_tags (tagged_user_id, tagger_user_id, tag) VALUES (%s, %s, %s)"
    vals = (target_user_id, tagger_user_id, tag)
    await query.execute(sql, vals)

async def db_delete_user_tag(tagged_user_id, tag):
  async with AgimusDB() as query:
    sql = "DELETE FROM user_tags WHERE tagged_user_id = %s AND tag = %s"
    vals = (tagged_user_id, tag)
    await query.execute(sql, vals)

async def db_clear_all_user_tags(tagged_user_id):
  async with AgimusDB() as query:
    sql = "DELETE FROM user_tags WHERE tagged_user_id = %s"
    vals = (tagged_user_id)
    await query.execute(sql, vals)

async def db_get_user_tags(user_discord_id):
  async with AgimusDB(dictionary=True) as query:
    sql = """
      SELECT tag, tagger_user_id, tagged_user_id
      FROM user_tags
      WHERE tagged_user_id = %s
      ORDER BY tag ASC
    """
    vals = (user_discord_id,)
    await query.execute(sql, vals)
    results = await query.fetchall()
  return results
