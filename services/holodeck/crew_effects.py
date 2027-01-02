"""Away Mission crew draws, checkpoint modifiers and interventions."""
import json
import random
from itertools import product

from . import checkpoints as cp
from .catalog import ROOT

CATALOG = json.loads((ROOT / "crew_effects.json").read_text(encoding="utf-8"))
# Branches are chosen before the checkpoint. Their hints disclose only direction.
BRANCHES = {
  "lucky_break": ("success", "Improves mission success.", "casualty", "Reduces casualty risk."),
  "bad_timing": ("success", "Reduces mission success.", "casualty", "Increases casualty risk."),
  "mistaken_identity": ("recruit", "Reduces recruitment chances.", "materials", "Reduces the chance of a Badge."),
  "collateral_damage": ("casualty", "Increases casualty risk.", "materials", "Reduces Crystal chances."),
}
MITIGATED = {"success", "casualty", "injury", "recovery", "failure_grade", "success_grade"}


def candidate(key, entry, matches, rng, difficulty):
  groups = set(entry["groups"])
  hint = entry["hint"]
  branch = None
  if key in BRANCHES:
    branches = BRANCHES[key]
    offset = rng.choice((0, 2))
    branch, hint = branches[offset:offset+2]
    groups.add(branch)
  if key == "calibration_drift":
    groups.discard("success" if difficulty == 0 else "exemplary")
    if difficulty == 0:
      hint = "Reduces the chance of an Exemplary Operation."
  return dict(key=key, title=entry["title"], kind=entry["kind"], text=entry["text"],
              hint=hint, branch=branch, route=entry.get("route"), groups=groups,
              matches=sorted(matches))


def compatible(rows):
  # Opposite routes never settle together. Global effects must fit either choice.
  global_groups, route_groups = set(), {}
  for row in rows:
    route = row["route"]
    if route is None:
      if global_groups & row["groups"]:
        return False
      global_groups.update(row["groups"])
    elif route in route_groups:
      return False
    else:
      route_groups[route] = row["groups"]
  if any(groups & global_groups for groups in route_groups.values()):
    return False
  if any(row["key"] == "a_different_perspective" for row in rows):
    return any(can_mitigate(row) for row in rows)
  return True


def can_mitigate(row):
  if "recovery" in row["groups"] and row["key"] != "manual_diagnostics":
    return False
  return row["kind"] == "Complication" and row["route"] is None and bool(row["groups"] & MITIGATED)


def draw(a):
  """Sample whole triples so seat order cannot prevent a response to a complication."""
  decision = a["checkpoint"]
  m = a["mission"]
  d = m["difficulty"]
  rng = random.Random(decision["seed"] + "/effects")
  traits = list(map(set, decision["traits"]))
  specialties = sum(role[0] in row for role, row in zip(m["roles"], traits))
  mismatch = any(row.isdisjoint(role) for role, row in zip(m["roles"], traits))
  bonus = sum(m["bonus"] in row for row in traits)
  decision["fit"] = dict(specialties=specialties, mismatch=mismatch, bonus=bonus)
  pools = []
  reserves = []
  for row in traits:
    options = {"Ability": [], "Complication": []}
    reserve = {"Ability": [], "Complication": []}
    for key, entry in CATALOG.items():
      # Apply known prerequisites to both regular and reserve trait matches.
      route = entry.get("route")
      if route is not None:
        if not decision["enabled"]:
          continue
        for_metric = {"success": 0, "casualty": 1}
        if any(not any(decision["ranges"][route][index])
               for group, index in for_metric.items() if group in entry["groups"]):
          continue
      if key == "contradictory_evidence" and specialties >= 2:
        continue
      if key == "incomplete_intelligence" and not bonus:
        continue
      if key == "against_the_odds" and a["odds"] >= cp.CAP[d] - 10:
        continue
      matches = row.intersection(entry["traits"])
      if not matches:
        extra = row.intersection(entry.get("reserve_traits", ()))
        if extra:
          reserve[entry["kind"]].append(candidate(key, entry, extra, rng, d))
        continue
      options[entry["kind"]].append(candidate(key, entry, matches, rng, d))
    pools.append(options)
    reserves.append(reserve)

  kinds = ["Ability", "Complication", rng.choice(("Ability", "Complication"))]
  rng.shuffle(kinds)
  # Try the assigned signs first. Enumerate sparse pools if rejection sampling stalls.
  for attempt in range(6):
    if attempt == 3:
      # Only broaden the trait mappings if all seat assignments failed for this mix.
      for pool, reserve in zip(pools, reserves):
        for kind in pool:
          pool[kind].extend(reserve[kind])
    selected = [pool[kind] for pool, kind in zip(pools, kinds)]
    if all(selected):
      for _ in range(24):
        rows = [rng.choice(pool) for pool in selected]
        if compatible(rows):
          break
      else:
        valid = [triple for triple in product(*selected) if compatible(triple)]
        rows = rng.choice(valid) if valid else None
      if rows:
        break
    kinds = kinds[1:] + kinds[:1]
  else:
    raise ValueError("No compatible crew effects for this lineup")

  for seat, row in enumerate(rows):
    if row["key"] == "a_different_perspective":
      targets = [item for item in rows if can_mitigate(item)]
      target = rng.choice(targets)
      row.update(target=target["key"], hint=f"May soften {target['title']}.")
    row.update(seat=seat, trait=rng.choice(row.pop("matches")), strong=rng.random() < .25)
  for row in rows:
    row.pop("groups")
  decision["effects"] = list(rows)


class Effects:
  """Use only frozen entries and the confirmed route throughout settlement."""
  def __init__(self, a):
    self.decision = a["checkpoint"]
    self.d = a["mission"]["difficulty"]
    self.route = self.decision["choice"]
    self.tradeoffs = self.decision["version"] >= 9
    self.active = {e["key"]: e for e in self.decision["effects"] if e["route"] in (None, self.route)}
    self.used = set()
    self.rescue = None
    self.reduced = None
    perspective = self.active.get("a_different_perspective")
    if perspective and self.roll("a_different_perspective", .24):
      self.reduced = perspective["target"]

  def factor(self, key, branch=None):
    row = self.active.get(key)
    if not row or (branch and row["branch"] != branch):
      return 0
    scale = (1 + .5*self.d) * (1.5 if row["strong"] else 1)
    return scale * (.5 if key == self.reduced else 1)

  def recruitment_factor(self):
    """Use the same route multiplier for primary and supplemental recruitment."""
    factor = self.decision["reward_factors"][self.route]
    factor += .04*(self.factor("open_invitation") - self.factor("early_departure"))
    if self.tradeoffs:
      factor += .02*(self.factor("slow_withdrawal") + self.factor("overextension") - self.factor("extra_cover"))
    return factor

  def mark(self, *keys):
    self.used.update(k for k in keys if k in self.active)

  def roll(self, key, chance):
    factor = self.factor(key)
    return bool(factor) and random.Random(self.decision["seed"] + "/" + key).random() < chance*factor

  def save(self, result):
    if self.reduced in self.used:
      self.mark("a_different_perspective")
    result["applied"] = [k for k in self.active if k in self.used]


def clip(n, low=0., high=1.):
  return max(low, min(n, high))


def odds(a, fx, route, interaction, cells):
  """Fit conditional risk changes and limit crew swings against the same route and roll."""
  p = a["odds"]
  decision = a["checkpoint"]
  fit = decision["fit"]
  d = fx.d
  # Deployments saved before the Routine adjustment used a ten-point band.
  cap, tail = cp.CAP[d], decision.get("success_tail", 10)
  limit = (3, 5, 7)[d]
  raw, hazard = cp.route_odds(a, route)
  base = cp.tenth(a["loss_probability"] * 100)
  gain = interaction["gain"] if interaction else 0
  points = interaction["points"] if interaction else 0
  original = cp.success_after(raw, points, cap, tail) if route == 0 else cp.tenth(raw + gain)

  def f(key, branch=None):
    effect = fx.active.get(key)
    if not effect or effect["route"] not in (None, route):
      return 0
    return fx.factor(key, branch)

  success_scale = 1 + .18*(f("thin_margin")-f("slow_withdrawal")-f("calculated_risk"))
  risk_scale = 1 + .18*(f("protective_measures")+f("overextension")
                       -f("restricted_movement")-f("extra_cover"))
  if fx.tradeoffs:
    success_scale += .08*(f("restricted_movement")-f("orderly_withdrawal")-f("cargo_limitations"))
    risk_scale += .08*(f("early_departure")-f("open_invitation")+f("hidden_cache"))
  delta = cp.tenth((raw-p)*success_scale)
  change = cp.tenth((hazard-base)*risk_scale)
  start = cp.success_after(p+delta, points, cap, tail) if route == 0 else p+gain
  boost = (2*(f("improvisation")+f("lucky_break", "success"))
           + (3 if p < (88, 74, 59)[d] else 1.5)*f("rally_the_team")
           + (3 if fit["mismatch"] else 1.5)*f("clear_instructions"))
  cost = (2*(f("untried_method")+f("contradictory_evidence")+f("bad_timing", "success"))
          + (3 if fit["mismatch"] else 1.5)*f("ambiguous_instructions")
          + (3 if fit["specialties"] < 2 else 1.5)*f("tunnel_vision")
          + min(3*fit["bonus"], 2*f("incomplete_intelligence"))
          + (2*f("calibration_drift") if d else 0))
  win = cp.tenth(cp.success_after(start, boost, cap, tail)-cost + (delta if route == 2 else 0))
  risk = base+change+2*(f("intermittent_lock")+f("bad_timing","casualty")+f("collateral_damage","casualty")
                        -f("emergency_preparedness")-f("lucky_break","casualty"))
  low, high = max(5, original-limit), min(cap-.1, original+limit)
  floor, ceiling = max(0, hazard-limit), min(100, hazard+limit)
  if route != 1:
    neutral, danger, _, _ = odds(a, fx, 1, interaction, cells)
    if route == 0:
      low, ceiling = max(low, neutral), min(ceiling, danger)
    else:
      high, floor = min(high, neutral), max(floor, danger)
  salvage = .06*f("second_look") + .085*f("against_the_odds")
  win = clip(win, 5 if salvage else low, high)/100
  risk = clip(cp.tenth(risk), 0, 100)/100
  _, fail_loss, _, win_loss = cp.margins(cells, win, risk)
  win_loss = clip(win_loss + win*.025*(f("poor_visibility")-f("safer_approach")), 0, win)
  fail_loss = clip(fail_loss + (1-win)*.04*(f("mixed_signals")-f("sense_of_danger")), 0, 1-win)
  total = clip(cp.tenth(100*(fail_loss+win_loss)), floor, ceiling)
  # Preserve the unaffected conditional branch, including when one side reaches zero.
  if f("sense_of_danger") or f("mixed_signals"):
    both = win_loss
  elif f("poor_visibility") or f("safer_approach"):
    both = total/100-fail_loss
  else:
    both = cp.margins(cells, win, total/100)[3]
  both = clip(both, max(0, win+total/100-1), min(win, total/100))
  weights = [max(0, n) for n in (1-win-total/100+both, total/100-both, win-both, both)]
  regular = sum(mass*sum(w for w, event in cell if event[0]=="failure")/sum(w for w, _ in cell)
                for mass, cell in zip(weights[:2], cells[:2]))
  final = clip(cp.success_after(win*100, regular*100*salvage, cap, tail), low, high)
  flip = clip((final/100-win)/regular) if regular and salvage else 0
  return cp.tenth(final), cp.tenth(total), weights, flip


def fates(a, fx, rng, overrides):
  """Resolve grade and losses before selecting a story ending or rolling rewards."""
  decision = fx.decision
  cells = cp.groups(a)
  event = decision.get("interaction")
  if event:
    decision["before_interaction"] = odds(a, fx, fx.route, None, cells)[0]
  success, casualty, weights, flip = odds(a, fx, fx.route, event, cells)
  decision.update(success=success, casualty=casualty)
  fx.mark("improvisation", "untried_method", "contradictory_evidence", "rally_the_team",
          "clear_instructions", "ambiguous_instructions", "incomplete_intelligence", "tunnel_vision",
          "emergency_preparedness", "intermittent_lock", "poor_visibility", "safer_approach",
          "sense_of_danger", "mixed_signals", "slow_withdrawal", "protective_measures",
          "restricted_movement", "calculated_risk", "thin_margin", "extra_cover", "overextension",
          "bad_timing", "lucky_break")
  if fx.tradeoffs:
    fx.mark("orderly_withdrawal", "open_invitation", "early_departure", "hidden_cache", "cargo_limitations")
  if fx.factor("collateral_damage", "casualty"):
    fx.mark("collateral_damage")
  if fx.d:
    fx.mark("calibration_drift")
  if overrides:
    from .missions import test_fates
    return test_fates(a, rng, overrides)
  cell = rng.choices(cells, weights=weights)[0]
  grade, provisional, victims, _ = rng.choices([e for _, e in cell], weights=[p for p, _ in cell])[0]
  if grade == "failure" and flip and rng.random() < flip:
    grade = "success"
    fx.mark("second_look", "against_the_odds")
  if grade == "success" and not victims and fx.roll("breakthrough", .04):
    grade = "exceptional"
    fx.mark("breakthrough")
  elif grade == "success" and not victims and fx.tradeoffs and fx.roll("thin_margin", .025):
    grade = "exceptional"
  elif grade == "exceptional":
    penalty = "calibration_drift" if not fx.d and fx.factor("calibration_drift") else "high_expectations"
    if fx.roll(penalty, .16):
      grade = "success"
      fx.mark(penalty)
  elif grade == "failure" and fx.roll("conflicting_assessments", .04):
    grade = "catastrophic"
    fx.mark("conflicting_assessments")
  elif grade == "catastrophic":
    for key in ("contingency_plan", "early_warning"):
      if fx.roll(key, .18):
        grade = "failure"
        fx.mark(key)
  if len(victims) == 1:
    for key in ("limited_supplies", "exposed_position"):
      if fx.roll(key, .04):
        victims.append(rng.choice([i for i in range(3) if i not in victims]))
        fx.mark(key)
        break
  if 0 < len(victims) < 3 and "narrow_escape_route" in fx.active:
    key = "narrow_escape_route"
    weights = [1., 1., 1.]
    weights[fx.active[key]["seat"]] += .65*fx.factor(key)
    count = len(victims)
    victims = []
    for _ in range(count):
      seat = rng.choices(range(3), weights=weights)[0]
      victims.append(seat)
      weights[seat] = 0
    fx.mark(key)
  rescue = None
  if victims:
    chances = {"emergency_transport": .13, "emergency_treatment": .12}
    if grade == "catastrophic":
      chances["last_resort"] = .23
    if len(victims) >= 2:
      chances["covering_positions"] = .20
      chances["last_line_of_defense"] = .30 if len(victims) == 3 else .08
    if "survival_instinct" in fx.active and fx.active["survival_instinct"]["seat"] in victims:
      chances["survival_instinct"] = .30
    for key, chance in chances.items():
      if fx.roll(key, chance):
        rescue = fx.active[key]["seat"] if key == "survival_instinct" else rng.choice(victims)
        victims.remove(rescue)
        fx.rescue = fx.active[key]["title"]
        fx.mark(key)
        if grade == "lethal":
          grade = "catastrophic"
        break
  return grade, provisional, sorted(victims), rescue


def recovery(a, result, fx, rng, rest, injury):
  """Apply each duration to the deployed Variant, including copies retained aboard."""
  injured = result["injured"]
  healthy = [i for i in range(3) if i not in injured and i not in result["lost"]]
  hours = {a["crew"][i]: injury if i in injured else rest for i in healthy + injured}
  for key in fx.active:
    duration = 2 if fx.active[key]["strong"] else 1
    if key == "medical_quarantine" and result["outcome"] == "catastrophic" and injured:
      hours[a["crew"][injured[0]]] += duration
    elif key == "extended_debrief" and result["outcome"] == "failure" and healthy:
      hours[a["crew"][rng.choice(healthy)]] += duration
    elif key in ("contamination_alert", "field_care") and injured:
      hours[a["crew"][injured[0]]] += duration if key == "contamination_alert" else -duration
    elif key in ("supply_shortfall", "a_moment_of_calm", "no_one_stands_alone") and healthy:
      if key == "no_one_stands_alone" and not result["lost"]:
        continue
      hours[a["crew"][rng.choice(healthy)]] += -duration if key == "a_moment_of_calm" else duration
    elif key == "interrupted_break" and fx.active[key]["seat"] in healthy:
      hours[a["crew"][fx.active[key]["seat"]]] += duration
    elif key in ("automated_assistance", "manual_diagnostics") and healthy and fx.roll(key, .19):
      for i in healthy:
        hours[a["crew"][i]] += -1 if key == "automated_assistance" else 1
    else:
      continue
    fx.mark(key)
  result["hours"] = hours


def identity_weights(fx, pool, owned, family):
  """Adjust identity within the rolled rarity only."""
  weights = [1 if k in owned else 4 for k in pool]
  for key in ("personal_connection", "uncertain_welcome", "cultural_exchange", "familiar_faces"):
    if key not in fx.active:
      continue
    if key in ("cultural_exchange", "uncertain_welcome"):
      families = {family(k) for k in owned}
      fresh = [family(k) not in families for k in pool]
    else:
      fresh = [k not in owned for k in pool]
    if any(fresh) and not all(fresh):
      fx.mark(key)
      favor = key in ("personal_connection", "cultural_exchange")
      return [w*(1+.5*fx.factor(key)) if new == favor else w for w, new in zip(weights, fresh)]
  return weights


def adjust_grants(a, result, ranks, minimum, floor):
  """Only optional units can be exchanged. Never multiply a bonus item."""
  if result["outcome"] == "lethal":
    return
  fx = Effects(a)
  fx.used.update(result["applied"])
  win = result["outcome"] in ("success", "exceptional")
  optional = (result["buffers"] + len(ranks) + result["universal"]
              + bool(result["badge"]) + bool(result["holo"])) > floor
  if optional and ranks and fx.roll("damaged_cargo", .08):
    ranks.pop()
    fx.mark("damaged_cargo")
  elif optional and 1 in ranks and fx.roll("careful_inventory", .09):
    ranks.remove(1)
    result["buffers"] += 1
    fx.mark("careful_inventory")
  elif optional and result["buffers"] > minimum and fx.roll("accounting_error", .09):
    result["buffers"] -= 1
    ranks.append(1)
    fx.mark("accounting_error")
  if win and fx.roll("resource_optimization", .04):
    result["buffers"] += 1
    fx.mark("resource_optimization")
  if result["outcome"] == "failure" and fx.roll("emergency_salvage", .055):
    result["buffers"] += 1
    fx.mark("emergency_salvage")
  for key, allowed in (("calculated_sacrifice", 0 < len(result["lost"]) < 3),
                       ("salvage_operations", result["outcome"] == "failure"),
                       ("trace_elements", win), ("hidden_cache", True)):
    if allowed and fx.roll(key, .06):
      ranks.append(1)
      fx.mark(key)
  fx.save(result)
