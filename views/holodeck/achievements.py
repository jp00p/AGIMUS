"""Private achievement cards and delivery of committed unlocks."""
import json

import discord
from PIL import Image, ImageDraw

from rendering.holodeck import cards as art
from services.holodeck.achievements import ACTIVE
from services.holodeck.catalog import CARDS, name
from views.holodeck import public as pub
from views.shared.components import BadgeContainer


def strip(keys):
  """Fit up to nine portraits in one or two centered rows."""
  count = len(keys)
  columns = count if count <= 5 else (count+1)//2
  size = min(220, 1010//columns)
  rows = 1 if count <= 5 else 2
  image = Image.new("RGB", (1100, rows*(size+20)+24), art.BLACK)
  pen = ImageDraw.Draw(image)
  pen.rounded_rectangle((3,3,1096,image.height-4), 32, outline=art.GOLD, width=5)
  for row in range(rows):
    here = keys[row*columns:(row+1)*columns]
    left = (1100-len(here)*(size+14)+14)//2
    for n,key in enumerate(here):
      art.portrait(image,key,left+n*(size+14),22+row*(size+20),size)
  return image


async def notice(awards):
  panel = BadgeContainer(color=pub.GOLD)
  pub.heading(panel, "Holodeck Achievement Unlocked!" if len(awards)==1 else "Holodeck Achievements Unlocked!")
  files = []
  shown = []
  for award in awards:
    panel.add_separator()
    history = "\n\n-# Earned retroactively" if award["historical"] else ""
    panel.add_text(f"## {award['title']}\n{award['description']}{history}")
    keys = [k for k in award.get("art",[]) if k in CARDS]
    if keys and keys not in shown:
      shown.append(keys)
      filename = f"achievement-{len(files)}.png"
      files.append(pub.file(await art.render(strip, keys), filename))
      pub.gallery(panel, ", ".join(map(name, keys)), filename)
  panel.add_separator()
  panel.add_text("Manage these DMs in `/holodeck` → **Notification Settings**.")
  payload = dict(view=pub.public(panel), allowed_mentions=discord.AllowedMentions.none())
  if files:
    payload["files"] = files
  return payload


async def deliver(cursor, bot):
  """Serialize senders across processes. Release the session lock before returning the connection."""
  await cursor.execute("SELECT GET_LOCK(CONCAT('holo:',LEFT(DATABASE(),55)),0) AS acquired")
  if not (await cursor.fetchone())["acquired"]:
    return
  try:
    await cursor.execute("""SELECT a.owner_id,a.milestone,a.reward,u.receive_notifications,u.holo_achievement_dms
                            FROM holo_accomplishments a
                            LEFT JOIN users u ON u.discord_id=a.owner_id
                            WHERE a.announced_at IS NULL AND JSON_EXTRACT(a.reward,'$.historical') IS NOT NULL
                            ORDER BY a.earned_at,a.owner_id,a.milestone LIMIT 120""")
    pending = await cursor.fetchall()
    if not pending:
      return
    owner = pending[0]["owner_id"]
    batch = [r for r in pending if r["owner_id"] == owner][:6]
    awards = []
    if batch[0]["receive_notifications"] and batch[0]["holo_achievement_dms"]:
      for item in batch:
        award = json.loads(item["reward"])
        rule = ACTIVE.get(item["milestone"])
        if rule and (award["historical"] or award.get("dm", True)):
          award.update(title=rule["title"], description=rule["description"])
          awards.append(award)
    if awards:
      try:
        user = bot.get_user(int(owner)) or await bot.fetch_user(int(owner))
        await user.send(**await notice(awards))
      except (discord.Forbidden, discord.NotFound):
        # Closed DMs and deleted accounts are terminal delivery outcomes.
        pass
    slots = ",".join(["%s"]*len(batch))
    await cursor.execute(f"""UPDATE holo_accomplishments SET announced_at=CURRENT_TIMESTAMP
                             WHERE owner_id=%s AND milestone IN ({slots}) AND announced_at IS NULL""",
                         (owner, *(r["milestone"] for r in batch)))
  finally:
    await cursor.execute("SELECT RELEASE_LOCK(CONCAT('holo:',LEFT(DATABASE(),55)))")
