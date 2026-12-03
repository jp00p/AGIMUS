"""Annual Echelon, crystal, Tongo and opt-in Wordcloud summaries."""

import re
from collections import Counter, defaultdict
from datetime import datetime

import aiomysql
from wordcloud import STOPWORDS

from utils.string_utils import common_words, more_stopwords
from wrapped.sources import PACIFIC

STOP_WORDS = {w.casefold() for w in (*STOPWORDS, *common_words, *more_stopwords)}
WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?", re.UNICODE)


async def stream(db, sql, params):
  """Page through the result on the connection without buffering a year of messages."""
  async with db.connection.cursor(aiomysql.SSDictCursor) as rows:
    await rows.execute(sql, params)
    while batch := await rows.fetchmany(1000):
      for row in batch:
        yield row


def new_facts():
  return {
    "xp": 0,
    "activity": Counter(),
    "months": [0] * 12,
    "heat": [[0] * 24 for _ in range(7)],
    "days_xp": defaultdict(Counter),
    "channels": {},
    "given": 0,
    "received": 0,
    "ranks": [],
    "rarest": None,
    "remats": 0,
    "games": 0,
    "chaired": 0,
    "dividends": {},
    "returned": 0,
  }


async def activity(db, period, parents):
  facts = defaultdict(new_facts)
  crew = Counter()
  sql = """
    SELECT user_discord_id, xp_gained, channel_id, reason, UNIX_TIMESTAMP(created_at) AS stamp
      FROM echelon_progress_history
     WHERE xp_gained > 0 AND created_at >= FROM_UNIXTIME(%s) AND created_at < FROM_UNIXTIME(%s)
  """
  async for row in stream(db, sql, period):
    uid = row["user_discord_id"]
    f = facts[uid]
    when = datetime.fromtimestamp(int(row["stamp"]), PACIFIC)
    day = when.date().isoformat()
    value, reason = row["xp_gained"], row["reason"] or "other"
    f["xp"] += value
    f["activity"][day] += value
    f["days_xp"][day][reason] += value
    posting = reason == "posted_message"
    if posting:
      f["months"][when.month - 1] += 1
      f["heat"][when.weekday()][when.hour] += 1
    parent = parents.get(row["channel_id"])
    if parent is not None:
      c = f["channels"].setdefault(str(parent), [0, 0, set()])
      c[0] += value
      if posting:
        c[1] += 1
        c[2].add(day)
        crew[str(parent)] += 1
      f["given"] += int(reason == "added_reaction")
      f["received"] += int(reason == "got_single_reaction")

  for f in facts.values():
    for c in f["channels"].values():
      c[2] = len(c[2])
    by_day = f.pop("days_xp")
    peak = min(f["activity"], key=lambda day: (-f["activity"][day], day))
    f["peak_day"] = peak
    f["peak_reason"] = min(by_day[peak], key=lambda reason: (-by_day[peak][reason], reason))
  return facts, crew


async def crystals(db, period, facts):
  await db.execute("SELECT rarity_rank, name FROM crystal_ranks ORDER BY rarity_rank DESC")
  ranks = [(r["rarity_rank"], r["name"]) for r in await db.fetchall()]
  await db.execute(
    """
    SELECT h.to_user_id AS uid, t.id, t.name, t.icon, t.description, t.rarity_rank, COUNT(*) AS qty
      FROM crystal_instance_history h
      JOIN crystal_instances i ON i.id = h.crystal_instance_id
      JOIN crystal_types t ON t.id = i.crystal_type_id
     WHERE h.event_type = 'replicated' AND h.to_user_id IS NOT NULL
       AND h.occurred_at >= FROM_UNIXTIME(%s) AND h.occurred_at < FROM_UNIXTIME(%s)
     GROUP BY h.to_user_id, t.id ORDER BY t.rarity_rank DESC, qty ASC, t.name, t.id
  """,
    period,
  )
  by_user = defaultdict(Counter)
  for row in await db.fetchall():
    uid = row["uid"]
    by_user[uid][row["rarity_rank"]] += row["qty"]
    if facts[uid]["rarest"] is None:
      facts[uid]["rarest"] = {k: row[k] for k in ("name", "icon", "description", "rarity_rank")}
  await db.execute(
    """
    SELECT user_discord_id AS uid, COUNT(*) AS qty FROM crystal_rematerializations
     WHERE status = 'completed' AND completed_at >= FROM_UNIXTIME(%s) AND completed_at < FROM_UNIXTIME(%s)
     GROUP BY user_discord_id
  """,
    period,
  )
  for row in await db.fetchall():
    facts[row["uid"]]["remats"] = row["qty"]
  for uid, count in by_user.items():
    facts[uid]["ranks"] = [[name, count[rank], rank] for rank, name in ranks]
  return ranks


async def ferengi(db, period, facts):
  queries = (
    ("games", "user_discord_id", "tongo_game_players", "joined_at"),
    ("chaired", "chair_user_id", "tongo_games", "created_at"),
  )
  for stat, user, table, stamp in queries:
    await db.execute(
      f"""
      SELECT {user} AS uid, COUNT(*) AS qty FROM {table}
      WHERE {stamp} >= FROM_UNIXTIME(%s) AND {stamp} < FROM_UNIXTIME(%s)
        AND {user} IS NOT NULL GROUP BY {user}
    """,
      period,
    )
    for row in await db.fetchall():
      facts[row["uid"]][stat] = row["qty"]
  # Legacy wagers retained instance and thrower, but carried no round ID. Match
  # the actual rewarded instance within its own round and omit ambiguous joins.
  await db.execute(
    """
    SELECT r.user_discord_id AS uid, COUNT(*) AS qty
      FROM tongo_game_rewards r
      JOIN tongo_games g ON g.id = r.game_id
      JOIN tongo_game_players p ON p.game_id = r.game_id AND p.user_discord_id = r.user_discord_id
     WHERE r.rewarded_at >= FROM_UNIXTIME(%s) AND r.rewarded_at < FROM_UNIXTIME(%s)
       AND EXISTS (
         SELECT 1 FROM badge_instance_history h
          WHERE h.badge_instance_id = r.badge_instance_id AND h.from_user_id = r.user_discord_id
            AND h.event_type = 'tongo_risk' AND h.occurred_at BETWEEN g.created_at AND r.rewarded_at
            AND NOT EXISTS (
              SELECT 1 FROM tongo_game_players other
               WHERE other.user_discord_id = p.user_discord_id AND other.game_id <> p.game_id
                 AND other.joined_at BETWEEN g.created_at AND r.rewarded_at
            )
       )
     GROUP BY r.user_discord_id
  """,
    period,
  )
  for row in await db.fetchall():
    facts[row["uid"]]["returned"] = row["qty"]


async def translators(db, period, parents):
  """Measure document frequency against the rest of the participating crew."""
  per_user = defaultdict(Counter)
  totals, documents, last = Counter(), Counter(), {}
  sources = defaultdict(set)
  sql = """
    SELECT h.id, h.user_discord_id AS uid, h.channel_id, h.message_text
      FROM message_history h JOIN users u ON u.discord_id = h.user_discord_id
     WHERE u.log_messages = 1 AND h.time_created >= FROM_UNIXTIME(%s) AND h.time_created < FROM_UNIXTIME(%s)
  """
  async for row in stream(db, sql, period):
    uid = row["uid"]
    channel = row["channel_id"]
    parent = parents.get(int(channel)) if channel.isdecimal() else None
    if parent is None:
      continue
    sources[uid].add(parent)
    tokens = {
      w for w in WORD.findall(row["message_text"].casefold()) if 3 <= len(w) <= 40 and w not in STOP_WORDS
    }
    documents[uid] += 1
    last[uid] = max(last.get(uid, 0), row["id"])
    totals.update(tokens)
    per_user[uid].update(tokens)

  result = {}
  total_docs = sum(documents.values())
  for uid, terms in per_user.items():
    mine, others = documents[uid], total_docs - documents[uid]
    if not others:
      continue
    words = []
    for term, seen in terms.items():
      other = totals[term] - seen
      expected = mine * other / others
      if seen >= 3 and seen > expected:
        words.append(((seen + 2) / (expected + 2), seen, term, seen / expected if other else None))
    words.sort(key=lambda w: (-w[0], -w[1], w[2]))
    if words:
      result[uid] = (
        last[uid],
        {
          "documents": mine,
          "channels": sorted(sources[uid]),
          "words": [[w, n, lift] for _, n, w, lift in words[:3]],
        },
      )
  return result


def channel_rankings(channels, crew, visible):
  """Rank within the same current set of eligible channels for both populations."""
  rows = [(cid, *values) for cid, values in channels.items() if cid in visible]
  xp = sorted(rows, key=lambda r: (-r[1], int(r[0])))[:3]
  my_total = sum(r[2] for r in rows)
  other_total = sum(n for cid, n in crew.items() if cid in visible) - my_total
  affinity = []
  if my_total and other_total > 0:
    for cid, _, posts, days in rows:
      others = crew.get(cid, 0) - posts
      expected = my_total * others / other_total
      if posts >= 10 and days >= 3 and others > 0 and posts > expected:
        score = (posts + 5) / (expected + 5)
        affinity.append((score, cid, posts, days, posts / my_total, others / other_total))
  affinity.sort(key=lambda r: (-r[0], -r[2], int(r[1])))
  return (
    [[visible[cid], amount] for cid, amount, _, _ in xp],
    [[visible[cid], posts, days, mine, other] for _, cid, posts, days, mine, other in affinity[:3]],
  )
