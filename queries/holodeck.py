"""Owner-serialized inventory, appearance settings and immutable acquisition history."""
import json
import time
from dataclasses import InitVar, dataclass, field

from queries import pattern_buffers
from services.holodeck import achievements
from queries.echelon_xp import xp_transaction
from queries.trade_transactions import lock_trade_users, TradeConflict
from services.holodeck.catalog import CAPTAIN, CARDS, PROGRAMS, TEAMS, FAMILIES, family, name, program_price, roll
from services.holodeck.catalog import LINEUP_LIMIT, lineup_id, lineup_kind, lineup_title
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
  recovery: dict = field(default_factory=dict)
  concise_missions: bool = False
  mission_safeties: bool = True
  checkpoints: bool = True
  checkpoint_dms: bool = True
  trade_dms: bool = True
  deployment: dict = field(default_factory=dict, init=False)
  mission_due: int = field(default=0, init=False)
  outgoing: dict = field(default_factory=dict, init=False)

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

  def recovery_until(self, key):
    expires = self.recovery.get(key, (0, False))[0]
    return expires if expires > time.time() else 0

  def recover(self, key, expires, injured):
    if expires > self.recovery_until(key) and expires > time.time():
      self.recovery[key] = [expires, injured]

  def count(self, key):
    return len(self.copies.get(key, ()))

  def lineup_ids(self, kind):
    return sorted(team for team in self.teams if lineup_kind(team) == kind)

  def create_lineup(self, team):
    kind = lineup_kind(team)
    require(kind in TEAMS, "Choose a valid lineup.")
    number = len(self.lineup_ids(kind)) + 1
    require(number <= LINEUP_LIMIT, "You already have 25 of these lineups.")
    require(team == lineup_id(kind, number) and team not in self.teams,
            "Your lineups changed. Reopen the organizer to create another.")
    self.teams[team] = {}

  def lineup(self, team):
    return [self.teams[team].get(slot, {}).get("pin") or
            self.prime.get(self.teams[team].get(slot, {}).get("family")) for slot in TEAMS[lineup_kind(team)]]

  def assigned_slot(self, team, key):
    return next((slot for slot, current in zip(TEAMS[lineup_kind(team)], self.lineup(team)) if current == key), None)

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
    return (key in self.wishes or "any:" + group in self.wishes
            or ("missing:" + group in self.wishes and not self.count(key)))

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
    """Keep both mission reservations stable when an older instance arrives."""
    copies = self.copies.get(key, ())
    if key not in self.deployment.get("crew", ()):
      return copies
    reserved = self.deployment["instances"][self.deployment["crew"].index(key)]
    home = [i for i in copies if i != reserved]
    if key not in self.deployment["protected"]:
      return home
    protected = self.deployment.get("home_instances", {}).get(key)
    if protected not in home:
      return home[1:]
    return [i for i in home if i != protected]

  def duplicates(self, key):
    return min(len(self.spendable(key)), max(0, self.count(key) - 1))

  def promised(self, key, exclude=None):
    return {instance for trade_id, (_, offer) in self.outgoing.items() if trade_id != exclude
            for line in offer if line["key"] == key for instance in line["ids"]}

  def uncommitted(self, key):
    reserved = self.promised(key)
    return sum(i not in reserved for i in self.copies.get(key, ()))

  def offer_copies(self, key):
    """Prefer unused instances, then allow explicit competing offers."""
    if key == CAPTAIN or self.flags.get(key) == "locked":
      return []
    promised = self.promised(key)
    return sorted(self.spendable(key), key=lambda instance: instance not in promised)

  def trade_copies(self, key, exclude=None):
    if key == CAPTAIN or self.flags.get(key) == "locked":
      return []
    reserved = self.promised(key, exclude)
    return [i for i in self.spendable(key) if i not in reserved]

  def available(self, key):
    limit = requestable(key, self.uncommitted(key), self.flags.get(key))
    return min(limit, len(self.trade_copies(key)))

  def has_offer(self, recipient):
    return any(partner == str(recipient) for partner, _ in self.outgoing.values())

  def require_slot(self, recipient):
    require(not self.has_offer(recipient), "You already have an outgoing offer to this crewmate. Check Outgoing Trades.")
    require(len(self.outgoing) < MAX_OUTGOING, "All three outgoing slots are in use. Check Outgoing Trades.")

  async def save(self, db):
    self.recovery = {k: state for k, state in self.recovery.items() if self.recovery_until(k)}
    fields = ("recovery", "prime", "teams", "titles", "favorites", "wishes", "flags", "wishlist_trade", "new_trade",
              "character_defaults", "enhancements", "universal_enhancements", "mission_dms", "trade_dms",
              "checkpoints", "checkpoint_dms", "concise_missions", "mission_safeties")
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
    if matched and "missing:" + group in self.wishes:
      self.wishes[key] = key
    if matched and not self.count(key):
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
    result = dict(symbol=key, instance=instance, label=label, source=source, matched=matched,
                  rarity=CARDS[key]["rarity"], character=group, prime=self.prime[group] == key, **extra)
    if source == "level" and key != CAPTAIN:
      result["trade_setting"] = self.flags.get(key, "spares")
      result["requestable"] = self.available(key)
      result["auto_locked"] = bool(matched and self.wishlist_trade == "locked" and self.count(key) == 1)
    await self.log(db, "received", result, f"level:{extra['level']}" if source == "level" else None)
    return result

async def load_outgoing(db, rosters):
  """Only copies offered by the sender are committed. Incoming requests never reserve inventory."""
  slots = ",".join(["%s"] * len(rosters))
  await db.execute(f"""SELECT id,sender,recipient,terms FROM holo_trades
                       WHERE sender IN ({slots}) AND status='active'""", tuple(rosters))
  for row in await db.fetchall():
    roster = rosters[str(row["sender"])]
    roster.outgoing[row["id"]] = (str(row["recipient"]), json.loads(row["terms"])[0])


async def load(db, owner):
  owner = str(owner)
  await db.execute("""SELECT p.preferences, p.last_level, u.holo_achievement_dms, a.deployment, a.due_at
                      FROM users u LEFT JOIN holo_profiles p ON p.owner_id=u.discord_id
                      LEFT JOIN holo_away_missions a ON a.active_owner=u.discord_id
                      WHERE u.discord_id=%s""", (owner,))
  profile = await db.fetchone() or {}
  preferences = json.loads(profile.get("preferences") or "{}")
  preferences["achievement_dms"] = bool(profile.get("holo_achievement_dms", True))
  roster = Roster(owner, profile.get("last_level") or 0, **preferences)
  roster.mission_due = profile.get("due_at") or 0
  roster.deployment = json.loads(profile.get("deployment") or "{}")
  await db.execute("SELECT id,symbol FROM holo_instances WHERE owner_id=%s ORDER BY id", (owner,))
  for item in await db.fetchall():
    roster.copies.setdefault(item["symbol"], []).append(item["id"])
  await db.execute("SELECT symbol FROM holo_archive WHERE owner_id=%s", (owner,))
  roster.archive = {r["symbol"] for r in await db.fetchall()}
  await load_outgoing(db, {owner: roster})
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

async def concise_default(owner):
  async with AgimusDB(dictionary=True) as db:
    await db.execute("SELECT preferences FROM holo_profiles WHERE owner_id=%s", (owner,))
    row = await db.fetchone()
    return bool(row and json.loads(row["preferences"] or "{}").get("concise_missions"))


async def read(owner):
  async with xp_transaction() as db:
    return await load(db, owner)


async def unwishlisted_targets(db, roster):
  # Match history survives subsequent Wishlist edits.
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
  assigned = {k for t in roster.teams for k in roster.lineup(t) if k}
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
    if action in ("title", "seat", "swap"):
      require(team in r.teams, "Reopen the organizer to choose an existing lineup.")
      if action == "swap":
        slots = TEAMS[lineup_kind(team)]
        require(slot in slots and params["other"] in slots and slot != params["other"], "Choose two valid positions.")
    if key:
      require(key in r.copies, "That Holo is no longer on your roster.")
    if action in ("flag", "bulk_trade", "character_trade", "new_trade"):
      require(params["value"] in ("open", "locked", "spares"), "Choose a trade setting.")
    if action == "trade_dms":
      r.trade_dms = bool(params["value"])
    elif action in ("checkpoints", "checkpoint_dms", "concise_missions", "mission_safeties"):
      setattr(r, action, bool(params["value"]))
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
        k in CARDS and k != CAPTAIN and not r.wants(k) for k in additions
      ), "Your collection or Wishlist changed. Go back and review your matches again.")
      r.wishes.update((k, k) for k in additions)
      params["count"] = len(additions)
    elif action == "wish":
      target = params["target"]
      if params["remove"]:
        if target in CARDS:
          group = family(target)
          # Expand a character preference before removing just one variant.
          if "any:" + group in r.wishes or "missing:" + group in r.wishes:
            remaining = [k for k in FAMILIES[group] if k != target and k != CAPTAIN and r.wants(k)]
            r.wishes.pop("any:" + group, None)
            r.wishes.pop("missing:" + group, None)
            r.wishes.update((k, k) for k in remaining)
        r.wishes.pop(target, None)
      else:
        example = params["example"]
        require(example in CARDS and example != CAPTAIN, "Choose a collectible Holo.")
        group = family(example)
        if target == "missing:" + group:
          require(any(not r.count(k) for k in FAMILIES[group]), "You already own every variant.")
        elif target != "any:" + group:
          require(target == example, "Choose a valid Holo.")
        require(target not in r.wishes, "This Holo is already on your Wishlist.")
        if target == example:
          require(not r.wants(example), "A character wish already covers this Holo.")
        else:
          for k in (*FAMILIES[group], "any:" + group, "missing:" + group):
            r.wishes.pop(k, None)
        r.wishes[target] = example
    elif action == "new_lineup":
      r.create_lineup(team)
    elif action == "title":
      require(len(params["title"]) <= 32, "Names can be up to 32 characters.")
      r.titles[team] = params["title"]
    elif action == "seat":
      require(slot in TEAMS[lineup_kind(team)], "Choose a valid position.")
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
MAX_OUTGOING = 3


def trade_limit(r, key, outgoing):
  return min(10, len(r.offer_copies(key)) if outgoing else r.available(key))


def last_impacts(r, key):
  impacts = ["Prime"] if r.prime.get(family(key)) == key else []
  for team in (*TEAMS, *sorted(r.teams.keys() - TEAMS.keys())):
    slot = r.assigned_slot(team, key)
    if slot:
      impacts.append(slot if team in TEAMS else f"{lineup_title(team)} • {slot}")
  return impacts


def describe(r, quantities, outgoing):
  """Freeze selected copies, last-copy warnings and the consequences for current assignments."""
  lines = []
  require(len(quantities) <= MAX_VARIANTS, "Use up to five variants per side.")
  for key, qty in sorted(quantities.items()):
    require(1 <= qty <= trade_limit(r, key, outgoing), f"{name(key)} is no longer available in that quantity.")
    ids = (r.offer_copies(key) if outgoing else r.trade_copies(key))[-qty:]
    promised = r.promised(key)
    last = set(r.copies[key]).issubset(promised.union(ids))
    line = dict(key=key, ids=ids, last=last,
                impacts=last_impacts(r, key) if last else [])
    if outgoing and promised:
      # Include overlap in the review snapshot so a stale send cannot introduce a conflict.
      line["shared_copies"] = len(promised.intersection(ids))
    if last and qty < r.count(key):
      line["also_offered"] = [str(trade_id) for trade_id, (_, offer) in r.outgoing.items()
                              if any(e["key"] == key for e in offer)]
      line["also_offered"].sort()
    lines.append(line)
  return lines

def terms(a, b, offer, request):
  require(a.owner != b.owner and (offer or request), "Choose a crewmate and at least one Holo.")
  a.require_slot(b.owner)
  require(not set(offer).intersection(request), "Remove matching variants from one side.")
  return [describe(a, offer, True), describe(b, request, False)]

def trade_quantities(sides):
  return tuple({line["key"]: len(line["ids"]) for line in side} for side in sides)


def release_counter_reservation(roster, previous, actor):
  """Exclude only the superseded reservation from this private roster snapshot."""
  if previous is None:
    return
  reservation = roster.outgoing.get(previous)
  require(reservation and reservation[0] == str(actor), "This offer changed. Reopen Holo Trading.")
  del roster.outgoing[previous]


async def previous_offer(trade):
  """Follow one immutable link, restricted to the same two traders in reverse order."""
  async with AgimusDB(dictionary=True) as db:
    await db.execute("""SELECT t.* FROM holo_events e JOIN holo_trades t
                        ON t.id=CAST(JSON_UNQUOTE(JSON_EXTRACT(e.details,'$.previous')) AS UNSIGNED)
                        WHERE e.owner_id=%s AND e.receipt=%s AND e.event_type='trade_counter'
                        AND t.sender=%s AND t.recipient=%s AND t.status='superseded'""",
                     (trade["sender"], f"counter:{trade['id']}", trade["recipient"], trade["sender"]))
    return await db.fetchone()


async def send_counter(owner, partner, previous, offer, request, reviewed):
  """Retire and replace an offer under both inventory locks. No copies move here."""
  async with xp_transaction() as db:
    await lock_trade_users(db, owner, partner)
    await db.execute("SELECT * FROM holo_trades WHERE id=%s FOR UPDATE", (previous,))
    old = await db.fetchone()
    require(old and old["status"] == "active" and old["recipient"] == str(owner)
            and old["sender"] == str(partner), "This offer changed. Reopen Holo Trading.")
    sides = json.loads(old["terms"])
    require(all(sides) and offer and request, "Counter-offers require Holos on both sides.")
    require(trade_quantities(sides) != (request, offer), "Change the offer or request before sending.")
    a, b = await load(db, owner), await load(db, partner)
    require(not cancellation_reason(b, a, sides), "The original trade is no longer valid. Reopen Holo Trading.")
    release_counter_reservation(b, previous, owner)
    actual = terms(a, b, offer, request)
    require(actual == reviewed, "Availability changed. Review the counter-offer again.")
    await db.execute("UPDATE holo_trades SET status='superseded' WHERE id=%s", (previous,))
    await db.execute("INSERT INTO holo_trades(sender,recipient,terms) VALUES (%s,%s,%s)",
                     (owner, partner, json.dumps(actual)))
    new_id = db.lastrowid
    await db.execute("""INSERT INTO holo_events(owner_id,event_type,details,receipt)
                        VALUES (%s,'trade_counter',%s,%s)""",
                     (owner, json.dumps(dict(previous=previous)), f"counter:{new_id}"))
    return new_id


async def send_trade(owner, partner, offer, request, reviewed):
  async with xp_transaction() as db:
    await lock_trade_users(db, owner, partner)
    a, b = await load(db, owner), await load(db, partner)
    require(terms(a, b, offer, request) == reviewed, "The trade changed. Review it again.")
    await db.execute("INSERT INTO holo_trades(sender,recipient,terms) VALUES (%s,%s,%s)",
                     (a.owner, b.owner, json.dumps(reviewed)))
    return db.lastrowid

def requestable(key, copies, setting):
  if key == CAPTAIN or setting == "locked":
    return 0
  return max(0, copies - (0 if setting == "open" else 1))


def matches_wish(giver, receiver, key, quantity=1, *, outgoing=False):
  if outgoing:
    return trade_limit(giver, key, True) >= quantity and receiver.wants(key)
  return giver.available(key) >= quantity and receiver.wants(key)


def matched_variants(giver, receiver):
  keys = (k for k in giver.copies if k in CARDS and matches_wish(giver, receiver, k))
  return sorted(keys, key=lambda k: (name(k).casefold(), k))


async def wishlist_matches(roster):
  """Group reciprocal matches by owner using the same request limits in both directions."""
  offered = [k for k in roster.copies if k in CARDS and roster.available(k)]
  if not roster.wishes or not offered:
    return []
  wanted = [k for k in CARDS if k != CAPTAIN and roster.wants(k)]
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
    await cursor.execute(f"""SELECT owner_id, symbol, id FROM holo_instances
                             WHERE owner_id IN ({owners}) AND symbol IN ({symbols})
                             ORDER BY owner_id, id""", (*partners, *wanted, *offered))
    for row in await cursor.fetchall():
      partners[str(row["owner_id"])].copies.setdefault(row["symbol"], []).append(row["id"])
    await load_outgoing(cursor, partners)
  matches = []
  for owner, other in partners.items():
    give = matched_variants(roster, other)
    if give:
      get = matched_variants(other, roster)
      if get and len(set(give).union(get)) > 1:
        matches.append((owner, give, get))
  return matches


async def trades(owner):
  async with AgimusDB(dictionary=True) as db:
    await db.execute("""SELECT t.*, EXISTS(SELECT 1 FROM holo_events e WHERE e.owner_id=t.sender
                          AND e.receipt=CONCAT('counter:',t.id) AND e.event_type='trade_counter') AS is_counter
                        FROM holo_trades t WHERE (t.sender=%s OR t.recipient=%s)
                        AND t.status='active' ORDER BY t.id DESC""", (str(owner), str(owner)))
    return list(await db.fetchall())


def cancellation_reason(a, b, sides):
  """Deployment and competing reservations can clear without changing the reviewed offer."""
  for roster, side, label in ((a, sides[0], "offered"), (b, sides[1], "requested")):
    for line in side:
      key, ids = line["key"], line["ids"]
      item = f"**{name(key)}** ×{len(ids)} ({label})"
      if not set(ids).issubset(roster.copies.get(key, ())):
        return f"{item} • A copy included in this offer is no longer in its owner’s collection."
      setting = roster.flags.get(key, "spares")
      if setting == "locked":
        return f"{item} • This variant is now locked."
      if roster is b and len(ids) > requestable(key, roster.count(key), setting):
        return f"{item} • The request would take a last copy protected by **Duplicates Only**."
      if len(ids) == roster.count(key):
        if not line["last"]:
          return f"{item} • The transfer would now remove a last copy that wasn't approved."
        if line["impacts"] != last_impacts(roster, key):
          return f"{item} • The Prime or crew assignments affected by this transfer have changed."
  return ""


async def queue_trade_notice(db, owner, details):
  """Commit a single delivery receipt per affected player with the trade decision."""
  await db.execute("""INSERT INTO holo_events(owner_id,event_type,details,receipt)
                      VALUES (%s,'trade_cancel_dm',%s,%s)""",
                   (owner, json.dumps(details), f"trade_cancel:{details['trade']}"))


async def cancel_invalid(db, trade, a, b):
  """Both users and the active trade are locked. Queue the notices in the same transaction."""
  sides = json.loads(trade["terms"])
  reason = cancellation_reason(a, b, sides)
  if not reason:
    return ""
  await db.execute("UPDATE holo_trades SET status='cancel_notice' WHERE id=%s AND status='active'", (trade["id"],))
  for owner, partner in ((a.owner, b.owner), (b.owner, a.owner)):
    details = dict(trade=trade["id"], partner=partner, gift=not sides[1], reason=reason)
    await queue_trade_notice(db, owner, details)
  return reason


async def recheck_trade(trade):
  async with xp_transaction() as db:
    sender, recipient = trade["sender"], trade["recipient"]
    await lock_trade_users(db, sender, recipient)
    await db.execute("""SELECT * FROM holo_trades WHERE id=%s AND status='active'
                        AND sender=%s AND recipient=%s FOR UPDATE""", (trade["id"], sender, recipient))
    current = await db.fetchone()
    if current:
      return await cancel_invalid(db, current, await load(db, sender), await load(db, recipient))


async def sweep_trades(owner=None):
  """Prefilter in batches. Only suspected conflicts need account locks and complete rosters."""
  async with AgimusDB(dictionary=True) as db:
    where = " AND (sender=%s OR recipient=%s)" if owner is not None else ""
    await db.execute("SELECT * FROM holo_trades WHERE status='active'" + where,
                     (str(owner), str(owner)) if owner is not None else ())
    active = list(await db.fetchall())
    if not active:
      return False
    rosters = {t[k]: Roster(t[k]) for t in active for k in ("sender", "recipient")}
    slots = ",".join(["%s"] * len(rosters))
    await db.execute(f"SELECT owner_id, preferences FROM holo_profiles WHERE owner_id IN ({slots})", tuple(rosters))
    for row in await db.fetchall():
      user = str(row["owner_id"])
      rosters[user] = Roster(user, **json.loads(row["preferences"]))
    symbols = {e["key"] for t in active for side in json.loads(t["terms"]) for e in side}
    keys = ",".join(["%s"] * len(symbols))
    await db.execute(f"""SELECT owner_id,symbol,id FROM holo_instances
                         WHERE owner_id IN ({slots}) AND symbol IN ({keys})""", (*rosters, *symbols))
    for row in await db.fetchall():
      rosters[str(row["owner_id"])].copies.setdefault(row["symbol"], []).append(row["id"])
  changed = False
  for trade in active:
    if cancellation_reason(rosters[trade["sender"]], rosters[trade["recipient"]], json.loads(trade["terms"])):
      if await recheck_trade(trade):
        changed = True
  return changed


async def cancellation_notices():
  async with AgimusDB(dictionary=True) as db:
    await db.execute("""SELECT e.id, e.owner_id, e.details FROM holo_trades t
                        JOIN holo_events e ON e.owner_id IN (t.sender,t.recipient)
                          AND e.receipt=CONCAT('trade_cancel:',t.id)
                        WHERE t.status IN ('cancel_notice','declined','cancelled') AND e.event_type='trade_cancel_dm'
                          AND COALESCE(CAST(JSON_EXTRACT(e.details,'$.retry_after') AS UNSIGNED),0) <= UNIX_TIMESTAMP()
                        ORDER BY e.id LIMIT 40""")
    return list(await db.fetchall())


async def claim_cancellation(event_id):
  async with AgimusDB(dictionary=True) as db:
    await db.execute("""UPDATE holo_events SET details=JSON_SET(details,'$.retry_after',UNIX_TIMESTAMP()+120)
                        WHERE id=%s AND event_type='trade_cancel_dm'
                          AND COALESCE(CAST(JSON_EXTRACT(details,'$.retry_after') AS UNSIGNED),0) <= UNIX_TIMESTAMP()""", (event_id,))
    return db.rowcount == 1


async def finish_cancellation(event_id, trade_id, outcome):
  async with xp_transaction() as db:
    await db.execute("SELECT sender,recipient FROM holo_trades WHERE id=%s FOR UPDATE", (trade_id,))
    trade = await db.fetchone()
    await db.execute("""UPDATE holo_events SET event_type='trade_cancelled',
                        details=JSON_SET(JSON_REMOVE(details,'$.retry_after'),'$.delivery',%s)
                        WHERE id=%s""", (outcome, event_id))
    await db.execute("""SELECT id FROM holo_events WHERE owner_id IN (%s,%s)
                        AND receipt=%s AND event_type='trade_cancel_dm'""",
                     (trade["sender"], trade["recipient"], f"trade_cancel:{trade_id}"))
    if not await db.fetchone():
      await db.execute("UPDATE holo_trades SET status='cancelled' WHERE id=%s AND status='cancel_notice'", (trade_id,))


def mission_blocks(a, b, sides):
  """Identify the deployed and protected instances on both sides of an active offer."""
  blocks = []
  for roster, side in ((a, sides[0]), (b, sides[1])):
    crew = roster.deployment.get("crew", ())
    for line in side:
      key = line["key"]
      if key not in crew:
        continue
      deployed = roster.deployment["instances"][crew.index(key)]
      if deployed in line["ids"]:
        blocks.append((key, "deployed", roster.mission_due))
      elif set(line["ids"]).intersection(roster.copies.get(key, ())).difference(roster.spendable(key)):
        blocks.append((key, "protected", roster.mission_due))
  return blocks


def trade_problem(a, b, trade_id, sides):
  """Validate the original instances without selecting replacements from today's inventory."""
  if (a.owner == b.owner or not any(sides) or
      {e["key"] for e in sides[0]}.intersection(e["key"] for e in sides[1])):
    return "The two sides of this offer are no longer valid."
  blocks = mission_blocks(a, b, sides)
  if blocks:
    key, status, due = blocks[0]
    state = "on an Away Mission" if status == "deployed" else "reserved aboard during an Away Mission"
    return f"**{name(key)}** is {state}." + (f" Expected return <t:{due}:R>." if due else "")
  for roster, side, sent in ((a, sides[0], True), (b, sides[1], False)):
    if len(side) > MAX_VARIANTS or len({line["key"] for line in side}) != len(side):
      return "The list of variants is no longer valid."
    for line in side:
      key, ids = line["key"], line["ids"]
      eligible = roster.offer_copies(key) if sent else roster.trade_copies(key)
      if not 1 <= len(ids) <= 10 or len(set(ids)) != len(ids) or not set(ids).issubset(eligible):
        return f"{name(key)} is no longer available for this offer."
      if not sent and len(ids) > roster.available(key):
        return f"{name(key)} is no longer requestable in that quantity."
      # The recipient must also see any new last-copy risk before accepting.
      last = len(ids) == (roster.count(key) if sent else roster.uncommitted(key))
      if last and (not line["last"] or line["impacts"] != last_impacts(roster, key)):
        return f"The last-copy warning or assignments for {name(key)} have changed."
  return ""


async def carry_last_warning(db, roster, line):
  """Keep the reviewed warning with the remaining copies if the last offer completes first."""
  key = line["key"]
  covered = line["also_offered"]
  if not roster.count(key) or last_impacts(roster, key) != line["impacts"]:
    return
  remaining = {i for tid, (_, offer) in roster.outgoing.items() if str(tid) in covered
               for e in offer if e["key"] == key for i in e["ids"]}
  if not remaining.issuperset(roster.copies[key]):
    return
  for other_id, (_, offer) in roster.outgoing.items():
    if str(other_id) not in covered:
      continue
    for entry in offer:
      if entry["key"] == key and not entry["last"]:
        entry.update(last=True, impacts=line["impacts"])
        await db.execute("""UPDATE holo_trades SET terms=JSON_REPLACE(terms, '$[0]', CAST(%s AS JSON))
                            WHERE id=%s AND sender=%s AND status='active'""",
                         (json.dumps(offer), other_id, roster.owner))


async def pin_legacy_home(db, roster, received):
  """Preserve a pre-update deployment's home copy before a transfer can reorder the inventory."""
  deployment = roster.deployment
  if "home_instances" in deployment or not any(e["key"] in deployment.get("protected", ()) for e in received):
    return
  home = {}
  for key in deployment["protected"]:
    deployed = deployment["instances"][deployment["crew"].index(key)]
    home[key] = next(i for i in roster.copies[key] if i != deployed)
  deployment["home_instances"] = home
  await db.execute("UPDATE holo_away_missions SET deployment=%s WHERE active_owner=%s",
                   (json.dumps(deployment), roster.owner))


def replacement_offer(sender, entries, transferred):
  """Keep every unaffected instance and fill gaps without changing the agreed quantities."""
  revised = []
  for entry in entries:
    key = entry["key"]
    ids = entry["ids"]
    kept = [instance for instance in ids if instance not in transferred]
    needed = len(ids) - len(kept)
    if not needed:
      revised.append(entry)
      continue
    if len(ids) == sender.count(key) and (
        not entry["last"] or entry["impacts"] != last_impacts(sender, key)):
      return None, f"Replacing **{name(key)}** would change the approved last-copy conditions."
    # offer_copies puts uncommitted copies last. Exclude the copies already on this line.
    pool = [instance for instance in sender.offer_copies(key)
            if instance not in kept and instance not in transferred]
    if len(pool) < needed:
      return None, f"Another offer was accepted first. Too few eligible copies of **{name(key)}** remain."
    revised.append(dict(entry, ids=kept + pool[-needed:]))
  return revised, ""


async def reconcile_competing_offers(db, sender, winner, offered):
  """Reassign or cancel competing offers under the same sender lock as the transfer."""
  transferred = {instance for line in offered for instance in line["ids"]}
  sender.outgoing.pop(winner, None)
  for trade_id in sorted(sender.outgoing):
    partner, entries = sender.outgoing[trade_id]
    if not any(transferred.intersection(e["ids"]) for e in entries):
      continue
    await db.execute("""SELECT terms FROM holo_trades WHERE id=%s AND sender=%s
                        AND status='active' FOR UPDATE""", (trade_id, sender.owner))
    trade = await db.fetchone()
    if not trade:
      continue
    sides = json.loads(trade["terms"])
    revised, reason = replacement_offer(sender, sides[0], transferred)
    if revised is not None:
      sides[0] = revised
      await db.execute("UPDATE holo_trades SET terms=%s WHERE id=%s", (json.dumps(sides), trade_id))
      sender.outgoing[trade_id] = (partner, revised)
      continue
    await db.execute("UPDATE holo_trades SET status='cancel_notice' WHERE id=%s", (trade_id,))
    for owner, other in ((sender.owner, partner), (partner, sender.owner)):
      await queue_trade_notice(db, owner, dict(trade=trade_id, partner=other,
                                              gift=not sides[1], reason=reason))
    del sender.outgoing[trade_id]


async def decide(owner, trade, action, *, reviewed_last=frozenset()):
  sender, recipient = trade["sender"], trade["recipient"]
  require(action in ("accepted", "declined", "cancelled") and
          str(owner) == (sender if action == "cancelled" else recipient), "This action belongs to the other trader.")
  async with xp_transaction() as db:
    await lock_trade_users(db, sender, recipient)
    await db.execute("SELECT * FROM holo_trades WHERE id=%s FOR UPDATE", (trade["id"],))
    current = await db.fetchone()
    require(current and current["status"] == "active"
            and (sender, recipient) == (current["sender"], current["recipient"]), "This trade has changed.")
    if action == "accepted":
      a, b = await load(db, sender), await load(db, recipient)
      sides = json.loads(current["terms"])
      reviewed = json.loads(trade["terms"])
      # Only the sender's interchangeable copies can change under the same trade ID.
      require(sides[1] == reviewed[1] and trade_quantities(sides) == trade_quantities(reviewed),
              "This trade has changed.")
      reason = await cancel_invalid(db, current, a, b)
      if reason:
        return reason
      problem = trade_problem(a, b, trade["id"], sides)
      require(not problem, problem)
      for entry in sides[1]:
        key = entry["key"]
        require(len(entry["ids"]) < b.uncommitted(key) or key in reviewed_last,
                f"{name(key)} may now be your last copy. Refresh the offer before accepting.")
      await pin_legacy_home(db, a, sides[1])
      await pin_legacy_home(db, b, sides[0])
      # Resolve unpinned positions only once both sides have arrived. A swap of
      # variants of the same character can keep a Prime-following officer seated.
      for old, new, side in ((a, b, sides[0]), (b, a, sides[1])):
        for line in side:
          key = line["key"]
          if old.recovery_until(key):
            new.recover(key, *old.recovery[key])
          for instance in line["ids"]:
            await db.execute("UPDATE holo_instances SET owner_id=%s WHERE id=%s AND owner_id=%s",
                             (new.owner, instance, old.owner))
            require(db.rowcount == 1, "A Holo has already changed hands.")
            old.copies[key].remove(instance)
            await new.receive(db, key, "trade", instance=instance, partner=old.owner,
                              trade=trade["id"], gift=not all(sides))
          if line.get("also_offered"):
            await carry_last_warning(db, old, line)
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
      await reconcile_competing_offers(db, a, trade["id"], sides[0])
      for roster in (a, b):
        for cast in roster.teams.values():
          for slot, seat in list(cast.items()):
            if seat["family"] not in roster.prime:
              del cast[slot]
        roster.clear_overlapping_followers()
        await roster.save(db)
        await roster.log(db, "trade_complete", dict(trade=trade["id"], teams=roster.teams, gift=not all(sides)))
    else:
      target = sender if action == "declined" else recipient
      details = dict(trade=current["id"], partner=str(owner), action=action,
                     gift=not json.loads(current["terms"])[1])
      await queue_trade_notice(db, target, details)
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
      # Prefer uncommitted copies without blocking an Enhancement.
      promised = r.promised(key)
      ids = sorted(r.spendable(key), key=promised.__contains__)[:cost]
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
