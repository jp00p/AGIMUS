"""Prepare share-safe, cached PNGs from published facts and current Discord sources."""

import asyncio
import hashlib
import json
from calendar import month_abbr
from dataclasses import dataclass
from io import BytesIO
from weakref import WeakValueDictionary

import aiohttp
from views.shared.components import BadgeContainer
import discord

from common.emoji_utils import get_emoji
from common.logs import logger
from wrapped import art, storage
from wrapped.cards import duty_shift
from wrapped.dividends import spend_details
from wrapped.sources import (
  PACIFIC,
  authored_text,
  discord_image_url,
  image_source,
  live_post,
)

LAYOUT_VERSION = 1
CARD_REVISIONS = {
  "overview": 4,
  "months": 2,
  "duty": 4,
  "hailing": 1,
  "subspace": 2,
  "shaka": 2,
  "crystals": 3,
  "ferengi": 3,
  "target_lock": 2,
}
_image_locks = WeakValueDictionary()


def notice_embed(
  description: str, *, title: str = "AGIMUS Wrapped", color: discord.Color | None = None
) -> discord.Embed:
  return discord.Embed(
    title=title, description=description, color=color if color is not None else discord.Color.red()
  )


@dataclass
class CardImage:
  png: bytes
  stamp: str
  description: str
  jump_url: str | None

  def file(self):
    return discord.File(BytesIO(self.png), filename="wrapped.png")

  def container(self, year, member):
    container = BadgeContainer()
    container.add_text(f"## {get_emoji('agimus')} AGIMUS WRAPPED {year} - {member.mention}")
    container.add_gallery(discord.MediaGalleryItem("attachment://wrapped.png", description=self.description))
    return container


async def download_image(session, url):
  """Return the image and whether a failed request should be retried."""
  if not discord_image_url(url):
    return None, False
  limit = 24 * 1024 * 1024
  try:
    async with session.get(url, allow_redirects=False) as response:
      if response.status != 200:
        return None, response.status not in (404, 410)
      if response.content_type.startswith("video/") or (response.content_length or 0) > limit:
        return None, False
      data = bytearray()
      async for chunk in response.content.iter_chunked(65536):
        data.extend(chunk)
        if len(data) > limit:
          return None, False
    image = await asyncio.to_thread(art.decoded_image, data)
    return image, image is None
  except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
    logger.warning(f"Wrapped image temporarily unavailable ({type(exc).__name__}).")
    return None, True


async def illustrations(url, emoji):
  images = {}
  async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as session:
    images["meme"], _ = await download_image(session, url)
    for reaction in emoji:
      eid = reaction["id"]
      if eid is not None:
        images[str(eid)], _ = await download_image(
          session, f"https://cdn.discordapp.com/emojis/{int(eid)}.png?size=64"
        )
  return images


async def quote_illustrations(quote):
  available = {int(match["id"]) for match in art.CUSTOM_EMOJI.finditer(quote)}
  images = {}
  cacheable = True
  if not available:
    return images, cacheable
  connector = aiohttp.TCPConnector(limit_per_host=4)
  async with aiohttp.ClientSession(connector=connector, timeout=aiohttp.ClientTimeout(total=15)) as session:
    while True:
      visible = await asyncio.to_thread(art.visible_quote_emoji, quote, available)
      pending = sorted(visible.difference(images))
      if not pending:
        break
      requests = [
        download_image(session, f"https://cdn.discordapp.com/emojis/{eid}.webp?size=64") for eid in pending
      ]
      for eid, (image, retry) in zip(pending, await asyncio.gather(*requests)):
        if image is None:
          available.remove(eid)
        else:
          images[eid] = image
        if retry:
          cacheable = False
      # A missing icon's :name: can change wrapping and expose a different line.
      if all(eid in images for eid in pending):
        break
  return images, cacheable


def alt_text(key, p, name, year):
  title = art.TITLES[key]
  if key == "overview":
    info = (
      f"{p['xp']:,} Echelon XP across {len(p['activity'])} active days. Longest streak: {p['streak']} days."
    )
  elif key == "months":
    info = ", ".join(f"{month_abbr[i]} {v:,}" for i, v in enumerate(p["months"], 1))
  elif key == "duty":
    info = ". ".join(duty_shift(p["heat"])) + f". Biggest XP day: {p['peak'] or 'none'}, {p['amount']:,} XP."
    info += " Empty slots are dark. Red shades rank your active hours by post count, with amber for the busiest."
  elif key == "hailing":
    info = ", ".join(f"#{n}: {xp:,} XP" for n, xp in p["xp"])
    info += f". Recorded reactions: {p['given']:,} given, {p['received']:,} received."
  elif key == "subspace":
    info = "; ".join(
      f"#{n}: {mine:.1%} of your posts, {other:.1%} across the rest of the crew"
      for n, _, _, mine, other in p["rows"]
    )
  elif key == "shaka":
    info = f"{sum(p['months']):,} image posts. {p['clips']:,} made a Clip Show board."
    if p.get("source"):
      info += f" Maximum Impact: {p['source']['total']:,} reactions. {p.get('image_description', '')}"
  elif key == "crystals":
    info = ", ".join(f"{qty} {rank}" for rank, qty, _ in p["ranks"])
    info += (
      f". Rarest: {(p['rarest'] or {}).get('name', 'none')}. Completed rematerializations: {p['remats']}."
    )
  elif key == "ferengi":
    label, total, rows, notes = spend_details(p["dividends"])
    purchases = ". ".join(
      f"{reward}: quantity {qty if qty != '—' else 'unknown'}, dividends {amount if amount != '—' else 'unknown'}"
      for reward, qty, amount in rows
    )
    info = (
      f"{label}: {total:,}. {purchases}. {p['games']:,} games played, {p['chaired']:,} chaired. "
      f"Your own badge came back {p['returned']:,} times. " + " ".join(notes)
    )
  elif key == "translator":
    info = ", ".join(f"{word}: {n} of {p['documents']} saved messages" for word, n, _ in p["words"])
  else:
    quote = art.CUSTOM_EMOJI.sub(r":\g<name>:", p["quote"])
    info = f"#{p['channel_name']} · {p['source']['total']} reactions. {p['source']['crew']} distinct crewmates reacted. {quote}"
  text = f"AGIMUS Wrapped {year} / {name} / {title}. {info}"
  # Discord counts UTF-16 units for the 1024-character gallery description.
  return text.encode("utf-16-le")[:2048].decode("utf-16-le", errors="ignore")


async def prepare_card(scan, member, key, data):
  page = dict(data)
  jump = media_url = None
  source = page.get("source")
  if source:
    msg = await live_post(member.guild, member.id, source, key)
    if msg is not None:
      permissions = msg.channel.permissions_for(member)
      if not permissions.view_channel or not permissions.read_message_history:
        msg = None
    if msg is None:
      if key == "target_lock":
        return None
      page["source"] = None
    else:
      jump = msg.jump_url
      page["date"] = msg.created_at.astimezone(PACIFIC).strftime("%b %d").upper()
      if key == "shaka":
        page["image_id"], media_url = image_source(msg)
        page["image_description"] = next(
          (a.description for a in msg.attachments if str(a.id) == page["image_id"] and a.description), ""
        )
      else:
        page.update(quote=authored_text(msg), channel_name=msg.channel.name)

  year, name = scan["recap_year"], member.display_name
  signature = [LAYOUT_VERSION, year, name, key, page]
  # Appending a card revision preserves the original cache signatures for other cards.
  if key in CARD_REVISIONS:
    signature.append(CARD_REVISIONS[key])
  stamp = hashlib.sha256(json.dumps(signature, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
  cache_key = (scan["id"], member.id, key)
  lock = _image_locks.setdefault(cache_key, asyncio.Lock())
  async with lock:
    png = await storage.get_image(*cache_key, stamp)
    if png is None:
      images, cacheable = {}, True
      if media_url:
        images = await illustrations(media_url, source["emoji"])
        cacheable = images.get("meme") is not None
      elif key == "target_lock":
        images, cacheable = await quote_illustrations(page["quote"])
      png = await asyncio.to_thread(art.render, key, year, name, page, images)
      if cacheable:
        await storage.store_image(*cache_key, stamp, png)
  return CardImage(png, stamp, alt_text(key, page, name, year), jump)
