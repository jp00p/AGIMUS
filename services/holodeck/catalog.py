"""Shared, read-only catalog and roll probabilities."""
import csv
import random
from collections import defaultdict
from pathlib import Path

ROOT = Path("data/holodeck")
CAPTAIN = "desoto_captain_crew"
RARITIES = ("Special", "Common", "Uncommon", "Rare", "Legendary", "Mythic", "Unobtanium")
EMOJI = dict(zip(RARITIES, ("✨", "⚪", "🟢", "🟣", "🔥", "💎", "💥")))


def rarity_label(rank):
  return f"{EMOJI[rank]} {rank}"


# Weights in basis points. Programs without Unobtanium retain the original Common odds.
WEIGHTS = (4575, 2800, 1600, 800, 200, 25)
BASE_WEIGHTS = (WEIGHTS[0] + WEIGHTS[-1], *WEIGHTS[1:-1])
PROGRAMS = {
  "all": ("To Boldly Go", "Space. The final frontier. Seek out new life and explore strange new forms.", "All ordinary Holos across all Programs."),
  "table": ("The Captain's Table", "It's a big chair. Somebody has to sit in it.", "Command officers, captains, first officers, and fleet leaders."),
  "ops": ("Warp Corps", "Two hours of work, six hours of buffer time. That's how you get a reputation as a miracle worker.", "Engineering, operations, flight control, and communications."),
  "science": ("Tricorders Out", "Fascinating. Now hold still while I run that scan again.", "Scientists, physicians, nurses, counselors, and researchers."),
  "alert": ("Red Alert", "Shields up. Weapons ready. Bangers incoming!", "Security, adversaries, espionage, and survival under fire."),
  "hours": ("After Hours", "Kick back and relax. Dusk, pool-side on Risa with a handy Horga'hn? Or maybe decked out in period-appropriate attire at the Alamo?", "Shore leave, disguises, sports, and period costumes."),
  "promenade": ("Meanwhile...", "The galaxy is full of adventure, even if sometimes you're stuck in the B Story.", "Local figures, traders, artists, diplomats, and community life."),
  "strange": ("Strange Energies", "Picking up something unusual on the sens-oars... Curious. Intriguing. Deadly?", "Anomalies, transformations, transporter accidents, and cosmic beings."),
  "fully": ("Fully Functional", "Batteries included. Sentience achieved. Safeguards disabled. What could possibly go wrong?", "Androids, holograms, sentient computers, and synthetic life."),
  "glass": ("Through the Looking Glass", "Somewhere in the infinite possibilities of the multiverse, everyone has a goatee and absolutely nobody can be trusted.", "Mirror Universe, alternate timelines, and parallel lives."),
}
BRIDGE = ("Captain", "First Officer", "Chief Engineer", "Chief Medical Officer", "Chief of Security",
          "Science Officer", "Helm", "Operations", "Communications")
CLUB = tuple(f"Position {i}" for i in range(1, 7))
TEAMS = {"bridge": BRIDGE, "club": CLUB}
TITLES = {"bridge": "Bridge Crew", "club": "Dustbuster Club"}
LINEUP_LIMIT = 25


def lineup_id(kind, number):
  """The original profile keys represent lineup 01."""
  return kind if number == 1 else f"{kind}:{number:02d}"


def lineup_kind(team):
  return team.partition(":")[0]


def lineup_title(team, custom=""):
  kind, _, number = team.partition(":")
  title = f"{TITLES[kind]} {number or '01'}"
  return f"{title} - {custom.strip()}" if custom.strip() else title


# Persisted family keys must survive display name changes.
FAMILY_KEYS = {"Species 42069": "Species 8472", "Bokai": "Buck"}
CARDS = {}
FAMILIES = defaultdict(list)
POOLS = {p: {r: [] for r in RARITIES[1:]} for p in PROGRAMS}

with (ROOT / "catalog.csv").open(encoding="utf-8-sig", newline="") as stream:
  for row in csv.DictReader(stream):
    key = row["symbol"]
    if key in CARDS or (key == CAPTAIN) != (row["rarity"] == "Special"):
      raise ValueError(f"Invalid catalog entry {key}")
    CARDS[key] = row
    FAMILIES[FAMILY_KEYS.get(row["character"], row["character"])].append(key)
    if key != CAPTAIN:
      for program in {"all", row["primary"], row["secondary"]} - {""}:
        POOLS[program][row["rarity"]].append(key)

if CAPTAIN not in CARDS or not all(pool for tiers in POOLS.values() for rank, pool in tiers.items() if rank != "Unobtanium"):
  raise ValueError("Holodeck catalog incomplete")


PROGRAM_PRICES = {
  "all": 1,
  "table": 2, "ops": 2, "science": 2,
  "alert": 2, "hours": 2, "promenade": 2,
  "fully": 3, "glass": 3, "strange": 2,
}


def program_price(program):
  return PROGRAM_PRICES[program]


def roll(program, discovered):
  # Reserve 25 basis points from Common only in Programs with eligible variants.
  if POOLS[program]["Unobtanium"]:
    rank = random.choices(RARITIES[1:], weights=WEIGHTS)[0]
  else:
    rank = random.choices(RARITIES[1:-1], weights=BASE_WEIGHTS)[0]
  pool = POOLS[program][rank]
  return random.choices(pool, weights=[1 if k in discovered else 3 for k in pool])[0]

def family(key):
  group = CARDS[key]["character"]
  return FAMILY_KEYS.get(group, group)

def name(key):
  return CARDS[key]["name"]

def memberships(key):
  return [p for p in (CARDS[key]["primary"], CARDS[key]["secondary"]) if p]
