"""Once-per-owner Holodeck achievements. Only reviewed definitions participate."""
import hashlib
import json
from collections import Counter
from services.holodeck.catalog import CAPTAIN, CARDS, FAMILIES, ROOT, family, lineup_kind

DEFINITIONS = json.loads((ROOT / "achievements.json").read_text(encoding="utf-8"))
for tier, title in enumerate(("Illuminated", "Aurum", "Celestial", "Radiance", "Resonance", "Transcendent"), 1):
  DEFINITIONS.append(dict(id=f"enhancement_{tier}", approved=True, kind="enhancement", value=tier,
                          title=title, description=f"Enhance a Holo to {title} for the first time."))

for milestone, title, description in (
  ("away_success", "First Landing", "Complete a successful Away Mission."),
  ("away_exceptional", "Above and Beyond", "Achieve an Exceptional Success on an Away Mission."),
  ("away_hard", "Against the Odds", "Succeed on a Critical Away Mission."),
  ("away_lock", "Pattern Acquired", "Save a crewmember with a crew ability or a Transporter Lock."),
  ("away_wipe", "They're Dead, Jim", "Lose all three crewmembers on a single Away Mission."),
  ("away_recruit", "One More to Beam Up", "Bring a new crewmember back from an Away Mission."),
):
  DEFINITIONS.append(dict(id=milestone, approved=True, kind=milestone, value=1, title=title, description=description))

ACTIVE = {r["id"]: r for r in DEFINITIONS if r["approved"] is True}
# A changed approval list or rule requires another history pass. Copy edits do not.
RULES = sorted((key, row["kind"], row["value"]) for key, row in ACTIVE.items())
HISTORY_RECEIPT = "public-achievements:" + hashlib.sha256(json.dumps(RULES).encode()).hexdigest()
BRIDGE_PAIRS = {key: set(row["value"]) for key, row in ACTIVE.items() if row["kind"] == "bridge_pair"}
TOTALS = {"program": {"runs", "programs"}, "trade_complete": {"trades", "partners"}, "received": {"matches"}}


def collection(roster):
  keys = (roster.archive & CARDS.keys()) - {CAPTAIN}
  counts = Counter(family(k) for k in keys)
  # Keep the original coverage rule and its historical receipt stable across the TLO rename.
  series = {CARDS[k]["series"] for k in keys}
  if "TLO" in series:
    series.add("ORIGINAL")
  return {
    "variants": len(keys), "characters": len(counts), "depth": max(counts.values(), default=0),
    "complete": sum(n > 1 and n == len(FAMILIES[f]) for f, n in counts.items()),
    "keys": keys, "families": counts.keys(),
    "series": series, "rarity": {CARDS[k]["rarity"] for k in keys},
  }


def lineup_facts(roster, team):
  kind = lineup_kind(team)
  lineup = roster.lineup(team)
  keys = [k for k in lineup if k in CARDS]
  full = len(keys) == len(lineup)
  facts = {("seat", kind): bool(keys), ("full", kind): full,
           ("title", kind): bool(roster.titles.get(team, "").strip())}
  if kind == "bridge":
    series = {CARDS[k]["series"] for k in keys}
    facts.update(chair=lineup[0] == CAPTAIN, mixed=len(series) == 9, same=full and len(series) == 1)
    for key, pair in BRIDGE_PAIRS.items():
      if pair.issubset(keys):
        facts["bridge_pair", key] = True
  else:
    facts.update(clones=full and len(set(map(family, keys))) == 1,
                 uniform=full and len({CARDS[k]["rarity"] for k in keys}) == 1)
  return facts


def snapshot(roster):
  facts = dict(owned=sum(k in CARDS and k != CAPTAIN and bool(v) for k,v in roster.copies.items()))
  for team in roster.teams:
    for metric, hit in lineup_facts(roster, team).items():
      facts[metric] = hit or facts.get(metric, False)
  facts["teams"] = facts["full", "bridge"] and facts["full", "club"]
  return facts


def lineup_art(roster, kind, metric):
  if metric == "teams":
    metric = ("full", "bridge")
  for team in roster.lineup_ids(kind):
    if lineup_facts(roster, team).get(metric):
      return [k for k in roster.lineup(team) if k in CARDS]
  return []


def event(kind, d):
  facts = {}
  if kind == "program":
    results = d["results"]
    ranks = {r["rarity"] for r in results}
    facts.update(program=True, four=len(results)==4, rainbow=len(ranks)==4,
                 double=len({r["symbol"] for r in results})<len(results),
                 fresh=len(results)==4 and all(r["label"]=="New Character!" for r in results),
                 legend="Legendary" in ranks, myth="Mythic" in ranks, both={"Legendary","Mythic"} <= ranks)
    facts["run",d["program"]] = True
  elif kind == "received":
    facts.update(matched=d["matched"], delivery=d["matched"] and d["source"]=="trade",
                 returning=d["label"]=="Welcome Back!", duplicate=d["label"]=="Additional Copy",
                 gift=d.get("gift",False))
  elif kind == "away_complete":
    success = d["outcome"] in ("success", "exceptional")
    facts.update(away_success=success, away_exceptional=d["outcome"] == "exceptional",
                 away_hard=success and d["difficulty"] == 2, away_lock=d["rescued"] is not None,
                 away_recruit=bool(d["holo"]), away_wipe=set(d.get("lost", ())) == {0, 1, 2})
  elif kind == "sent":
    facts["give"] = d.get("gift",False)
  elif kind == "trade_complete":
    facts["swap_trade"] = not d["gift"]
  elif kind == "wish":
    facts["wish"] = not d["remove"]
  elif kind in ("welcome","prime"):
    facts[kind] = True
  elif kind == "title":
    facts["title",lineup_kind(d["team"])] = bool(d["title"].strip())
  if "teams" in d:
    for team, size in (("bridge",9),("club",6)):
      sizes = [len(slots) for t, slots in d["teams"].items() if lineup_kind(t) == team]
      facts["seat",team] = any(sizes)
      facts["full",team] = size in sizes
  return facts


def qualifies(row, facts):
  kind, value = row["kind"], row["value"]
  if kind == "bridge_pair":
    return facts.get(("bridge_pair", row["id"]), False)
  if kind == "set":
    return "keys" in facts and facts["keys"].issuperset(value)
  if kind == "subset":
    return "keys" in facts and len(facts["keys"].intersection(value[1])) >= value[0]
  if kind == "coverage":
    return value[0] in facts and facts[value[0]].issuperset(value[1])
  if kind == "group":
    return "families" in facts and facts["families"] >= set(value)
  if isinstance(value,str):
    return facts.get((kind,value),False)
  return facts.get(kind,0) >= value


async def totals(db, owner, kinds):
  facts = {}
  for kind, metrics in TOTALS.items():
    if not metrics.intersection(kinds):
      continue
    field = {"program":"program","received":"matched","trade_complete":"gift"}[kind]
    await db.execute("""SELECT JSON_UNQUOTE(JSON_EXTRACT(details,%s)) AS bucket, COUNT(*) AS n
                        FROM holo_events WHERE owner_id=%s AND event_type=%s GROUP BY bucket""",
                     ("$."+field,owner,kind))
    counts = {r["bucket"]:r["n"] for r in await db.fetchall()}
    if kind == "program":
      facts.update(runs=sum(counts.values()), programs=len(counts))
    elif kind == "received":
      facts["matches"] = counts.get("true",0)
    else:
      facts["trades"] = counts.get("false",0)
      if "partners" in kinds:
        await db.execute("""SELECT COUNT(DISTINCT JSON_UNQUOTE(JSON_EXTRACT(details,'$.partner'))) AS n
                            FROM holo_events WHERE owner_id=%s AND event_type='sent'
                            AND JSON_UNQUOTE(JSON_EXTRACT(details,'$.gift'))='false'""",(owner,))
        facts["partners"] = (await db.fetchone())["n"]
  return facts


def replay(roster, events, facts):
  """Recover historical inventory peaks and completed lineups from the ordered audit trail."""
  past = type(roster)(roster.owner)
  pictures = {}
  for entry in events:
    kind = entry["event_type"]
    d = json.loads(entry["details"])
    hits = event(kind,d)
    key = d.get("symbol") or d.get("key")
    if kind == "received" and key in CARDS:
      past.copies.setdefault(key,[]).append(d["instance"])
      if d.get("prime"):
        past.prime[family(key)] = key
      if d.get("source") != "trade":
        facts["owned"] = max(facts["owned"], len(past.copies) - int(CAPTAIN in past.copies))
    elif kind == "sent" and key in CARDS:
      remaining = [i for i in past.copies.get(key,[]) if i not in d["ids"]]
      if remaining:
        past.copies[key] = remaining
      else:
        past.copies.pop(key,None)
      if d.get("source") != "enhancement":
        past.prime[family(key)] = d.get("prime")
    elif kind == "prime" and key in CARDS:
      past.prime[family(key)] = key
    if kind in ("seat","swap","title","prime","trade_complete"):
      past.teams = d.get("teams",past.teams)
      if kind == "title":
        past.titles[d["team"]] = d["title"]
      state = snapshot(past)
      facts["owned"] = max(facts["owned"], state.pop("owned"))
      for metric,hit in state.items():
        if hit and not facts.get(metric):
          if isinstance(metric, tuple) and metric[0] == "bridge_pair":
            facts[metric] = True
            continue
          team = metric[1] if isinstance(metric,tuple) else "club" if metric in ("clones","uniform") else "bridge"
          pictures[metric] = lineup_art(past, team, metric)
        if hit:
          hits[metric] = True
    for metric,hit in hits.items():
      if hit:
        facts[metric] = True
  return pictures


async def record(db, roster, kind=None, details=None):
  """A missing event requests a history scan under the caller's owner lock."""
  if not ACTIVE:
    return
  await db.execute("SELECT milestone FROM holo_accomplishments WHERE owner_id=%s",(roster.owner,))
  earned = {r["milestone"] for r in await db.fetchall()}
  pending = [r for k,r in ACTIVE.items() if k not in earned]
  if not pending:
    return
  facts = {}
  if kind is None or kind == "received":
    facts.update(collection(roster))
  if kind is None or kind in ("seat","swap","title","prime","trade_complete") or (
      kind == "received" and details["source"] != "trade"):
    facts.update(snapshot(roster))
  pictures = {}
  metrics = {r["kind"] for r in pending}
  if kind is None:
    await db.execute("SELECT event_type,details FROM holo_events WHERE owner_id=%s ORDER BY id",(roster.owner,))
    pictures = replay(roster, await db.fetchall(), facts)
  else:
    facts.update(event(kind,details))
    metrics &= TOTALS.get(kind,set())
  if kind in (None, "enhancement"):
    facts["enhancement"] = max(roster.enhancements.values(), default=0)
  facts.update(await totals(db,roster.owner,metrics))
  for row in pending:
    if qualifies(row,facts):
      metric = (row["kind"],row["value"]) if isinstance(row["value"],str) else row["kind"]
      metadata = {"title":row["title"], "description":row["description"], "historical":kind is None,
                  "dm":roster.achievement_dms,
                  "art":pictures.get(metric) or artwork(row, roster, kind, details)}
      await db.execute("""INSERT INTO holo_accomplishments(owner_id,milestone,reward)
                          VALUES (%s,%s,%s)
                          ON DUPLICATE KEY UPDATE milestone=milestone""",
                       (roster.owner,row["id"],json.dumps(metadata)))


def artwork(row, roster, kind=None, details=None):
  """Prefer relevant collected variants, including those traded away."""
  rule, value = row["kind"], row["value"]
  if kind == "away_complete" and rule.startswith("away_"):
    return [details["holo"]] if rule == "away_recruit" else details["crew"]
  if rule == "enhancement":
    if kind == "enhancement":
      return [details["symbol"]]
    return [key for key, tier in roster.enhancements.items() if tier >= value and key in CARDS][:1]
  if rule == "bridge_pair":
    return value
  if rule == "group":
    keys = []
    for group in value:
      prime = roster.prime.get(group)
      variants = [k for k in FAMILIES[group] if k in roster.archive]
      if variants:
        keys.append(prime if prime in variants else variants[0])
    return keys[:9]
  if rule in ("set","subset"):
    pool = value if rule == "set" else value[1]
    keys = [k for k in pool if k in roster.archive and k in CARDS]
    if len(keys) > 9:
      return [keys[i*len(keys)//5] for i in range(5)]
    return keys
  if rule == "welcome":
    return [CAPTAIN]
  if rule in ("chair","mixed","same","teams","clones","uniform","seat","full","title"):
    team = value if isinstance(value,str) else "club" if rule in ("clones","uniform") else "bridge"
    return lineup_art(roster, team, (rule, team) if rule in ("seat", "full", "title") else rule)
  if kind == "program":
    return [x["symbol"] for x in details["results"] if x["symbol"] in CARDS]
  if kind == "received" and details["symbol"] in CARDS:
    return [details["symbol"]]
  return []
