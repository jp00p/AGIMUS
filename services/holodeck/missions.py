"""Daily simulations, team composition, and Away Mission probabilities."""
import json
import random
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from itertools import product
from functools import lru_cache
from zoneinfo import ZoneInfo

from services.holodeck import checkpoints as cp, interactions
from services.holodeck.catalog import CARDS, POOLS, RARITIES, ROOT, WEIGHTS, family, name

PACIFIC = ZoneInfo("America/Los_Angeles")
EPOCH = date(1970, 1, 1)
DURATION = 3 * 3600
REST_HOURS = 4
INJURY_HOURS = 7
DIFFICULTIES = ("Routine (Easy)", "Priority (Medium)", "Critical (Hard)")
DISCIPLINES = ("Command", "Science", "Engineering", "Diplomacy")
OUTCOMES = {"success": "🟩 Success", "exceptional": "🏆 Exceptional Success",
            "failure": "🟥 Failure", "catastrophic": "🚨 Catastrophic Failure"}
OUTCOMES["lethal"] = "Lethal Disaster"
BASE = (55, 39, 25)
CAP = cp.CAP
EXCEPTIONAL = (.15, .20, .25)
CATASTROPHIC = (.05, .15, .20)
RISK = {"exceptional": (0, 0, 0), "success": (.015, .04, .07),
        "failure": (.11, .19, .28), "catastrophic": (.21, .34, .48)}

# Version 2 checkpoint payouts. Each row is indexed by difficulty.
UUU_CHANCES = {
  "exceptional": ((0., .44, .52), (0., .55, .65), (0., .65, .75)),
  "success": ((0., .10, .15), (0., .16, .26), (0., .195, .33)),
  "failure": ((0., .03, .04),) * 3,
  "catastrophic": ((0., 0., 0.),) * 3,
}
BUFFER_CHANCES = (.25, .64, .60)
BADGE_CHANCES = (.25, .50, .75)
RECRUIT_CHANCES = (.10, .20, .20)
V4_BUFFERS = (.25, .60, .70)
V4_RECRUITS = (.12, .20, .30)
CRYSTAL_CHANCES = (.60, .74, .915)
SECOND_CRYSTAL = (.20, .58, .90)
MIN_ITEMS = {"exceptional": 3, "success": 2, "failure": 1, "catastrophic": 1}
FLOOR_BUFFER_CHANCE = .18

# Deployments launched before v4.5.5 stored odds but no per-outcome risks or Buffer range.
LEGACY_RISK = {"exceptional": (0, 0, 0), "success": (.0075, .025, .05),
               "failure": (.05, .14, .24), "catastrophic": (.12, .28, .46)}
LEGACY_BUFFER_RANGES = ((1, 2), (1, 4), (2, 6))

MISSIONS = {int(k): v for k, v in json.loads((ROOT / "mission_stories.json").read_text(encoding="utf-8")).items()}
TRAITS = {key: set(card["traits"].split(" | ")) for key, card in CARDS.items()}
BONUS_TRAITS = set().union(*(TRAITS[k] for k in TRAITS if CARDS[k]["rarity"] != "Special"))
for story in MISSIONS.values():
  bonuses = story["bonuses"]
  if (len(bonuses) not in (2, 3) or len(set(bonuses)) != len(bonuses)
      or story["bonus"] not in bonuses or not BONUS_TRAITS.issuperset(bonuses)):
    raise ValueError(f"Invalid bonus pool: {story['title']}")
  if len(story["paths"]) != 3 or any(len(p["ends"]) != 4 or not all(p["ends"]) or not p["lethalDisaster"]
                                     for p in story["paths"]):
    raise ValueError(f"Incomplete mission story: {story['title']}")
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
  pool = mission["bonuses"]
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
  return not roster.recovery_until(key) and meets_protocols(roster, key, safe)


def meets_protocols(roster, key, safe):
  if key not in CARDS or CARDS[key]["rarity"] not in BONUS:
    return False
  if safe:
    return key not in roster.favorites and roster.count(key) >= 2
  return roster.count(key) >= 1


def matches(mission, slot, key):
  return [trait for trait in mission["roles"][slot] if trait in TRAITS[key]]


def specialty(mission, slot):
  role = mission["roles"][slot]
  return role[0] if len(role) == 4 else None


def match_count(mission, slot, key):
  """A position specialty counts as two matches."""
  hits = matches(mission, slot, key)
  return len(hits) + int(specialty(mission, slot) in hits)


def points(mission, slot, key):
  count = min(3, match_count(mission, slot, key))
  return ((0, 3, 8, 13)[count] + BONUS[CARDS[key]["rarity"]]
          + 3 * (mission["bonus"] in TRAITS[key]))


def candidates(roster, team, slot):
  blocked = {family(k) for i, k in enumerate(team.crew) if k and i != slot}
  keys = (k for k in roster.copies if eligible(roster, k, team.safe) and family(k) not in blocked)
  return sorted(keys, key=lambda k: (-points(team.mission, slot, k), -roster.count(k), name(k), k))


def collection_weight(size):
  """Taper recommendation assistance continuously as the collection grows."""
  return 1 / (1 + (size / 240) ** 2)


def recommend(roster, team, rng=random):
  """Fill free seats within three points of the original best legal total."""
  m = team.mission
  crew = list(team.crew)
  if not distinct(crew) or any(k and not eligible(roster, k, team.safe) for k in crew):
    return None
  open_slots = [i for i, key in enumerate(crew) if not key]
  if not open_slots:
    return tuple(crew)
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

  def draw():
    needed = target - 3
    slots = open_slots.copy()
    rng.shuffle(slots)
    blocked = set()
    result = crew.copy()
    while slots:
      i = slots.pop()
      viable = []
      # Only families in the remaining leaders can change the ceiling.
      relevant = {family(k) for j in slots for k in leaders[j]}
      by_family = {}
      for key in pools[i]:
        group = family(key)
        if group in blocked:
          continue
        limit = group if group in relevant else None
        if limit not in by_family:
          by_family[limit] = ceiling(slots, blocked | {group})
        rest = by_family[limit]
        if rest is not None and values[i][key] + rest >= needed:
          viable.append(key)
      result[i] = rng.choice(viable)
      blocked.add(family(result[i]))
      needed -= values[i][result[i]]
    return tuple(result)

  size = sum(CARDS[k]["rarity"] in BONUS for k in roster.copies if k in CARDS and roster.count(k))
  weight = collection_weight(size)
  draws = 1 + sum(rng.random() < weight for _ in range(3))
  if draws == 1:
    return draw()

  def preference(keys):
    # Assess both routes symmetrically. Hidden discoveries never affect Fill.
    traits = [TRAITS[k] for k in keys]
    coverage = sum(cp.coverage(m, traits, pool) for pool in cp.POOLS if pool)
    spares = sum(roster.count(keys[i]) > 1 for i in open_slots)
    return 2 ** (.75 * score(m, keys) + .5 * coverage + 2 * spares)

  options = [draw() for _ in range(draws)]
  selected = rng.choices(options, weights=[preference(keys) for keys in options])[0]
  return prefer_spares(roster, m, open_slots, selected, options)


def prefer_spares(roster, mission, open_slots, selected, options):
  """Reduce high-rarity last-copy exposure without sacrificing points or risking more last copies."""
  def exposure(keys):
    singles = [keys[i] for i in open_slots if roster.count(keys[i]) == 1]
    high = sum(CARDS[k]["rarity"] in ("Legendary", "Mythic", "Unobtanium") for k in singles)
    return high, len(singles)

  high, singles = exposure(selected)
  if not high:
    return selected
  minimum = score(mission, selected)
  best = selected
  rank = (high, -minimum)
  for keys in options:
    rare, total = exposure(keys)
    if rare >= high or total > singles:
      continue
    points = score(mission, keys)
    if points >= minimum and (rare, -points) < rank:
      best, rank = keys, (rare, -points)
  return best


def score(mission, crew):
  return sum(points(mission, i, key) for i, key in enumerate(crew) if key)


def odds(team, *, extra=0):
  d = team.mission["difficulty"]
  return cp.success_after(BASE[d], score(team.mission, team.crew) + extra, CAP[d], cp.TAIL[d])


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


def bonus_holo(mission, crew, owned, rng, *, missing_weight=3):
  group = {family(k) for k in crew}
  recruits = RECRUITS[mission["discipline"]]
  pools = [[k for k in recruits[rank] if family(k) not in group] for rank in RARITIES[1:]]
  pool = rng.choices(pools, weights=[w if keys else 0 for keys, w in zip(pools, WEIGHTS)])[0]
  return rng.choices(pool, weights=[1 if k in owned else missing_weight for k in pool])[0]


def resolve(snapshot, owned, rng=random):
  """Use current holdings for version 2 and the lifetime archive for earlier deployments."""
  mission = snapshot["mission"]
  d = mission["difficulty"]
  if "checkpoint" in snapshot:
    return resolve_checkpoint(snapshot, owned, rng)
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
    result["holo"] = bonus_holo(mission, snapshot["crew"], owned, rng)
  if rng.random() < (0, .035, .105)[d] * (1 + extra):
    result["universal"] = 1 + int(d == 2 and rng.random() < .25)
  rolls = sum(rng.random() < (.45, .65, .85)[d] for _ in range(1 + extra))
  result["crystals"] = rolls * rng.randint(*((1, 1), (1, 2), (2, 3))[d])
  return result


def test_fates(snapshot, rng, overrides):
  """Condition the stored distribution on the requested test outcomes."""
  decision = snapshot["checkpoint"]
  cells = cp.groups(snapshot)
  weights = cp.margins(cells, decision["success"]/100, decision["casualty"]/100)
  options, odds = [], []
  for mass, cell in zip(weights, cells):
    total = sum(w for w, _ in cell)
    for w, event in cell:
      grade, _, lost, _ = event
      if len(lost) != overrides.get("deaths", len(lost)):
        continue
      if overrides.get("injury") and grade in ("exceptional", "lethal"):
        continue
      if overrides.get("injury") is False and grade == "catastrophic":
        continue
      if overrides.get("recruitment") and grade not in ("success", "exceptional"):
        continue
      options.append(event)
      odds.append(mass * w / total)
  return rng.choices(options, weights=odds)[0]


def resolve_checkpoint(snapshot, owned, rng, overrides=None):
  """Determine the final outcome before rolling any rewards."""
  decision = snapshot["checkpoint"]
  interactions.apply(decision)
  grade, provisional, lost, rescued = test_fates(snapshot, rng, overrides) if overrides else cp.fates(snapshot, rng)
  result = dict(outcome=grade, provisional=provisional, lost=lost, rescued=rescued, injured=[],
                buffers=0, universal=0, badge=False, holo=None, crystals=0)
  if grade == "lethal":
    if snapshot["mission"]["difficulty"] != 0 and (decision["version"] < 4 or rng.random() < .33):
      result["universal"] = 1
    else:
      result["buffers"] = rng.randint(2, 3)
    return result
  if decision["version"] >= 3:
    injury = random.Random(decision["seed"] + "/injury")
    rates = {"success": (.045, .064, .075), "failure": (.12, .14, .17)}
    chance = rates.get(grade, (0, 0, 0))[snapshot["mission"]["difficulty"]]
    chance *= .65 * (.70, 1, 1.30)[decision["choice"]]
    injured = grade == "catastrophic" or injury.random() < chance
    if (overrides or {}).get("injury", injured):
      result["injured"] = [injury.choice([i for i in range(3) if i not in lost])]
  elif grade == "catastrophic":
    result["injured"] = [rng.choice([i for i in range(3) if i not in lost])]
  if decision["version"] >= 2:
    checkpoint_rewards(snapshot, result, owned, rng)
    if overrides and "recruitment" in overrides:
      if not overrides["recruitment"]:
        result["holo"] = None
      elif not result["holo"]:
        result["holo"] = bonus_holo(snapshot["mission"], snapshot["crew"], owned, rng, missing_weight=4)
    return result

  # Preserve the original reward order for in-flight version 1 deployments.
  mission = snapshot["mission"]
  d = mission["difficulty"]
  factor = decision["reward_factors"][decision["choice"]]

  def roll(chance):
    return rng.random() < min(1, chance*factor)

  if grade not in ("success", "exceptional"):
    result["crystals"] = int(grade == "failure" and roll(.15))
    return result
  extra = grade == "exceptional"
  if roll((.15, .30, .44)[d]):
    result["buffers"] = rng.randint(*snapshot["buffer_range"])
  result["badge"] = roll((.25, .50, .75)[d])
  if roll((.10, .20, .25)[d]):
    result["holo"] = bonus_holo(mission, snapshot["crew"], owned, rng)
  if rng.random() < (0, .035, .105)[d] * (1 + extra):
    result["universal"] = 1 + int(d == 2 and rng.random() < .25)
  rolls = sum(roll((.45, .65, .85)[d]) for _ in range(1 + extra))
  result["crystals"] = rolls * rng.randint(*((1, 1), (1, 2), (2, 3))[d])
  return result


def payout_quantity(count):
  """Round the 20% increase up once per reward category."""
  return (6 * count + 4) // 5


def checkpoint_rewards(snapshot, result, owned, rng):
  """Roll versioned loot. Settlement checks the minimum after attempting the badge grant."""
  mission = snapshot["mission"]
  d = mission["difficulty"]
  decision = snapshot["checkpoint"]
  route = decision["choice"]
  grade = result["outcome"]
  chance = UUU_CHANCES[grade][route][d]
  if decision["version"] >= 7 and d == 2 and grade == "success" and route == 1:
    chance = .29
  result["universal"] = int(d != 0 and rng.random() < chance)
  if grade not in ("success", "exceptional"):
    return result

  factor = decision["reward_factors"][route]
  extra = grade == "exceptional"
  if decision["version"] >= 7:
    # Direct probabilities include the material boost. Recruitment rolls once per win.
    buffers = (.55, .66, .745)[d]
    badges = (.44, .60, .90)[d]
    recruitment = (.06, .20, .38)[d]
    crystals = (.85, .855, 1.098)[d]
    second = (.50, .696, 1.)[d]
  else:
    current = decision["version"] >= 4
    boost = 1.2 if decision["version"] >= 5 else 1.0
    buffers = (V4_BUFFERS if current else BUFFER_CHANCES)[d] * boost
    badges = BADGE_CHANCES[d] * boost
    recruitment = (V4_RECRUITS if current else RECRUIT_CHANCES)[d]
    crystals = CRYSTAL_CHANCES[d] * boost
    second = SECOND_CRYSTAL[d] * boost

  def roll(chance):
    return rng.random() < min(1, chance * factor)

  critical = decision["version"] >= 7 and d == 2
  if roll(buffers):
    result["buffers"] = 2 if critical else 1
  result["badge"] = roll(badges)
  recruitment += .05 if extra else 0
  if rng.random() < min(1, recruitment * factor):
    result["holo"] = bonus_holo(mission, snapshot["crew"], owned, rng, missing_weight=4)
  for _ in range(1 + extra):
    if roll(crystals):
      result["crystals"] += 1 + int(rng.random() < min(1., second))
      if critical and rng.random() < .40:
        result["crystals"] += 1
  return result


def supplemental_recruit(snapshot, result, roster, rng):
  """Offer a Common duplicate only after an unsuccessful winning recruitment roll."""
  if result["outcome"] not in ("success", "exceptional") or result["holo"]:
    return
  decision = snapshot["checkpoint"]
  size = sum(k in CARDS and CARDS[k]["rarity"] in BONUS and roster.count(k) > 0 for k in roster.copies)
  current = decision["version"] >= 4
  weight = 1 / (1 + (size / 180) ** 2) if current else 1 / (1 + (size / 350) ** 3)
  if rng.random() >= .20 * weight * decision["reward_factors"][decision["choice"]]:
    return
  blocked = {family(k) for k in snapshot["crew"]}
  pool = RECRUITS[snapshot["mission"]["discipline"]]["Common"]
  candidates = [k for k in pool if roster.count(k) == 1 and family(k) not in blocked
                and k not in roster.favorites and roster.flags.get(k) != "locked"]
  if current and not candidates:
    # Small rosters can lack any Common from the day's discipline.
    candidates = [k for k in roster.copies if k in CARDS and CARDS[k]["rarity"] == "Common"
                  and roster.count(k) == 1 and family(k) not in blocked
                  and k not in roster.favorites and roster.flags.get(k) != "locked"]
  if candidates:
    result["holo"] = rng.choice(candidates)


def top_up(result, rng):
  """Count individual grants after badge selection, before crediting Buffers and Crystals."""
  if result["outcome"] == "lethal":
    return
  granted = (result["universal"] + result["buffers"] + result["crystals"]
             + int(bool(result["badge"])) + int(bool(result["holo"])))
  for _ in range(MIN_ITEMS[result["outcome"]] - granted):
    key = "buffers" if rng.random() < FLOOR_BUFFER_CHANCE else "crystals"
    result[key] += 1
