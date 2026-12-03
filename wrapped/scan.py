"""Manually invoked, restartable Wrapped history scan. Progress is committed per channel."""

import asyncio
import json
from collections import defaultdict
from datetime import datetime, timezone

import discord

from common.logs import logger
from utils.database import AgimusDB
from wrapped import dividends, statistics
from wrapped.sources import (
  PACIFIC,
  discover,
  image_source,
  in_channel_list,
  is_temba,
  is_text_post,
  live_post,
  ordinary,
  public_source,
  wordcloud_source,
  year_start,
)
from wrapped.storage import target_lock_source

_running = {}


def better(ref, previous):
  return previous is None or (ref["total"], -ref["id"]) > (previous["total"], -previous["id"])


async def scan_channel(channel, start, end, boards, overrides_before=None, users=None):
  if users is None:
    users = {}
  # Forums store their messages in post threads. An empty interval can reuse the checkpoint as-is.
  if isinstance(channel, discord.ForumChannel) or start >= end:
    return users
  temba = is_temba(channel)
  earlier_overrides = users.get("_earlier_overrides", {})
  after = discord.Object(id=discord.utils.time_snowflake(start) - 1)
  async for msg in channel.history(after=after, before=end, oldest_first=True, limit=None):
    if overrides_before and msg.created_at < overrides_before and msg.author.id == channel.guild.me.id:
      receipt = dividends.earlier_override(msg)
      if receipt:
        recipient, cost = receipt
        line = earlier_overrides.setdefault(recipient, [0, 0])
        line[0] += 1
        line[1] += cost
    if not ordinary(msg):
      continue
    meme = temba and image_source(msg)
    reactions = sum(r.count for r in msg.reactions)
    text = reactions and is_text_post(msg)
    if not (meme or text):
      continue
    user = users.setdefault(str(msg.author.id), {})
    if meme:
      months = user.setdefault("meme_months", [0] * 12)
      months[msg.created_at.astimezone(PACIFIC).month - 1] += 1
      user["clips"] = user.get("clips", 0) + int(msg.id in boards)
    if not reactions:
      continue
    key = "shaka" if meme else "target_lock"
    ref = {"id": msg.id, "channel": channel.id, "total": reactions}
    previous = target_lock_source(user) if key == "target_lock" else user.get(key)
    if better(ref, previous):
      if meme:
        ref["emoji"] = [
          {
            "id": getattr(r.emoji, "id", None),
            "name": getattr(r.emoji, "name", str(r.emoji)),
            "count": r.count,
          }
          for r in sorted(msg.reactions, key=lambda r: (-r.count, str(r.emoji)))[:3]
        ]
      user[key] = ref
  if overrides_before:
    users["_earlier_overrides"] = earlier_overrides
  return users


async def distinct_crew(message):
  ids = set()
  for reaction in message.reactions:
    types = [discord.ReactionType.normal]
    if reaction.count_details.burst:
      types.append(discord.ReactionType.burst)
    for kind in types:
      async for member in reaction.users(type=kind):
        if not member.bot and member.id != message.author.id:
          ids.add(member.id)
  return len(ids)


async def progress(guild_id, year):
  async with AgimusDB(dictionary=True) as db:
    await db.execute(
      """
      SELECT id, published_at FROM wrapped_scans WHERE guild_id = %s AND recap_year = %s ORDER BY id DESC LIMIT 1
    """,
      (guild_id, year),
    )
    row = await db.fetchone()
    if not row:
      return "Discovering channels."
    if row["published_at"]:
      return "The previous scan is available."
    await db.execute(
      """
      SELECT COUNT(result) AS done, COUNT(*) AS total FROM wrapped_scan_channels WHERE scan_id = %s
    """,
      (row["id"],),
    )
    info = await db.fetchone()
  return f"{info['done']:,}/{info['total']:,} channels and threads checkpointed."


async def start_scan(guild, year, refresh=False, full_rebuild=False):
  key = (guild.id, year)
  if key in _running:
    return f"Scan already running. {await progress(*key)}"

  ready = asyncio.get_running_loop().create_future()

  async def run():
    async with AgimusDB(dictionary=True) as db:
      lock = f"agimus.wrapped.{guild.id}.{year}"
      await db.execute("SELECT GET_LOCK(%s, 0) AS acquired", (lock,))
      if not (await db.fetchone())["acquired"]:
        ready.set_result(f"Scan already running. {await progress(*key)}")
        return
      try:
        await run_locked(db, guild, year, refresh, ready, full_rebuild)
      finally:
        await db.execute("SELECT RELEASE_LOCK(%s)", (lock,))

  def finished(task):
    _running.pop(key, None)
    if task.cancelled():
      ready.cancel()
      return
    error = task.exception()
    if error is not None:
      logger.error(
        f"Wrapped scan failed for {guild.id}/{year}", exc_info=(type(error), error, error.__traceback__)
      )
      if not ready.done():
        ready.set_exception(error)

  task = asyncio.create_task(run(), name=f"wrapped-{guild.id}-{year}")
  _running[key] = task
  task.add_done_callback(finished)
  return await asyncio.shield(ready)


async def run_locked(db, guild, year, refresh, ready, full_rebuild=False):
  await db.execute(
    """
    SELECT id, cutoff, published_at, IF(published_at IS NULL, channel_totals, NULL) AS draft_plan FROM wrapped_scans
     WHERE guild_id = %s AND recap_year = %s ORDER BY id DESC LIMIT 1
  """,
    (guild.id, year),
  )
  row = await db.fetchone()
  if row and row["published_at"] and not (refresh or full_rebuild):
    ready.set_result(f"Wrapped {year} is ready. Use refresh:True to build a new snapshot.")
    return
  start = year_start(year)
  baseline = None
  if row and not row["published_at"]:
    scan_id, cutoff = row["id"], row["cutoff"]
    baseline = json.loads(row["draft_plan"]) if row["draft_plan"] else None
    mode = "incremental" if baseline else "full"
    ready.set_result(f"Resuming the {year} {mode} scan. {await progress(guild.id, year)}")
  else:
    cutoff = min(int(datetime.now(timezone.utc).timestamp()), int(year_start(year + 1).timestamp()))
    if row and not full_rebuild and row["cutoff"] <= cutoff:
      await db.execute(
        "SELECT 1 FROM wrapped_scan_channels WHERE scan_id = %s AND result IS NOT NULL LIMIT 1", (row["id"],)
      )
      if await db.fetchone():
        baseline = {"scan_id": row["id"], "cutoff": row["cutoff"]}
    # Only published rows expose channel totals. Drafts use this JSON field to
    # remember the source snapshot across restarts until publication replaces it.
    await db.execute(
      "INSERT INTO wrapped_scans (guild_id, recap_year, cutoff, channel_totals) VALUES (%s, %s, %s, %s)",
      (guild.id, year, cutoff, json.dumps(baseline) if baseline else None),
    )
    scan_id = db.lastrowid
    mode = "incremental" if baseline else "full"
    ready.set_result(f"Started the {year} {mode} scan. Run this command again to check progress.")
  end = datetime.fromtimestamp(cutoff, timezone.utc)
  channels = await discover(guild, start, end)
  if not channels:
    raise RuntimeError("No crew-visible channels with readable history were discovered.")
  parents = {cid: (c.parent_id if isinstance(c, discord.Thread) else cid) for cid, c in channels.items()}
  await db.executemany(
    """
    INSERT INTO wrapped_scan_channels (scan_id, channel_id, parent_id) VALUES (%s, %s, %s)
    ON DUPLICATE KEY UPDATE parent_id = wrapped_scan_channels.parent_id
  """,
    [(scan_id, cid, pid) for cid, pid in parents.items()],
  )
  # The old replicator announced the amount and mentioned the recipient. Stop
  # at the first committed redemption so a modern announcement cannot also count.
  await db.execute("SELECT UNIX_TIMESTAMP(MIN(redeemed_at)) AS first_receipt FROM tongo_dividend_redemptions")
  first_receipt = (await db.fetchone())["first_receipt"]
  overrides_before = (
    min(end, datetime.fromtimestamp(first_receipt, timezone.utc)) if first_receipt is not None else end
  )
  zeks = {
    cid
    for cid, channel in channels.items()
    if isinstance(channel, discord.TextChannel)
    and overrides_before > start
    and in_channel_list(channel, ("zeks-table",))
  }
  await db.execute(
    """
    SELECT channel_id, result IS NULL AS pending, JSON_CONTAINS_PATH(result, 'one', '$._earlier_overrides') AS checked_overrides
      FROM wrapped_scan_channels WHERE scan_id = %s
  """,
    (scan_id,),
  )
  checkpoints = await db.fetchall()
  pending = [
    r["channel_id"]
    for r in checkpoints
    if r["pending"] or (r["channel_id"] in zeks and not r["checked_overrides"])
  ]
  await db.execute(
    """
    SELECT DISTINCT message_id FROM starboard_posts
     WHERE CAST(message_id AS UNSIGNED) >= %s AND CAST(message_id AS UNSIGNED) < %s
  """,
    (discord.utils.time_snowflake(start), discord.utils.time_snowflake(end)),
  )
  boards = {int(r["message_id"]) for r in await db.fetchall()}
  for cid in pending:
    channel = channels.get(cid)
    if channel is None or not public_source(channel):
      continue
    since, prior = start, None
    if baseline:
      await db.execute(
        "SELECT result FROM wrapped_scan_channels WHERE scan_id = %s AND channel_id = %s AND parent_id = %s",
        (baseline["scan_id"], cid, parents[cid]),
      )
      saved = await db.fetchone()
      if saved and saved["result"] is not None:
        prior = json.loads(saved["result"])
        if cid in zeks and "_earlier_overrides" not in prior:
          prior = None
        else:
          since = datetime.fromtimestamp(baseline["cutoff"], timezone.utc)
    try:
      result = await scan_channel(channel, since, end, boards, overrides_before if cid in zeks else None, prior)
    except (discord.Forbidden, discord.NotFound):
      # Discard partial results from channels that became inaccessible.
      parents.pop(cid, None)
      continue
    await db.execute(
      "UPDATE wrapped_scan_channels SET result = %s WHERE scan_id = %s AND channel_id = %s",
      (json.dumps(result), scan_id, cid),
    )

  # A channel removed between attempts cannot contribute its old checkpoint.
  parents = {cid: pid for cid, pid in parents.items() if public_source(channels[cid])}
  discarded = [(scan_id, r["channel_id"]) for r in checkpoints if r["channel_id"] not in parents]
  if discarded:
    await db.executemany("DELETE FROM wrapped_scan_channels WHERE scan_id = %s AND channel_id = %s", discarded)
  period = (int(start.timestamp()), cutoff)
  facts, crew = await statistics.activity(db, period, parents)
  ranks = await statistics.crystals(db, period, facts)
  await statistics.ferengi(db, period, facts)
  spending = await dividends.statements(db, period)
  word_parents = {cid: pid for cid, pid in parents.items() if wordcloud_source(channels[cid])}
  word_results = await statistics.translators(db, period, word_parents)

  candidates = defaultdict(list)
  # Read one checkpoint at a time; never load an entire server's message history.
  for cid in parents:
    await db.execute(
      "SELECT result FROM wrapped_scan_channels WHERE scan_id = %s AND channel_id = %s", (scan_id, cid)
    )
    saved = (await db.fetchone())["result"]
    checkpoint = json.loads(saved or "{}")
    for uid, (quantity, cost) in checkpoint.pop("_earlier_overrides", {}).items():
      dividends.add_earlier_overrides(spending[uid], quantity, cost)
    for uid, v in checkpoint.items():
      if "meme_months" in v:
        facts[uid]["meme_months"] = v["meme_months"]
        facts[uid]["clips"] = v["clips"]
        facts[uid]["shaka"] = v.get("shaka")
        facts[uid]["temba"] = cid
      if top_post := target_lock_source(v):
        candidates[uid].append(top_post)

  for uid, refs in candidates.items():
    for ref in sorted(refs, key=lambda r: (-r["total"], r["id"])):
      post = await live_post(guild, int(uid), ref, "target_lock")
      if post is None:
        continue
      try:
        ref["crew"] = await distinct_crew(post)
      except (discord.NotFound, discord.Forbidden):
        continue
      facts[uid]["target_lock"] = ref
      break

  for uid, statement in spending.items():
    if uid in facts or dividends.has_spending(statement):
      facts[uid]["dividends"] = statement

  # Publication is a single atomic switch. Re-running after any failure discards
  # partially assembled recaps while retaining completed channel checkpoints.
  await db.execute("DELETE FROM wrapped_recaps WHERE scan_id = %s", (scan_id,))
  for uid in facts.keys() | word_results.keys():
    f = facts[uid]
    if not f["ranks"]:
      f["ranks"] = [[name, 0, rank] for rank, name in ranks]
    f.pop("days_xp", None)
    anchor, words = word_results.get(uid, (None, None))
    await db.execute(
      """
      INSERT INTO wrapped_recaps (scan_id, user_id, facts, word_anchor, translator)
      SELECT %s, %s, %s, h.id, IF(u.log_messages AND h.id IS NOT NULL, %s, NULL)
        FROM users u LEFT JOIN message_history h ON h.id = %s AND h.user_discord_id = u.discord_id
       WHERE u.discord_id = %s AND u.xp_enabled
    """,
      (scan_id, int(uid), json.dumps(f), json.dumps(words) if words else None, anchor, uid),
    )
  await db.execute(
    "UPDATE wrapped_scans SET channel_totals = %s, published_at = CURRENT_TIMESTAMP WHERE id = %s",
    (json.dumps(crew), scan_id),
  )
  await db.execute(
    "DELETE FROM wrapped_scans WHERE guild_id = %s AND recap_year = %s AND id < %s", (guild.id, year, scan_id)
  )
  logger.info(f"Published AGIMUS Wrapped {year} for guild {guild.id} (scan {scan_id}).")
