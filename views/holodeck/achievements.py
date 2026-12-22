"""Public achievement cards and delivery of committed unlocks."""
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


async def notice(owner, awards, *, ping_on_badge):
  panel = BadgeContainer(color=pub.GOLD)
  pub.heading(panel, "Holodeck Achievement Unlocked!" if len(awards)==1 else "Holodeck Achievements Unlocked!")
  count = len(awards)
  panel.add_text(f"### <@{owner}> • {count} achievements" if count > 1 else f"### <@{owner}>")
  files = []
  shown = []
  for award in awards:
    panel.add_separator()
    panel.add_text(f"## {award['title']}\n{award['description']}")
    keys = [k for k in award.get("art",[]) if k in CARDS]
    if keys and keys not in shown:
      shown.append(keys)
      filename = f"achievement-{len(files)}.png"
      files.append(pub.file(await art.render(strip, keys), filename))
      pub.gallery(panel, ", ".join(map(name, keys)), filename)
  panel.add_row(pub.OpenHolodeck())
  mentions = discord.AllowedMentions.none()
  if ping_on_badge and any(not a["historical"] for a in awards):
    mentions.users = [discord.Object(id=int(owner))]
  payload = dict(view=pub.public(panel), allowed_mentions=mentions)
  if files:
    payload["files"] = files
  return payload


async def deliver(cursor, channel):
  """Serialize senders across processes. Release the session lock before returning the connection."""
  await cursor.execute("SELECT GET_LOCK(CONCAT('holo:',LEFT(DATABASE(),55)),0) AS acquired")
  if not (await cursor.fetchone())["acquired"]:
    return
  try:
    await cursor.execute("""SELECT a.owner_id,a.milestone,a.reward,u.ping_on_badge
                            FROM holo_accomplishments a
                            LEFT JOIN users u ON u.discord_id=a.owner_id
                            WHERE a.announced_at IS NULL AND JSON_EXTRACT(a.reward,'$.historical') IS NOT NULL
                            ORDER BY a.earned_at,a.owner_id,a.milestone LIMIT 120""")
    pending = [r for r in await cursor.fetchall() if r["milestone"] in ACTIVE]
    if not pending:
      return
    owner = pending[0]["owner_id"]
    batch = [r for r in pending if r["owner_id"] == owner][:6]
    awards = [json.loads(r["reward"]) for r in batch]
    for item,award in zip(batch,awards):
      definition = ACTIVE[item["milestone"]]
      award.update(title=definition["title"], description=definition["description"])
    await channel.send(**await notice(owner, awards, ping_on_badge=batch[0]["ping_on_badge"]))
    slots = ",".join(["%s"]*len(batch))
    await cursor.execute(f"""UPDATE holo_accomplishments SET announced_at=CURRENT_TIMESTAMP
                             WHERE owner_id=%s AND milestone IN ({slots}) AND announced_at IS NULL""",
                         (owner, *(r["milestone"] for r in batch)))
  finally:
    await cursor.execute("SELECT RELEASE_LOCK(CONCAT('holo:',LEFT(DATABASE(),55)))")
