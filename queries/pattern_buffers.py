"""One wallet shared by The Arch, the Replicator, Tongo and Echelon."""
from utils.database import AgimusDB

async def balance(owner):
  async with AgimusDB(dictionary=True) as db:
    await db.execute("SELECT buffer_count FROM pattern_buffer_credits WHERE user_discord_id=%s", (str(owner),))
    row = await db.fetchone()
    return row["buffer_count"] if row else 0

async def credit(owner, amount=1, *, cursor=None):
  if amount < 1:
    raise ValueError("A credit must be positive.")
  if cursor is None:
    async with AgimusDB() as db:
      return await credit(owner, amount, cursor=db)
  await cursor.execute("""
    INSERT INTO pattern_buffer_credits (user_discord_id, buffer_count) VALUES (%s,%s)
    ON DUPLICATE KEY UPDATE buffer_count=buffer_count+%s
  """, (str(owner), amount, amount))

async def spend(cursor, owner, quantity):
  if quantity < 1:
    raise ValueError("A debit must be positive.")
  await cursor.execute("""
    UPDATE pattern_buffer_credits SET buffer_count=buffer_count-%s
    WHERE user_discord_id=%s AND buffer_count >= %s
  """, (quantity, str(owner), quantity))
  return cursor.rowcount == 1

async def set_balance(user_discord_id: str, amount: int):
  sql = """
    INSERT INTO pattern_buffer_credits (user_discord_id, buffer_count)
    VALUES (%s, %s)
    ON DUPLICATE KEY UPDATE buffer_count = %s
  """
  async with AgimusDB() as db:
    await db.execute(sql, (str(user_discord_id), amount, amount))

