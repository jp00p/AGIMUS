"""Versioned checkpoint choices. All probabilities exposed to the UI are percentages."""
from decimal import Decimal, ROUND_HALF_UP
from itertools import product
import random
import secrets
import time

ROUTES = ("Safe", "Moderate", "Risky")
GRADES = ("exceptional", "success", "failure", "catastrophic", "lethal")
TITLES = dict(zip(GRADES, ("Exemplary Operation", "Mission Accomplished", "Complicated Resolution",
                           "Catastrophic Failure", "Lethal Disaster")))
OPEN = 90 * 60
CLOSE = 105 * 60

# Provisional parameters for the balance study.
SUCCESS = (6, 9, 12)
CASUALTY = (4, 7, 10)
REWARDS = (.85, 1., 1.20)
POOLS = (("Inspiring", "Resourceful", "Communicator"), (), ("Inspiring", "Maverick", "Survivalist"))


def tenth(value):
  return float(Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def coverage(mission, traits, pool):
  """Match each secondary trait and crewmember at most once."""
  options = [(set(pool) & set(row)) - set(role) - {mission["bonus"]}
             for row, role in zip(traits, mission["roles"])]
  return max(len(set(selected) - {None}) for selected in product(*[(*row, None) for row in options]))


def bands(mission, traits, success, casualty):
  d = mission["difficulty"]
  s, c = SUCCESS[d], CASUALTY[d]
  safe, _, risky = (coverage(mission, traits, pool) for pool in POOLS)
  options = (((s/3 + safe, s), (-c, -(c-1)/3 - safe)),
             ((0, 0), (0, 0)),
             ((-s + risky, -s/3), ((c-1)/3, c - risky)))
  return [[[tenth(max(lo-base, min(hi-base, v))) for v in span]
           for span, base, lo, hi in zip(option, (success, casualty), (5, 0), (96, 100))]
          for option in options]


def prepare(a, roster, traits, now, exemplary, catastrophic):
  crew_traits = [sorted(traits[k]) for k in a["crew"]]
  casualty = tenth(a["loss_probability"] * 100)
  a["checkpoint"] = dict(version=1, seed=secrets.token_hex(16), opens=now+OPEN, closes=now+CLOSE, traits=crew_traits,
                         ranges=bands(a["mission"], crew_traits, a["odds"], casualty),
                         reward_factors=REWARDS, exemplary=exemplary, catastrophic=catastrophic,
                         reminders=roster.checkpoint_dms, enabled=roster.checkpoints)
  if not roster.checkpoints:
    commit(a, 1, "disabled")


def available(cp, now):
  return cp["enabled"] and "choice" not in cp and cp["opens"] <= now < cp["closes"]


def commit(a, route, reason):
  cp = a["checkpoint"]
  if "choice" in cp or route not in range(3):
    raise ValueError("Invalid or duplicate checkpoint decision.")
  success, casualty = cp["ranges"][route]
  u = random.Random(cp["seed"] + "/choice").random() if route != 1 else 0
  cp.update(choice=route, reason=reason, decided_at=int(time.time()),
            success=tenth(a["odds"] + success[0] + (success[1]-success[0])*u),
            casualty=tenth(tenth(a["loss_probability"]*100) + casualty[1] - (casualty[1]-casualty[0])*u))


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
