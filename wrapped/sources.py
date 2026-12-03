"""Discord sources that can be used on a shareable Wrapped card."""

import re
from datetime import datetime
from pathlib import PurePosixPath
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import discord

from common.config_utils import config

PACIFIC = ZoneInfo("America/Los_Angeles")
FIRST_YEAR = 2026
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
CHANNEL_TYPES = (discord.TextChannel, discord.ForumChannel, discord.VoiceChannel, discord.StageChannel)


def year_start(year):
  return datetime(year, 1, 1, tzinfo=PACIFIC)


def alias(channel):
  return channel.name.encode("ascii", errors="ignore").decode().strip()


def in_channel_list(channel, keys):
  ids = {str(config["channels"].get(key, key)) for key in keys}
  return alias(channel) in keys or str(channel.id) in ids


def public_source(channel):
  if channel is None:
    return False
  parent = channel
  if isinstance(channel, discord.Thread):
    parent = channel.parent
    if parent is None or channel.is_private():
      return False
  if not isinstance(parent, CHANNEL_TYPES) or parent.is_nsfw():
    return False

  excluded = config["commands"]["wrapped"]["excluded_channels"]
  if in_channel_list(parent, excluded) or (parent is not channel and in_channel_list(channel, excluded)):
    return False
  for principal in (parent.guild.default_role, parent.guild.me):
    if principal is None:
      return False
    perms = parent.permissions_for(principal)
    if not (perms.view_channel and perms.read_message_history):
      return False
  return True


def wordcloud_source(channel):
  excluded = config["handlers"]["save_message"]["blocked_channels"]
  if isinstance(channel, discord.Thread) and in_channel_list(channel.parent, excluded):
    return False
  return not in_channel_list(channel, excluded)


def is_temba(channel):
  return channel is not None and (
    channel.id == config["channels"].get("temba-his-arms-wide") or alias(channel) == "temba-his-arms-wide"
  )


async def discover(guild, start, end):
  """Include public active and archived threads, rolling their XP up to the parent."""
  channels = {}
  parents = [c for c in guild.channels if public_source(c) and c.created_at < end]
  for parent in parents:
    channels[parent.id] = parent
  for thread in await guild.active_threads():
    if thread.parent_id in channels and thread.created_at < end and public_source(thread):
      channels[thread.id] = thread
  for parent in parents:
    if not isinstance(parent, (discord.TextChannel, discord.ForumChannel)):
      continue
    try:
      async for thread in parent.archived_threads(limit=None):
        if thread.archive_timestamp and thread.archive_timestamp < start:
          break
        if thread.created_at < end and public_source(thread):
          channels[thread.id] = thread
    except (discord.NotFound, discord.Forbidden):
      # The channel or its archive can disappear while enumerating the guild.
      continue
  return channels


def discord_image_url(url):
  """Use the Discord attachment/CDN proxy, including its signed query string."""
  if not url:
    return None
  parts = urlsplit(str(url))
  if parts.scheme == "https" and parts.hostname in {
    "cdn.discordapp.com",
    "media.discordapp.net",
    "images-ext-1.discordapp.net",
    "images-ext-2.discordapp.net",
  }:
    return str(url)
  return None


def image_source(message):
  """An image upload or an image-type embed. A video poster is never a meme image."""
  for attachment in message.attachments:
    content_type = (attachment.content_type or "").partition(";")[0].lower()
    if content_type.startswith("video/") or PurePosixPath(attachment.filename).suffix.lower() in {
      ".mp4",
      ".mov",
      ".mkv",
      ".webm",
      ".avi",
      ".m4v",
    }:
      return None
  if any(e.type in ("video", "gifv") or getattr(e.video, "url", None) for e in message.embeds):
    return None
  for attachment in message.attachments:
    content_type = (attachment.content_type or "").partition(";")[0].lower()
    extension = PurePosixPath(attachment.filename).suffix.lower()
    if attachment.is_spoiler():
      continue
    if content_type in IMAGE_TYPES or (not content_type and extension in IMAGE_EXTENSIONS):
      url = discord_image_url(attachment.url)
      if url:
        return str(attachment.id), url
  for embed in message.embeds:
    if embed.type != "image" or "||" in message.content:
      continue
    for media in (embed.image, embed.thumbnail):
      url = discord_image_url(getattr(media, "proxy_url", None)) or discord_image_url(
        getattr(media, "url", None)
      )
      if url:
        return url.partition("?")[0], url
  return None


def is_text_post(message):
  if message.attachments or message.stickers or message.embeds or getattr(message, "poll", None):
    return False
  # A link, mention, spoiler or custom emoji alone is not a standalone quotation.
  if "||" in message.content:
    return False
  words = re.sub(r"https?://\S+|<[^>\s]+>", "", message.content, flags=re.IGNORECASE)
  return any(char.isalnum() for char in words)


def authored_text(message):
  text = message.clean_content.strip()
  for channel in message.channel_mentions:
    if not public_source(channel):
      text = text.replace(f"#{channel.name}", "#channel")
  return text


def ordinary(message):
  return (
    not message.author.bot
    and not message.webhook_id
    and message.type in (discord.MessageType.default, discord.MessageType.reply)
    and not message.snapshots
  )


async def live_post(guild, owner_id, source, kind):
  """Check Discord again before displaying or sharing a saved source reference."""
  channel_id = source["channel"]
  channel = guild.get_channel_or_thread(channel_id)
  try:
    if channel is None:
      channel = await guild.fetch_channel(channel_id)
    if not public_source(channel):
      return None
    message = await channel.fetch_message(source["id"])
  except (discord.Forbidden, discord.NotFound):
    return None
  if message.author.id != owner_id or not ordinary(message):
    return None
  if kind == "shaka":
    if is_temba(channel) and image_source(message):
      return message
  elif kind == "target_lock" and is_text_post(message):
    return message
  return None
