"""Private Holo wishes, discovery and Program coverage."""
from dataclasses import replace

import discord

from queries import holodeck as db
from rendering.holodeck import cards as art
from services.holodeck.catalog import CAPTAIN, CARDS, FAMILIES, PROGRAMS, RARITIES, family, memberships, name, rarity_label
from services.holodeck.search import character_label
from . import public as pub
from .gallery import MISSING_LEGEND, missing_counts

PRIMARY = discord.ButtonStyle.primary


def missing(roster, group):
  return [k for k in FAMILIES[group] if k != CAPTAIN and not roster.count(k)]


def tracked(r):
  groups = {}
  for k in CARDS:
    if k != CAPTAIN and r.wants(k):
      groups.setdefault(family(k), []).append(k)
  return groups


def page_items(view, keys):
  view.sort_grid(keys)
  page = min(view.s.page, max(0, (len(keys)-1)//20))
  return page, keys[20*page:20*page+20]


def shared_gallery(view):
  """Build every grid from the sorted keys that were previewed privately."""
  from .gallery import Gallery, GRID_SIZE
  keys, r = view.shared_keys, view.r
  overview = view.s.kind == "wishlist"
  characters = overview and view.s.by_character
  owner = view.i.user.display_name
  title = view.post_title
  groups = tracked(r) if overview else {}
  if overview:
    count = sum(map(len, groups.values()))
    scope = f"{len(groups):,} Character{'s' if len(groups) != 1 else ''}"
  else:
    count = sum(r.wants(k) for k in keys)
    size = len(FAMILIES[view.s.group])
    scope = f"{size-len(missing(r, view.s.group))}/{size} Collected  /  {len(keys):,} Shown"
  strip = art.GridStrip("OWNER:", f"{owner}  /  {scope}  /  {count:,} Wishlisted Variant{'s' if count != 1 else ''}")
  grids = []
  pages = (len(keys) + GRID_SIZE - 1) // GRID_SIZE
  for start in range(0, len(keys), GRID_SIZE):
    here = keys[start:start + GRID_SIZE]
    labels = list(map(character_label if characters else name, here))
    counts = {k: len(groups[family(k)]) for k in here} if characters else None
    wishes = set(here) if overview else {k for k in here if r.wants(k)}
    detail = f"Grid {len(grids)+1} of {pages}"
    grids.append((here, labels, title, detail, set(here) if characters else {k for k in here if not r.count(k)}, {}, set(), wishes, counts))
  return Gallery(title, view.i.user.mention, grids, {}, summary=strip, owner_name=owner, wishlist=True,
                 missing_variants=missing_counts(r, keys) if characters else None)


async def home(view):
  from .hub import default_portrait, option
  s, r, p = view.s, view.r, view.panel
  await view.section_header("Wishlist")
  p.add_text("# Manage Wishlist")
  groups = tracked(r)
  add = view.go("Add Holos", s.child("grid", mode="catalog", by_character=s.by_character, wish_browse=True), PRIMARY)
  settings_button = view.go("Wishlist Settings", s.child("wish_settings"))
  assess = view.go("Assess Programs", s.child("wish_programs"), disabled=not groups)
  if not groups:
    p.add_text("## Your Wishlist is Empty\nAdd a Character or Variant to find trading partners and Programs that can generate it.")
    p.add_row(add)
    p.add_row(settings_button, assess)
    return
  toggle = replace(s, by_character=not s.by_character, page=0, picks={}, sort_by="alpha_asc", search_sort="")
  browse = view.go("🔘 Browsing By Character" if s.by_character else "🔘 Browsing by Variant", toggle, PRIMARY)
  total = sum(map(len, groups.values()))
  summary = f"**{len(groups)} Character{'s' if len(groups) != 1 else ''} • {total} Wishlisted Variant{'s' if total != 1 else ''}**"
  if not s.by_character:
    p.add_text(f"{summary}\nSelect a Variant to view its card and manage your Wishlist.")
    keys = [k for items in groups.values() for k in items]
    await variants(view, keys, "My Wishlist • Variants", actions=(browse,))
    view.shared_keys = tuple(keys)
    view.post_title = "My Wishlist • Variants"
    p.add_row(add)
    p.add_row(settings_button, assess)
    return
  keys = [items[0] if len(items) == 1 and items[0] in r.wishes else default_portrait(group)
          for group, items in groups.items()]
  page, here = page_items(view, keys)
  view.shared_keys = tuple(keys)
  view.post_title = "My Wishlist"
  counts = {k: len(groups[family(k)]) for k in here}
  p.add_text(f"{summary}\nSelect a Character to manage your Wishlist.")
  gaps = missing_counts(r, here)
  if here:
    legend = ["✨ marks Wishlisted Characters.", "🟣 counts indicate the number of Wishlisted Variants."]
    if gaps:
      legend.append(MISSING_LEGEND)
    view.legend(*legend)
  labels = [character_label(k) for k in here]
  await view.picture(", ".join(f"{character_label(k)} ×{counts[k]}" for k in here), art.roster,
                     here, labels, "My Wishlist", f"{view.i.user.display_name} / Page {page+1}",
                     set(here), None, (), set(here), counts, None, "#c7a4ff", (), None, gaps)

  def detail(k):
    group = family(k)
    if "any:" + group in r.wishes:
      return "Any Variant • Includes additional copies"
    if "missing:" + group in r.wishes:
      return f"{counts[k]} Wishlisted • Includes additional copies"
    return name(k) if counts[k] == 1 else f"{counts[k]} specific variants"

  p.add_row(browse)
  view.sort_menu()
  view.choose("Select a Character", [option(k, character_label(k), detail(k)) for k in here],
              lambda k: character_screen(s, k), label="Character", remember=False)
  if len(keys) > 20:
    view.pages(len(keys))
  p.add_row(add)
  p.add_row(settings_button, assess)


def wishlist_home(screen, *, fallback=None):
  from .hub import Screen
  while screen and screen.kind != "wishlist":
    screen = screen.back
  return screen or fallback or Screen().child("wishlist")


async def variants(view, keys, title, *, program_menu=None, actions=()):
  from .hub import option
  s, r = view.s, view.r

  def add_actions():
    if actions:
      view.panel.add_row(*actions)
    if s.kind == "wish_find" and "missing:" + s.group in r.wishes:
      view.panel.add_notices("**All Missing** keeps acquired matches on your Wishlist for extra copies.")

  page, here = page_items(view, keys)
  if not here:
    await view.picture("No Results", art.no_results)
    add_actions()
    if s.kind == "wish_find":
      view.search_controls()
    return
  wishes = {k for k in here if r.wants(k)}
  primes = set(r.prime.values()).intersection(here)
  legend = []
  if primes:
    legend.append("⭐ marks your Prime.")
  if wishes:
    legend.append("✨ marks Variants on your Wishlist.")
  view.legend(*legend)
  captions = [name(k) for k in here]
  view.match_count = len(keys)
  if s.group:
    size = len(FAMILIES[s.group])
    detail = f"{size-len(missing(r, s.group))}/{size} owned / Page {page+1}"
  else:
    detail = f"{len(keys)} Wishlisted / Page {page+1}"
  await view.picture(", ".join(captions), art.roster, here, captions, title, detail, {k for k in here if not r.count(k)}, None, primes, wishes)
  if s.kind == "wish_find":
    view.shared_keys = tuple(keys)
    view.post_title = f"Wishlist • {character_label(keys[0])}"
  add_actions()
  if program_menu:
    program_menu()
  if s.kind == "wish_find":
    view.search_controls()
  else:
    view.sort_menu(compact=program_menu is not None)
  view.choose("Select a Variant", [option(k, name(k), ("✨ " if r.wants(k) else "") + rarity_label(CARDS[k]["rarity"]))
                                for k in here], lambda k: s.child("detail", key=k), label="Variant", remember=False)
  if len(keys) > 20:
    view.pages(len(keys))


def character_screen(screen, key, **filters):
  group = family(key)
  if len(FAMILIES[group]) == 1:
    return screen.child("detail", key=key, owned_only=False)
  return screen.child("wish_find", group=group, **filters)


async def find(view):
  s, r, p = view.s, view.r, view.panel
  group = s.group
  pool = [k for k in FAMILIES[group] if k != CAPTAIN]
  saved = sum(r.wants(k) for k in pool)
  size = len(FAMILIES[group])
  await view.section_header("Wishlist", character_label(FAMILIES[group][0]), page_title=True)
  summary = f"**{size-len(missing(r, group))}/{size} collected • {saved} Wishlisted**" if size > 1 else ""
  if not pool:
    p.add_notices("You already own this Holo." if size == 1 else "You already own every Variant of this Character.")
    return
  if summary:
    p.add_text(summary.strip())
  actions = []
  if saved:
    actions.append(view.go("Remove All", s.child("wish_clear", group=group), discord.ButtonStyle.danger))
  if not s.back or s.back.kind != "grid" or s.back.group != group:
    actions.append(view.go("Manage Character", s.child("grid", mode="catalog", group=group, owned_only=False)))
  await variants(view, [k for k in pool if s.accepts(k)], "Character Variants", actions=actions)
  any_saved = "any:" + group in r.wishes
  all_saved = "missing:" + group in r.wishes
  hints = []
  if any_saved:
    hints.append("**Any Variant** stays active for additional copies.")
  controls = []
  if size > 1 and not any_saved:
    if saved:
      hints.append("A Character Wishlist entry replaces existing entries for this Character, including Variants hidden by filters.")
    def track(prefix):
      return view.update(s, "wish", target=prefix + group, example=pool[0], remove=False)
    hints.append("**Any Variant** includes owned Variants.")
    controls.append(view.go("Wishlist Any Variant", track("any:"), PRIMARY))
    if not all_saved and missing(r, group):
      hints.append("**All Missing** keeps tracking each missing Variant after acquisition.")
      controls.append(view.go("Wishlist All Missing", track("missing:"), PRIMARY))
  if hints:
    p.add_notices(" ".join(hints))
  if controls:
    p.add_row(*controls)


async def clear(view):
  s, p = view.s, view.panel
  pub.heading(p, "Remove from Wishlist")
  p.add_text(f"Remove all Wishlist entries for **{character_label(FAMILIES[s.group][0])}**, including variants hidden by filters?")
  p.add_row(view.go("Remove All", view.update(wishlist_home(s), "clear_character_wishes", group=s.group),
                    discord.ButtonStyle.danger), view.go("Cancel", s.back))


async def guide(view):
  from .hub import DECK, destination, option
  s, p = view.s, view.panel
  wanted = [k for items in tracked(view.r).values() for k in items]
  pub.heading(p, "Assess Programs")
  if not wanted:
    p.add_text("Your Wishlist is empty.")
    return
  pools = {key: [k for k in wanted if key == "all" or key in memberships(k)] for key in PROGRAMS}
  ranked = sorted((k for k in pools if k != "all" and pools[k]), key=lambda k: -len(pools[k]))
  preview = s.mode == "preview" and bool(pools[s.program])

  def line(k):
    return f"`{PROGRAMS[k][0]}` • {len(pools[k])}"

  def select_program(key):
    if s.mode == "preview":
      return replace(s, program=key, page=0)
    return s.child("wish_programs", program=key, mode="preview")

  def program_menu():
    choices = [option(k, PROGRAMS[k][0], f"{len(pools[k])} Wishlisted", preview and s.program == k)
               for k in ["all", *ranked]]
    view.choose("Select a Program", choices, select_program, label="Programs", remember=False)

  if not preview:
    p.add_text("Select a Program to preview Wishlisted Variants. A Variant can appear in several Programs.")
    if ranked:
      p.add_notices("### Wishlisted Variants\n" + "\n".join(map(line, ranked)))
    p.add_notices("### Full Catalog\n" + line("all"))
    program_menu()
  else:
    p.add_text(f"**Program**: `{PROGRAMS[s.program][0]}`")
    await variants(view, pools[s.program], "Wishlisted Variants", program_menu=program_menu)
    p.add_row(view.go("Open The Arch", s.child("arch", program=s.program),
                      PRIMARY, disabled=not destination(view.i, DECK)))
    p.add_row(view.go("All Programs", s.back))


TRADE_OPTIONS = {
  "open": ("🔓 Any Copy", "Crewmates can request your last copy, including a Prime."),
  "spares": ("🔑 Duplicates Only", "Crewmates can request extras. You can still offer your last copy."),
  "locked": ("🔒 Locked", "Prevent offers and requests for every copy."),
}


async def settings(view):
  from .hub import option
  s, r, p = view.s, view.r, view.panel
  pub.heading(p, "Wishlist Settings")
  help_text = {
    "defaults": "**⚙️ Use My Defaults** follows the individual Character's setting. If none is configured, "
                "your **Incoming Variant Preferences** apply.",
    "spares": "**🔑 Duplicates Only** lets crewmates request extra copies of incoming Wishlisted Holos. "
              "You can still offer your last copy.",
    "locked": "**🔒 Locked** prevents you from offering these Holos or receiving requests for them, "
              "even if your default is Any Copy.",
    "open": "**🔓 Any Copy** lets crewmates request any copy, including your last copy or a Prime.",
  }
  p.add_text("## Incoming Wishlisted Holos\nWhen you acquire a Wishlisted Variant you don’t currently own, it becomes a 👑 Favorite. "
             "Additional copies keep your existing Favorite and trade settings.\n\n"
             f"> {help_text[r.wishlist_trade]}\n\n"
             "Characters set to 🔒 Locked stay locked when you receive a Wishlist Holo.\n\n"
             "-# These preferences apply to future acquisitions only.")
  choices = {
    "defaults": ("⚙️ Use My Defaults", "Use the Character setting, then your Incoming Variant preference."),
    **TRADE_OPTIONS,
  }
  view.choose("Incoming Wishlisted Holos",
              [option(k, label, desc, k == r.wishlist_trade) for k, (label, desc) in choices.items()],
              lambda value: view.update(s, "wishlist_trade", value=value), remember=False)
  p.add_separator()
  variant_help = {
    "open": help_text["open"],
    "spares": "**🔑 Duplicates Only** lets crewmates request extra copies. You can still offer your last copy.",
    "locked": "**🔒 Locked** prevents offers and requests for every copy until you change the Variant's availability.",
  }
  p.add_text("## Incoming Variant Preferences\nChoose the default trade availability when you acquire a Variant "
             "you don't currently own.\n\n"
             f"> {variant_help[r.new_trade]}\n\n"
             "Character settings and Wishlist preferences take priority. Additional copies keep the Variant's current setting.\n\n"
             "-# These preferences apply to future acquisitions only.")
  view.choose("Default trade availability", [option(k, label, desc, k == r.new_trade)
              for k, (label, desc) in TRADE_OPTIONS.items()],
              lambda value: view.update(s, "new_trade", value=value), remember=False)
  p.add_row(view.go("Open Bulk Actions", s.child("bulk_availability"), PRIMARY))


CATEGORIES = {
  "favorite": "👑 Favorites", "!favorite": "Non-Favorites",
  "prime": "⭐ Primes", "!prime": "Non-Primes",
  "matched": "✨ Acquired from Wishlist", "!matched": "Not Acquired from Wishlist",
  "assigned": "Assigned to Bridge Crew or Dustbuster Club", "!assigned": "Unassigned",
  "enhanced": "Enhanced", "!enhanced": "Unenhanced",
}
COPIES = {"single": "Single Copies", "duplicates": "Duplicates"}
AVAILABILITY = {k: label for k, (label, _) in TRADE_OPTIONS.items()}


COLLECTION_FIELDS = {
  "favorite": "Favorites", "prime": "Primes", "matched": "Wishlist History",
  "assigned": "Assignments", "enhanced": "Enhancements",
}


async def open_filters(view, interaction, collection):
  from .hub import SERIES_NAMES, option
  s = view.s
  inputs, menus = [], {}

  def menu(field, label, choices, maximum=None):
    current = s.picks.get("categories" if collection else field, ())
    if isinstance(current, str):
      current = (current,)
    select = discord.ui.Select(
      required=False, min_values=0, max_values=maximum or len(choices), placeholder="Any • Optional",
      options=[option(k, text, selected=k in current) for k, text in choices.items()])
    menus[field] = select
    inputs.append(discord.ui.Label(label, select))

  if collection:
    for field, label in COLLECTION_FIELDS.items():
      menu(field, label, {k: CATEGORIES[k] for k in (field, "!" + field)}, 1)
  else:
    menu("availability", "Current Availability • Match any", AVAILABILITY)
    menu("copies", "Copies Owned", COPIES, 1)
    menu("rarity", "Rarity • Match any", {k: rarity_label(k) for k in RARITIES if k != "Special"})
    menu("series", "Series • Match any", {k: f"{k} • {v}" for k, v in sorted(SERIES_NAMES.items())})

  def apply():
    filters = dict(s.picks)
    if collection:
      filters.pop("categories", None)
      categories = tuple(m.values[0] for m in menus.values() if m.values)
      if categories:
        filters["categories"] = categories
    else:
      for field, select in menus.items():
        filters.pop(field, None)
        if select.values:
          filters[field] = select.values[0] if field == "copies" else tuple(select.values)
    return replace(s, picks=filters, mode="protected", page=0)

  await view.show_form(interaction, "Collection Filters" if collection else "Holo Filters", inputs, apply)


LEGEND = "-# Legend: 🔓 Any Copy • 🔑 Duplicates Only • 🔒 Locked • 🟡 Copies owned"


async def availability_grid(view, rows, title="Current Availability"):
  if not rows:
    await view.picture("No matching Holos", art.no_results)
    return
  view.panel.add_separator()
  view.panel.add_text(LEGEND)
  view.panel.add_separator()
  keys = sorted(rows, key=lambda k: (name(k).casefold(), k))
  page = min(view.s.page, (len(keys) - 1) // 20)
  here = keys[20*page:20*page+20]
  detail = f"{len(keys):,} Variant{'s' if len(keys) != 1 else ''} / Page {page+1}"
  await view.picture(", ".join(map(name, here)), art.roster, here, list(map(name, here)), title, detail, (),
                     {k: rows[k][1] for k in here}, (), (), None, {k: [rows[k][0]] for k in here})
  if title == "Current Availability":
    view.panel.add_text("-# The grid shows current availability and the number of copies you own.")


async def bulk_result(view):
  s, r, p = view.s, view.r, view.panel
  pub.heading(p, "Bulk Availability Actions")
  rows = {k: (flag, r.count(k)) for k, flag in r.bulk_targets(True).items() if k in s.picks}
  n = len(s.picks)
  p.add_text(f"## Changes Applied\nUpdated **{n:,}** Variant{'s' if n != 1 else ''} to **{AVAILABILITY[s.key]}**."
             "\n\n-# The grid shows the updated Variants with their current availability and copy counts.")
  await availability_grid(view, rows, "Updated Availability")
  view.pages(len(rows))
  p.add_row(view.go("Return to Filters", s.back, PRIMARY))


def search_summary(query):
  return f"Search: `{query.replace('`', 'ˋ')}`"


def availability_controls(view, *, has_matches=True):
  from .hub import button, option
  s, p = view.s, view.panel
  filters = s.picks
  categories = filters.get("categories", ())
  lines = [CATEGORIES[k] for k in categories]
  query = filters.get("query", "")
  if query:
    lines.append(search_summary(query))
  for field, labels in (("availability", AVAILABILITY), ("rarity", {}), ("series", {})):
    if filters.get(field):
      lines.append(" or ".join(labels.get(k, k) for k in filters[field]))
  if filters.get("copies"):
    lines.append(COPIES[filters["copies"]])
  p.add_notices("**Filters:** " + (" • ".join(lines) or "All Holos") +
                "\n\n-# Combine filters to narrow the list. Select Any Copy and Duplicates Only for all unlocked Holos.")

  if "matched" in categories or "!matched" in categories:
    p.add_text("-# Acquired from Wishlist includes Variants received while Wishlisted, even if you later removed them from your Wishlist.")

  async def collection_filters(i):
    await open_filters(view, i, True)

  async def holo_filters(i):
    await open_filters(view, i, False)

  def search(value):
    updated = dict(filters)
    if value:
      updated["query"] = value
    else:
      updated.pop("query", None)
    return replace(s, picks=updated, mode="protected", page=0)

  reset = replace(s, picks={}, key="", mode="protected", page=0)
  discord.ui.Container.add_item(p, discord.ui.ActionRow(
    view.go("Clear", reset, disabled=not (filters or s.key)),
    view.prompt("Search", "Name, trait, series, or rarity • Blank clears", query, search),
    button("Collection Filters", collection_filters), button("Holo Filters", holo_filters)))
  if not has_matches:
    return
  view.choose("Select Trade Availability", [option(k, label, desc, k == s.key)
              for k, (label, desc) in TRADE_OPTIONS.items()],
              lambda value: replace(s, key=value, page=0, mode="protected"),
              label="New Availability", remember=False)


async def bulk_availability(view):
  s, r, p = view.s, view.r, view.panel
  pub.heading(p, "Bulk Availability Actions")
  flags = list(r.bulk_targets(True).values())
  p.add_text("Change trade availability for Holos you already own. Future preferences and Favorites stay unchanged.\n\n"
             "**Collection Availability:** " + " • ".join(f"{label}: {flags.count(k):,}" for k, label in AVAILABILITY.items()))
  if not flags:
    p.add_notices("No tradable Variants yet.")
    await availability_grid(view, {})
    return
  matches = await db.availability_targets(r, s.picks)
  if not matches:
    p.add_notices("No owned Variants match these filters.")
    await availability_grid(view, matches)
    availability_controls(view, has_matches=False)
    return
  total = len(matches)
  copies = sum(count for _, count in matches.values())
  summary = f"**{total:,}** Variant{'s' if total != 1 else ''} • **{copies:,}** Holo{'s' if copies != 1 else ''}"
  if not s.key:
    p.add_notices(summary)
    await availability_grid(view, matches)
    availability_controls(view)
    view.pages(len(matches))
    return

  include = s.mode == "include_locked"
  changes = db.availability_changes(matches, s.key, include)
  locked = sum(flag == "locked" for flag, _ in matches.values()) if s.key != "locked" else 0
  changed = len(changes)
  affected = sum(count for _, count in changes.values())
  lines = ["## Proposed Changes"]
  for flag, label in AVAILABILITY.items():
    number = sum(old == flag for old, _ in changes.values())
    if number:
      lines.append(f"**Modification:** {label} → {AVAILABILITY[s.key]} • {number:,}")
  lines.append(summary + " matched")
  lines.append(f"**{changed:,}** Variant{'s' if changed != 1 else ''} • "
               f"**{affected:,}** Holo{'s' if affected != 1 else ''} will change")
  lines.append("")
  unchanged = sum(flag == s.key for flag, _ in matches.values())
  if unchanged:
    lines.append(f"-# {unchanged:,} already set to {AVAILABILITY[s.key]}.")
  if locked:
    lines.append(f"⚠️ This will unlock **{locked:,}** Variant{'s' if locked != 1 else ''}, including any Wishlist locks."
                 if include else f"-# Existing locks protected • {locked:,}")
  p.add_notices("\n".join(lines))
  if locked:
    toggle = replace(s, mode="protected" if include else "include_locked", page=0)
    p.add_row(view.go("Exclude Locked" if include else f"Include Locked ({locked:,})", toggle))
  await availability_grid(view, changes or matches)
  availability_controls(view)
  if changes:
    p.add_notices("-# Changes apply to every page. Pending trades that become invalid will be automatically cancelled.")

    label = f"Apply to {changed:,} Variant{'s' if changed != 1 else ''}"
    preview = s.child("bulk_confirm", key=s.key, picks=changes)
    style = discord.ButtonStyle.danger if locked and include else PRIMARY
    p.add_row(view.go(label, preview, style))
  view.pages(len(changes or matches))


def save_availability(origin, changes):
  async def save(i):
    await db.edit(i.user.id, "bulk_trade", value=origin.key, filters=origin.picks,
                  include_locked=origin.mode == "include_locked", expected=changes)
    reset = replace(origin, key="", page=0, mode="protected")
    return reset.child("bulk_result", key=origin.key, picks=dict.fromkeys(changes)), ""

  return save


async def bulk_confirm(view):
  s, p = view.s, view.panel
  pub.heading(p, "Confirm Bulk Availability")
  changes = s.picks
  locked = sum(flag == "locked" for flag, _ in changes.values())
  proposed = {k: (s.key, count) for k, (_, count) in changes.items()}
  n = len(proposed)
  summary = f"Apply this change to **{n:,}** Variant{'s' if n != 1 else ''}?"
  if s.key == "locked" or (s.key == "spares" and any(flag == "open" for flag, _ in changes.values())):
    summary += "\n\n⚠️ Pending trades that become invalid will be automatically cancelled."
  if s.back.picks.get("query"):
    summary += "\n" + search_summary(s.back.picks["query"])
  if locked:
    summary += (f"\n\n⚠️ This will remove **{locked:,}** existing lock{'s' if locked != 1 else ''}, "
                "including any Wishlist locks.")
  p.add_text(f"## {AVAILABILITY[s.key]}\n{TRADE_OPTIONS[s.key][1]}\n\n{summary}\n\n"
             "-# The grid shows availability after confirmation. Changes apply to every page.")
  await availability_grid(view, proposed, "Proposed Availability")
  view.pages(len(proposed))
  p.add_row(view.go("Cancel", s.back, discord.ButtonStyle.secondary),
            view.go("Confirm Changes", save_availability(s.back, changes), discord.ButtonStyle.danger))


async def confirm_wishes(view):
  s, p = view.s, view.panel
  origin = s.back
  targets = tuple(s.picks)
  groups = len({family(k) for k in targets})
  count = len(targets)
  summary = (f"**{groups:,}** Character{'s' if groups != 1 else ''} • "
             f"**{count:,}** Variant{'s' if count != 1 else ''}")
  filters = []
  if origin.query:
    from .hub import SEARCH_FIELDS
    field = SEARCH_FIELDS.get(origin.search_by, origin.search_by.title())
    filters.append(f"{field}: {origin.query.replace('`', 'ˋ')}")
  filters.extend(", ".join(values) for values in (origin.series, origin.rarity) if values)
  scope = " • ".join(f"`{value}`" for value in filters) or "`Entire catalog • No filters`"
  await view.section_header("Wishlist")
  pub.heading(p, "Add All To Wishlist")
  applies = summary.replace("**", "`")
  p.add_text(f"**Applies to:** {applies}\n**Filters:** {scope}")
  p.add_separator()
  p.add_text("Add these Variants from **all pages** to your Wishlist? "
             "Owned Variants are included for extra copies. Existing entries are skipped. Each Variant is tracked individually.")

  async def confirm(i):
    await db.edit(i.user.id, "wish", additions=targets, remove=False)
    return origin, f"Added to your Wishlist • {summary}"

  p.add_row(view.go("Cancel", origin), view.go("Confirm Additions", confirm, PRIMARY))


SCREENS = {"wish_add_all": confirm_wishes, "bulk_confirm": bulk_confirm, "bulk_result": bulk_result, "wish_clear": clear, "wish_settings": settings, "bulk_availability": bulk_availability,
           "wishlist": home, "wish_find": find, "wish_programs": guide}
