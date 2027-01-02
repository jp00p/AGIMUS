"""Daily simulations, team composition, and Away Mission probabilities."""
import json
import random
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from itertools import product
from functools import lru_cache
from zoneinfo import ZoneInfo

from services.holodeck import checkpoints as cp, crew_effects as effects, interactions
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
BASE = (50, 39, 25)
CAP = cp.CAP
EXCEPTIONAL = (.15, .20, .25)
CATASTROPHIC = (.05, .15, .20)
RISK = {"exceptional": (0, 0, 0), "success": (.015, .04, .07),
        "failure": (.11, .19, .28), "catastrophic": (.21, .34, .48)}

# Checkpoint UUU probabilities by route and difficulty.
UUU_CHANCES = {
  "exceptional": ((0., .44, .52), (0., .55, .65), (0., .65, .75)),
  "success": ((0., .10, .15), (0., .16, .29), (0., .195, .33)),
  "failure": ((0., .03, .04),) * 3,
  "catastrophic": ((0., 0., 0.),) * 3,
}
MIN_ITEMS = {"exceptional": 3, "success": 2, "failure": 1, "catastrophic": 1}
FLOOR_BUFFER_CHANCE = .18

# Pre-v4.5.5 reports lack the original per-outcome risks.
LEGACY_RISK = {"exceptional": (0, 0, 0), "success": (.0075, .025, .05),
               "failure": (.05, .14, .24), "catastrophic": (.12, .28, .46)}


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
  fills: int = 0
  manual_before_fill: int | None = None
  suggested: tuple = ("", "", "")
  edited_slots: frozenset = frozenset()
  safety_changes: int = 0
  clears: int = 0
  prefer_duplicates: bool = False
  duplicate_fills: int = 0
  strategy: str = "Balanced"
  fill_history: tuple = ()

  def filled(self, crew):
    """Record only successful Fill actions, leaving preselected seats untouched."""
    suggested = tuple(previous if key else new for previous, key, new in zip(self.suggested, self.crew, crew))
    manual = self.manual_before_fill if self.fills else sum(bool(k) for k in self.crew)
    return replace(self, crew=crew, fill_history=(*self.fill_history[-9:], self.strategy),
                   fills=self.fills + 1, manual_before_fill=manual, suggested=suggested,
                   duplicate_fills=self.duplicate_fills + int(self.prefer_duplicates and not self.safe))

  def selection_summary(self):
    """Keep counts on the launched draft without retaining discarded crew identities."""
    return dict(strategy=self.strategy, recent_strategies=self.fill_history,
                prefer_duplicates=self.prefer_duplicates, duplicate_fills=self.duplicate_fills,
                fills=self.fills, manual_before_fill=self.manual_before_fill,
                suggested_slots=sum(bool(k) for k in self.suggested),
                edited_slots=len(self.edited_slots), clears=self.clears, safety_changes=self.safety_changes,
                changed_slots=sum(bool(k) and k != final for k, final in zip(self.suggested, self.crew)))

  @property
  def mission(self):
    return assignment(self.day, self.assignment)

  def assign(self, slot, key):
    crew = list(self.crew)
    crew[slot] = key
    if not distinct(crew):
      raise ValueError("Select three different characters.")
    edited = self.edited_slots
    if self.suggested[slot] and self.crew[slot] == self.suggested[slot] and key != self.crew[slot]:
      edited = edited | {slot}
    return replace(self, crew=tuple(crew), edited_slots=edited, lock=None if slot == self.lock else self.lock)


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


# Score, spare-copy and trait-affinity weights for near-best lineups.
STRATEGIES = {
  "Preservation": (.5, 4, 6, "emergency_preparedness emergency_transport covering_positions survival_instinct "
                           "sense_of_danger last_line_of_defense safer_approach emergency_treatment "
                           "protective_measures extra_cover last_resort"),
  "Mission Success": (2, .25, 3, "improvisation contingency_plan rally_the_team second_look breakthrough "
                                  "clear_instructions early_warning against_the_odds calculated_risk promising_results"),
  "Recruitment": (.55, .5, 8, "first_contact personal_connection cultural_exchange room_for_one_more "
                               "familiar_faces personnel_priority open_invitation unexpected_opportunity"),
  "Wildcard": (.25, .25, 8, "lucky_break a_different_perspective last_resort against_the_odds second_look "
                             "last_line_of_defense room_for_one_more careful_inventory survival_instinct unexpected_opportunity"),
}


@lru_cache(maxsize=None)
def affinity(key, strategy):
  pool = {k for k, entry in effects.CATALOG.items()
          if entry["kind"] == "Ability" and not TRAITS[key].isdisjoint(entry["traits"])}
  return len(pool.intersection(STRATEGIES[strategy][3].split())) / max(1, len(pool))


def recommend(roster, team, rng=random):
  """Draw a Balanced lineup before considering a lower-exposure alternative."""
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

  def preference(keys):
    # Assess both routes symmetrically. Hidden discoveries never affect Fill.
    traits = [TRAITS[k] for k in keys]
    coverage = sum(cp.coverage(m, traits, pool) for pool in cp.POOLS if pool)
    spares = sum(roster.count(keys[i]) > 1 for i in open_slots)
    return 2 ** (.75 * score(m, keys) + .5 * coverage + 2 * spares)

  options = [draw() for _ in range(draws)]
  balanced = options[0]
  if draws > 1:
    selected = rng.choices(options, weights=[preference(keys) for keys in options])[0]
    balanced = prefer_spares(roster, m, open_slots, selected, options)
  def exposure(keys):
    singles = [keys[i] for i in open_slots if roster.count(keys[i]) == 1]
    return len(singles), sum(CARDS[k]["rarity"] in ("Legendary", "Mythic", "Unobtanium") for k in singles)

  if team.strategy in STRATEGIES:
    skill, spare, fit, _ = STRATEGIES[team.strategy]
    limit = exposure(balanced)
    candidates_by_fit = dict.fromkeys([balanced] + [draw() for _ in range(16)])
    options = [keys for keys in candidates_by_fit if all(a <= b for a, b in zip(exposure(keys), limit))]

    def rating(keys):
      return (skill * score(m, keys) - spare * exposure(keys)[0]
              + fit * sum(affinity(keys[i], team.strategy) for i in open_slots))

    balanced = rng.choices(options, weights=[2 ** rating(keys) for keys in options])[0]
  if team.safe or not team.prefer_duplicates:
    return balanced

  def rank(i, key):
    single = roster.count(key) == 1
    rare = single and CARDS[key]["rarity"] in ("Legendary", "Mythic", "Unobtanium")
    fit = affinity(key, team.strategy) if team.strategy in STRATEGIES else 0
    return values[i][key] - 4 * single, -int(single), -int(rare), fit

  def quality(keys):
    return tuple(map(sum, zip(*(rank(i, k) for i, k in zip(open_slots, keys)))))

  alternatives = []
  for i in open_slots:
    best = {}
    for k in sorted(pools[i], key=lambda k: rank(i, k), reverse=True):
      best.setdefault(family(k), k)
      if len(best) == len(open_slots):
        break
    alternatives.append(best.values())
  chosen = max((keys for keys in product(*alternatives) if distinct(keys)), key=quality)
  _, singles, rare, _ = quality(chosen)
  _, previous, valuable, _ = quality([balanced[i] for i in open_slots])
  if singles < previous or rare < valuable or (singles, rare) == (previous, valuable):
    return balanced
  for i, key in zip(open_slots, chosen):
    crew[i] = key
  return tuple(crew)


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
  base = deployment_loss_probability(team.mission, team.crew, team.lock, odds(team))
  if any(team.crew) and team.lock is None and team.mission["difficulty"] < 2:
    return base + .03
  return base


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


def bonus_holo(mission, crew, owned, rng, *, missing_weight=3, fx=None):
  group = {family(k) for k in crew}
  recruits = RECRUITS[mission["discipline"]]
  pools = [[k for k in recruits[rank] if family(k) not in group] for rank in RARITIES[1:]]
  pool = rng.choices(pools, weights=[w if keys else 0 for keys, w in zip(pools, WEIGHTS)])[0]
  weights = (effects.identity_weights(fx, pool, owned, family) if fx
             else [1 if k in owned else missing_weight for k in pool])
  return rng.choices(pool, weights=weights)[0]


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


def resolve(snapshot, owned, rng=random, overrides=None):
  """Determine the final outcome before rolling any rewards."""
  decision = snapshot["checkpoint"]
  fx = effects.Effects(snapshot) if cp.has_effects(snapshot) else None
  if fx:
    grade, provisional, lost, rescued = effects.fates(snapshot, fx, rng, overrides)
  else:
    interactions.apply(decision)
    grade, provisional, lost, rescued = test_fates(snapshot, rng, overrides) if overrides else cp.fates(snapshot, rng)
  result = dict(outcome=grade, provisional=provisional, lost=lost, rescued=rescued, injured=[],
                buffers=0, universal=0, badge=False, holo=None, crystals=0)
  if fx:
    fx.save(result)
    if rescued is not None:
      result["rescue_effect"] = fx.rescue
  if grade == "lethal":
    if snapshot["mission"]["difficulty"] != 0 and rng.random() < .33:
      result["universal"] = 1
    else:
      result["buffers"] = rng.randint(2, 3)
    return result
  injury = random.Random(decision["seed"] + "/injury")
  rates = {"success": (.045, .064, .075), "failure": (.12, .14, .17)}
  chance = rates.get(grade, (0, 0, 0))[snapshot["mission"]["difficulty"]]
  chance *= .65 * (.70, 1, 1.30)[decision["choice"]]
  if fx and grade in rates:
    chance += .03 * (fx.factor("delayed_treatment") - fx.factor("preventive_medicine"))
    fx.mark("delayed_treatment", "preventive_medicine")
  injured = grade == "catastrophic" or injury.random() < chance
  if fx and "emergency_treatment" in fx.used:
    result["injured"] = [rescued]
  elif (overrides or {}).get("injury", injured):
    result["injured"] = [injury.choice([i for i in range(3) if i not in lost])]
  if fx:
    if (not overrides and grade == "success" and not lost and not result["injured"]
        and fx.roll("promising_results", .045)):
      result["outcome"] = "exceptional"
      fx.mark("promising_results")
    effects.recovery(snapshot, result, fx, rng, REST_HOURS, INJURY_HOURS)
  checkpoint_rewards(snapshot, result, owned, rng, fx)
  if fx:
    fx.save(result)
  if overrides and "recruitment" in overrides:
    if not overrides["recruitment"]:
      result["holo"] = None
    elif not result["holo"]:
      result["holo"] = bonus_holo(snapshot["mission"], snapshot["crew"], owned, rng, missing_weight=4)
  return result


def payout_quantity(count):
  """Round the 20% increase up once per reward category."""
  return (6 * count + 4) // 5


def checkpoint_rewards(snapshot, result, owned, rng, fx=None):
  """Roll checkpoint rewards. Settlement checks the minimum after attempting the badge grant."""
  mission = snapshot["mission"]
  d = mission["difficulty"]
  decision = snapshot["checkpoint"]
  route = decision["choice"]
  grade = result["outcome"]
  chance = UUU_CHANCES[grade][route][d]
  result["universal"] = int(d != 0 and rng.random() < chance)
  if grade not in ("success", "exceptional"):
    rescue = {"failure": ("room_for_one_more", .018), "catastrophic": ("unexpected_opportunity", .012)}
    if fx and grade in rescue and fx.roll(*rescue[grade]):
      blocked = {family(k) for k in snapshot["crew"]}
      pool = [k for k in RECRUITS[mission["discipline"]]["Common"] if family(k) not in blocked]
      if pool:
        result["holo"] = rng.choice(pool)
        fx.mark(rescue[grade][0])
    return result

  factor = decision["reward_factors"][route]
  extra = grade == "exceptional"
  # Direct probabilities include the material boost. Recruitment rolls once per win.
  buffers = (.55, .66, .745)[d]
  badges = (.44, .60, .90)[d]
  recruitment = (.06, .20, .38)[d]
  crystals = (.85, .855, 1.098)[d]
  second = (.50, .696, 1.)[d]

  def mod(key, branch=None):
    if not fx or not fx.factor(key, branch):
      return 0
    fx.mark(key)
    return fx.factor(key, branch)

  material = factor + .04*mod("orderly_withdrawal") - .06*mod("cargo_limitations")
  personnel = fx.recruitment_factor() if fx else factor
  if fx:
    fx.mark("open_invitation", "early_departure")
    if fx.tradeoffs:
      material -= .02*(mod("protective_measures") + mod("calculated_risk"))
  critical = d == 2
  tradeoff = mod("cargo_priority") - mod("personnel_priority")
  if rng.random() < effects.clip(buffers*material + .035*(tradeoff - mod("excessive_overhead"))):
    result["buffers"] = 2 if critical else 1
  badge_mod = mod("favorable_terms") - mod("disputed_claim") - mod("mistaken_identity", "materials")
  result["badge"] = rng.random() < effects.clip(badges*material + .03*badge_mod)
  recruitment += .05 if extra else 0
  recruit_mod = (mod("first_contact") - mod("translation_delay") - tradeoff - mod("mistaken_identity", "recruit")
                 - mod("restricted_passage" if extra else "protocol_dispute"))
  if result["buffers"]:
    recruit_mod -= mod("conflicting_priorities")
  if rng.random() < effects.clip(recruitment*personnel + .025*recruit_mod):
    result["holo"] = bonus_holo(mission, snapshot["crew"], owned, rng, missing_weight=4, fx=fx)
  for attempt in range(1 + extra):
    penalty = mod("collateral_damage", "materials") + (mod("limited_capacity") if attempt else 0)
    if grade == "success":
      penalty += mod("sample_decay")
    if rng.random() < effects.clip(crystals*material - .05*penalty):
      result["crystals"] += 1 + int(rng.random() < effects.clip(second - .075*mod("unstable_sample")))
      if critical and rng.random() < .40:
        result["crystals"] += 1
  return result


def supplemental_recruit(snapshot, result, roster, rng):
  """Offer a Common duplicate only after an unsuccessful winning recruitment roll."""
  if result["outcome"] not in ("success", "exceptional") or result["holo"]:
    return
  decision = snapshot["checkpoint"]
  size = sum(k in CARDS and CARDS[k]["rarity"] in BONUS and roster.count(k) > 0 for k in roster.copies)
  weight = 1 / (1 + (size / 180) ** 2)
  factor = decision["reward_factors"][decision["choice"]]
  penalty = 0
  if cp.has_effects(snapshot):
    fx = effects.Effects(snapshot)
    factor = fx.recruitment_factor()
    penalty = .025*fx.factor("missed_introduction")
    fx.used.update(result["applied"])
    fx.mark("missed_introduction")
    if result["outcome"] == "exceptional":
      penalty += .025*fx.factor("unwelcome_attention")
      fx.mark("unwelcome_attention")
    fx.save(result)
  if rng.random() >= .20 * weight * factor - penalty:
    return
  blocked = {family(k) for k in snapshot["crew"]}
  pool = RECRUITS[snapshot["mission"]["discipline"]]["Common"]
  candidates = [k for k in pool if roster.count(k) == 1 and family(k) not in blocked
                and k not in roster.favorites and roster.flags.get(k) != "locked"]
  if not candidates:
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
