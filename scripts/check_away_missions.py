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

  a = snapshot(team)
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
  a.update(instances=[1, 2, 3], protected=CREW, guaranteed_materials=True)
  roster = deepcopy(ROSTER)
  roster.save = AsyncMock()
  roster.log = AsyncMock()
  roster.receive = AsyncMock()
  with patch.object(cp, "fates", Mock(return_value=("lethal", "success", [0, 1, 2], None))):
    r = rules.resolve(a, set())
    await ui.db.apply_result(cursor, roster, a, r)
    assert roster.universal_enhancements == 1 and not any(r[k] for k in ("buffers", "badge", "holo", "crystals"))
    assert not r["returning"] and r["remaining"] == [1, 1, 1]
    assert all(roster.count(k) == 1 for k in CREW)
    roster.receive.assert_not_awaited()

  for lock in (0, 1, 2, None):
    a = snapshot(replace(team, safe=False, lock=lock))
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
  print("Checkpoint decisions, protection, Fill and consolation grant passed.")


async def main():
  assert discord.__version__ == "2.8.1"
  assert public.persistent_controls().is_persistent() and dms.persistent_controls().is_persistent()
  assert {i for d in range(3) for day in range(4) for i in rules.orders(day, d)} == set(rules.MISSIONS)
  day = next(day for day in range(4) if 16 in rules.orders(day, 1))
  team = rules.Team(day, 16, tuple(CREW))
  await transactions(team)
  away = Screen().child("away")
  orders = away.child("orders", qty=1)
  assigned = orders.child("mission_team", deployment=team)
  a = snapshot(team)
  row = dict(owner_id="123", id=42, due_at=NOW+5300, deployment=a)
  recent = dict(id=41, title=team.mission["title"], difficulty=1, outcome="success", story=1, due_at=NOW-200)
  interaction = SimpleNamespace(user=SimpleNamespace(id=123))

  async def show(screen):
    v = await Hub(interaction, screen).build()
    return check(v, v.files, screen.kind)

  with patch.object(db, "read", AsyncMock(return_value=ROSTER)), patch.object(rules, "today", return_value=day), \
       patch.object(ui.db, "history", AsyncMock(return_value=[recent])), patch.object(ui.db, "read", AsyncMock()) as read, \
       patch.object(ui.db, "pending_offers", AsyncMock(return_value=set())), patch.object(ui.pattern_buffers, "balance", AsyncMock(return_value=5)):
    read.return_value = None
    await show(away)
    await show(away.child("mission_settings"))
    reminder = ui.reminder_message(row)["view"]
    dms.add_controls(reminder.children[0], dms.dm_buttons("checkpoint_dms"))
    check(reminder, [], "reminder")
    for tier in range(3):
      await show(replace(orders, qty=tier))
    await show(replace(assigned, deployment=rules.Team(day, 16)))
    await show(assigned)
    await show(assigned.child("mission_pick", qty=0, deployment=team, mode="all", sort_by="recommended"))
    for t in (team, replace(team, safe=False, lock=1)):
      text = await show(assigned.child("mission_review", deployment=t))
      assert text.count("Room For Six") == 1 and "# Room For Six • Deployment Review" in text
    read.return_value = row
    assert "Checkpoint Choice" in await show(away)
    c = a["checkpoint"]
    assert not cp.available(c, c["opens"]-1) and cp.available(c, c["opens"]) and not cp.available(c, c["closes"])
    cp.commit(a, 1, "expired")
    assert c["success"] == a["odds"] and c["casualty"] == cp.tenth(a["loss_probability"]*100)
    await show(away)
    row["result"] = result(a, 4)
    text = await show(away.child("mission_report", key="42"))
    assert text.count("Room For Six") == 1 and "Consolation Award" in text
    assert "Mission Briefing" in text and "Commander’s Log" in text
    assert text.count(team.mission["brief"]) == 1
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
      payload = await ui.report_message(row, full=full, announcement=link)
      if link:
        dms.add_controls(payload["view"].children[0], dms.dm_buttons("mission_dms"))
      text = check(payload["view"], payload["files"], "report")
      assert ("Mission Briefing" in text) == bool(full or link)
  with patch.object(ui, "beam", AsyncMock()), patch.object(ui.art, "render", AsyncMock(return_value=b"PNG")):
    for key in rules.MISSIONS:
      for route in range(3):
        a = snapshot(replace(team, assignment=key))
        cp.commit(a, route, "selected")
        for index in range(5):
          row.update(deployment=a, result=result(a, index))
          payload = await ui.report_message(row, full=True)
          check(payload["view"], payload["files"])
    a = snapshot(replace(team, assignment=4))
    cp.commit(a, 1, "selected")
    a["names"] = sorted(map(name, rules.CARDS), key=len)[-3:]
    r = result(a, 1)
    r["crystals"] = [{"emoji": "🟣", "name": "X"*65}]*6
    r.update(holo=CREW[0], acquisition={"label": "Additional Copy"}, badge={"name": "Y"*95, "wanted": True, "tier": 0})
    row.update(deployment=a, result=r)
    payload = await ui.report_message(row, full=True)
    check(payload["view"], payload["files"], "long report")
    legacy_mission = json.loads((rules.ROOT / "away_missions.json").read_text(encoding="utf-8"))[16]
    previous = dict(mission=legacy_mission, names=list(map(name, CREW)), crew=CREW, lock=None,
                    odds=68, loss_probability=.224, buffer_range=[1, 2])
    with patch.object(cp, "fates", side_effect=AssertionError("Legacy launch entered checkpoint flow")):
      assert rules.resolve(previous, set())["outcome"] in cp.GRADES[:4]
    legacy_result = dict(outcome="success", lost=[], returning=[0, 1, 2], narrative="Saved report",
                         status="Returned", holo=None, universal=0, buffers=0, badge=False, crystals=[])
    row.update(deployment=previous, result=legacy_result)
    payload = await ui.report_message(row, full=True)
    text = check(payload["view"], payload["files"], "saved history")
    assert "Saved report" in text and "Checkpoint Choice" not in text
  print("All drafted stories, routes and final grades passed.")


if __name__ == "__main__":
  asyncio.run(main())
