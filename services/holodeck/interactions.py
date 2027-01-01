"""Hidden preflight encounters. Only the saved deployment participates in resolution."""
import json
import random
from collections import Counter, defaultdict
from itertools import permutations

from .catalog import CARDS, ROOT, family
from .checkpoints import CAP, TAIL, success_after, tenth
from .mission_reports import story_text

# One roll per eligible team, irrespective of the number of matching pairs.
CHANCE = .33
POINTS = (8, 9, 12)
MAX_WEIGHT_RATIO = 6
PAIRS = json.loads((ROOT / "trait_interactions.json").read_text(encoding="utf-8"))


def eligible_cast(pair, trait, symbol):
  """Only narrow this scene's casting. The original traits still count for mission scoring."""
  rule = pair.get("cast", {}).get(trait, {})
  if "allow" in rule:
    return symbol in rule["allow"]
  return symbol not in rule.get("exclude", ())


def cast_counts():
  """Count legal two-variant casts per scene, excluding same-character combinations."""
  variants = defaultdict(list)
  for key, card in CARDS.items():
    if card["rarity"] != "Special":
      for trait in card["traits"].split(" | "):
        variants[trait].append(key)

  counts = {}
  for pair in PAIRS:
    left, right = (
      Counter(family(k) for k in variants[trait] if eligible_cast(pair, trait, k))
      for trait in pair["traits"]
    )
    shared = sum(n * right[group] for group, n in left.items())
    counts[tuple(pair["traits"])] = left.total() * right.total() - shared
  return counts


CAST_COUNTS = cast_counts()


def choose_scene(choices, rng):
  """Favor rarer casts while keeping common scenes in the rotation."""
  if len(choices) == 1:
    return choices[0]
  counts = [CAST_COUNTS[tuple(pair["traits"])] for pair, _ in choices]
  rarest = min(counts)
  weights = [max(rarest / count, 1 / MAX_WEIGHT_RATIO) for count in counts]
  return rng.choices(choices, weights=weights, k=1)[0]


def matches(mission, traits, crew=None):
  """Group valid seat assignments by pairing so duplicate matches get no extra weight."""
  secondary = [set(row) - set(role) - {mission["bonus"]} for row, role in zip(traits, mission["roles"])]
  for pair in PAIRS:
    left, right = pair["traits"]
    seats = [(i, j) for i, j in permutations(range(3), 2) if left in secondary[i] and right in secondary[j]]
    if seats and crew is not None:
      seats = [
        (i, j) for i, j in seats
        if eligible_cast(pair, left, crew[i]) and eligible_cast(pair, right, crew[j])
      ]
    if seats:
      yield pair, seats


def prepare(deployment, boosted_odds, *, force=False):
  """Freeze the cast, text and score conversion before a deployment is saved."""
  cp = deployment["checkpoint"]
  delta = tenth(boosted_odds - deployment["odds"])
  rng = random.Random(cp["seed"] + "/interaction")
  if rng.random() >= CHANCE and not force:
    return
  choices = list(matches(deployment["mission"], cp["traits"], deployment["crew"]))
  if not choices:
    return
  pair, seats = choose_scene(choices, rng)
  i, j = rng.choice(seats)
  names = [deployment["names"][i], deployment["names"][j]]
  d = deployment["mission"]["difficulty"]
  cp["interaction"] = dict(cap=CAP[d], tail=TAIL[d], traits=pair["traits"], seats=[i, j], points=POINTS[d], gain=delta,
                           text=story_text(pair["scenes"][0], names))


def apply(decision):
  """Keep the locked choice for comparison and never award the same bonus twice."""
  event = decision.get("interaction")
  if not event or "before_interaction" in decision:
    return
  before = decision["success"]
  if "tail" in event:
    # Apply the saved gain before the Risky penalty. Safe consumes part of the same headroom.
    after = (success_after(before, event["points"], event["cap"], event["tail"])
             if decision["choice"] == 0 else min(event["cap"] - .1, tenth(before + event["gain"])))
  else:
    after = min(96., tenth(before + event["gain"]))
  decision.update(before_interaction=before, success=after)
