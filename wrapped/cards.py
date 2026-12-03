"""Turn one annual snapshot into the available pages of a private recap."""

import calendar
from datetime import date

from wrapped.dividends import has_spending
from wrapped.sources import is_temba, public_source, wordcloud_source
from wrapped.statistics import channel_rankings
from wrapped.storage import target_lock_source


def visible_channels(guild, member):
  return {
    str(c.id): c
    for c in guild.channels
    if public_source(c)
    and c.permissions_for(member).view_channel
    and c.permissions_for(member).read_message_history
  }


def longest_streak(days):
  best = run = 0
  previous = None
  for day in sorted(map(date.fromisoformat, days)):
    run = run + 1 if previous and (day - previous).days == 1 else 1
    best = max(best, run)
    previous = day
  return best


def pages_for(row, guild, member):
  f, words = row["facts"], row["words"]
  visible = visible_channels(guild, member)
  xp, affinity = channel_rankings(
    f["channels"], row["channel_totals"], {cid: c.name for cid, c in visible.items()}
  )
  pages = {
    "overview": {"xp": f["xp"], "activity": f["activity"], "streak": longest_streak(f["activity"])},
    "months": {"months": f["months"]},
    "duty": {
      "heat": f["heat"],
      "peak": f.get("peak_day"),
      "amount": max(f["activity"].values(), default=0),
      "reason": f.get("peak_reason") or "",
    },
    "hailing": {"xp": xp, "given": f["given"], "received": f["received"]},
  }
  if affinity:
    pages["subspace"] = {"rows": affinity}
  temba = visible.get(str(f.get("temba")))
  if temba and is_temba(temba):
    pages["shaka"] = {"months": f["meme_months"], "clips": f["clips"], "source": f.get("shaka")}
  if f["rarest"] or f["remats"]:
    pages["crystals"] = {"ranks": f["ranks"], "rarest": f["rarest"], "remats": f["remats"]}
  if f["games"] or f["chaired"] or f["returned"] or has_spending(f["dividends"]):
    pages["ferengi"] = {k: f[k] for k in ("games", "chaired", "returned", "dividends")}
  if words and all(str(cid) in visible and wordcloud_source(visible[str(cid)]) for cid in words["channels"]):
    pages["translator"] = {"words": words["words"], "documents": words["documents"]}
  if source := target_lock_source(f):
    pages["target_lock"] = {"source": source}
  return pages


def duty_shift(heat):
  # Ties use weekday/hour order, then the earliest six-hour watch.
  shifts = ("Delta", "Alpha", "Beta", "Gamma")
  totals = [sum(sum(row[6 * n : 6 * n + 6]) for row in heat) for n in range(4)]
  if not any(totals):
    return "No posting shift", "No recorded posting hours"
  shift = shifts[max(range(4), key=lambda n: totals[n])]
  day, hour = max(((d, h) for d in range(7) for h in range(24)), key=lambda p: heat[p[0]][p[1]])
  return (
    f"{shift} Shift",
    f"Peak hour: {calendar.day_name[day]}s at {hour % 12 or 12} {'PM' if hour >= 12 else 'AM'}",
  )
