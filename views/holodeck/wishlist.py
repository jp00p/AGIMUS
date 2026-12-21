"""Private Holo wishes, discovery and Program coverage."""
from dataclasses import replace

import discord

from queries import holodeck as db
from rendering.holodeck import cards as art
from services.holodeck.catalog import CAPTAIN, CARDS, FAMILIES, PROGRAMS, family, memberships, name, rarity_label
from . import public as pub

PRIMARY = discord.ButtonStyle.primary


def wish_label(target, example):
  if target.startswith("any:"):
    return f"{family(example)}: Any variant"
  if target.startswith("missing:"):
    return f"{family(example)}: All missing variants"
  return name(example)


def missing(roster, group):
  return [k for k in FAMILIES[group] if k != CAPTAIN and not roster.count(k)]


def search(view, screen):
  return view.prompt("Find a Holo", "Character, variant, series, trait, or rarity", screen.query,
                     lambda q: replace(screen, page=0, query=q))


async def home(view):
  from .hub import option
  s, r, p = view.s, view.r, view.panel
  await view.picture("Wishlist", art.banner, "Wishlist")
  p.add_text("Keep track of the Holos you're looking for. Entries clear automatically as you complete them. "
             "When you request a trade, matching Holos appear first.")
  p.add_text("**This Variant**: Only the exact Holo counts.\n"
             "**Any Variant**: The first version of a character you don't own counts.\n"
             "**All Missing**: Keep tracking the character until you own every variant.")
  entries = sorted(r.wishes.items(), key=lambda pair: (family(pair[1]).casefold(), wish_label(*pair)))
  if entries:
    page = min(s.page, (len(entries)-1)//20)
    here = entries[20*page:20*page+20]
    options, lines = [], []
    for target, example in here:
      label = wish_label(target, example)
      if target == example:
        detail = rarity_label(CARDS[example]["rarity"])
      else:
        detail = f"{len(missing(r, family(example)))} missing"
      options.append(option(target, label, detail))
      display = f"`{detail}`" if target == example else detail
      lines.append(f"**{label}** • {display}")
    p.add_notices(f"### My Wishlist: {len(entries)}\n" + "\n".join(lines))
    view.choose("Review or remove an entry", options, lambda target: s.child("wish_edit", key=r.wishes[target]))
    if len(entries) > 20:
      view.pages(len(entries))
  else:
    p.add_notices("### My Wishlist\nYour Wishlist is empty. Try Find a Holo and search for a favorite like Tasha Yar.")
  find = s.child("wish_find")
  p.add_row(search(view, find), view.go("Browse Missing", find, PRIMARY),
            view.go("Program Guide", s.child("wish_programs"), disabled=not entries))


async def find(view):
  from .hub import matches, option, programs
  s, r, p = view.s, view.r, view.panel
  pub.heading(p, "Wishlist: Find a Holo")
  p.add_text("Only missing Holos appear here. Select a variant to track it or its character. "
             "✨ marks Holos that match your Wishlist.")
  keys = sorted((k for k in CARDS if k != CAPTAIN and not r.count(k)
                 and (s.program == "all" or s.program in memberships(k))
                 and (not s.query or matches(k, s.query))), key=lambda k: (family(k).casefold(), name(k)))
  if s.query:
    p.add_text(f"**Search**: **{discord.utils.escape_markdown(s.query)}**")
  page = min(s.page, max(0, (len(keys)-1)//20))
  here = keys[20*page:20*page+20]
  if here:
    captions = [name(k) for k in here]
    await view.picture(", ".join(captions), art.roster, here, captions, "Wishlist",
                       art.grid_detail(view.i.user.display_name, len(keys), page), set(here))
  else:
    p.add_notices("No missing Holos match. Try another search or clear your filters.")
  view.choose("Filter by Program", programs(s.program), lambda program: replace(s, program=program, page=0))
  view.choose("Choose a Holo", [option(k, name(k), ("✨ " if r.wants(k) else "") + rarity_label(CARDS[k]["rarity"]))
                               for k in here], lambda k: s.child("wish_edit", key=k))
  view.pages(len(keys), search(view, s), view.go("Clear", replace(s, query="", program="all", page=0, picks={}),
                                                disabled=not s.query and s.program == "all"))
  p.add_row(view.go("My Wishlist", s.back, PRIMARY))


async def edit(view):
  from .hub import Screen
  s, r, p = view.s, view.r, view.panel
  group = family(s.key)
  unowned = missing(r, group)
  keys = FAMILIES[group]
  pub.heading(p, "Wishlist: " + group)
  p.add_text(f"**{group}:** {len(keys)-len(unowned)} of {len(keys)} variants collected")
  if s.key in unowned:
    p.add_text(f"## {name(s.key)}\n`{rarity_label(CARDS[s.key]['rarity'])}` • {CARDS[s.key]['series']}")
    await view.picture(name(s.key), art.single, s.key)
    p.add_text("**Available in**: " + " • ".join(PROGRAMS[k][0] for k in ["all", *memberships(s.key)]))
  else:
    p.add_text(f"You already own **{name(s.key)}**.")
  home_screen = (s.back if s.back.kind == "wishlist" else s.back.back if s.back.kind == "wish_find"
                 else Screen().child("wishlist"))
  options = [(s.key, "This Variant", f"Only {name(s.key)} counts.", s.key in unowned),
             ("any:"+group, "Any Variant", f"The first {group} you collect counts.", len(unowned) == len(keys)),
             ("missing:"+group, "All Missing", f"Track every missing {group} until your set is complete.", bool(unowned))]

  def toggle(target, remove):
    async def save(i):
      await db.edit(i.user.id, "wish", target=target, example=s.key, remove=remove)
      action = "Removed" if remove else "Added"
      return s, f"{action}: **{wish_label(target, s.key)}**"
    return save

  controls, hints = [], []
  for target, label, hint, allowed in options:
    saved = target in r.wishes
    if not saved and (not allowed or (target != s.key and len(keys) == 1)):
      continue
    hints.append(f"**{label}**: {hint}")
    controls.append(view.go(("Remove " if saved else "Add ") + label, toggle(target, saved),
                            discord.ButtonStyle.secondary if saved else PRIMARY))
  if controls:
    p.add_notices("\n".join(hints))
    p.add_toggle_row(*controls)
  else:
    p.add_notices("You have every variant of this character.")
  p.add_row(view.go("My Wishlist", home_screen))


async def guide(view):
  from .hub import DECK, destination, option, programs
  s, r, p = view.s, view.r, view.panel
  pub.heading(p, "Wishlist: Program Guide")
  p.add_text("See how many Holos in each Program match your Wishlist. Programs overlap, "
             "and one entry can match several variants.")
  wanted = [k for k in CARDS if k != CAPTAIN and r.wants(k) and not r.count(k)]
  counts = {k: sum(k == "all" or k in memberships(key) for key in wanted) for k in PROGRAMS}
  if not wanted:
    p.add_notices("Your Wishlist is empty. Go back to find a Holo.")
    return
  lines = [f"**{PROGRAMS[k][0]}**: {count}" for k, count in counts.items() if count]
  p.add_notices("### Matching Holos\n" + "\n".join(lines))
  if destination(view.i, DECK):
    view.choose("Open a Program in The Arch", [option(item.value, item.label, item.description)
                                              for item in programs(None, prices=True) if counts[item.value]],
                lambda k: s.child("arch", program=k, picks={"Select a Program": k}))
  else:
    p.add_notices(f"Open `/holodeck` in {pub.location(DECK)} to run Programs and generate new Holos!")


SCREENS = {"wishlist": home, "wish_find": find, "wish_edit": edit, "wish_programs": guide}
