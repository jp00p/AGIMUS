"""Daily simulations, team composition, and Away Mission probabilities."""
import json
import random
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from itertools import product
from functools import lru_cache
from zoneinfo import ZoneInfo

from services.holodeck import checkpoints as cp
from services.holodeck.catalog import CARDS, POOLS, RARITIES, ROOT, WEIGHTS, family, name

PACIFIC = ZoneInfo("America/Los_Angeles")
EPOCH = date(1970, 1, 1)
DURATION = 3 * 3600
DIFFICULTIES = ("Routine (Easy)", "Priority (Medium)", "Critical (Hard)")
DISCIPLINES = ("Command", "Science", "Engineering", "Diplomacy")
OUTCOMES = {"success": "🟩 Success", "exceptional": "🏆 Exceptional Success",
            "failure": "🟥 Failure", "catastrophic": "🚨 Catastrophic Failure"}
OUTCOMES["lethal"] = "Lethal Disaster"
BASE = (55, 39, 25)
CAP = (95, 90, 76)
SLOPE = (.5, .6, .4)
BUFFER_RANGES = ((1, 1), (1, 2), (2, 3))
EXCEPTIONAL = (.15, .20, .25)
CATASTROPHIC = (.05, .15, .20)
RISK = {"exceptional": (0, 0, 0), "success": (.015, .04, .07),
        "failure": (.11, .19, .28), "catastrophic": (.21, .34, .48)}

# Deployments launched before v4.5.5 stored odds but no per-outcome risks or Buffer range.
LEGACY_RISK = {"exceptional": (0, 0, 0), "success": (.0075, .025, .05),
               "failure": (.05, .14, .24), "catastrophic": (.12, .28, .46)}
LEGACY_BUFFER_RANGES = ((1, 2), (1, 4), (2, 6))

MISSIONS = {int(k): v for k, v in json.loads((ROOT / "mission_stories.json").read_text(encoding="utf-8")).items()}
for story in MISSIONS.values():
  if len(story["paths"]) != 3 or any(len(p["ends"]) != 4 or not all(p["ends"]) or not p["lethalDisaster"]
                                     for p in story["paths"]):
    raise ValueError(f"Incomplete mission story: {story['title']}")
TRAITS = {key: set(card["traits"].split(" | ")) for key, card in CARDS.items()}
BONUS = dict(zip(RARITIES[1:], (2, 3, 4, 5, 6, 7)))
DIPLOMATS = {rank: [k for k in POOLS["all"][rank]
                    if TRAITS[k].intersection({"Diplomat", "Ambassador", "Politician"})]
             for rank in RARITIES[1:]}
RECRUITS = (POOLS["table"], POOLS["science"], POOLS["ops"], DIPLOMATS)


def today():
  return (datetime.now(PACIFIC).date() - EPOCH).days


def next_reset(day):
  tomorrow = EPOCH + timedelta(days=day + 1)
  return int(datetime.combine(tomorrow, time.min, tzinfo=PACIFIC).timestamp())


def orders(day, difficulty):
  """All players see the same permutation in each Pacific rotation of the available stories."""
  for field in range(4):
    pool = [n for n, m in MISSIONS.items() if (m["difficulty"], m["discipline"]) == (difficulty, field)]
    if not pool:
      continue
    cycle, position = divmod(day, len(pool))
    random.Random(f"{cycle}/{difficulty}/{field}").shuffle(pool)
    yield pool[position]


@lru_cache(maxsize=96)
def assignment(day, index):
  mission = MISSIONS[index]
  pool = mission.get("bonuses", [mission["bonus"]])
  if len(pool) == 1:
    return mission
  return dict(mission, bonus=random.Random(f"bonus/{day}/{index}").choice(pool))


@dataclass(frozen=True)
class Team:
  day: int
  assignment: int
  crew: tuple = ("", "", "")
  safe: bool = True
  lock: int | None = None

  @property
  def mission(self):
    return assignment(self.day, self.assignment)

  def assign(self, slot, key):
    crew = list(self.crew)
    crew[slot] = key
    if not distinct(crew):
      raise ValueError("Select three different characters.")
    return replace(self, crew=tuple(crew), lock=None if slot == self.lock else self.lock)


def distinct(keys):
  groups = [family(k) for k in keys if k]
  return len(groups) == len(set(groups))


def eligible(roster, key, safe):
  if key not in CARDS or CARDS[key]["rarity"] not in BONUS:
    return False
  if safe:
    return key not in roster.favorites and roster.count(key) >= 2
  return roster.count(key) >= 1


def matches(mission, slot, key):
  return [trait for trait in mission["roles"][slot] if trait in TRAITS[key]]


def points(mission, slot, key):
  count = len(matches(mission, slot, key))
  return ((0, 8, 11, 13)[count] + BONUS[CARDS[key]["rarity"]]
          + 3 * (mission["bonus"] in TRAITS[key]))


def candidates(roster, team, slot):
  blocked = {family(k) for i, k in enumerate(team.crew) if k and i != slot}
  keys = (k for k in roster.copies if eligible(roster, k, team.safe) and family(k) not in blocked)
  return sorted(keys, key=lambda k: (-points(team.mission, slot, k), -roster.count(k), name(k), k))


def recommend(roster, team, rng=random):
  """Fill free seats within three points of the original best legal total."""
  m = team.mission
  crew = list(team.crew)
  if not distinct(crew) or any(k and not eligible(roster, k, team.safe) for k in crew):
    return None
  open_slots = [i for i, key in enumerate(crew) if not key]
  pools = {i: [k for k in candidates(roster, team, i)
               if k not in roster.favorites and roster.flags.get(k) != "locked"] for i in open_slots}
  values = {i: {k: points(m, i, k) for k in pool} for i, pool in pools.items()}
  # At most two better families can be blocked by the other seats.
  leaders = {}
  for i, pool in pools.items():
    best = {}
    for key in pool:
      best.setdefault(family(key), key)
      if len(best) == 3:
        break
    leaders[i] = tuple(best.values())

  def ceiling(slots, taken):
    return max((sum(values[i][k] for i, k in zip(slots, keys))
                for keys in product(*(leaders[i] for i in slots))
                if distinct(keys) and all(family(k) not in taken for k in keys)), default=None)

  target = ceiling(open_slots, set())
  if target is None:
    return None
  needed = target - 3
  rng.shuffle(open_slots)
  blocked = set()
  while open_slots:
    i = open_slots.pop()
    viable = []
    by_family = {}
    for key in pools[i]:
      group = family(key)
      if group in blocked:
        continue
      if group not in by_family:
        by_family[group] = ceiling(open_slots, blocked | {group})
      rest = by_family[group]
      if rest is not None and values[i][key] + rest >= needed:
        viable.append(key)
    crew[i] = rng.choice(viable)
    blocked.add(family(crew[i]))
    needed -= values[i][crew[i]]
  return tuple(crew)


def score(mission, crew):
  return sum(points(mission, i, key) for i, key in enumerate(crew) if key)


def odds(team):
  d = team.mission["difficulty"]
  raw = score(team.mission, team.crew)
  return min(CAP[d], BASE[d] + min(raw, 36) + max(0, raw-36)*SLOPE[d])


def casualty_rates(difficulty, risks=RISK):
  return {outcome: rates[difficulty] for outcome, rates in risks.items()}


def loss_probability(team):
  return deployment_loss_probability(team.mission, team.crew, team.lock, odds(team))


def deployment_loss_probability(mission, crew, lock, success_odds, *, rates=None):
  """Chance of at least one casualty, using the supplied success odds."""
  d = mission["difficulty"]
  if rates is None:
    rates = casualty_rates(d)
  p = success_odds / 100
  probabilities = {"success": p * (1 - EXCEPTIONAL[d]), "failure": (1 - p) * (1 - CATASTROPHIC[d]),
                   "catastrophic": (1 - p) * CATASTROPHIC[d]}
  count = sum(1 for i, key in enumerate(crew) if key and i != lock)
  return sum(weight * (1 - (1 - rates[outcome]) ** count) for outcome, weight in probabilities.items())


def saved_rates(snapshot):
  if "casualty_rates" in snapshot:
    return snapshot["casualty_rates"]
  return casualty_rates(snapshot["mission"]["difficulty"], LEGACY_RISK)


def bonus_holo(mission, crew, archive, rng):
  group = {family(k) for k in crew}
  recruits = RECRUITS[mission["discipline"]]
  pools = [[k for k in recruits[rank] if family(k) not in group] for rank in RARITIES[1:]]
  pool = rng.choices(pools, weights=[w if keys else 0 for keys, w in zip(pools, WEIGHTS)])[0]
  return rng.choices(pool, weights=[1 if k in archive else 3 for k in pool])[0]


def resolve(snapshot, archive, rng=random):
  """Roll one outcome, then independent casualties and loot for that outcome."""
  mission = snapshot["mission"]
  d = mission["difficulty"]
  if "checkpoint" in snapshot:
    return resolve_checkpoint(snapshot, archive, rng)
  win = rng.random() < snapshot["odds"] / 100
  if win:
    outcome = "exceptional" if rng.random() < EXCEPTIONAL[d] else "success"
  else:
    outcome = "catastrophic" if rng.random() < CATASTROPHIC[d] else "failure"
  risk = saved_rates(snapshot)[outcome]
  hit = [i for i in range(3) if rng.random() < risk]
  lock = snapshot["lock"]
  result = dict(outcome=outcome, lost=[i for i in hit if i != lock], rescued=lock if lock in hit else None,
                buffers=0, universal=0, badge=False, holo=None, crystals=0)
  if not win:
    result["crystals"] = int(outcome == "failure" and rng.random() < .15)
    return result
  extra = outcome == "exceptional"
  if rng.random() < (.15, .30, .44)[d]:
    result["buffers"] = rng.randint(*snapshot.get("buffer_range", LEGACY_BUFFER_RANGES[d]))
  result["badge"] = rng.random() < (.25, .50, .75)[d]
  if rng.random() < (.10, .20, .25)[d]:
    result["holo"] = bonus_holo(mission, snapshot["crew"], archive, rng)
  if rng.random() < (0, .035, .105)[d] * (1 + extra):
    result["universal"] = 1 + int(d == 2 and rng.random() < .25)
  rolls = sum(rng.random() < (.45, .65, .85)[d] for _ in range(1 + extra))
  result["crystals"] = rolls * rng.randint(*((1, 1), (1, 2), (2, 3))[d])
  return result


def resolve_checkpoint(snapshot, archive, rng):
  """Only new deployments enter this branch. Keep provisional reward rolls isolated."""
  decision = snapshot["checkpoint"]
  grade, provisional, lost, rescued = cp.fates(snapshot, rng)
  result = dict(outcome=grade, provisional=provisional, lost=lost, rescued=rescued, injured=[],
                buffers=0, universal=0, badge=False, holo=None, crystals=0)
  if grade == "lethal":
    result["universal"] = 1
    return result
  mission = snapshot["mission"]
  d = mission["difficulty"]
  factor = decision["reward_factors"][decision["choice"]]

  def roll(chance):
    return rng.random() < min(1, chance*factor)

  if grade == "catastrophic":
    result["injured"] = [rng.choice([i for i in range(3) if i not in lost])]
  if grade not in ("success", "exceptional"):
    result["crystals"] = int(grade == "failure" and roll(.15))
    return result
  extra = grade == "exceptional"
  if roll((.15, .30, .44)[d]):
    result["buffers"] = rng.randint(*snapshot["buffer_range"])
  result["badge"] = roll((.25, .50, .75)[d])
  if roll((.10, .20, .25)[d]):
    result["holo"] = bonus_holo(mission, snapshot["crew"], archive, rng)
  if rng.random() < (0, .035, .105)[d] * (1 + extra):
    result["universal"] = 1 + int(d == 2 and rng.random() < .25)
  rolls = sum(roll((.45, .65, .85)[d]) for _ in range(1 + extra))
  result["crystals"] = rolls * rng.randint(*((1, 1), (1, 2), (2, 3))[d])
  return result
