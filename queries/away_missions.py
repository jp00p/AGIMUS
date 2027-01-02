"""Durable Away Missions. A user's inventory lock serializes launch, trades, and settlement."""
import json
import random
import time

from queries import holodeck as holos, pattern_buffers
from queries.crystal_auto_attach import consume_acquisitions
from queries.crystal_instances import db_select_random_crystal_type_by_rarity_rank
from queries.echelon_xp import xp_transaction
from queries.holodeck import require
from queries.trade_transactions import lock_trade_users
from services.crystals.instances import create_new_crystal_instance
from services.holodeck import checkpoints, missions
from services.holodeck.catalog import family, name
from services.holodeck.mission_reports import story_report
from utils.database import AgimusDB


def review(roster, team):
  require(not roster.deployment, "You already have an away team in the field.")
  require(team.assignment in missions.MISSIONS and team.day == missions.today()
          and team.assignment in missions.orders(team.day, team.mission["difficulty"]),
          "Starfleet has issued new orders. Choose a new assignment.")
  require(len(team.crew) == 3 and all(missions.eligible(roster, k, team.safe) for k in team.crew),
          "Choose three eligible Holos. With Safety Protocols on, only duplicates of non-Favorites can deploy.")
  require(missions.distinct(team.crew), "Choose three different characters. Variants of one character cannot deploy together.")
  require(team.lock is None, "This draft has expired. Select a new away team.")
  return tuple(tuple(roster.copies[k]) for k in team.crew)


def affected_offers(owner, expected, trades):
  """Launch deploys the first copy and reserves the next one aboard, when present."""
  affected = set()
  for trade in trades:
    side = json.loads(trade["terms"])[0 if trade["sender"] == str(owner) else 1]
    ids = {i for line in side for i in line["ids"]}
    for index, copies in enumerate(expected):
      if copies[0] in ids:
        affected.add((trade["id"], index, "deployed"))
      elif len(copies) > 1 and copies[1] in ids:
        affected.add((trade["id"], index, "protected"))
  return affected


async def pending_offers(owner, expected):
  return affected_offers(owner, expected, await holos.trades(owner))


async def launch(owner, team, expected, *, reviewed_offers=frozenset()):
  async with xp_transaction() as db:
    await lock_trade_users(db, owner)
    roster = await holos.load(db, owner)
    require(review(roster, team) == expected, "Your crew’s available copies changed. Review your team again.")
    await db.execute("""SELECT id,sender,terms FROM holo_trades
                        WHERE (sender=%s OR recipient=%s) AND status='active'""", (roster.owner, roster.owner))
    affected = affected_offers(owner, expected, await db.fetchall())
    require(affected.issubset(reviewed_offers), "A new offer involves your crew. Review the deployment again.")
    now = int(time.time())
    difficulty = team.mission["difficulty"]
    deployment = dict(mission=team.mission, crew=team.crew, safe=team.safe, lock=None,
                      selection=team.selection_summary(),
                      instances=[ids[0] for ids in expected], odds=missions.odds(team),
                      loss_probability=missions.loss_probability(team),
                      casualty_rates=missions.casualty_rates(difficulty),
                      protected=[k for k in team.crew if roster.count(k) > 1],
                      home_instances={k: ids[1] for k, ids in zip(team.crew, expected) if len(ids) > 1},
                      names=list(map(name, team.crew)))
    checkpoints.prepare(deployment, roster, missions.TRAITS, now,
                        missions.EXCEPTIONAL[difficulty], missions.CATASTROPHIC[difficulty])
    boosted = missions.odds(team, extra=missions.interactions.POINTS[difficulty])
    deployment["checkpoint"]["boosted_odds"] = boosted
    missions.interactions.prepare(deployment, boosted)
    await db.execute("""INSERT INTO holo_away_missions(owner_id,started_at,due_at,deployment)
                        VALUES (%s,%s,%s,%s)""",
                     (roster.owner, now, now + missions.DURATION, json.dumps(deployment)))
    cp = deployment["checkpoint"]
    drawn = [{k: e[k] for k in ("seat", "trait", "key", "branch", "strong")} for e in cp["effects"]]
    collection = sum(missions.meets_protocols(roster, k, False) for k in roster.copies)
    await roster.log(db, "away_launch", dict(
      crew=team.crew, title=team.mission["title"], lock=None, difficulty=difficulty, version=cp["version"],
      selection=deployment["selection"], safe=team.safe, collection=collection, mission_id=db.lastrowid,
      duplicates=len(deployment["protected"]), last_copies=3-len(deployment["protected"]),
      success=deployment["odds"], casualty=checkpoints.tenth(100*deployment["loss_probability"]), effects=drawn))


async def grant_badge(db, owner):
  await db.execute("SELECT current_prestige_tier FROM echelon_progress WHERE user_discord_id=%s", (owner,))
  tier = (await db.fetchone() or {}).get("current_prestige_tier", 0)
  await db.execute("""
    SELECT b.id,b.badge_name,w.badge_info_id IS NOT NULL AS wanted
    FROM badge_info b LEFT JOIN badge_instances_wishlists w
      ON w.badge_info_id=b.id AND w.user_discord_id=%s
    WHERE b.special=FALSE AND NOT EXISTS (
      SELECT 1 FROM badge_instances i WHERE i.badge_info_id=b.id
      AND i.owner_discord_id=%s AND i.prestige_level=%s AND i.active=TRUE
    )
    ORDER BY wanted DESC, RAND() LIMIT 1
  """, (owner, owner, tier))
  badge = await db.fetchone()
  if not badge:
    return None
  await db.execute("""INSERT INTO badge_instances
                      (badge_info_id, owner_discord_id, origin_user_id, prestige_level, locked, status)
                      VALUES (%s,%s,%s,%s,%s,'active')""", (badge["id"], owner, owner, tier, badge["wanted"]))
  instance = db.lastrowid
  await db.execute("""INSERT INTO badge_instance_history (badge_instance_id,to_user_id,event_type)
                      VALUES (%s,%s,'away_mission')""", (instance, owner))
  await consume_acquisitions(db, owner, "badge", [instance])
  return dict(name=badge["badge_name"], wanted=bool(badge["wanted"]), tier=tier, instance=instance)


async def crystal_ranks(db, count, common):
  if not count or common:
    return [1] * count
  await db.execute("SELECT rarity_rank,drop_chance FROM crystal_ranks WHERE drop_chance>0")
  ranks = {r["rarity_rank"]: float(r["drop_chance"]) for r in await db.fetchall()}
  return random.choices(list(ranks), weights=list(ranks.values()), k=count)


async def grant_crystals(db, owner, count, common, *, ranks=None):
  if ranks is None:
    ranks = await crystal_ranks(db, count, common)
  if not ranks:
    return []
  items = []
  for rank in ranks:
    crystal = await db_select_random_crystal_type_by_rarity_rank(rank, cursor=db)
    item = await create_new_crystal_instance(owner, crystal["id"], "away_mission", cursor=db)
    items.append(dict(name=item["crystal_name"], instance=item["crystal_instance_id"], emoji=item["emoji"]))
  await consume_acquisitions(db, owner, "crystal", [i["instance"] for i in items])
  return items


async def apply_result(db, roster, deployment, result):
  crew = deployment["crew"]
  roster.deployment = {}
  for i in result["lost"]:
    key, instance = crew[i], deployment["instances"][i]
    require(key not in deployment["protected"] or roster.count(key) >= 2, "The protected copy is missing.")
    await db.execute("DELETE FROM holo_instances WHERE id=%s AND owner_id=%s AND symbol=%s",
                     (instance, roster.owner, key))
    require(db.rowcount == 1, "The deployed copy is missing.")
    roster.remove_copy(key, instance)
    await roster.log(db, "sent", dict(symbol=key, ids=[instance], source="away_mission",
                                      prime=roster.prime.get(family(key)), teams=roster.teams))
  roster.universal_enhancements += result["universal"]
  decision = deployment["checkpoint"]
  boosted = deployment["mission"]["difficulty"] != 0
  if result["holo"]:
    result["acquisition"] = await roster.receive(db, result["holo"], "away_mission")
  result["badge"] = await grant_badge(db, roster.owner) if result["badge"] else None
  current = checkpoints.has_effects(deployment)
  if boosted and result["badge"] and (not current or deployment["mission"]["difficulty"] == 2):
    result["extra_badge"] = await grant_badge(db, roster.owner)
  win = result["outcome"] in ("success", "exceptional")
  # Check the actual grant since the player may already own every eligible badge.
  missions.top_up(result, random.Random(decision["seed"] + "/floor"))
  if boosted:
    for kind in ("buffers", "crystals"):
      result[kind] = missions.payout_quantity(result[kind])
  # Apply the minimum after rounding so a guaranteed single Buffer stays single.
  minimum = 0
  if result["outcome"] == "exceptional":
    minimum = (1, 2, 2)[deployment["mission"]["difficulty"]]
    result["buffers"] = max(result["buffers"], minimum)
  if current:
    ranks = await crystal_ranks(db, result["crystals"], not win)
    floor = missions.MIN_ITEMS.get(result["outcome"], 0)
    missions.effects.adjust_grants(deployment, result, ranks, minimum, floor)
  if result["buffers"]:
    await pattern_buffers.credit(roster.owner, result["buffers"], cursor=db)
  if current:
    result["crystals"] = await grant_crystals(db, roster.owner, len(ranks), not win, ranks=ranks)
  else:
    result["crystals"] = await grant_crystals(db, roster.owner, result["crystals"], not win)
  remaining = [roster.count(k) for k in crew]
  result["last_copies"] = [i for i in result["lost"] if not remaining[i]]
  result["remaining"] = remaining
  report = story_report(deployment, result, remaining, name(result["holo"]) if result["holo"] else None)
  result.update(narrative=report.narrative, status=report.status, returning=report.returning_slots)
  await roster.save(db)


async def active_teams():
  async with AgimusDB(dictionary=True) as db:
    await db.execute("""SELECT id, active_owner FROM holo_away_missions
                        WHERE active_owner IS NOT NULL ORDER BY due_at""")
    return await db.fetchall()


def configure_test(deployment, checkpoint, trait_interaction):
  """Apply explicit admin selections to a locked deployment before saving or settling."""
  cp = deployment["checkpoint"]
  if trait_interaction is not None:
    if not trait_interaction:
      cp.pop("interaction", None)
    elif "interaction" not in cp:
      boosted = cp["boosted_odds"]
      missions.interactions.prepare(deployment, boosted, force=True)
      require("interaction" in cp, "No eligible trait pair on this team. Choose two crew with compatible "
              "secondary traits or omit the interaction override.")
  if checkpoint is not None:
    require(checkpoint in checkpoints.ROUTES, "Choose Safe, Moderate, or Risky.")
    # Only an explicit test decision can replace an already confirmed route.
    cp.pop("choice", None)
    checkpoints.commit(deployment, checkpoints.ROUTES.index(checkpoint), "selected")


async def trigger_checkpoint(owner, mission_id, admin, checkpoint=None, trait_interaction=None):
  async with xp_transaction() as db:
    await lock_trade_users(db, owner)
    await db.execute("""SELECT deployment FROM holo_away_missions
                        WHERE active_owner=%s AND id=%s FOR UPDATE""", (str(owner), mission_id))
    row = await db.fetchone()
    require(row, "That mission is no longer active.")
    deployment = json.loads(row["deployment"])
    cp = deployment.get("checkpoint")
    now = int(time.time())
    require(cp and cp["enabled"] and "choice" not in cp and now < cp["opens"],
            "This mission has no upcoming checkpoint.")
    configure_test(deployment, checkpoint, trait_interaction)
    start = now - checkpoints.OPEN
    cp.update(opens=now, closes=start + checkpoints.CLOSE, triggered_by=str(admin))
    await db.execute("""UPDATE holo_away_missions SET deployment=%s, started_at=%s, due_at=%s
                        WHERE id=%s AND result IS NULL""",
                     (json.dumps(deployment), start, start + missions.DURATION, mission_id))
    require(db.rowcount == 1, "This mission is no longer active.")


async def settle(owner, *, expedited_id=None, admin=None, overrides=None):
  """The worker and the player can both request settlement, including after a restart."""
  async with xp_transaction() as db:
    await lock_trade_users(db, owner)
    now = int(time.time())
    await db.execute("""SELECT id,deployment,due_at FROM holo_away_missions
                        WHERE active_owner=%s FOR UPDATE""", (str(owner),))
    row = await db.fetchone()
    if expedited_id is not None:
      require(admin and row and row["id"] == expedited_id, "That mission is no longer active.")
    elif not row or row["due_at"] > now:
      return
    roster = await holos.load(db, owner)
    deployment = json.loads(row["deployment"])
    cp = deployment["checkpoint"]
    if overrides:
      require(admin and expedited_id is not None,
              "Overrides require a current checkpoint mission and an administrator.")
      configure_test(deployment, overrides.get("checkpoint"), overrides.get("trait_interaction"))
    if "choice" not in cp:
      checkpoints.commit(deployment, 1, "expedited" if expedited_id is not None else "expired")
    rng = random.Random(cp["seed"] + "/settlement")
    outcomes = {k: v for k, v in (overrides or {}).items() if k in ("injury", "deaths", "recruitment")}
    if outcomes:
      require(overrides.get("deaths", 0) <= 3 - int(deployment["lock"] is not None),
              "Transporter Lock protects one crewmember.")
      require(overrides.get("deaths") != 3 or not (overrides.get("injury") or overrides.get("recruitment")),
              "Lethal Disaster cannot include an injury or a recruit.")
    result = missions.resolve(deployment, roster.copies, rng, outcomes)
    if not overrides or "recruitment" not in overrides:
      missions.supplemental_recruit(deployment, result, roster, random.Random(cp["seed"] + "/recruit"))
    finish = min(now, row["due_at"])
    result["recovery"] = {}
    for i, key in enumerate(deployment["crew"]):
      if i in result["lost"]:
        continue
      injured = i in result["injured"]
      default = missions.INJURY_HOURS if injured else missions.REST_HOURS
      expires = finish + result.get("hours", {}).get(key, default) * 3600
      roster.recover(key, expires, injured)
      result["recovery"][key] = expires
    await apply_result(db, roster, deployment, result)
    result["dm_requested"] = roster.mission_dms
    await db.execute("""UPDATE holo_away_missions SET deployment=%s,result=%s,notify_after=%s,due_at=LEAST(due_at,%s)
                        WHERE id=%s AND result IS NULL""",
                     (json.dumps(deployment), json.dumps(result), now, now, row["id"]))
    require(db.rowcount == 1, "This Away Mission was already resolved.")
    event = {k: result[k] for k in ("outcome", "lost", "rescued", "holo", "universal", "buffers")}
    event.update(crew=deployment["crew"], difficulty=deployment["mission"]["difficulty"],
                 mission_id=row["id"], version=cp.get("version"), safe=deployment.get("safe"),
                 selection=deployment.get("selection"), route=cp["choice"], reason=cp["reason"],
                 success=cp["success"], casualty=cp["casualty"], interaction=cp.get("interaction", {}).get("traits"),
                 applied=result.get("applied", []), rescue_effect=result.get("rescue_effect"),
                 injured=result["injured"], recovery=result["recovery"], last_copies=result["last_copies"],
                 badges=int(bool(result["badge"])) + int(bool(result.get("extra_badge"))),
                 crystals=len(result["crystals"]))
    if expedited_id is not None:
      event["completed_by"] = str(admin)
      if overrides:
        event["test_overrides"] = overrides
    await roster.log(db, "away_complete", event, f"away:{row['id']}")


async def due():
  async with AgimusDB(dictionary=True) as db:
    await db.execute("""SELECT active_owner FROM holo_away_missions WHERE due_at<=%s AND active_owner IS NOT NULL
                        ORDER BY due_at LIMIT 50""", (int(time.time()),))
    return [r["active_owner"] for r in await db.fetchall()]


async def history_count(owner):
  async with AgimusDB(dictionary=True) as db:
    await db.execute("""SELECT COUNT(*) AS total FROM holo_away_missions
                        WHERE owner_id=%s AND result IS NOT NULL""", (str(owner),))
    return (await db.fetchone())["total"]


async def history(owner, page=0):
  async with AgimusDB(dictionary=True) as db:
    await db.execute("""SELECT id,due_at, JSON_EXTRACT(deployment,'$.checkpoint.version') AS story,
                        JSON_UNQUOTE(JSON_EXTRACT(deployment,'$.mission.title')) AS title,
                        JSON_UNQUOTE(JSON_EXTRACT(deployment,'$.mission.difficulty')) AS difficulty,
                        JSON_UNQUOTE(JSON_EXTRACT(result,'$.outcome')) AS outcome
                        FROM holo_away_missions WHERE owner_id=%s AND result IS NOT NULL
                        ORDER BY id DESC LIMIT 20 OFFSET %s""", (str(owner), page * 20))
    return await db.fetchall()


async def read(owner, mission_id=None):
  async with AgimusDB(dictionary=True) as db:
    if mission_id is None:
      await db.execute("SELECT * FROM holo_away_missions WHERE active_owner=%s", (str(owner),))
    else:
      await db.execute("SELECT * FROM holo_away_missions WHERE owner_id=%s AND id=%s AND result IS NOT NULL",
                       (str(owner), mission_id))
    row = await db.fetchone()
    if row:
      row["deployment"] = json.loads(row["deployment"])
      if row["result"]:
        row["result"] = json.loads(row["result"])
    return row


async def save_announcement(mission_id, message):
  """Checkpoint public delivery before attempting the optional private report."""
  async with AgimusDB() as db:
    await db.execute("""UPDATE holo_away_missions
                        SET result=JSON_SET(result,'$.announcement',%s,'$.message',%s)
                        WHERE id=%s AND result IS NOT NULL""", (message.jump_url, str(message.id), mission_id))


async def public_report(message_id):
  """Resolve only missions linked to a posted announcement."""
  async with AgimusDB(dictionary=True) as db:
    await db.execute("""SELECT owner_id, due_at, deployment, result FROM holo_away_missions
                        WHERE JSON_UNQUOTE(JSON_EXTRACT(result,'$.message'))=%s LIMIT 1""",
                     (str(message_id),))
    row = await db.fetchone()
    if row:
      row["deployment"] = json.loads(row["deployment"])
      row["result"] = json.loads(row["result"])
    return row


async def claim_notice():
  """Lease one queued notification. Retry transient failures after the lease expires."""
  async with xp_transaction() as db:
    now = int(time.time())
    await db.execute("""SELECT id,owner_id FROM holo_away_missions WHERE notify_after<=%s
                        ORDER BY notify_after LIMIT 1 FOR UPDATE""", (now,))
    row = await db.fetchone()
    if row:
      await db.execute("""SELECT u.receive_notifications, p.preferences FROM users u
                          JOIN holo_profiles p ON p.owner_id=u.discord_id WHERE u.discord_id=%s""", (row["owner_id"],))
      prefs = await db.fetchone()
      row["enabled"] = prefs and prefs["receive_notifications"] and json.loads(prefs["preferences"]).get("mission_dms")
      await db.execute("UPDATE holo_away_missions SET notify_after=%s WHERE id=%s", (now + 300, row["id"]))
    return row


async def finish_notice(mission_id):
  async with AgimusDB() as db:
    await db.execute("UPDATE holo_away_missions SET notify_after=NULL WHERE id=%s", (mission_id,))


async def decide_route(owner, mission_id, route):
  """Serialize confirmation with launch and settlement. Reject stale controls."""
  async with xp_transaction() as db:
    await lock_trade_users(db, owner)
    await db.execute("""SELECT id,deployment FROM holo_away_missions
                        WHERE active_owner=%s AND id=%s FOR UPDATE""", (str(owner), mission_id))
    row = await db.fetchone()
    require(row, "This mission is no longer active.")
    a = json.loads(row["deployment"])
    cp = a.get("checkpoint")
    require(cp and checkpoints.available(cp, time.time()), "This decision has closed or was already confirmed.")
    require(route in range(3), "Choose an available route.")
    checkpoints.commit(a, route, "selected")
    await db.execute("UPDATE holo_away_missions SET deployment=%s WHERE id=%s", (json.dumps(a), row["id"]))


async def expire_checkpoints():
  """Close missed windows even if nobody reopens the hub. Settlement also covers worker outages."""
  now = int(time.time())
  async with xp_transaction() as db:
    await db.execute("""SELECT id,deployment FROM holo_away_missions
                        WHERE active_owner IS NOT NULL AND due_at<=%s AND due_at>%s
                        AND JSON_EXTRACT(deployment,'$.checkpoint.version') IS NOT NULL
                        AND JSON_EXTRACT(deployment,'$.checkpoint.choice') IS NULL
                        ORDER BY due_at LIMIT 50 FOR UPDATE""", (now+missions.DURATION-checkpoints.CLOSE, now))
    for row in await db.fetchall():
      a = json.loads(row["deployment"])
      checkpoints.commit(a, 1, "expired")
      await db.execute("UPDATE holo_away_missions SET deployment=%s WHERE id=%s", (json.dumps(a), row["id"]))


async def claim_reminder():
  """Lease a reminder without using the completed-report delivery queue."""
  now = int(time.time())
  async with xp_transaction() as db:
    await db.execute("""SELECT id,owner_id,deployment FROM holo_away_missions
                        WHERE active_owner IS NOT NULL AND due_at<=%s AND due_at>%s
                        AND JSON_UNQUOTE(JSON_EXTRACT(deployment,'$.checkpoint.reminders'))='true'
                        AND JSON_EXTRACT(deployment,'$.checkpoint.choice') IS NULL
                        AND COALESCE(JSON_EXTRACT(deployment,'$.checkpoint.retry'),0)<=%s
                        ORDER BY due_at LIMIT 1 FOR UPDATE""",
                     (now+missions.DURATION-checkpoints.OPEN, now+missions.DURATION-checkpoints.CLOSE, now))
    row = await db.fetchone()
    if not row:
      return None
    a = json.loads(row["deployment"])
    cp = a["checkpoint"]
    await db.execute("""SELECT u.receive_notifications,p.preferences FROM users u
                        JOIN holo_profiles p ON p.owner_id=u.discord_id WHERE u.discord_id=%s""", (row["owner_id"],))
    prefs = await db.fetchone()
    row["enabled"] = bool(prefs and prefs["receive_notifications"] and
                          json.loads(prefs["preferences"]).get("checkpoint_dms", True))
    cp["retry"] = min(now + 120, cp["closes"]) if row["enabled"] else cp["closes"]
    await db.execute("UPDATE holo_away_missions SET deployment=%s WHERE id=%s", (json.dumps(a), row["id"]))
    row["deployment"] = a
    return row


async def finish_reminder(mission_id):
  async with AgimusDB() as db:
    await db.execute("""UPDATE holo_away_missions SET deployment=JSON_SET(deployment,'$.checkpoint.retry',due_at)
                        WHERE id=%s AND active_owner IS NOT NULL""", (mission_id,))
