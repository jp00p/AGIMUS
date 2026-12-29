"""Owner-serialized inventory, appearance settings and immutable acquisition history."""
import json
from dataclasses import InitVar, dataclass, field

from queries import pattern_buffers
from services.holodeck import achievements
from queries.echelon_xp import xp_transaction
from queries.trade_transactions import lock_trade_users, TradeConflict
from services.holodeck.catalog import CAPTAIN, CARDS, PROGRAMS, TEAMS, FAMILIES, family, name, program_price, roll
from services.holodeck.search import relevance
from utils.database import AgimusDB

def require(condition, message):
  if not condition:
    raise TradeConflict(message)

@dataclass
class Roster:
  owner: str
  last: int = 0
  copies: dict = field(default_factory=dict)
  archive: set = field(default_factory=set)
  prime: dict = field(default_factory=dict)
  teams: dict = field(default_factory=lambda: {"club": {}, "bridge": {}})
  titles: dict = field(default_factory=dict)
  favorites: dict = field(default_factory=dict)
  wishes: dict = field(default_factory=dict)
  flags: dict = field(default_factory=dict)
  auto_lock: InitVar[bool] = True
  new_trade: str = "spares"
  character_defaults: dict = field(default_factory=dict)
  wishlist_trade: str = "spares"
  enhancements: dict = field(default_factory=dict)
  universal_enhancements: int = 0
  achievement_dms: bool = True
  mission_dms: bool = False
  trade_dms: bool = True
  deployment: dict = field(default_factory=dict, init=False)

  def __post_init__(self, auto_lock):
    # Legacy profiles stored only the Auto-Lock toggle. Preserve opt-outs.
    if not auto_lock:
      self.wishlist_trade = "defaults"

  def character_targets(self, group):
    return {k: self.flags.get(k, "spares") for k in FAMILIES.get(group, ())
            if k != CAPTAIN and self.count(k)}

  def bulk_targets(self, include_locked=False):
    return {k:self.flags.get(k,"spares") for k in self.copies
            if k != CAPTAIN and self.count(k) and (include_locked or self.flags.get(k) != "locked")}

  def count(self, key):
    return len(self.copies.get(key, ()))

  def lineup(self, team):
    return [self.teams[team].get(slot, {}).get("pin") or
            self.prime.get(self.teams[team].get(slot, {}).get("family")) for slot in TEAMS[team]]

  def assigned_slot(self, team, key):
    return next((slot for slot, current in zip(TEAMS[team], self.lineup(team)) if current == key), None)

  def prime_conflict(self, key):
    group = family(key)
    return self.prime.get(group) != key and any(
      self.assigned_slot(team, key) and any(
        seat["family"] == group and not seat["pin"] for seat in cast.values()
      ) for team, cast in self.teams.items()
    )

  def clear_overlapping_followers(self):
    # A replacement Prime after a trade may already occupy a pinned position.
    for cast in self.teams.values():
      pinned = {seat["pin"] for seat in cast.values() if seat["pin"]}
      for slot, seat in list(cast.items()):
        if not seat["pin"] and self.prime.get(seat["family"]) in pinned:
          del cast[slot]

  def wants(self, key):
    group = family(key)
    return (key in self.wishes or ("any:" + group in self.wishes and group not in self.prime)
            or ("missing:" + group in self.wishes and key not in self.copies))

  def remove_copy(self, key, instance):
    group = family(key)
    self.copies[key].remove(instance)
    if not self.copies[key]:
      del self.copies[key]
      self.flags.pop(key, None)
      if self.prime.get(group) == key:
        del self.prime[group]
        replacement = next((v for v in FAMILIES[group] if self.count(v)), None)
        if replacement:
          self.prime[group] = replacement
      for cast in self.teams.values():
        for slot, seat in list(cast.items()):
          if seat["pin"] == key or (seat["family"] == group and group not in self.prime):
            del cast[slot]
      self.clear_overlapping_followers()

  def spendable(self, key):
    """Reserve the exact deployed instance and, under Safety Protocols, one at home."""
    copies = self.copies.get(key, ())
    if key not in self.deployment.get("crew", ()):
      return copies
    reserved = self.deployment["instances"][self.deployment["crew"].index(key)]
    home = [i for i in copies if i != reserved]
    return home[1:] if key in self.deployment["protected"] else home

  def duplicates(self, key):
    return min(len(self.spendable(key)), max(0, self.count(key) - 1))

  def available(self, key):
    limit = requestable(key, self.count(key), self.flags.get(key))
    if key in self.deployment.get("crew", ()):
      limit = min(limit, max(0, self.count(key) - 1 - int(key in self.deployment["protected"])))
    return limit

  async def save(self, db):
    fields = ("prime", "teams", "titles", "favorites", "wishes", "flags", "wishlist_trade", "new_trade",
              "character_defaults", "enhancements", "universal_enhancements", "mission_dms", "trade_dms")
    prefs = {k: getattr(self, k) for k in fields}
    await db.execute("""
      INSERT INTO holo_profiles(owner_id, preferences) VALUES (%s,%s)
      ON DUPLICATE KEY UPDATE preferences=%s
    """, (self.owner, json.dumps(prefs), json.dumps(prefs)))

  async def log(self, db, kind, details, receipt=None):
    await db.execute("INSERT INTO holo_events(owner_id,event_type,details,receipt) VALUES (%s,%s,%s,%s)",
                     (self.owner, kind, json.dumps(details), receipt))
    await achievements.record(db, self, kind, details)

  async def receive(self, db, key, source, *, instance=None, **extra):
    group = family(key)
    label = ("Additional Copy" if self.count(key) else "Welcome Back!" if key in self.archive
             else "New Variant!" if any(k in self.archive for k in FAMILIES[group]) else "New Character!")
    matched = self.wants(key)
    if matched:
      self.favorites[key] = True
    if instance is None:
      await db.execute("INSERT INTO holo_instances(owner_id,symbol) VALUES (%s,%s)", (self.owner, key))
      instance = db.lastrowid
    if key not in self.archive:
      await db.execute("INSERT INTO holo_archive(owner_id,symbol) VALUES (%s,%s)", (self.owner, key))
      self.archive.add(key)
    if key != CAPTAIN and not self.count(key):
      setting = self.character_defaults.get(group, self.new_trade)
      if matched and self.wishlist_trade != "defaults" and self.character_defaults.get(group) != "locked":
        setting = self.wishlist_trade
      self.flags[key] = setting
    self.copies.setdefault(key, []).append(instance)
    self.prime.setdefault(group, key)
    self.wishes.pop(key, None)
    self.wishes.pop("any:" + group, None)
    if all(k in self.copies for k in FAMILIES[group]):
      self.wishes.pop("missing:" + group, None)
    result = dict(symbol=key, instance=instance, label=label, source=source, matched=matched,
                  rarity=CARDS[key]["rarity"], character=group, prime=self.prime[group] == key, **extra)
    if source == "level" and key != CAPTAIN:
      result["trade_setting"] = self.flags.get(key, "spares")
      result["requestable"] = self.available(key)
      result["auto_locked"] = bool(matched and self.wishlist_trade == "locked" and self.count(key) == 1)
    await self.log(db, "received", result, f"level:{extra['level']}" if source == "level" else None)
    return result

async def load(db, owner):
  owner = str(owner)
  await db.execute("""SELECT p.preferences, p.last_level, u.holo_achievement_dms, a.deployment
                      FROM users u LEFT JOIN holo_profiles p ON p.owner_id=u.discord_id
                      LEFT JOIN holo_away_missions a ON a.active_owner=u.discord_id
                      WHERE u.discord_id=%s""", (owner,))
  profile = await db.fetchone() or {}
  preferences = json.loads(profile.get("preferences") or "{}")
  preferences["achievement_dms"] = bool(profile.get("holo_achievement_dms", True))
  roster = Roster(owner, profile.get("last_level") or 0, **preferences)
  roster.deployment = json.loads(profile.get("deployment") or "{}")
  await db.execute("SELECT id,symbol FROM holo_instances WHERE owner_id=%s ORDER BY id", (owner,))
  for item in await db.fetchall():
    roster.copies.setdefault(item["symbol"], []).append(item["id"])
  await db.execute("SELECT symbol FROM holo_archive WHERE owner_id=%s", (owner,))
  roster.archive = {r["symbol"] for r in await db.fetchall()}
  # Resolve preferences saved before the two hockey variants were retired.
  for key, group in (("kim_hockey_crew", "Kim"), ("paris_hockey_crew", "Tom Paris")):
    roster.flags.pop(key, None)
    roster.wishes.pop(key, None)
    if roster.prime.get(group) == key:
      del roster.prime[group]
      replacement = next((k for k in roster.copies if k in FAMILIES[group]), None)
      if replacement:
        roster.prime[group] = replacement
    for target in ("any:" + group, "missing:" + group):
      if roster.wishes.get(target) == key:
        missing = next((k for k in FAMILIES[group] if not roster.count(k)), None)
        if missing:
          roster.wishes[target] = missing
        else:
          del roster.wishes[target]
    for slots in roster.teams.values():
      for slot, seat in list(slots.items()):
        if seat["pin"] == key or (seat["family"] == group and group not in roster.prime):
          del slots[slot]
  roster.clear_overlapping_followers()
  return roster

async def read(owner):
  async with xp_transaction() as db:
    return await load(db, owner)


async def unwishlisted_targets(db, roster):
  # Fulfilled wishes disappear from the active list. History retains the match across duplicates.
  await db.execute("""
    SELECT DISTINCT JSON_UNQUOTE(JSON_EXTRACT(details, '$.symbol')) AS symbol
    FROM holo_events
    WHERE owner_id=%s AND event_type='received'
      AND JSON_UNQUOTE(JSON_EXTRACT(details, '$.matched')) = 'true'
  """, (roster.owner,))
  matched = {row["symbol"] for row in await db.fetchall()}
  return {k: flag for k, flag in roster.bulk_targets(True).items() if k not in matched}


async def preview_unwishlisted(roster):
  async with xp_transaction() as db:
    return await unwishlisted_targets(db, roster)


async def availability_targets(roster, filters, db=None):
  """Use the same ownership and history criteria in previews and locked writes."""
  categories = set(filters.get("categories", ()))
  assigned = set(roster.lineup("bridge") + roster.lineup("club"))
  primes = set(roster.prime.values())
  past = set()
  if categories & {"matched", "!matched"}:
    others = await unwishlisted_targets(db, roster) if db is not None else await preview_unwishlisted(roster)
    past = roster.copies.keys() - others.keys()

  targets = {}
  query = filters.get("query", "")
  for key, flag in roster.bulk_targets(True).items():
    if query and relevance(key, query) is None:
      continue
    card = CARDS[key]
    count = roster.count(key)
    if filters.get("availability") and flag not in filters["availability"]:
      continue
    if filters.get("copies") and filters["copies"] != ("single" if count == 1 else "duplicates"):
      continue
    if any(filters.get(field) and card[field] not in filters[field] for field in ("rarity", "series")):
      continue
    traits = {"favorite": key in roster.favorites, "prime": key in primes, "matched": key in past,
              "assigned": key in assigned, "enhanced": roster.enhancements.get(key, 0) > 0}
    if all(traits[tag.lstrip("!")] != tag.startswith("!") for tag in categories):
      targets[key] = (flag, count)
  return targets


def availability_changes(targets, value, include_locked):
  return {key: state for key, state in targets.items()
          if state[0] != value and (include_locked or state[0] != "locked")}


async def recent(owner):
  async with AgimusDB(dictionary=True) as db:
    await db.execute("""SELECT details FROM holo_events WHERE owner_id=%s AND event_type='received'
                        AND JSON_UNQUOTE(JSON_EXTRACT(details, '$.symbol')) NOT IN ('kim_hockey_crew','paris_hockey_crew')
                        ORDER BY id DESC LIMIT 60""", (str(owner),))
    return [json.loads(r["details"]) for r in await db.fetchall()]

async def levels(db, owner, first, last):
  """The Echelon transaction already owns the user lock."""
  if first > last:
    return []
  roster = await load(db, owner)
  first = max(first, roster.last + 1)
  if first > last:
    return []
  # The entire first XP award is the welcome, even across multiple levels.
  # Record the final level so retries cannot award the skipped levels.
  if not roster.last:
    first = last
  results = []
  for level in range(first, last + 1):
    welcome = not roster.last
    if welcome:
      await pattern_buffers.credit(roster.owner, 3, cursor=db)
      await roster.log(db, "welcome", dict(level=level, buffers=3))
    key = CAPTAIN if welcome else roll("all", roster.archive)
    results.append(await roster.receive(db, key, "level", level=level, program="welcome" if welcome else "all"))
    roster.last = level
  await roster.save(db)
  await db.execute("""UPDATE holo_profiles SET last_level=%s,welcome_level=COALESCE(welcome_level,%s)
                      WHERE owner_id=%s""", (last, first, roster.owner))
  return results

async def generate(owner, program, qty, token):
  require(program in PROGRAMS and 1 <= qty <= 4, "Choose a Program and one to four Holos.")
  async with xp_transaction() as db:
    await lock_trade_users(db, owner)
    roster = await load(db, owner)
    receipt = f"program:{token}"
    await db.execute("SELECT id FROM holo_events WHERE owner_id=%s AND receipt=%s", (roster.owner, receipt))
    require(not await db.fetchone(), "This Program already ran. Check Recent for your results.")
    unit_price = program_price(program)
    total = qty * unit_price
    require(await pattern_buffers.spend(db, roster.owner, total), "Not enough Pattern Buffers. No Buffers spent.")
    results = []
    for _ in range(qty):
      key = roll(program, roster.archive)
      results.append(await roster.receive(db, key, "arch", program=program, batch=str(token)))
    await roster.save(db)
    await roster.log(db, "program", dict(program=program, buffers=total, unit_price=unit_price, results=results), receipt)
    return results

async def edit(owner, action, **params):
  async with xp_transaction() as db:
    await lock_trade_users(db, owner)
    r = await load(db, owner)
    key = params.get("key")
    team = params.get("team")
    slot = params.get("slot")
    if key:
      require(key in r.copies, "That Holo is no longer on your roster.")
    if action in ("flag", "bulk_trade", "character_trade", "new_trade"):
      require(params["value"] in ("open", "locked", "spares"), "Choose a trade setting.")
    if action == "trade_dms":
      r.trade_dms = bool(params["value"])
    elif action == "mission_dms":
      r.mission_dms = bool(params["value"])
    elif action == "achievement_dms":
      r.achievement_dms = bool(params["value"])
      await db.execute("UPDATE users SET holo_achievement_dms=%s WHERE discord_id=%s",
                       (r.achievement_dms, owner))
    elif action == "wishlist_trade":
      require(params["value"] in ("defaults", "open", "spares", "locked"), "Choose a Wishlist trade preference.")
      r.wishlist_trade = params["value"]
    elif action == "new_trade":
      r.new_trade = params["value"]
    elif action == "bulk_trade":
      matches = await availability_targets(r, params["filters"], db)
      targets = availability_changes(matches, params["value"], params["include_locked"])
      require(targets and targets == params.pop("expected"), "Your collection changed. Review your trade settings again.")
      r.flags.update(dict.fromkeys(targets, params["value"]))
      params["count"] = len(targets)
    elif action == "character_trade":
      group = params["group"]
      targets = r.character_targets(group)
      require(targets and targets == params.pop("expected"), "Your collection changed. Review this character again.")
      if "expected_counts" in params:
        require(all(r.count(k) == n for k, n in params.pop("expected_counts").items()),
                "Your copy counts changed. Review this character again.")
      require(r.character_defaults.get(group) == params.pop("expected_default"),
              "The character default changed. Review this character again.")
      r.character_defaults[group] = params["value"]
      r.flags.update(dict.fromkeys(targets, params["value"]))
      params["count"] = len(targets)
    elif action == "character_favorites":
      members = FAMILIES.get(params["group"], ())
      require(members, "This character is no longer in the catalog.")
      owned = {k for k in members if r.count(k)}
      saved = set(members).intersection(r.favorites)
      require((owned, saved) == params.pop("expected"),
              "Your collection or favorites changed. Reopen Character Favorites to review them.")
      if params["value"]:
        r.favorites.update(dict.fromkeys(owned, True))
        params["count"] = len(owned - saved)
      else:
        for k in saved:
          r.favorites.pop(k)
        params["count"] = len(saved)
    elif action == "favorite":
      require(key in CARDS and r.count(key), "Choose a Holo in your Roster.")
      if params["value"]:
        r.favorites[key] = True
      else:
        r.favorites.pop(key, None)
    elif action == "prime":
      require(not r.prime_conflict(key),
              "This would assign the same variant twice. Check Bridge Crew and Dustbuster Club and clear or pin the position following this Prime first.")
      r.prime[family(key)] = key
    elif action == "flag":
      require(key != CAPTAIN, "Captain DeSoto stays aboard.")
      r.flags[key] = params["value"]
    elif action == "clear_character_wishes":
      group = params["group"]
      require(group in FAMILIES, "Choose a character.")
      for target in (*FAMILIES[group], "any:" + group, "missing:" + group):
        r.wishes.pop(target, None)
    elif action == "wish" and "additions" in params:
      additions = params.pop("additions")
      require(additions and not params["remove"] and all(
        k in CARDS and k != CAPTAIN and not r.count(k) and not r.wants(k) for k in additions
      ), "Your collection or Wishlist changed. Go back and review your matches again.")
      r.wishes.update((k, k) for k in additions)
      params["count"] = len(additions)
    elif action == "wish":
      target = params["target"]
      if params["remove"]:
        if target in CARDS:
          group = family(target)
          require("any:" + group not in r.wishes, "Remove Any Variant from the character first.")
          if r.wishes.pop("missing:" + group, None) is not None:
            # Preserve the other missing variants as individual wishes.
            for k in FAMILIES[group]:
              if k != target and k != CAPTAIN and not r.count(k):
                r.wishes[k] = k
        r.wishes.pop(target, None)
      else:
        example = params["example"]
        require(example in CARDS and example != CAPTAIN, "Choose a collectible Holo.")
        group = family(example)
        if target == "any:" + group:
          require(group not in r.prime, "You already own a variant of this character.")
        elif target == "missing:" + group:
          require(any(not r.count(k) for k in FAMILIES[group]), "You already own every variant.")
        else:
          require(target == example, "Choose a valid Holo.")
          require(target not in r.copies, "You already own this Holo.")
        require(target not in r.wishes, "This Holo is already on your Wishlist.")
        if target == example:
          require(not r.wants(example), "A character wish already covers this Holo.")
        else:
          for k in (*FAMILIES[group], "any:" + group, "missing:" + group):
            r.wishes.pop(k, None)
        r.wishes[target] = example
    elif action == "title":
      r.titles[team] = params["title"]
    elif action == "seat":
      require(slot in TEAMS[team], "Choose a valid position.")
      cast = r.teams[team]
      if key:
        pin = params.get("pin", True)
        target = key if pin else r.prime.get(family(key))
        require(target and r.count(target), "Choose an owned variant.")
        if "expected" in params:
          require(params.pop("expected") == (cast, target), "The lineup or Prime changed. Review the assignment again.")
        source = r.assigned_slot(team, target)
        if source and source != slot:
          cast.pop(source)
          if slot in cast:
            cast[source] = cast[slot]
        cast[slot] = {"family": family(key), "pin": target if pin else None}
      else:
        if "expected_key" in params:
          require(r.assigned_slot(team, params.pop("expected_key")) == slot,
                  "This assignment changed. Review the current lineup before clearing it.")
        cast.pop(slot, None)
    elif action == "swap":
      other = params["other"]
      cast = r.teams[team]
      a, b = cast.pop(slot, None), cast.pop(other, None)
      if a:
        cast[other] = a
      if b:
        cast[slot] = b
    else:
      raise ValueError(action)
    await r.save(db)
    await r.log(db, action, dict(params, teams=r.teams) if team else params)

MAX_VARIANTS = 5


def describe(r, quantities, outgoing):
  """Freeze selected copies, last-copy warnings and the consequences for current assignments."""
  lines = []
  require(len(quantities) <= MAX_VARIANTS, "Use up to five variants per side.")
  for key, qty in sorted(quantities.items()):
    limit = len(r.spendable(key)) if outgoing and r.flags.get(key) != "locked" else r.available(key)
    require(key != CAPTAIN and 1 <= qty <= min(10, limit), f"{name(key)} is no longer available in that quantity.")
    last = qty == r.count(key)
    impacts = []
    if last:
      if r.prime[family(key)] == key:
        impacts.append("Prime")
      for team, slots in TEAMS.items():
        impacts.extend(slot for slot, k in zip(slots, r.lineup(team)) if k == key)
    lines.append(dict(key=key, ids=r.spendable(key)[-qty:], last=last, impacts=impacts))
  return lines

def terms(a, b, offer, request):
  require(a.owner != b.owner and (offer or request), "Choose a crewmate and at least one Holo.")
  require(not set(offer).intersection(request), "Remove matching variants from one side.")
  return [describe(a, offer, True), describe(b, request, False)]

async def send_trade(owner, partner, offer, request, reviewed, *, mutual=False):
  async with xp_transaction() as db:
    await lock_trade_users(db, owner, partner)
    a, b = await load(db, owner), await load(db, partner)
    if mutual:
      require_mutual(a, b, offer, request)
    require(terms(a, b, offer, request) == reviewed, "The trade changed. Review it again.")
    await db.execute("SELECT id FROM holo_trades WHERE sender=%s AND status='active'", (a.owner,))
    require(not await db.fetchone(), "Review your outgoing trade first.")
    await db.execute("INSERT INTO holo_trades(sender,recipient,terms) VALUES (%s,%s,%s)",
                     (a.owner, b.owner, json.dumps(reviewed)))
    return db.lastrowid

def requestable(key, copies, setting):
  if key == CAPTAIN or setting == "locked":
    return 0
  return max(0, copies - (0 if setting == "open" else 1))


def matches_wish(giver, receiver, key, quantity=1):
  return giver.available(key) >= quantity and not receiver.count(key) and receiver.wants(key)


def require_mutual(a, b, offer, request):
  require(any(matches_wish(a, b, k, n) for k,n in offer.items()) and
          any(matches_wish(b, a, k, n) for k,n in request.items()),
          "Both sides need an available Wishlist match. Refresh matches or start a regular trade.")


def matched_variants(giver, receiver):
  keys = (k for k in giver.copies if k in CARDS and matches_wish(giver, receiver, k))
  return sorted(keys, key=lambda k: (name(k).casefold(), k))


async def wishlist_matches(roster):
  """Group reciprocal matches by owner using the same request limits in both directions."""
  offered = [k for k in roster.copies if k in CARDS and roster.available(k)]
  if not roster.wishes or not offered:
    return []
  wanted = [k for k in CARDS if k != CAPTAIN and not roster.count(k) and roster.wants(k)]
  if not wanted:
    return []
  slots = ",".join(["%s"] * len(wanted))
  async with AgimusDB(dictionary=True) as cursor:
    await cursor.execute(f"""
      SELECT p.owner_id, p.preferences, a.deployment FROM holo_profiles p
      LEFT JOIN holo_away_missions a ON a.active_owner=p.owner_id
      WHERE p.owner_id <> %s AND EXISTS (
        SELECT 1 FROM holo_instances i WHERE i.owner_id=p.owner_id AND i.symbol IN ({slots})
      )
    """, (roster.owner, *wanted))
    partners = {}
    for row in await cursor.fetchall():
      prefs = json.loads(row["preferences"])
      if prefs.get("wishes"):
        owner = str(row["owner_id"])
        partners[owner] = Roster(owner, **prefs)
        partners[owner].deployment = json.loads(row["deployment"] or "{}")
    if not partners:
      return []
    owners = ",".join(["%s"] * len(partners))
    symbols = ",".join(["%s"] * (len(wanted) + len(offered)))
    await cursor.execute(f"""SELECT owner_id, symbol, COUNT(*) AS copies FROM holo_instances
                             WHERE owner_id IN ({owners}) AND symbol IN ({symbols})
                             GROUP BY owner_id, symbol""", (*partners, *wanted, *offered))
    for row in await cursor.fetchall():
      partners[str(row["owner_id"])].copies[row["symbol"]] = range(row["copies"])
  matches = []
  for owner, other in partners.items():
    give = matched_variants(roster, other)
    if give:
      get = matched_variants(other, roster)
      if get:
        matches.append((owner, give, get))
  return matches


async def trades(owner):
  async with AgimusDB(dictionary=True) as db:
    await db.execute("""SELECT * FROM holo_trades WHERE (sender=%s OR recipient=%s)
                        AND status='active' ORDER BY id DESC""", (str(owner), str(owner)))
    return list(await db.fetchall())

async def decide(owner, trade, action):
  sender, recipient = trade["sender"], trade["recipient"]
  require(action in ("accepted", "declined", "cancelled") and
          str(owner) == (sender if action == "cancelled" else recipient), "This action belongs to the other trader.")
  async with xp_transaction() as db:
    await lock_trade_users(db, sender, recipient)
    await db.execute("SELECT * FROM holo_trades WHERE id=%s FOR UPDATE", (trade["id"],))
    current = await db.fetchone()
    require(current and current["status"] == "active" and current["terms"] == trade["terms"]
            and (sender, recipient) == (current["sender"], current["recipient"]), "This trade has changed.")
    if action == "accepted":
      a, b = await load(db, sender), await load(db, recipient)
      sides = json.loads(current["terms"])
      quantities = [{line["key"]: len(line["ids"]) for line in side} for side in sides]
      require(terms(a, b, *quantities) == sides, "Inventory or assignments changed. Decline and create a new offer.")
      # Resolve unpinned positions only once both sides have arrived. A swap of
      # variants of the same character can keep a Prime-following officer seated.
      for old, new, side in ((a, b, sides[0]), (b, a, sides[1])):
        for line in side:
          key = line["key"]
          for instance in line["ids"]:
            await db.execute("UPDATE holo_instances SET owner_id=%s WHERE id=%s AND owner_id=%s",
                             (new.owner, instance, old.owner))
            require(db.rowcount == 1, "A Holo has already changed hands.")
            old.copies[key].remove(instance)
            await new.receive(db, key, "trade", instance=instance, partner=old.owner,
                              trade=trade["id"], gift=not all(sides))
          if not old.count(key):
            del old.copies[key]
            old.flags.pop(key, None)
            group = family(key)
            if old.prime[group] == key:
              del old.prime[group]
              replacement = next((k for k in FAMILIES[group] if k in old.copies), None)
              if replacement:
                old.prime[group] = replacement
            for cast in old.teams.values():
              for slot, seat in list(cast.items()):
                if seat["pin"] == key:
                  del cast[slot]
          await old.log(db, "sent", dict(symbol=key, ids=line["ids"], partner=new.owner,
                                        trade=trade["id"], gift=not all(sides), teams=old.teams, prime=old.prime.get(family(key))))
      for roster in (a, b):
        for cast in roster.teams.values():
          for slot, seat in list(cast.items()):
            if seat["family"] not in roster.prime:
              del cast[slot]
        roster.clear_overlapping_followers()
        await roster.save(db)
        await roster.log(db, "trade_complete", dict(trade=trade["id"], teams=roster.teams, gift=not all(sides)))
    await db.execute("UPDATE holo_trades SET status=%s WHERE id=%s", (action, trade["id"]))

async def history_owners():
  """Include existing accounts with Holodeck activity, even without a profile."""
  async with AgimusDB(dictionary=True) as db:
    await db.execute("""SELECT h.owner_id FROM (
                          SELECT owner_id FROM holo_profiles UNION SELECT owner_id FROM holo_archive
                          UNION SELECT owner_id FROM holo_events UNION SELECT owner_id FROM holo_instances
                          UNION SELECT owner_id FROM holo_accomplishments
                        ) h JOIN users u ON u.discord_id=h.owner_id
                        WHERE NOT EXISTS (SELECT 1 FROM holo_events e
                          WHERE e.owner_id=h.owner_id AND e.receipt=%s)
                        ORDER BY h.owner_id""", (achievements.HISTORY_RECEIPT,))
    return [r["owner_id"] for r in await db.fetchall()]


async def backfill_achievements(owner):
  """Commit the history receipt and queued awards in the same transaction."""
  async with xp_transaction() as db:
    await lock_trade_users(db, owner)
    receipt = (str(owner), achievements.HISTORY_RECEIPT)
    await db.execute("SELECT id FROM holo_events WHERE owner_id=%s AND receipt=%s FOR UPDATE", receipt)
    if await db.fetchone():
      return
    roster = await load(db, owner)
    # The review build recorded silent unlocks with a timestamp and no delivery metadata.
    await db.execute("SELECT milestone,reward FROM holo_accomplishments WHERE owner_id=%s", (owner,))
    for item in await db.fetchall():
      rule = achievements.ACTIVE.get(item["milestone"])
      meta = json.loads(item["reward"])
      if rule and "historical" not in meta and set(meta) == {"title","description"}:
        meta.update(title=rule["title"], description=rule["description"], historical=True,
                    art=achievements.artwork(rule, roster))
        await db.execute("""UPDATE holo_accomplishments SET reward=%s,announced_at=NULL
                            WHERE owner_id=%s AND milestone=%s""", (json.dumps(meta),owner,rule["id"]))
    await achievements.record(db, roster)
    await db.execute("""INSERT INTO holo_events(owner_id,event_type,details,receipt)
                        VALUES (%s,'achievement_scan','{}',%s)""", receipt)


ENHANCEMENTS = ("Standard", "Illuminated", "Aurum", "Celestial", "Radiance", "Resonance", "Transcendent")
COSTS = (1, 1, 2, 3, 5, 8)
UNIT_COSTS = (1, 1, 1, 2, 3, 5)


def can_use_units(roster, key):
  level = roster.enhancements.get(key, 0)
  return (key != CAPTAIN and roster.count(key) > 0 and level < len(UNIT_COSTS)
          and roster.universal_enhancements >= UNIT_COSTS[level])


async def enhance(owner, key, level, method, expected):
  owner = str(owner)
  async with xp_transaction() as db:
    await lock_trade_users(db, owner)
    r = await load(db, owner)
    require(key in CARDS and key != CAPTAIN and r.count(key), "Choose an owned, non-Special Holo.")
    require(0 <= level < len(COSTS) and level == r.enhancements.get(key, 0),
            "This Enhancement changed. Reopen the Holo.")
    require((tuple(r.copies[key]), r.universal_enhancements) == expected,
            "Your collection changed. Review the upgrade again.")
    ids = []
    if method == "universal":
      require(can_use_units(r, key), "You need more Universal Upgrade Units.")
      r.universal_enhancements -= UNIT_COSTS[level]
    else:
      cost = COSTS[level]
      require(method == "copies" and r.duplicates(key) >= cost, "You need more available duplicates.")
      # Preserve the newest instances used by pending trade offers where possible.
      ids = r.spendable(key)[:cost]
      for instance in ids:
        await db.execute("DELETE FROM holo_instances WHERE id=%s AND owner_id=%s AND symbol=%s", (instance, owner, key))
        require(db.rowcount == 1, "Inventory changed. Review the upgrade again.")
        r.copies[key].remove(instance)
      await r.log(db, "sent", dict(symbol=key, ids=ids, source="enhancement"))
    r.enhancements[key] = level + 1
    await r.save(db)
    await r.log(db, "enhancement", dict(symbol=key, level=level+1, method=method, consumed=ids,
                                      universal_remaining=r.universal_enhancements))


async def earned_achievements(owner):
  async with AgimusDB(dictionary=True) as db:
    await db.execute("""SELECT milestone, reward, earned_at FROM holo_accomplishments
                        WHERE owner_id=%s ORDER BY earned_at DESC, milestone""", (str(owner),))
    return [(row["earned_at"], achievements.ACTIVE.get(row["milestone"]) or json.loads(row["reward"]))
            for row in await db.fetchall()]


async def trade_notifications(sender, recipient):
  async with AgimusDB(dictionary=True) as cursor:
    await cursor.execute("""
      SELECT u.discord_id, p.preferences FROM users u
      LEFT JOIN holo_profiles p ON p.owner_id=u.discord_id
      WHERE u.discord_id IN (%s,%s) AND u.receive_notifications=1
    """, (sender, recipient))
    return {str(row["discord_id"]) for row in await cursor.fetchall()
            if json.loads(row["preferences"] or "{}").get("trade_dms", True)}
