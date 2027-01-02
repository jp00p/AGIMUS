"""Offline component and narrative checks. No API requests or database writes."""
import asyncio
import json
import re
import time
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord

from queries import holodeck as db
from services.holodeck import checkpoints as cp, missions as rules
from services.holodeck.catalog import name
from services.holodeck.mission_reports import story_report
from views.holodeck import missions as ui, public
from views.holodeck.hub import Screen, Hub
from views.shared import notification_dms as dms

CREW = ["sisko_postfirstcontact_crew", "paris_delta_crew", "crusher_labcoat_crew"]
ROSTER = db.Roster("123", copies={k: [i+1, i+4] for i, k in enumerate(CREW)})
NOW = int(time.time())


def legacy(a):
  decision = a["checkpoint"]
  decision["version"] = 7
  decision.pop("effects", None)
  decision.pop("fit", None)
  a["loss_probability"] = rules.deployment_loss_probability(a["mission"], a["crew"], a["lock"], a["odds"])
  decision["ranges"] = cp.launch_ranges(a["mission"], decision["traits"], a["odds"],
                                       cp.tenth(a["loss_probability"]*100), decision["seed"])
  return a


def snapshot(team):
  d = team.mission["difficulty"]
  a = dict(mission=team.mission, names=list(map(name, CREW)), crew=CREW, lock=team.lock, odds=rules.odds(team),
           casualty_rates=rules.casualty_rates(d), loss_probability=rules.loss_probability(team))
  cp.prepare(a, ROSTER, rules.TRAITS, NOW-5500, rules.EXCEPTIONAL[d], rules.CATASTROPHIC[d])
  return json.loads(json.dumps(a))


def result(a, index):
  lost = ([0, 1, 2] if index == 4 else [0] if index in (1, 2, 3) else [])
  r = dict(outcome=cp.GRADES[index], lost=lost, rescued=None, last_copies=lost, remaining=[0, 0, 0],
           injured=[1] if index == 3 else [], universal=int(index == 4), badge=False, buffers=0, holo=None, crystals=[])
  report = story_report(a, r, r["remaining"])
  return dict(r, status=report.status, narrative=report.narrative, returning=report.returning_slots)


def check(view, files, label=""):
  data = view.to_components()

  def size(item):
    return 1+sum(size(c) for c in item.get("components", []))+int(bool(item.get("accessory")))

  if label in ("mission_team", "mission_review"):
    parts = data[0]["components"]
    idx = next(i for i, part in enumerate(parts) if "Success Probability:" in part.get("content", ""))
    assert [v["type"] for v in parts[idx-2:idx]] == [12, 14]
  for panel in data:
    parts = panel.get("components", [])
    for i, part in enumerate(parts):
      if part.get("content", "").startswith("### Abilities & Complications"):
        assert parts[i-1]["type"] == parts[i+1]["type"] == 14
      assert not part.get("content", "").startswith("## Final Success:")
      if "### Recruited" in part.get("content", ""):
        assert part["content"].startswith("### Recruited") and i and parts[i-1]["type"] == 14
  count = sum(map(size, data))
  texts = [c.content for c in view.walk_children() if isinstance(c, discord.ui.TextDisplay)]
  text = "\n".join(texts)
  chars = sum(len(t.encode("utf-16-le"))//2 for t in texts)
  assert not re.search(r"@(others|[ABCDIR])\b", text), text
  assert count <= 40 and chars <= 4000, (label, count, chars)
  assert all(f.fp.getbuffer().nbytes for f in files)
  assert len(set(f.filename for f in files)) == len(files) <= 10
  assert set(re.findall(r'attachment://([\w.-]+)', json.dumps(data))) == {f.filename for f in files}
  for f in files:
    f.close()
  if label:
    print(label, count, chars)
  return text


async def transactions(team):
  from contextlib import asynccontextmanager
  from copy import deepcopy
  from unittest.mock import Mock
  from queries.trade_transactions import TradeConflict

  cursor = SimpleNamespace(execute=AsyncMock(), fetchone=AsyncMock(), rowcount=1)

  @asynccontextmanager
  async def transaction():
    yield cursor

  a = legacy(snapshot(team))
  cursor.fetchone.return_value = {"id": 42, "deployment": json.dumps(a)}
  with patch.object(ui.db, "xp_transaction", transaction), patch.object(ui.db, "lock_trade_users", AsyncMock()):
    await ui.db.decide_route(123, 42, 2)
    saved = cursor.execute.await_args.args[1][0]
    cursor.fetchone.return_value["deployment"] = saved
    assert json.loads(saved)["checkpoint"]["choice"] == 2
    try:
      await ui.db.decide_route(123, 42, 1)
    except TradeConflict:
      pass
    else:
      raise AssertionError("The second choice was accepted.")

  cp.commit(a, 1, "expired")
  a.update(instances=[1, 2, 3], protected=CREW)
  roster = deepcopy(ROSTER)
  roster.save = AsyncMock()
  roster.log = AsyncMock()
  roster.receive = AsyncMock()
  with patch.object(cp, "fates", Mock(return_value=("lethal", "success", [0, 1, 2], None))), \
       patch.object(ui.db.pattern_buffers, "credit", AsyncMock()) as credit:
    r = rules.resolve(a, set())
    await ui.db.apply_result(cursor, roster, a, r)
    assert (r["universal"], r["buffers"]) in {(1, 0), (0, 3), (0, 4)}
    assert roster.universal_enhancements == r["universal"] and not any(r[k] for k in ("badge", "holo", "crystals"))
    if r["buffers"]:
      credit.assert_awaited_once_with(roster.owner, r["buffers"], cursor=cursor)
    else:
      credit.assert_not_awaited()
    assert not r["returning"] and r["remaining"] == [1, 1, 1]
    assert all(roster.count(k) == 1 for k in CREW)
    roster.receive.assert_not_awaited()

  for lock in (0, 1, 2, None):
    a = legacy(snapshot(replace(team, safe=False, lock=lock)))
    cells = cp.groups(a)
    for cell in cells:
      for _, (outcome, grade, lost, rescue) in cell:
        assert lock not in lost and (outcome == "lethal") == (len(lost) == 3)
        assert not (grade == "exceptional" and lost)
    for route in range(3):
      trial = deepcopy(a)
      cp.commit(trial, route, "selected")
      d = trial["checkpoint"]
      win, loss = d["success"]/100, d["casualty"]/100
      weights = cp.margins(cells, win, loss)
      assert abs(sum(weights)-1) < 1e-10
      assert abs(weights[2]+weights[3]-win) < 1e-10 and abs(weights[1]+weights[3]-loss) < 1e-10

  auto = snapshot(team)
  cp.prepare(auto, replace(ROSTER, checkpoints=False), rules.TRAITS, NOW, .2, .15)
  assert auto["checkpoint"]["choice"] == 1 and auto["checkpoint"]["reason"] == "disabled"
  original = replace(team, crew=(CREW[0], "", ""))
  assert rules.recommend(ROSTER, original)[0] == CREW[0]
  assert not rules.recommend(replace(ROSTER, flags={CREW[1]: "locked"}), original)
  print("Checkpoint decisions, protection, Fill and commemorative grant passed.")


async def balance(team):
  from copy import deepcopy
  from math import isclose
  from random import Random

  role_sets = set()
  for mission in rules.MISSIONS.values():
    assert len(mission["roles"]) == 3
    assigned = set()
    for role in mission["roles"]:
      traits = frozenset(role)
      assert len(role) == len(traits) == 4 and traits <= rules.BONUS_TRAITS
      assert traits not in role_sets and traits.isdisjoint(assigned)
      assert traits.isdisjoint(mission["bonuses"])
      role_sets.add(traits)
      assigned.update(traits)
  for tier, retention in enumerate((1, .33, .10)):
    index = next(k for k, mission in rules.MISSIONS.items() if mission["difficulty"] == tier)
    a = snapshot(replace(team, assignment=index))
    assert a["checkpoint"]["version"] == 9 and a["checkpoint"]["reward_factors"] == [.80, 1, 1.30]
    cap, tail = cp.CAP[tier], cp.TAIL[tier]
    odds = [cp.success_after(rules.BASE[tier], score, cap, tail) for score in range(201)]
    assert a["checkpoint"]["success_tail"] == tail
    if tier == 0:
      assert (odds[0], odds[30], odds[35], cap) == (50, 80, 84.3, 95)
    assert odds == sorted(odds) and odds[-1] == cap - .1
    for base in odds:
      safe = cp.success_after(base, cp.SUCCESS[tier], cap, tail)
      bonus = cp.success_after(safe, rules.interactions.POINTS[tier], cap, tail)
      assert base <= safe <= bonus < cap
    cells = cp.groups(a)
    assert isclose(sum(w for cell in cells for w, _ in cell), 1)
    lethal = sum(w for w, event in cells[1] if event[0] == "lethal")
    win = a["odds"] / 100
    catastrophic = a["checkpoint"]["catastrophic"]
    risks = a["casualty_rates"]
    expected = (1 - win) * ((1 - catastrophic) * risks["failure"]**3 + catastrophic * risks["catastrophic"]**3)
    expected += win * (1 - a["checkpoint"]["exemplary"]) * risks["success"]**3
    assert isclose(lethal, expected * retention)

    for route in range(3):
      trial = legacy(deepcopy(a))
      cp.commit(trial, route, "selected")
      if tier == 0:
        for grade in cp.GRADES:
          with patch.object(cp, "fates", return_value=(grade, grade, [], None)):
            rng = Random(1)
            rng.random = lambda: 0.0
            payout = rules.resolve(trial, ROSTER.copies, rng)
            assert payout["universal"] == 0
            if grade == "lethal":
              assert payout["buffers"] in (2, 3)
      for grade, minimum in rules.MIN_ITEMS.items():
        rng = Random(194)
        with patch.object(cp, "fates", return_value=(grade, grade, [], None)):
          payout = rules.resolve(trial, ROSTER.copies, rng)
        assert payout["universal"] in (0, 1)
        if grade == "catastrophic":
          assert not payout["universal"] and len(payout["injured"]) == 1
        if grade in ("catastrophic", "failure"):
          assert not any(payout[k] for k in ("badge", "buffers", "crystals", "holo"))
        rules.top_up(payout, rng)
        assert sum(payout[k] for k in ("buffers", "crystals", "universal", "badge")) + bool(payout["holo"]) >= minimum

  # A new Priority can grant one badge. An in-flight Priority retains both attempts.
  for old, count in ((False, 1), (True, 2)):
    run = snapshot(team)
    if old:
      legacy(run)
    cp.commit(run, 1, "selected")
    roster = deepcopy(ROSTER)
    roster.save = AsyncMock()
    payout = rules.resolve(run, roster.copies, Random(123), dict(deaths=0, injury=False))
    payout.update(outcome="exceptional", badge=True, buffers=0, crystals=0, holo=None)
    with patch.object(ui.db, "grant_badge", AsyncMock(return_value={"name": "Test"})) as badge, \
         patch.object(ui.db, "crystal_ranks", AsyncMock(return_value=[])), \
         patch.object(ui.db, "grant_crystals", AsyncMock(return_value=[])), \
         patch.object(ui.db.pattern_buffers, "credit", AsyncMock()):
      await ui.db.apply_result(object(), roster, run, payout)
    assert badge.await_count == count and payout["buffers"] >= 2

  # An unavailable badge leaves a slot open. Credit the full Buffer total once.
  a = legacy(snapshot(team))
  cp.commit(a, 1, "selected")
  a["checkpoint"]["seed"] = "2"  # The first floor roll awards a Buffer.
  roster = deepcopy(ROSTER)
  roster.save = AsyncMock()
  cursor = object()
  with patch.object(cp, "fates", return_value=("exceptional", "exceptional", [], None)):
    payout = rules.resolve(a, roster.copies, Random(1))
  payout.update(universal=1, buffers=1, crystals=0, badge=True, holo=None)
  with patch.object(ui.db, "grant_badge", AsyncMock(return_value=None)), \
       patch.object(ui.db.pattern_buffers, "credit", AsyncMock()) as credit, \
       patch.object(ui.db, "grant_crystals", AsyncMock(return_value=[])) as crystals:
    await ui.db.apply_result(cursor, roster, a, payout)
    credit.assert_awaited_once_with(roster.owner, 3, cursor=cursor)
    crystals.assert_awaited_once_with(cursor, roster.owner, 0, False)
    assert not payout["badge"] and roster.universal_enhancements == 1

  original = replace(team, crew=(CREW[0], "", ""))
  assert rules.collection_weight(240) == .5
  assert all(rules.collection_weight(n) > rules.collection_weight(n+1) > 0 for n in range(2035))
  for weight, draws in ((0, 1), (.5, 2), (1, 4)):
    rng = Random(10)
    with patch.object(rules, "collection_weight", return_value=weight), patch.object(rng, "shuffle", wraps=rng.shuffle) as shuffle:
      keys = rules.recommend(ROSTER, original, rng)
      assert keys[0] == CREW[0] and set(keys) == set(CREW) and shuffle.call_count == draws
    for excluded in (replace(ROSTER, favorites={CREW[1]: True}), replace(ROSTER, flags={CREW[1]: "locked"})):
      assert not rules.recommend(excluded, replace(original, safe=False), rng)
  # Keep a manually assigned first seat. Compare the drawn alternatives only.
  for rarity in ("Legendary", "Mythic", "Unobtanium"):
    rare = rules.POOLS["all"][rarity][0]
    common, spare, single = rules.POOLS["all"]["Common"][:3]
    selected = (CREW[0], rare, spare)
    better = (CREW[0], common, spare)
    exposed = (CREW[0], common, single)
    roster = db.Roster("123", copies={rare: [1], common: [2], spare: [3, 4], single: [5], CREW[0]: [6]})
    for points, expected in ((39, selected), (40, better), (41, better)):
      totals = {selected: 40, better: points, exposed: 45}
      with patch.object(rules, "score", side_effect=lambda mission, keys: totals[keys]):
        assert rules.prefer_spares(roster, team.mission, [1, 2], selected, [selected, exposed, better]) == expected
    roster.copies[rare].append(7)
    assert rules.prefer_spares(roster, team.mission, [1, 2], selected, [better]) == selected

  trial = snapshot(team)
  cp.commit(trial, 1, "selected")
  for deaths in range(3):
    override = dict(injury=True, deaths=deaths, recruitment=True)
    payout = rules.resolve(trial, ROSTER.copies, Random(12), override)
    assert len(payout["lost"]) == deaths and payout["holo"]
    assert len(payout["injured"]) == 1 and payout["injured"][0] not in payout["lost"]
  awards = set()
  for seed in range(64):
    wipe = rules.resolve(trial, ROSTER.copies, Random(seed), dict(deaths=3))
    assert wipe["outcome"] == "lethal" and not wipe["injured"]
    awards.add((wipe["universal"], wipe["buffers"]))
  assert awards == {(1, 0), (0, 2), (0, 3)}
  print("Checkpoint loot, casualty weights, actual grants, overrides and Fill preferences passed.")


def recovery_checks(team):
  from copy import deepcopy
  from unittest.mock import Mock

  roster = deepcopy(ROSTER)
  key = CREW[0]
  with patch("queries.holodeck.time.time", return_value=NOW):
    roster.recover(key, NOW + 7 * 3600, True)
    receiver = deepcopy(ROSTER)
    receiver.recover(key, *roster.recovery[key])
    receiver.recover(key, NOW + 4 * 3600, False)
    assert receiver.recovery[key] == [NOW + 7 * 3600, True]
    assert not rules.eligible(receiver, key, False)
    assert not rules.recommend(receiver, replace(team, crew=("", "", "")))
  with patch("queries.holodeck.time.time", return_value=NOW + 7 * 3600):
    assert rules.eligible(receiver, key, True)
  a = legacy(snapshot(team))
  cp.commit(a, 1, "selected")
  common = next(k for k in rules.RECRUITS[a["mission"]["discipline"]]["Common"]
                if rules.distinct([*CREW, k]))
  roster.copies[common] = [19]
  result = dict(outcome="success", holo=None)
  rng = Mock()
  rng.random.return_value = 0
  rng.choice.side_effect = lambda keys: keys[0]
  roster.flags[common] = "locked"
  rules.supplemental_recruit(a, result, roster, rng)
  assert result["holo"] is None
  roster.flags.clear()
  rules.supplemental_recruit(a, result, roster, rng)
  assert result["holo"] == common
  rules.supplemental_recruit(a, result, roster, rng)
  rng.choice.assert_called_once()

  pool = rules.RECRUITS[a["mission"]["discipline"]]["Common"]
  other = next(k for k in rules.POOLS["all"]["Common"] if k not in pool and rules.distinct([*CREW, k]))
  roster.copies[other] = [20]
  roster.favorites[common] = True
  result["holo"] = None
  rules.supplemental_recruit(a, result, roster, rng)
  assert result["holo"] == other
  print("Recovery expiry, transfer, Fill exclusion and Common recruitment passed.")



async def interaction_checks(team):
  from contextlib import asynccontextmanager
  from copy import deepcopy
  from random import Random
  from services.holodeck import interactions as it
  from services.holodeck.catalog import family

  pool = [k for k in rules.CARDS if rules.CARDS[k]["rarity"] in rules.BONUS]
  used = set()
  for pair in it.PAIRS:
    terms = tuple(sorted(pair["traits"]))
    assert len(terms) == 2 and terms not in used
    used.add(terms)
    sides = [[k for k in pool if t in rules.TRAITS[k]] for t in pair["traits"]]
    assert min(map(len, sides)) >= 3
    assert any(family(k) != family(v) for k in sides[0] for v in sides[1])
    assert len(pair["scenes"]) == 1
    assert set(pair.get("cast", {})) <= set(terms)
    for trait, rule in pair.get("cast", {}).items():
      assert set(rule) in ({"allow"}, {"exclude"})
      assert all(trait in rules.TRAITS[k] for k in next(iter(rule.values())))
    cast = [[k for k in side if it.eligible_cast(pair, t, k)] for t, side in zip(pair["traits"], sides)]
    assert any(family(k) != family(v) for k in cast[0] for v in cast[1])
    for text in pair["scenes"]:
      assert set(re.findall("@[A-Z]", text)) == {"@A", "@B"}
      assert not set("“”‘’").intersection(text)

  assert len(used) == 80
  assert len({p["title"] for p in it.PAIRS}) == 80
  assert len({p["scenes"][0] for p in it.PAIRS}) == 80
  mission = dict(roles=[[], [], []], bonus="Pilot")
  # Matching text alone must not let an excluded variant take the role.
  seats = [["Constable"], ["Thief"], ["Thief"]]
  cast = ["odo_constable_crew", "kim_lieutenant_crew", "vash_runaway_crew"]
  assert [s for _, s in it.matches(mission, seats, cast)] == [[(0, 2)]]
  cast[2] = "spock_evsuit_crew"
  assert not list(it.matches(mission, seats, cast))
  seats[0] = ["Jury Rigger"]
  cast[0] = "obrien_postfirstcontact_crew"
  assert [s for _, s in it.matches(mission, seats, cast)] == [[(0, 2)]]

  def pairs(*rows):
    return [pair["traits"] for pair, _ in it.matches(mission, rows)]
  assert not pairs(["Veteran", "Rookie"], [], [])
  assert pairs(["Rookie"], [], ["Veteran"]) == [["Veteran", "Rookie"]]
  assert pairs(["Gambler"], [], ["Gambler"]) == [["Gambler", "Gambler"]]
  assert not pairs(["Pilot"], ["Displaced"], [])
  mission["roles"][0] = ["Rookie"]
  assert not pairs(["Rookie"], ["Veteran"], [])

  # Persist a real matching crew through the launch path with an in-memory cursor.
  keys = ("wesley_cadet_crew", "worf_bridge_crew", CREW[2])
  trial = replace(team, crew=keys)
  roster = db.Roster("123", copies={k: [i+1, i+4] for i, k in enumerate(keys)})
  cursor = SimpleNamespace(lastrowid=42, execute=AsyncMock(), fetchall=AsyncMock(return_value=[]))

  @asynccontextmanager
  async def transaction():
    yield cursor

  with patch.object(ui.db, "xp_transaction", transaction), patch.object(ui.db, "lock_trade_users", AsyncMock()), \
       patch.object(ui.db.holos, "load", AsyncMock(return_value=roster)), patch.object(roster, "log", AsyncMock()), \
       patch.object(rules, "today", return_value=trial.day), patch.object(it, "CHANCE", 1):
    await ui.db.launch(123, trial, ui.db.review(roster, trial))
  a = json.loads(cursor.execute.await_args.args[1][-1])
  assert cp.has_effects(a)
  effects = a["checkpoint"]["effects"]
  assert len(effects) == len({e["key"] for e in effects}) == 3
  assert {e["kind"] for e in effects} == {"Ability", "Complication"}
  assert all(e["seat"] == i and e["trait"] in rules.TRAITS[keys[i]] for i, e in enumerate(effects))
  targets = [e["route"] for e in effects if e["route"] is not None]
  assert len(targets) == len(set(targets)) and set(targets) <= {0, 2}
  routes = []
  for route in range(3):
    run = deepcopy(a)
    cp.commit(run, route, "selected")
    decision = run["checkpoint"]
    prior = decision["casualty"]
    saved = json.loads(json.dumps(run))
    result = rules.resolve(run, roster.copies, Random(42))
    assert result == rules.resolve(saved, roster.copies, Random(42))
    assert saved == run and decision["effects"] == effects
    assert set(result["applied"]) <= {e["key"] for e in effects if e["route"] in (None, route)}
    assert len(result["injured"]) <= 1 and not set(result["injured"]).intersection(result["lost"])
    assert 5 <= decision["success"] < cp.CAP[team.mission["difficulty"]]
    assert abs(decision["casualty"] - prior) <= 5.01
    routes.append((decision["success"], decision["casualty"]))
  assert routes[0][0] >= routes[1][0] >= routes[2][0]
  assert routes[0][1] <= routes[1][1] <= routes[2][1]

  # An active version 7 deployment keeps its saved interaction and roll distribution.
  legacy(a)
  c = a["checkpoint"]
  event = c["interaction"]
  expected_pairs = {("Veteran", "Rookie"), ("Veteran", "Prodigy"), ("Survivalist", "Pilot")}
  assert tuple(event["traits"]) in expected_pairs
  assert event["seats"] == [1, 0]
  observed = set()
  for seed in range(256):
    sample = deepcopy(a)
    trial_cp = sample["checkpoint"]
    trial_cp.pop("interaction")
    trial_cp["seed"] = str(seed)
    it.prepare(sample, rules.odds(trial, extra=it.POINTS[trial.mission["difficulty"]]))
    triggered = Random(trial_cp["seed"] + "/interaction").random() < .33
    assert ("interaction" in trial_cp) == triggered
    if "interaction" in trial_cp:
      observed.add(tuple(trial_cp["interaction"]["traits"]))
    else:
      observed.add(None)
  assert observed == expected_pairs | {None}
  assert all(name(k) in event["text"] for k in keys[:2])
  assert "before_interaction" not in c and "success" not in c
  clean = deepcopy(a)
  clean["checkpoint"].pop("interaction")
  with patch.object(it, "CHANCE", 0):
    it.prepare(clean, 96)
  assert "interaction" not in clean["checkpoint"]
  for route in range(3):
    for base in (a, clean):
      run = deepcopy(base)
      cp.commit(run, route, "selected")
      decision = run["checkpoint"]
      before, casualty = decision["success"], decision["casualty"]
      with patch.object(cp, "fates", wraps=cp.fates) as roll:
        rules.resolve(run, roster.copies, Random(10))
        roll.assert_called_once()
      expected = before
      if base is a:
        expected = (cp.success_after(before, event["points"], event["cap"], event["tail"])
                    if route == 0 else cp.tenth(before + event["gain"]))
      assert ("before_interaction" in decision) == (base is a)
      assert expected < event["cap"]
      assert decision["success"] == expected and decision["casualty"] == casualty
      it.apply(decision)
      assert decision["success"] == expected
  capped = dict(interaction=event, choice=0, success=event["cap"] - .1)
  it.apply(capped)
  assert capped["before_interaction"] == capped["success"] < event["cap"]
  cp.commit(a, 1, "disabled")
  rules.resolve(a, roster.copies, Random(71))
  assert c["before_interaction"] == a["odds"]
  assert c["success"] == cp.tenth(rules.odds(trial, extra=it.POINTS[trial.mission["difficulty"]]))
  print("Interaction eligibility, cast, launch, route, disclosure and replay checks passed.")
  return event


def tradeoff_checks(team):
  from copy import deepcopy
  from random import Random

  fx = rules.effects
  for category in {e["category"] for e in fx.CATALOG.values()}:
    kinds = [e["kind"] for e in fx.CATALOG.values() if e["category"] == category]
    assert kinds.count("Ability") == kinds.count("Complication") > 0, category
  a = snapshot(team)
  c = a["checkpoint"]
  c["seed"] = "simultaneous"
  c["ranges"] = [[[5, 5], [-5, -5]], [[0, 0], [0, 0]], [[-5, -5], [5, 5]]]

  def effect(key, seat):
    entry = fx.CATALOG[key]
    return dict(entry, groups=set(entry["groups"]), key=key, route=entry.get("route"),
                strong=False, branch=None, trait=entry["traits"][0], seat=seat)

  safe, risky = effect("slow_withdrawal", 0), effect("thin_margin", 1)
  assert fx.compatible([safe, risky, effect("field_care", 2)])
  assert not fx.compatible([safe, effect("protective_measures", 1)])
  assert not fx.compatible([risky, effect("extra_cover", 0)])
  assert not fx.compatible([safe, risky, effect("improvisation", 2)])
  c["effects"] = [safe, risky, effect("delayed_treatment", 2)]
  for route, expected in enumerate(("slow_withdrawal", None, "thin_margin")):
    trial = deepcopy(a)
    cp.commit(trial, route, "selected")
    active = set(fx.Effects(trial).active)
    assert active == ({"delayed_treatment", expected} if expected else {"delayed_treatment"})
    result = rules.resolve(trial, ROSTER.copies, Random(55))
    assert set(result["applied"]) <= active
    assert not expected or expected in result["applied"]

  c["choice"] = 2
  c["effects"] = [effect("hidden_cache", 0)]
  cells = cp.groups(a)
  c["version"] = 8
  old = fx.odds(a, fx.Effects(a), 2, None, cells)
  c["version"] = 9
  new = fx.odds(a, fx.Effects(a), 2, None, cells)
  assert old[1] == cp.route_odds(a, 2)[1] < new[1]

  for key, grade, lost, buffers, crystals in (
      ("emergency_salvage", "failure", [], 1, []),
      ("emergency_salvage", "success", [], 0, []),
      ("calculated_sacrifice", "success", [0], 0, [1]),
      ("calculated_sacrifice", "success", [], 0, []),
      ("calculated_sacrifice", "lethal", [0, 1, 2], 0, [])):
    c["effects"] = [effect(key, 0)]
    payout = dict(outcome=grade, lost=lost, buffers=0, badge=False, holo=None, universal=0, applied=[])
    ranks = []
    with patch.object(fx.Effects, "roll", lambda self, entry, chance: entry == key):
      fx.adjust_grants(a, payout, ranks, 0, 1)
    assert (payout["buffers"], ranks) == (buffers, crystals)
    assert (key in payout["applied"]) == bool(buffers or crystals)

  c["effects"] = [effect("unexpected_opportunity", 0)]
  with patch.object(fx.Effects, "roll", lambda self, key, chance: key in self.active):
    for outcome in ("failure", "catastrophic"):
      payout = dict(outcome=outcome, holo=None)
      rules.checkpoint_rewards(a, payout, {}, Random(0), fx.Effects(a))
      assert bool(payout["holo"]) == (outcome == "catastrophic")

  c["effects"] = [effect("promising_results", 0)]
  with patch.object(fx.Effects, "roll", lambda self, key, chance: key in self.active):
    for lost in ([], [0]):
      with patch.object(fx, "fates", return_value=("success", "success", lost, None)):
        payout = rules.resolve(a, {}, Random(1))
        assert (payout["outcome"] == "exceptional") == (not lost and not payout["injured"])

  c["effects"] = [effect("unwelcome_attention", 0)]
  for outcome in ("success", "exceptional"):
    payout = dict(outcome=outcome, holo=None, applied=[])
    rules.supplemental_recruit(a, payout, ROSTER, Random(0))
    assert ("unwelcome_attention" in payout["applied"]) == (outcome == "exceptional")
  for key, grade, injured in (("extended_debrief", "failure", []), ("medical_quarantine", "catastrophic", [0])):
    c["effects"] = [effect(key, 0)]
    for outcome in (grade, "success"):
      payout = dict(outcome=outcome, lost=[], injured=injured)
      applied = fx.Effects(a)
      fx.recovery(a, payout, applied, Random(1), 4, 8)
      assert (key in applied.used) == (outcome == grade)
      assert sum(payout["hours"].values()) == 12 + 4*len(injured) + int(outcome == grade)
  c["effects"] = [effect("sample_decay", 0)]
  for grade in ("success", "exceptional"):
    applied = fx.Effects(a)
    payout = dict(outcome=grade, buffers=0, crystals=0, holo=None)
    rules.checkpoint_rewards(a, payout, {}, Random(1), applied)
    assert ("sample_decay" in applied.used) == (grade == "success")
  print("Dual route, version 8 compatibility and outcome effect checks passed.")


async def main():
  assert discord.__version__ == "2.8.1"
  assert public.persistent_controls().is_persistent() and dms.persistent_controls().is_persistent()
  assert {i for d in range(3) for day in range(4) for i in rules.orders(day, d)} == set(rules.MISSIONS)
  day = next(day for day in range(4) if 16 in rules.orders(day, 1))
  team = rules.Team(day, 16, tuple(CREW))
  assert ui.checkpoint_delay(5399) == "1 hour and 30 minutes"
  assert ui.checkpoint_delay(3600) == "1 hour"
  assert ui.checkpoint_delay(60) == "1 minute"
  window = dict(enabled=True, opens=5400, closes=6300)
  assert ui.checkpoint_window(window, 10800) == (5400, 6300)
  assert ui.checkpoint_window(dict(window, decided_at=5820), 10800) == (5400, 5820)
  assert ui.checkpoint_window(dict(window, enabled=False), 10800) is None
  assert ui.checkpoint_window(dict(window, decided_at=6500), 10800) == (5400, 6300)
  tradeoff_checks(team)
  event_sample = await interaction_checks(team)
  await transactions(team)
  await balance(team)
  recovery_checks(team)
  away = Screen().child("away")
  orders = away.child("orders", qty=1)
  assigned = orders.child("mission_team", deployment=team)
  a = snapshot(team)
  a["checkpoint"]["interaction"] = event_sample
  row = dict(owner_id="123", id=42, due_at=NOW+5300, deployment=a)
  recent = dict(id=41, title=team.mission["title"], difficulty=1, outcome="success", story=1, due_at=NOW-200)
  interaction = SimpleNamespace(guild=None, user=SimpleNamespace(id=123))

  async def show(screen):
    v = await Hub(interaction, screen).build()
    return check(v, v.files, screen.kind)

  with patch.object(db, "read", AsyncMock(return_value=ROSTER)), patch.object(rules, "today", return_value=day), \
       patch.object(ui.db, "history", AsyncMock(return_value=[recent])), patch.object(ui.db, "read", AsyncMock()) as read, \
       patch.object(ui.db, "pending_offers", AsyncMock(return_value=set())):
    read.return_value = None
    await show(away)
    await show(away.child("mission_settings"))
    for kind in ("sickbay", "ten_forward"):
      stale = await Hub(interaction, away.child(kind)).build()
      assert stale.s.kind == "away"
      empty = [c for c in stale.walk_children() if isinstance(c, discord.ui.Button)
               and c.label in ("Sixbay (0)", "Nine Forward (0)")]
      assert len(empty) == 2 and all(c.disabled for c in empty)
      check(stale, stale.files)
    ROSTER.recovery = {CREW[0]: [NOW+4000, True], CREW[1]: [NOW+2000, False], CREW[2]: [NOW-1, True]}
    for index, kind in enumerate(("sickbay", "ten_forward")):
      page = await Hub(interaction, away.child(kind)).build()
      parts = page.to_components()[0]["components"]
      assert parts[0]["content"] == ("# Sixbay", "# Nine Forward")[index]
      assert parts[1]["type"] == 14
      buttons = [[b["label"] for b in row["components"]] for row in parts if row["type"] == 1]
      assert buttons[0] == ["Refresh", "Nine Forward" if not index else "Sixbay"]
      hours = (rules.INJURY_HOURS, rules.REST_HOURS)[index]
      intro, help_text = parts[2]["content"].split("\n\n")
      assert ("medical team", "off-duty crew")[index] in intro and "below" in intro
      assert help_text.startswith("-# ") and f"{hours} hours" in help_text
      assert [part["type"] for part in parts[3:8]] == [12, 14, 12, 14, 10]
      assert parts[7]["content"].startswith("## Return to Duty")
      grid, room = page.files
      assert grid.filename in ("holodeck.png", "holodeck.webp")
      assert room.filename == ("sickbay.webp", "ten-forward.webp")[index]
      assert room.fp.getvalue()[8:12] == b"WEBP"
      assert parts[3]["items"][0]["media"]["url"] == f"attachment://{grid.filename}"
      assert parts[5]["items"][0]["media"]["url"] == f"attachment://{room.filename}"
      assert name(CREW[index]) in check(page, page.files, kind)
    with patch.object(ui, "recovering", return_value=[(NOW+4000, CREW[0], True)]):
      page = await Hub(interaction, away.child("sickbay")).build()
      assert next(c for c in page.walk_children() if getattr(c, "label", "") == "Nine Forward").disabled
      check(page, page.files)
    pool = CREW + ["data_tng_crew", "guinan_bartender_crew", "riker_s2_commander_crew"]
    for kind, renderer, other in (("ten_forward", ui.ten_forward, "Sixbay"), ("sickbay", ui.sickbay, "Nine Forward")):
      active = [(NOW+4000, k, kind == "sickbay") for k in pool]
      with patch.object(ui, "recovering", return_value=active), \
           patch.object(renderer, "render", wraps=renderer.render) as scene:
        page = await Hub(interaction, away.child(kind, page=1)).build()
        guests = scene.call_args.args[0]
        assert len(guests) == len(set(guests)) == 3 and set(guests).issubset(pool)
        assert next(c for c in page.walk_children() if getattr(c, "label", "") == other).disabled
        assert name(pool[-1]) in check(page, page.files, f"{kind} page 2")
    picker = assigned.child("mission_pick", qty=0, deployment=rules.Team(day, 16), mode="all", sort_by="recommended")
    recovering_view = await Hub(interaction, picker).build()
    values = [o.value for c in recovering_view.walk_children() if isinstance(c, discord.ui.Select) for o in c.options]
    assert CREW[0] not in values and CREW[1] not in values and CREW[2] in values
    check(recovering_view, recovering_view.files, "recovery picker")
    ROSTER.recovery.clear()
    reminder = ui.reminder_message(row)["view"]
    dms.add_controls(reminder.children[0], dms.dm_buttons("checkpoint_dms"))
    check(reminder, [], "reminder")
    for tier in range(3):
      await show(replace(orders, qty=tier))
    await show(replace(assigned, deployment=rules.Team(day, 16)))
    draft = replace(assigned, deployment=rules.Team(day, 16, safe=False))
    for prefer, label in ((False, "🔘 Prefer Duplicates • Off"), (True, "🔘 Prefer Duplicates • On")):
      screen = replace(draft, deployment=replace(draft.deployment, prefer_duplicates=prefer))
      view = await Hub(interaction, screen).build()
      assert any(getattr(item, "label", "") == label for item in view.walk_children())
      strategy = next(c for c in view.walk_children() if isinstance(c, discord.ui.Select))
      assert [o.value for o in strategy.options] == ["Balanced", *rules.STRATEGIES]
      assert strategy.options[0].default
      assert not strategy.disabled
      assert all(not c.disabled for c in view.walk_children()
                 if getattr(c, "label", "") in (label, "Fill Recommended"))
      parts = view.to_components()[0]["components"]
      idx = next(i for i, part in enumerate(parts) if part.get("content") == "-# Fill Strategy")
      assert parts[idx+1]["components"][0]["type"] == 3
      assert [b["label"] for b in parts[idx+2]["components"]] == [label, "Fill Recommended"]
      assert [b["label"] for b in parts[idx-2]["components"]] == ["Clear Team", *[f"Choose {role}" for role in ui.ROLES]]
      text = check(view, view.files, "mission_team")
      assert "Copy Preference" not in text and "Recovering Variants:" not in text
      assert "Safety Protocol Warning" not in text and text.index("Success Probability") < text.index("**Commander**")
    assigned_text = await show(assigned)
    for role in ui.ROLES:
      assert re.search(rf"^\*\*{role}\*\*:.+$", assigned_text, re.MULTILINE)
    await show(assigned.child("mission_pick", qty=0, deployment=team, mode="all", sort_by="recommended"))
    for t in (team, replace(team, safe=False)):
      draft_view = await Hub(interaction, replace(assigned, deployment=t)).build()
      toggle = next(b for b in draft_view.walk_children() if getattr(b, "label", "").startswith("🔘 Safety Protocols"))
      fill_controls = [c for c in draft_view.walk_children()
                       if getattr(c, "placeholder", "") == "Fill Strategy"
                       or (getattr(c, "label", "") or "").startswith(("Fill Recommended", "🔘 Prefer Duplicates"))]
      assert len(fill_controls) == (2 if t.safe else 3) and all(c.disabled for c in fill_controls)
      assert toggle.style == (discord.ButtonStyle.success if t.safe else discord.ButtonStyle.danger)
      next_screen = toggle.callback.keywords["target"]
      assert next_screen.kind == "mission_safety" and next_screen.deployment == t
      explanation = await Hub(interaction, next_screen).build()
      button = next(b for b in explanation.walk_children() if getattr(b, "label", "").endswith("for This Mission"))
      assert button.callback.keywords["target"].deployment.safe != t.safe
      check(draft_view, draft_view.files)
      check(explanation, explanation.files)
      text = await show(assigned.child("mission_review", deployment=t))
      assert ("⚠️ Safety Protocols Disabled ⚠️" in text) == (not t.safe)
      assert "Transporter Lock" not in text
      assert text.count("Room For Six") == 1 and "# Room For Six • Deployment Review" in text
    read.return_value = row
    view = await Hub(interaction, away).build()
    checkpoint = check(view, view.files, "full checkpoint")
    labels = [item.label for item in view.walk_children() if isinstance(item, discord.ui.Button)]
    assert "🔘 Displaying • Full" in labels and not any(label.startswith(("Nine Forward", "Sixbay")) for label in labels)
    parts = view.to_components()[0]["components"]
    for i, part in enumerate(parts):
      if part["type"] == 9 or part.get("content", "").startswith(("## Abilities", "## Checkpoint", "> ")):
        assert parts[i-1]["type"] == 14
    opening = ui.quote(ui.story_text(a["mission"]["opening"], a["names"]).rstrip())
    assert opening in checkpoint
    concise = await Hub(interaction, replace(away, concise=True)).build()
    assert any(getattr(item, "label", "") == "🔘 Displaying • Concise" for item in concise.walk_children())
    short = check(concise, concise.files, "concise checkpoint")
    assert opening not in short and "## Checkpoint Choice" in short
    assert checkpoint.index("## Abilities & Complications") < checkpoint.index("## Mission Briefing") < checkpoint.index("## Checkpoint Choice")
    assert set(ui.EFFECT_ICONS) == set(rules.effects.CATALOG)
    for effect in a["checkpoint"]["effects"]:
      icon = "🟢" if effect["kind"] == "Ability" else "🔴"
      scene = ui.quote(effect["text"].replace("@", a["names"][effect["seat"]]))
      assert scene in checkpoint and scene in short
      assert (f"{effect['title']} • **{a['names'][effect['seat']]}** • *{effect['trait']}*  {icon}\n"
              f"{scene}\n-# {effect['hint']}") in checkpoint
      for body in (checkpoint, short):
        assert f"### {ui.EFFECT_ICONS[effect['key']]} {effect['title']}" in body and effect["trait"] in body
        assert f"{scene}\n-# {effect['hint']}" in body
    assert "Previously On" not in checkpoint and event_sample["text"] not in checkpoint
    assert checkpoint.index("### Launch Success:") < checkpoint.index("**Decision closes:**")
    assert "## Checkpoint Choice\n-# Base Materials & Recruitment Chances: Safe ×0.80 • Moderate ×1.00 • Risky ×1.30" in checkpoint
    for key in rules.MISSIONS:
      trial = snapshot(replace(team, assignment=key))
      trial["names"] = sorted(map(name, rules.CARDS), key=len)[-3:]
      read.return_value = dict(row, deployment=trial)
      for route in range(3):
        screen = replace(away, mode="decision", key="42", qty=route)
        v = await Hub(interaction, screen).build()
        text = check(v, v.files)
        assert text.index("## Mission Briefing") < text.index("## Commander's Log") < text.index("## Checkpoint Choice")
        for effect in trial["checkpoint"]["effects"]:
          if effect["route"] is not None:
            note = f"-# **{effect['title']}** • {effect['hint']}"
            assert text.partition("## Checkpoint Choice")[2].count(effect["hint"]) == 1 and note in text
        assert trial["names"][0] in text and text.count(trial["mission"]["brief"]) == 1
        assert any(getattr(item, "label", None) == f"Confirm {cp.ROUTES[route]}" for item in v.walk_children())
    read.return_value = row
    for route in range(3):
      dm = Screen(kind="checkpoint_dm", mode="decision", key="42", qty=route)
      v = await Hub(interaction, dm).build()
      rows = [part for part in v.to_components()[0]["components"] if part["type"] == 1]
      buttons = [[item["label"] for item in row["components"] if item["type"] == 2] for row in rows]
      assert list(filter(bool, buttons)) == [["🔘 Displaying • Full", f"Confirm {cp.ROUTES[route]}"], ["Close"]]
      confirm = next(b for b in v.walk_children() if getattr(b, "label", "") == f"Confirm {cp.ROUTES[route]}")
      with patch.object(ui.db, "decide_route", AsyncMock()) as decide:
        dest, _ = await confirm.callback.keywords["target"](interaction)
        decide.assert_awaited_once_with(v.actor, 42, route)
      check(v, v.files, "DM checkpoint")
      receipt = await show(dest)
      assert "Checkpoint Confirmed" in receipt and cp.ROUTES[route] in receipt
      assert "Final Success" not in receipt and "Final Casualty" not in receipt
    c = a["checkpoint"]
    assert not cp.available(c, c["opens"]-1) and cp.available(c, c["opens"]) and not cp.available(c, c["closes"])
    cp.commit(a, 1, "expired")
    assert c["success"] == a["odds"] and c["casualty"] == cp.tenth(a["loss_probability"]*100)
    progress = await show(away)
    assert "Final Success" not in progress and "Final Casualty" not in progress
    assert "Previously On" not in progress
    rules.interactions.apply(c)
    row["result"] = result(a, 4)
    row["result"]["applied"] = [e["key"] for e in c["effects"] if e["route"] is None]
    text = await show(away.child("mission_report", key="42"))
    for e in c["effects"]:
      entry = f"**{ui.EFFECT_ICONS[e['key']]} {e['title']}** • {a['names'][e['seat']]} • *{e['trait']}*"
      assert (entry in text) == (e["route"] is None)
    assert text.index("Previously On...") < text.index("Mission Briefing")
    assert "## Previously On... • Bonus " in text and text.count("Success before bonus") == 1
    assert text.index("Success before bonus") < text.index(ui.quote(event_sample["text"]))
    assert "Final Success" in text and "Final Casualty" in text
    assert text.count("Room For Six") == 1 and "Commemorative Honor" in text
    assert "\n## Mission Briefing\n" in text and "\n## Commander's Log • " in text
    assert text.count(team.mission["brief"]) == 1
    short = await show(away.child("mission_report", key="42", concise=True))
    assert "Previously On..." in short and "Mission Briefing" in short and "Checkpoint Choice" in short
    assert ui.quote(row["result"]["narrative"]) not in short
    # Exercise the direct-response path, including the in-memory attachment size check.
    from unittest.mock import Mock
    current = await Hub(interaction, away).build()
    dest = await Hub(interaction, away.child("mission_report", key="42")).build()
    current._holo_trace = Mock()
    event = SimpleNamespace(response=SimpleNamespace(is_done=lambda: False, edit_message=AsyncMock()),
                            edit_original_response=AsyncMock())
    with patch("views.holodeck.hub.check_navigation"), patch("views.holodeck.hub.send_snapshot", AsyncMock()):
      await current.swap(event, dest)
      event.response.edit_message.assert_awaited_once()
    for f in dest.files:
      f.close()
    for full, link in [(False,None),(True,None),(False,"https://discord.com")]:
      payload = await ui.report_message(row, full=full, announcement=link, concise=False)
      if link:
        dms.add_controls(payload["view"].children[0], dms.dm_buttons("mission_dms"))
      text = check(payload["view"], payload["files"], "report")
      if not full and not link:
        assert text.index("Away team deployed by") < text.index("**Difficulty:**")
        assert text.index("## Checkpoint Choice\n**Moderate") < text.index("### Away Team Status") < text.index("### Abilities & Complications")
        for e in c["effects"]:
          line = f"**{ui.EFFECT_ICONS[e['key']]} {e['title']}** • {a['names'][e['seat']]} • *{e['trait']}*"
          assert (line in text) == (e["route"] is None)
      assert text.count("Previously On...") == 1
      assert ("Mission Briefing" in text) == bool(full or link)
  with patch.object(ui, "beam", AsyncMock()), patch.object(ui.art, "render", AsyncMock(return_value=b"PNG")):
    for key in rules.MISSIONS:
      for route in range(3):
        a = snapshot(replace(team, assignment=key))
        cp.commit(a, route, "selected")
        a["checkpoint"].update(interaction=event_sample, before_interaction=a["odds"])
        for index in range(5):
          row.update(deployment=a, result=result(a, index))
          payload = await ui.report_message(row, full=True)
          check(payload["view"], payload["files"])
    a = snapshot(replace(team, assignment=4))
    cp.commit(a, 1, "selected")
    a["checkpoint"].update(interaction=event_sample, before_interaction=a["odds"])
    a["names"] = sorted(map(name, rules.CARDS), key=len)[-3:]
    r = result(a, 1)
    r["crystals"] = [{"emoji": "🟣", "name": "X"*65}]*6
    r.update(holo=CREW[0], acquisition={"label": "Additional Copy"}, badge={"name": "Y"*95, "wanted": True, "tier": 0})
    row.update(deployment=a, result=r)
    payload = await ui.report_message(row, full=True)
    text = check(payload["view"], payload["files"], "long report")
    assert "### Recruited" in text and f"🤝 **{name(CREW[0])}**" in text
    assert '`[Fade To Black]` "Space, the final frontier. These are the voyages..."' in text
    assert "recruited.png" in [f.filename for f in payload["files"]]
    assert not any(f.filename.endswith(".txt") for f in payload["files"])
    legacy_mission = json.loads((rules.ROOT / "away_missions.json").read_text(encoding="utf-8"))[16]
    previous = dict(mission=legacy_mission, names=list(map(name, CREW)), crew=CREW, lock=None,
                    odds=68, loss_probability=.224, buffer_range=[1, 2])
    legacy_result = dict(outcome="success", lost=[], returning=[0, 1, 2], narrative="Saved report",
                         status="Returned", holo=None, universal=0, buffers=0, badge=False, crystals=[])
    row.update(deployment=previous, result=legacy_result)
    payload = await ui.report_message(row, full=True)
    text = check(payload["view"], payload["files"], "saved history")
    assert "Saved report" in text and "Checkpoint Choice" not in text
  print("All drafted stories, routes and final grades passed.")


if __name__ == "__main__":
  asyncio.run(main())
