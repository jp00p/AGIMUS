"""Private Holo wishes, discovery and Program coverage."""
from dataclasses import replace

import discord

from queries import holodeck as db
from rendering.holodeck import cards as art
from services.holodeck.catalog import CAPTAIN, CARDS, FAMILIES, PROGRAMS, family, memberships, name, rarity_label
from . import public as pub

PRIMARY = discord.ButtonStyle.primary


def missing(roster, group):
  return [k for k in FAMILIES[group] if k != CAPTAIN and not roster.count(k)]


def tracked(r):
  groups = {}
  for k in CARDS:
    if k != CAPTAIN and not r.count(k) and r.wants(k):
      groups.setdefault(family(k), []).append(k)
  return groups


def page_items(view, keys):
  view.sort_grid(keys)
  page = min(view.s.page, max(0, (len(keys)-1)//20))
  return page, keys[20*page:20*page+20]


async def home(view):
  from .hub import BAZAAR, character_label, default_portrait, destination, option, trading
  s, r, p = view.s, view.r, view.panel
  await view.section_header("Wishlist")
  groups = tracked(r)
  add = view.go("Find Holos", s.child("grid", mode="catalog", by_character=True, wish_browse=True), PRIMARY)
  settings_button = view.go("Wishlist Settings", s.child("wish_settings"))
  if not groups:
    p.add_text("## Your Wishlist is Empty\nAdd a character or variant to find trading partners and Programs that can generate it.")
    p.add_row(add)
    p.add_row(settings_button)
    return
  keys = [items[0] if len(items) == 1 and items[0] in r.wishes else default_portrait(group)
          for group, items in groups.items()]
  page, here = page_items(view, keys)
  counts = {k: len(groups[family(k)]) for k in here}
  total = sum(map(len, groups.values()))
  p.add_text(f"**{len(keys)} Character{'s' if len(keys) != 1 else ''} • {total} Matching Variant{'s' if total != 1 else ''}**\n"
             "Choose a character to edit your wishes.\n\n-# Legend: 🟣 counts indicate missing variants that match.")
  labels = [character_label(k) for k in here]
  await view.picture(", ".join(f"{character_label(k)} ×{counts[k]}" for k in here), art.roster,
                     here, labels, "My Wishlist", f"{view.i.user.display_name} / Page {page+1}",
                     set(here), None, (), set(here), counts, None, "#c7a4ff")

  def detail(k):
    group = family(k)
    if "any:" + group in r.wishes:
      return "Any Variant • First one completes this wish"
    if "missing:" + group in r.wishes:
      return f"All Missing • {counts[k]} remaining"
    return name(k) if counts[k] == 1 else f"{counts[k]} specific variants"

  view.choose("Choose a Character", [option(k, character_label(k), detail(k)) for k in here],
              lambda k: s.child("wish_find", group=family(k)), label="Character", remember=False)
  view.sort_menu()
  if len(keys) > 20:
    view.pages(len(keys))
  available = destination(view.i, BAZAAR) and await trading.member_matches(view)
  p.add_row(add, view.go("View Wishlist Matches", s.child("trade_matches"), PRIMARY, disabled=not available))
  p.add_row(view.go("Assess Programs", s.child("wish_programs")), settings_button)


def wishlist_home(screen):
  from .hub import Screen
  while screen and screen.kind != "wishlist":
    screen = screen.back
  return screen or Screen().child("wishlist")


async def variants(view, keys, title):
  from .hub import option
  s, r = view.s, view.r
  page, here = page_items(view, keys)
  if not here:
    await view.picture("No Results", art.no_results)
    return
  captions = [name(k) for k in here]
  await view.picture(", ".join(captions), art.roster, here, captions, title,
                     art.grid_detail(view.i.user.display_name, len(keys), page), set(here), None, (),
                     {k for k in here if r.wants(k)})
  view.choose("Choose a Variant", [option(k, name(k), ("✨ " if r.wants(k) else "") + rarity_label(CARDS[k]["rarity"]))
                                for k in here], lambda k: s.child("wish_edit", key=k), remember=False)
  view.sort_menu()
  if len(keys) > 20:
    view.pages(len(keys))


async def find(view):
  from .hub import SEARCH_FIELDS, matches
  s, r, p = view.s, view.r, view.panel
  group = s.group
  pool = missing(r, group)
  saved = sum(r.wants(k) for k in pool)
  size = len(FAMILIES[group])
  await view.section_header("Wishlist", group)
  summary = f"**{size-len(pool)}/{size} collected • {saved} matching**" if size > 1 else ""
  if not pool:
    p.add_notices("You already own this Holo." if size == 1 else "You already own every variant of this character.")
    return
  if s.query:
    summary += f"\n**Active search • {SEARCH_FIELDS[s.search_by]}**: {discord.utils.escape_markdown(s.query)}"
  if size > 1:
    summary += "\n\n-# Legend: ✨ marks variants on your Wishlist."
  if summary:
    p.add_text(summary.strip())
  if size == 1:
    key = pool[0]
    await view.picture(name(key), art.single, key)
    if saved:
      p.add_row(view.go("Remove from Wishlist", view.update(s, "clear_character_wishes", group=group)))
    else:
      p.add_row(view.go("Wishlist this Holo", view.update(s, "wish", target=key, example=key, remove=False), PRIMARY))
    p.add_row(view.go("My Wishlist", wishlist_home(s)))
    return
  await variants(view, [k for k in pool if not s.query or matches(k, s.query, s.search_by)], "Missing Variants")
  actions = []
  if s.query:
    actions.append(view.go("Clear Filters", replace(s, query="", search_by="all", page=0, picks={})))
  any_saved = "any:" + group in r.wishes
  all_saved = "missing:" + group in r.wishes
  hints = []
  if any_saved:
    hints.append("**Any Variant** clears when you collect your first variant.")
  elif all_saved:
    hints.append("**All Missing** tracks every missing variant until the set is complete.")
  controls = []
  if size > 1 and not all_saved:
    if saved:
      hints.append("A character wish replaces your current wishes for this character, including filtered variants.")
    def track(prefix):
      return view.update(s, "wish", target=prefix + group, example=pool[0], remove=False)
    if len(pool) == size and not any_saved:
      hints.append("**Any Variant** needs just one.")
      controls.append(view.go("Wishlist Any Variant", track("any:"), PRIMARY))
    hints.append("**All Missing** tracks the full set, including filtered variants.")
    controls.append(view.go("Wishlist All Missing", track("missing:"), PRIMARY))
  if hints:
    p.add_notices(" ".join(hints))
  if controls:
    p.add_row(*controls)
  if saved:
    actions.append(view.go("Remove All", s.child("wish_clear", group=group), discord.ButtonStyle.danger))
  actions.append(view.go("My Wishlist", wishlist_home(s)))
  p.add_row(*actions)


async def clear(view):
  s, p = view.s, view.panel
  pub.heading(p, "Remove from Wishlist")
  p.add_text(f"Remove all Wishlist entries for **{s.group}**, including variants hidden by filters?")
  p.add_row(view.go("Remove All", view.update(wishlist_home(s), "clear_character_wishes", group=s.group),
                    discord.ButtonStyle.danger), view.go("Cancel", s.back))


async def edit(view):
  s, r, p = view.s, view.r, view.panel
  group = family(s.key)
  pub.heading(p, "Wishlist: " + group)
  if r.count(s.key):
    p.add_text(f"You already own **{name(s.key)}**.")
  else:
    await view.picture(name(s.key), art.single, s.key)
    if "any:" + group in r.wishes:
      p.add_notices("Any variant completes this wish. Manage it on the character screen.")
    else:
      saved = r.wants(s.key)
      if "missing:" + group in r.wishes:
        p.add_notices("Removing this variant keeps the others as individual wishes.")
      p.add_row(view.go("Remove from Wishlist" if saved else "Add to Wishlist",
                        view.update(s, "wish", target=s.key, example=s.key, remove=saved),
                        discord.ButtonStyle.secondary if saved else PRIMARY))
    if not s.back or s.back.kind != "wish_find":
      p.add_row(view.go("Manage Character", s.child("wish_find", group=group)))
  p.add_row(view.go("My Wishlist", wishlist_home(s)))


async def guide(view):
  from .hub import DECK, destination, option
  s, p = view.s, view.panel
  wanted = [k for items in tracked(view.r).values() for k in items]
  pub.heading(p, "Assess Programs")
  if not wanted:
    p.add_text("Your Wishlist is empty.")
    return
  pools = {key: [k for k in wanted if key == "all" or key in memberships(k)] for key in PROGRAMS}
  order = sorted((k for k in pools if k != "all" and pools[k]), key=lambda k: -len(pools[k])) + ["all"]
  def line(k):
    return f"`{PROGRAMS[k][0]}` • {len(pools[k])}"
  if s.mode != "preview" or not pools[s.program]:
    p.add_text("Choose a Program to preview matching variants. A variant can appear in several Programs.")
    if len(order) > 1:
      p.add_notices("### Matching Variants\n" + "\n".join(map(line, order[:-1])))
    p.add_notices("### Full Catalog\n" + line("all"))
  else:
    p.add_text(f"**Program**: `{PROGRAMS[s.program][0]}`\n\n-# Legend: ✨ marks variants on your Wishlist.")
    await variants(view, pools[s.program], "Wishlist Matches")
  view.choose("Choose a Program", [option(k, PROGRAMS[k][0], f"{len(pools[k])} matching",
                                         s.mode == "preview" and s.program == k) for k in order],
              lambda k: replace(s, program=k, mode="preview", page=0), remember=False)
  if s.mode == "preview" and pools[s.program]:
    p.add_row(view.go("Open The Arch", s.child("arch", program=s.program, picks={"Select a Program": s.program}),
                      PRIMARY, disabled=not destination(view.i, DECK)))
    p.add_row(view.go("All Programs", replace(s, mode="prime", page=0)))


TRADE_OPTIONS = {
  "spares": ("🔑 Duplicates Only", "Keep one copy. You can still offer your last copy."),
  "open": ("🔓 Any Copy", "Allow requests for your last copy, including a Prime."),
  "locked": ("🔒 Locked", "Prevent offers and requests for every copy."),
}


async def settings(view):
  from .hub import option
  s, r, p = view.s, view.r, view.panel
  pub.heading(p, "Wishlist Settings")
  p.add_text("### Wishlist Trade Preference\nChoose how to handle new Wishlist matches. "
             "Locked characters stay locked. Existing variants keep their settings.")
  choices = {
    "spares": ("🔑 Duplicates Only", "Others can request extras. You can still offer your last copy."),
    "locked": TRADE_OPTIONS["locked"],
    "defaults": ("Use My Defaults", "Use the character default or, if unset, your New Variants setting."),
  }
  view.choose("Choose a Wishlist trade preference",
              [option(k, label, desc, k == r.wishlist_trade) for k, (label, desc) in choices.items()],
              lambda value: view.update(s, "wishlist_trade", value=value), remember=False)
  p.add_separator()
  p.add_text("### New Variants\nThis default applies when no character or Wishlist preference overrides it.")
  view.choose("Default trade availability", [option(k,label,desc,k == r.new_trade)
              for k,(label,desc) in TRADE_OPTIONS.items()],
              lambda value: view.update(s,"new_trade",value=value), remember=False)
  all_flags = r.bulk_targets(True)
  p.add_notices("### Bulk Trade Settings\n" +
                " • ".join(f"**{label}** {list(all_flags.values()).count(k)}" for k,(label,_) in TRADE_OPTIONS.items()) +
                "\n\nChoose how crewmates can request your current Holos. Review how many variants will change before applying.")
  if all_flags:
    view.choose("Change trade availability", [option(k,label,desc) for k,(label,desc) in TRADE_OPTIONS.items()],
                lambda value: s.child("wish_confirm", key=value), remember=False)
  else:
    p.add_text("No tradable variants yet.")


async def confirm_trade(view):
  s, r, p = view.s, view.r, view.panel
  label, desc = TRADE_OPTIONS[s.key]
  pub.heading(p, "Review Trade Settings")
  all_flags = r.bulk_targets(True)
  unlocked = r.bulk_targets()
  locked = len(all_flags)-len(unlocked)
  p.add_text(f"## {label}\n{desc}\n\n**{len(unlocked)}** unlocked variants • **{locked}** locked variants. "
             "This only changes your current collection. Pending trades are checked again at acceptance.")

  def apply(button, targets, style, *, include_locked=False, unwishlisted=False):
    changed = sum(v != s.key for v in targets.values())

    async def save(i):
      await db.edit(i.user.id, "bulk_trade", value=s.key, include_locked=include_locked,
                    unwishlisted=unwishlisted, expected=targets)
      return s.back, f"Updated **{changed}** variant{'s' if changed != 1 else ''} to **{label}**."

    return view.go(f"{button} ({changed})", save, style, disabled=not changed)

  buttons = [apply("Apply to Unlocked", unlocked, PRIMARY)]
  if s.key != "locked" and locked:
    p.add_notices("⚠️ **Apply to All** removes every existing lock, including automatic Wishlist locks.")
    buttons.append(apply("Apply to All", all_flags, discord.ButtonStyle.danger, include_locked=True))
  p.add_row(*buttons)

  others = await db.preview_unwishlisted(r)
  note = "**Apply to Unwishlisted** skips variants you previously received as Wishlist matches."
  unlocks = sum(flag == "locked" for flag in others.values()) if s.key != "locked" else 0
  if unlocks:
    note += f"\n\n⚠️ This will unlock **{unlocks}** other variant{'s' if unlocks != 1 else ''}."
  p.add_notices(note)
  style = discord.ButtonStyle.danger if unlocks else discord.ButtonStyle.secondary
  p.add_row(apply("Apply to Unwishlisted", others, style, include_locked=True, unwishlisted=True))


SCREENS = {"wish_clear": clear, "wish_settings": settings, "wish_confirm": confirm_trade, "wishlist": home, "wish_find": find, "wish_edit": edit, "wish_programs": guide}
