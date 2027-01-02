"""Versioned checkpoint choices. All probabilities exposed to the UI are percentages."""
from decimal import Decimal, ROUND_HALF_UP
from itertools import product
import math
import random
import secrets
import time

ROUTES = ("Safe", "Moderate", "Risky")
GRADES = ("exceptional", "success", "failure", "catastrophic", "lethal")
TITLES = dict(zip(GRADES, ("Exemplary Operation", "Mission Accomplished", "Complicated Resolution",
                           "Catastrophic Failure", "Lethal Disaster")))
OPEN = 90 * 60
CLOSE = 105 * 60

VERSION = 9
CAP = (95, 85, 75)
# Routine keeps 30 full-value crew points before tapering at 80%.
TAIL = (15, 10, 10)
# Keep the lower endpoints independent of the maximum gain and cost.
MIN_SUCCESS = (2, 3, 4)
MIN_CASUALTY = (1, 2, 3)
SUCCESS = (9, 14, 18)
RISKY_COST = (7, 9, 8)
CASUALTY = (6, 10, 14)
REWARDS = (.80, 1., 1.30)
LETHAL_RETENTION = (1., .33, .10)
POOLS = (("Inspiring", "Resourceful", "Communicator"), (), ("Inspiring", "Maverick", "Survivalist"))


def tenth(value):
  return float(Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def success_after(base, points, cap, tail):
  """Unit slope until the last band, then decay the remaining distance exponentially."""
  straight = min(points, max(0., cap - tail - base))
  remaining = (cap - base - straight) * math.exp(-(points - straight) / tail)
  return min(cap - .1, tenth(cap - remaining))


def coverage(mission, traits, pool):
  """Match each secondary trait and crewmember at most once."""
  options = [(set(pool) & set(row)) - set(role) - {mission["bonus"]}
             for row, role in zip(traits, mission["roles"])]
  return max(len(set(selected) - {None}) for selected in product(*[(*row, None) for row in options]))


def bands(mission, traits, success, casualty):
  d = mission["difficulty"]
  s, c = SUCCESS[d], CASUALTY[d]
  safe, _, risky = (coverage(mission, traits, pool) for pool in POOLS)
  # Safe uses the same diminishing returns as launch. Risky keeps a real cost near the cap.
  gains = tuple(tenth(success_after(success, pts, CAP[d], TAIL[d]) - success)
                for pts in (MIN_SUCCESS[d] + safe, s))
  options = ((gains, (-c, -MIN_CASUALTY[d] - safe)),
             ((0, 0), (0, 0)),
             ((-RISKY_COST[d] + risky, -MIN_SUCCESS[d]), (MIN_CASUALTY[d], c - risky)))
  return [[[tenth(max(lo-base, min(hi-base, v))) for v in span]
           for span, base, lo, hi in zip(option, (success, casualty), (5, 0), (CAP[d] - .1, 100))]
          for option in options]


def launch_ranges(mission, traits, success, casualty, seed):
  """Vary each endpoint once. Never reverse the tradeoff or exceed the launch cap."""
  ranges = bands(mission, traits, success, casualty)
  rng = random.Random(seed + "/ranges")
  for route in (0, 2):
    for metric, (base, floor, ceiling) in enumerate(((success, 5, CAP[mission["difficulty"]] - .1),
                                                    (casualty, 0, 100))):
      positive = (route == 0) == (metric == 0)
      low, high = (0, ceiling - base) if positive else (floor - base, 0)
      ranges[route][metric] = sorted(
        tenth(max(low, min(high, endpoint + rng.randint(-15, 15) / 10)))
        for endpoint in ranges[route][metric]
      )
  return ranges


def prepare(a, roster, traits, now, exemplary, catastrophic):
  crew_traits = [sorted(traits[k]) for k in a["crew"]]
  casualty = tenth(a["loss_probability"] * 100)
  seed = secrets.token_hex(16)
  a["checkpoint"] = dict(version=VERSION, seed=seed, opens=now+OPEN, closes=now+CLOSE, traits=crew_traits,
                         success_tail=TAIL[a["mission"]["difficulty"]],
                         ranges=launch_ranges(a["mission"], crew_traits, a["odds"], casualty, seed),
                         reward_factors=REWARDS, exemplary=exemplary, catastrophic=catastrophic,
                         reminders=roster.checkpoint_dms, enabled=roster.checkpoints)
  from . import crew_effects
  crew_effects.draw(a)
  if not roster.checkpoints:
    commit(a, 1, "disabled")


def available(cp, now):
  return cp["enabled"] and "choice" not in cp and cp["opens"] <= now < cp["closes"]


def commit(a, route, reason):
  cp = a["checkpoint"]
  if "choice" in cp or route not in range(3):
    raise ValueError("Invalid or duplicate checkpoint decision.")
  success, casualty = route_odds(a, route)
  cp.update(choice=route, reason=reason, decided_at=int(time.time()), success=success, casualty=casualty)


def has_effects(a):
  return a["checkpoint"].get("version", 0) >= 8


def route_odds(a, route):
  cp = a["checkpoint"]
  success, casualty = cp["ranges"][route]
  u = random.Random(cp["seed"] + "/choice").random() if route != 1 else 0
  return (tenth(a["odds"] + success[0] + (success[1]-success[0])*u),
          tenth(tenth(a["loss_probability"]*100) + casualty[1] - (casualty[1]-casualty[0])*u))


def groups(a):
  """Partition the shared-grade roll by final success and actual deaths after protection."""
  cp = a["checkpoint"]
  win = a["odds"]/100
  priors = (win*cp["exemplary"], win*(1-cp["exemplary"]),
            (1-win)*(1-cp["catastrophic"]), (1-win)*cp["catastrophic"])
  cells = [[] for _ in range(4)]
  for grade, prior in zip(GRADES, priors):
    risk = a["casualty_rates"][grade]
    for flags in product((False, True), repeat=3):
      hits = sum(flags)
      weight = prior * risk**hits * (1-risk)**(3-hits)
      if not weight:
        continue
      lost = [i for i, hit in enumerate(flags) if hit and i != a["lock"]]
      rescue = a["lock"] if a["lock"] is not None and flags[a["lock"]] else None
      outcome = "lethal" if len(lost) == 3 else grade
      index = 2*int(outcome in GRADES[:2]) + int(bool(lost))
      cells[index].append((weight, (outcome, grade, lost, rescue)))
  if a["lock"] is None:
    retain = LETHAL_RETENTION[a["mission"]["difficulty"]]
    if retain < 1:
      # Keep the total weight of failures with casualties fixed. Shift only
      # the relative odds of losing three copies versus losing one or two.
      lethal = sum(w for w, outcome in cells[1] if outcome[0] == "lethal")
      other = sum(w for w, outcome in cells[1] if outcome[0] != "lethal")
      if lethal and other:
        scale = 1 + lethal * (1 - retain) / other
        cells[1] = [(w * (retain if outcome[0] == "lethal" else scale), outcome)
                    for w, outcome in cells[1]]
  return cells


def margins(cells, win, loss):
  """Fit the two stored marginals while preserving the original 2x2 odds ratio."""
  a, b, c, d = [sum(w for w, _ in cell) for cell in cells]
  low, high = max(0, win+loss-1), min(win, loss)
  for _ in range(52):
    both = (low+high)/2
    if both*(1-win-loss+both)*b*c < (win-both)*(loss-both)*a*d:
      low = both
    else:
      high = both
  return [max(0, v) for v in (1-win-loss+low, loss-low, win-low, low)]


def fates(a, rng):
  cp = a["checkpoint"]
  cells = groups(a)
  weights = margins(cells, cp["success"]/100, cp["casualty"]/100)
  cell = rng.choices(cells, weights=weights)[0]
  probs, outcomes = zip(*cell)
  return rng.choices(outcomes, weights=probs)[0]
