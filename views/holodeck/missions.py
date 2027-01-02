"""Private Away Mission selection, deployment review, and persistent reports."""
import asyncio
import math
import random
import time
from dataclasses import replace
from datetime import datetime, timezone
from functools import lru_cache

import discord

from queries import away_missions as db, holodeck as holos
from queries.holodeck import read, require
from rendering.holodeck import cards as art
from rendering.holodeck import sickbay, ten_forward
from rendering.holodeck.transport import lineup, transport
from services.badges.prestige import PRESTIGE_TIERS
from services.holodeck import checkpoints as cp, missions as rules
from services.holodeck.catalog import CARDS, name, rarity_label
from services.holodeck.mission_reports import ROLES, story_text
from services.holodeck.missions import DIFFICULTIES, DISCIPLINES, MISSIONS, OUTCOMES, Team
from views.shared.components import BadgeContainer
from . import public as pub

PRIMARY = discord.ButtonStyle.primary
DANGER = discord.ButtonStyle.danger
INTRO = ("Starfleet has transmitted today's training simulations to The Hood. Choose an assignment and send three crewmembers "
         "whose skills fit the job. You can launch another mission in three hours.\n\n"
         "Check your team's odds before you give the order to energize. The galaxy is a dangerous place and "
         "anyone can don the Red Shirt. Even a successful mission can leave an empty spot on the transporter pad.")
SAFETY = ("### ⚠️ Safety Protocol Warning ⚠️\n"
          "You may deploy Holos even if you own only one copy or they are a Favorite. If a deployed Holo is lost, it will be permanently "
          "removed from your collection.\n\nEnhancement progress and Lifetime Archive records will be preserved.")
MATCH_LABELS = {"✅": "Excellent match.", "☑️": "Partial match.", "⬜": "No matching traits."}


def option(value, label, detail="", selected=False):
  return discord.SelectOption(value=str(value), label=label[:100], description=detail[:100] or None, default=selected)


def home(screen):
  return screen.ancestor("hub").child("away")


PHASES = (
  ("Securing the landing zone.", "Establishing communications.", "Confirming team positions.",
   "Coordinating field operations.", "Accounting for personnel.", "Signaling for extraction."),
  ("Calibrating tricorders.", "Scanning the area.", "Recording observations.",
   "Comparing sensor readings.", "Verifying the findings.", "Transmitting survey data."),
  ("Unpacking field equipment.", "Checking power levels.", "Running diagnostics.",
   "Adjusting system settings.", "Testing system stability.", "Transmitting engineering logs."),
  ("Opening diplomatic channels.", "Making introductions.", "Hearing each party's concerns.",
   "Exploring common ground.", "Reviewing points of agreement.", "Briefing the captain."),
)


def intro(mission):
  return (f"## Difficulty: {DIFFICULTIES[mission['difficulty']]} • {DISCIPLINES[mission['discipline']]}\n"
          f"> {mission['brief']}")


async def staging(view, team):
  gains = [rules.points(team.mission, i, k) if k else 0 for i, k in enumerate(team.crew)]
  details = []
  m = team.mission
  for i, key in enumerate(team.crew):
    if not key:
      details.append((0, [(m["roles"][i][0], "specialty")]))
      continue
    matches = rules.matches(m, i, key)
    bonus = m["bonus"]
    labels = [(trait, "specialty" if trait == rules.specialty(m, i) else
               "bonus" if trait == bonus else "match") for trait in matches]
    if bonus in rules.TRAITS[key] and bonus not in matches:
      labels.append((bonus, "bonus"))
    details.append((view.r.count(key), labels))
  await view.picture("Away team on the transporter pad", lineup, team.crew, ROLES, gains, details)


def position_traits(mission, slot, traits):
  specialty = rules.specialty(mission, slot)
  return " • ".join(f"★ {trait}" if trait == specialty else trait for trait in traits)


def marker(mission, slot, key):
  return ("⬜", "☑️", "✅")[min(2, rules.match_count(mission, slot, key))]


def warning(roster, key):
  favorite = " • 👑 Favorite" if key in roster.favorites else ""
  return favorite + (" • ⚠️ Last Copy" if roster.count(key) == 1 else "")


async def beam(p, files, crew, returning=None):
  data = await asyncio.to_thread(transport, crew, returning, ROLES)
  filename = "transporter.webp" if data.startswith(b"RIFF") else "transporter.png"
  slots = range(3) if returning is None else returning
  caption = "Beaming out" if returning is None else "Returning"
  names = ", ".join(name(crew[i]) for i in slots)
  files.append(pub.file(data, filename))
  pub.gallery(p, f"{caption}: {names}" if names else "The transporter pad is empty.", filename)


def deployment_probabilities(deployment):
  """Use the launch snapshot, including the Transporter Lock on older deployments."""
  success = deployment["odds"]
  casualty = deployment.get("loss_probability")
  if casualty is None:
    casualty = rules.deployment_loss_probability(
      deployment["mission"], deployment["crew"], deployment["lock"], success, rates=rules.saved_rates(deployment)
    )
  if "checkpoint" in deployment:
    return f"**Launch Success:** {success:.1f}% • **Launch Casualty:** {cp.tenth(casualty*100):.1f}%"
  return f"**Success Probability:** {success}% • **Casualty Probability:** {casualty:.1%}"


@lru_cache(maxsize=8)
def artwork(filename):
  return (art.IMAGE_ROOT / "missions" / filename).read_bytes()


def attach(files, key):
  filename = f"{key}.png"
  files.append(pub.file(artwork(filename), filename))
  return f"attachment://{filename}"


def section(panel, files, key, title, content):
  panel.add_separator()
  panel.add_section(discord.ui.TextDisplay(content),
                    accessory=discord.ui.Thumbnail(url=attach(files, key), description=title))


def quote(text):
  return "\n".join(f"> {line}" for line in text.splitlines())


def grade(row):
  return (cp.TITLES if row.get("story") else OUTCOMES)[row["outcome"]]


def span(bounds):
  lo, hi = bounds
  if lo == hi:
    return f"{lo:+g}%" if lo else "Unchanged"
  return f"{lo:+g}% to {hi:+g}%"


async def settings(view):
  p, s = view.panel, view.s
  pub.heading(p, "Mission Settings")

  def toggle(key, label):
    enabled = getattr(view.r, key)

    async def change(i):
      await holos.edit(view.actor, key, value=not enabled)
      return s, ""

    style = discord.ButtonStyle.success if enabled else discord.ButtonStyle.secondary
    return view.go(f"{label} {'On' if enabled else 'Off'}", change, style)

  p.add_text("### Holodeck Safeties Default\nOn limits new away teams to non-Favorite duplicates. "
             "Off allows Favorites and last copies, which can be permanently lost. "
             "You can change safeties for any individual mission.")
  p.add_row(toggle("mission_safeties", "Holodeck Safeties Default"))
  p.add_notices("### Interactive Checkpoints\nChoose a route 90 minutes after launch. "
             "If you don't respond within 15 minutes, your team follows Moderate. Changes apply to future missions.")
  p.add_row(toggle("checkpoints", "Checkpoints"))
  p.add_notices("### Checkpoint DMs\nSend a reminder via DM when a decision is ready. Your server notification preferences still apply.")
  p.add_row(toggle("checkpoint_dms", "Checkpoint DMs"))
  p.add_notices("### Concise by Default\nHide story passages when opening private checkpoints and reports, including DMs. "
                "Crew effects and results stay visible. Tap the mode button to show or hide the story.")
  p.add_row(toggle("concise_missions", "Concise by Default"))


def checkpoint_title(mission):
  return f"{mission['title']} • {DIFFICULTIES[mission['difficulty']]}"


def reminder_message(row):
  a = row["deployment"]
  p = BadgeContainer(color=pub.GOLD)
  pub.heading(p, "Mission Checkpoint")
  p.add_text(f"## {checkpoint_title(a['mission'])}\n**Decision closes:** <t:{a['checkpoint']['closes']}:R> • "
             "Moderate as Default will be chosen if unanswered.")
  p.add_row(pub.OpenCheckpoint())
  return dict(view=pub.public(p))


def mission_context(p, files, a):
  m = a["mission"]
  section(p, files, "briefing_dossier", "Mission Briefing", "## Mission Briefing\n" + quote(m["brief"]))
  section(p, files, "log", "Commander's Log",
          f"## Commander's Log • {a['names'][0]}\n**{m['place']}**\n" + quote(story_text(m["log"], a["names"])))


def concise_mode(view):
  return view.r.concise_missions if view.s.concise is None else view.s.concise


EFFECT_ICONS = {
  "improvisation": "🛠️", "untried_method": "🧪", "contingency_plan": "📋",
  "conflicting_assessments": "⚖️", "rally_the_team": "📣", "high_expectations": "🥇",
  "second_look": "🔍", "contradictory_evidence": "🧩", "breakthrough": "💡",
  "calibration_drift": "📊", "clear_instructions": "🎯", "ambiguous_instructions": "❓",
  "early_warning": "📡", "incomplete_intelligence": "🗂️", "against_the_odds": "🎲",
  "tunnel_vision": "🔭", "emergency_preparedness": "🩺", "limited_supplies": "🩹",
  "emergency_transport": "🌀", "intermittent_lock": "📶", "covering_positions": "♟️",
  "exposed_position": "🔦", "survival_instinct": "🐾", "narrow_escape_route": "🚪",
  "sense_of_danger": "👁️", "mixed_signals": "📻", "last_line_of_defense": "🏰",
  "no_one_stands_alone": "🤝", "safer_approach": "🧭", "poor_visibility": "🌫️",
  "emergency_treatment": "🚑", "delayed_treatment": "⏳", "preventive_medicine": "💉",
  "contamination_alert": "☣️", "field_care": "⚕️", "supply_shortfall": "📦",
  "a_moment_of_calm": "🍵", "interrupted_break": "⏰", "automated_assistance": "🤖",
  "manual_diagnostics": "🔧", "salvage_operations": "🧲", "damaged_cargo": "🧳",
  "resource_optimization": "♻️", "excessive_overhead": "🪫", "favorable_terms": "📜",
  "disputed_claim": "⚔️", "trace_elements": "⚛️", "unstable_sample": "🧫",
  "cargo_priority": "🚚", "limited_capacity": "🗜️", "careful_inventory": "📝",
  "accounting_error": "🧮", "first_contact": "🖖", "translation_delay": "💬",
  "personal_connection": "🔗", "uncertain_welcome": "🤔", "cultural_exchange": "🌐",
  "protocol_dispute": "🛑", "room_for_one_more": "➕", "restricted_passage": "🚷",
  "familiar_faces": "👤", "missed_introduction": "👋", "personnel_priority": "🧑‍🚀",
  "conflicting_priorities": "↔️", "orderly_withdrawal": "🔙", "slow_withdrawal": "🐢",
  "protective_measures": "🪖", "restricted_movement": "🚧", "open_invitation": "✉️",
  "early_departure": "🕒", "calculated_risk": "📐", "thin_margin": "🪢",
  "extra_cover": "🧱", "overextension": "📈", "hidden_cache": "🗝️",
  "cargo_limitations": "⛔", "lucky_break": "🍀", "bad_timing": "🕰️",
  "a_different_perspective": "🔄", "mistaken_identity": "🎭", "last_resort": "🛟",
  "extended_debrief": "🎙️", "sample_decay": "🧬", "medical_quarantine": "😷",
  "collateral_damage": "💢", "promising_results": "📑", "emergency_salvage": "🪝",
  "unwelcome_attention": "📸", "calculated_sacrifice": "🕯️", "unexpected_opportunity": "📞",
}


def crew_briefing(a):
  lines = []
  for e in a["checkpoint"].get("effects", ()):
    who = a["names"][e["seat"]]
    icon = "🟢" if e["kind"] == "Ability" else "🔴"
    lines.append(f"### {EFFECT_ICONS.get(e['key'], '')} {e['title']} • **{who}** • *{e['trait']}*  {icon}")
    lines.append(quote(e["text"].replace("@", who)))
    lines.append(f"-# {e['hint']}")
  return "\n".join(lines)


def text_units(text):
  return len(text.encode("utf-16-le")) // 2


def units(item):
  return text_units(item.get("content", "")) + sum(units(child) for child in item.get("components", ()))


def checkpoint(view, active):
  p, s = view.panel, view.s
  a = active["deployment"]
  decision, m = a["checkpoint"], a["mission"]
  attach(view.files, "mission_checkpoint")
  pub.gallery(p, "Mission Checkpoint", "mission_checkpoint.png")
  concise = concise_mode(view)
  p.add_notices(f"## {checkpoint_title(m)} • {DISCIPLINES[m['discipline']]}\n"
                f"### {deployment_probabilities(a).replace('**', '')}\n"
                f"**Decision closes:** <t:{decision['closes']}:R> • Defaults to Moderate.")
  briefing = crew_briefing(a)
  if briefing:
    p.add_notices("## Abilities & Complications\n" + briefing)
  mission_context(p, view.files, a)
  if not concise:
    p.add_notices(quote(story_text(m["opening"], a["names"]).rstrip()))
  rewards = " • ".join(f"{route} ×{factor:.2f}" for route, factor in zip(cp.ROUTES, decision["reward_factors"]))
  p.add_notices(f"## Checkpoint Choice\n-# Base Materials & Recruitment Chances: {rewards}")
  selected = s.qty if s.mode == "decision" and s.key == str(active["id"]) else 1
  options = []
  for i, route in enumerate(cp.ROUTES):
    success, death = decision["ranges"][i]
    action = m["paths"][i]["name"]
    effect = next((e for e in decision.get("effects", ()) if e["route"] == i), None)
    text = f"### {route} • {action}\n**Success:** {span(success)} • **Casualty:** {span(death)}"
    if effect:
      text += f"\n-# **{effect['title']}** • {effect['hint']}"
    section(p, view.files, route.lower(), route, text)
    options.append(option(i, f"{route} • {action}", selected=i == selected))
  view.choose("Checkpoint Choice", options,
              lambda value: replace(s, mode="decision", key=str(active["id"]), qty=int(value)), remember=False)

  async def confirm(i):
    await db.decide_route(view.actor, active["id"], selected)
    if s.kind == "checkpoint_dm":
      return replace(s, mode="confirmed", qty=selected, receipt_text=m["paths"][selected]["name"]), ""
    return home(s), ""

  # Keep the selector and its controls together to leave room for the story dividers.
  toggle = view.go(pub.story_label(concise), replace(s, concise=not concise))
  submit = view.go(f"Confirm {cp.ROUTES[selected]}", confirm, PRIMARY)
  discord.ui.Container.add_item(p, discord.ui.ActionRow(toggle, submit))


async def checkpoint_dm(view):
  s, p = view.s, view.panel
  if s.mode == "confirmed":
    pub.heading(p, "Checkpoint Confirmed")
    route = cp.ROUTES[s.qty]
    section(p, view.files, route.lower(), route, f"## Checkpoint Choice\n**{route}** • {s.receipt_text}")
    return
  active = await db.read(view.actor)
  decision = active and active["deployment"].get("checkpoint")
  if not decision or (s.key and s.key != str(active["id"])):
    pub.heading(p, "Checkpoint Unavailable")
  elif "choice" in decision:
    pub.heading(p, "Checkpoint Confirmed")
    choice_section(p, view.files, active["deployment"])
  elif cp.available(decision, time.time()):
    checkpoint(view, active)
  else:
    pub.heading(p, "Checkpoint Unavailable")


def report_effects(panel, decision, applied, names):
  """Show only effects used during resolution, grouped by polarity."""
  lines = []
  for kind, marker in (("Ability", "🟢"), ("Complication", "🔴")):
    for e in decision.get("effects", ()):
      if e["kind"] != kind or e["key"] not in applied:
        continue
      icon = EFFECT_ICONS.get(e["key"], "")
      lines.append(f"**{icon} {e['title']}** • {names[e['seat']]} • *{e['trait']}* {marker}\n-# {e['hint']}")
  if lines:
    panel.add_notices("### Abilities & Complications\n" + "\n".join(lines))


def choice_section(p, files, a, *, final=False):
  decision = a["checkpoint"]
  i = decision["choice"]
  route = cp.ROUTES[i]
  auto = " • Automatic" if decision["reason"] != "selected" else ""
  content = f"## Checkpoint Choice\n**{route}{auto}** • {a['mission']['paths'][i]['name']}"
  if final:
    content += f"\n**Final Success:** {decision['success']:.1f}% • **Final Casualty:** {decision['casualty']:.1f}%"
  section(p, files, route.lower(), route, content)


def recovering(roster):
  now = time.time()
  return sorted((expires, key, injured) for key, (expires, injured) in roster.recovery.items()
                if expires > now and roster.count(key))


def recovery_buttons(view):
  rows = recovering(view.r)
  injured = sum(1 for _, _, hurt in rows if hurt)
  root = home(view.s)
  resting = len(rows) - injured
  view.panel.add_row(view.go(f"Sixbay ({injured})", root.child("sickbay"), disabled=not injured),
                     view.go(f"Nine Forward ({resting})", root.child("ten_forward"), disabled=not resting))


async def recovery_screen(view):
  s, p = view.s, view.panel
  sick = s.kind == "sickbay"
  title = "Sixbay" if sick else "Nine Forward"
  state = "Injured" if sick else "Resting"
  active = recovering(view.r)
  rows = [(expires, k) for expires, k, injured in active if injured == sick]
  if not rows:
    # A timer may expire between rendering a button and following it.
    view.s = home(s)
    return await away(view)

  page = min(s.page, (len(rows)-1)//5)
  here = rows[page*5:page*5+5]
  pub.heading(p, title)
  if sick:
    intro = ("The Hood's medical team is tending to crewmembers injured on Away Missions. "
             "Check the duty roster below to see when each Holo will be cleared for another assignment.")
    help_text = f"Injured Holos usually recover in Sixbay for {rules.INJURY_HOURS} hours before they can join another Away Mission."
  else:
    intro = ("Your off-duty crew is swapping stories over drinks in Nine Forward. "
             "Planning your next Away Mission? Check below to see when each Holo will be back on duty.")
    help_text = f"Holos usually rest in Nine Forward for {rules.REST_HOURS} hours before they can join another Away Mission."
  p.add_text(f"{intro}\n\n-# {help_text}")
  keys = [k for _, k in here]
  labels = list(map(name, keys))
  await view.picture(", ".join(labels), art.roster, keys, labels, title,
                     f"{len(rows)} {state} / Page {page+1}", keys=keys)
  p.add_separator()

  guests = random.sample([key for _, key in rows], min(len(rows), 3))
  renderer, filename = (sickbay.render, "sickbay.webp") if sick else (ten_forward.render, "ten-forward.webp")
  image = await asyncio.to_thread(renderer, guests, art.sprite)
  view.files.append(pub.file(image, filename))
  pub.gallery(p, f"{title} • " + ", ".join(map(name, guests)), filename)
  p.add_separator()

  p.add_text("## Return to Duty\n" + "\n".join(
    f"**{name(k)}** • <t:{expires}:R> • <t:{expires}:t>" for expires, k in here))
  other = "ten_forward" if sick else "sickbay"
  p.add_row(view.go("Refresh", replace(s, page=page)),
            view.go("Nine Forward" if sick else "Sixbay", replace(s, kind=other, page=0),
                    disabled=len(rows) == len(active)))
  view.pages(len(rows), per_page=5)


def checkpoint_delay(seconds):
  hours, minutes = divmod(math.ceil(seconds / 60), 60)
  parts = [f"{n} {unit}{'s' if n != 1 else ''}" for n, unit in ((hours, "hour"), (minutes, "minute")) if n]
  return " and ".join(parts)


def checkpoint_window(decision, due_at):
  """Return the interactive interval in seconds since deployment."""
  if not decision or not decision["enabled"]:
    return None
  start = due_at - rules.DURATION
  end = min(decision["closes"], decision.get("decided_at", decision["closes"]))
  if end > decision["opens"]:
    return decision["opens"] - start, end - start
  return None


async def away(view):
  p, s = view.panel, view.s
  active = await db.read(view.actor)
  if active and active["due_at"] <= time.time():
    await db.settle(view.actor)
    view.r = await read(view.actor)
    active = await db.read(view.actor)
  decision = active["deployment"].get("checkpoint") if active else None
  if decision:
    now = time.time()
    if cp.available(decision, now):
      return checkpoint(view, active)
    if "choice" not in decision and now >= decision["closes"]:
      cp.commit(active["deployment"], 1, "expired")
  recent = await db.history(view.actor)
  await view.section_header("Away Missions")
  if active:
    a = active["deployment"]
    phases = PHASES[a["mission"]["discipline"]]
    elapsed = rules.DURATION - (active["due_at"] - time.time())
    phase = min(len(phases)-1, max(0, int(elapsed * len(phases) / rules.DURATION)))
    p.add_text(f"## 🚀 {a['mission']['title']} • {DISCIPLINES[a['mission']['discipline']]}\n> {a['mission']['brief']}\n**Mission Status:** {phases[phase]}"
               f"\n**Expected Return:** <t:{active['due_at']}:R>.")
    p.add_separator()
    if s.mode == "launch":
      await beam(p, view.files, a["crew"])
    else:
      await view.picture(", ".join(a["names"]), art.away_team, a["crew"], ROLES,
                         max(0, min(1, elapsed/rules.DURATION)), checkpoint_window(decision, active["due_at"]))
    p.add_separator()
    p.add_text(
      f"**Difficulty:** {DIFFICULTIES[a['mission']['difficulty']]} • "
      f"{deployment_probabilities(a)}"
    )
    p.add_separator()
    p.add_text("\n".join(f"**{role}:** {who}" + (" • Transporter Lock" if a["lock"] == i else "")
                         for i, (role, who) in enumerate(zip(ROLES, a["names"]))))
    if decision:
      if "choice" in decision:
        choice_section(p, view.files, a)
      else:
        reminders = "on" if decision["reminders"] and view.r.checkpoint_dms else "off"
        delay = checkpoint_delay(decision["opens"] - now)
        p.add_notices(f"**Checkpoint:** in `{delay}` (<t:{decision['opens']}:t>) • DM reminder {reminders}")
    p.add_row(view.go("Refresh Status", home(s)))
  else:
    p.add_text(INTRO)
    detail = ("A quiet shift on the frontier. What could go wrong?",
              "Incoming distress signal. Every second counts.", "Red alert. Bring your best crew.")
    view.choose("Select a Difficulty", [option(i, label, detail[i]) for i, label in enumerate(DIFFICULTIES)],
                lambda d: home(s).child("orders", qty=int(d)), label="Today's Simulations", remember=False)
  if recent:
    row = recent[0]
    section(p, view.files, "latest_report", "Latest Report",
            f"## Latest Report\n**Mission:** {row['title']}\n"
            f"**Difficulty:** {DIFFICULTIES[int(row['difficulty'])]}\n"
            f"**Outcome:** {grade(row)}")
    p.add_toggle_row(view.go("View Mission Report", home(s).child("mission_report", key=str(row["id"])), PRIMARY),
                     view.go("Mission Log", home(s).child("mission_log")))
  recovery_buttons(view)
  p.add_row(view.go("Mission Settings", home(s).child("mission_settings")))


async def orders(view):
  p, s = view.panel, view.s
  day = rules.today()
  ids = tuple(rules.orders(day, s.qty))
  await view.section_header("Away Missions", f"Today's Simulations • {DIFFICULTIES[s.qty]}")
  p.add_text(f"Simulations change <t:{rules.next_reset(day)}:R>. Choose one assignment for your away team.")
  for n in ids:
    m = rules.assignment(day, n)
    p.add_separator()
    index = m["discipline"]
    discipline = DISCIPLINES[index]
    filename = f"{discipline.lower()}.png"
    view.files.append(pub.file(await art.render(art.discipline_icon, index), filename))
    text = f"### {m['title']} • {discipline}\n> {m['brief']}\n**Bonus Trait**: {m['bonus']}"
    p.add_section(discord.ui.TextDisplay(text),
                  accessory=discord.ui.Thumbnail(url=f"attachment://{filename}", description=discipline))
  options = [option(n, MISSIONS[n]["title"], DISCIPLINES[MISSIONS[n]["discipline"]]) for n in ids]
  def select_assignment(value):
    team = Team(day, int(value), safe=view.r.mission_safeties)
    return s.child("mission_team", deployment=team)

  view.choose("Select an Assignment", options, select_assignment, remember=False)


def match_legend(view, markers, *extras):
  visible = set(markers)
  view.legend(*(f"{symbol} {label}" for symbol, label in MATCH_LABELS.items() if symbol in visible), *extras)


def team_text(roster, team):
  m = team.mission
  rows = []
  for i, key in enumerate(team.crew):
    if not key:
      rows.append(f"**{ROLES[i]}**: Select a crewmember\n{position_traits(m, i, m['roles'][i])}")
      continue
    matches = rules.matches(m, i, key)
    traits = matches or ["No matching traits"]
    bonus = f" • {m['bonus']} bonus" if m["bonus"] in rules.TRAITS[key] else ""
    rows.append(f"**{ROLES[i]}**: {name(key)} • `{rarity_label(CARDS[key]['rarity'])}`{warning(roster, key)}\n"
                f"{marker(m, i, key)} {position_traits(m, i, traits)}{bonus} • +{rules.points(m, i, key)} pts")
  return "\n\n".join(rows)


def forecast(panel, team):
  casualty = f"{cp.tenth(100*rules.loss_probability(team)):.1f}%" if any(team.crew) else "~"
  panel.add_text(f"## Success Probability: {rules.odds(team):.1f}% • Casualty Probability: {casualty}")


async def team_screen(view):
  p, s, r = view.panel, view.s, view.r
  t = s.deployment
  require(t.day == rules.today(), "Simulations have changed. Go back and choose today's training scenarios.")
  require(not r.deployment, "An away team is already deployed. Check Away Missions for its status.")
  m = t.mission
  pub.heading(p, m["title"])
  stale = any(k and not rules.eligible(r, k, t.safe) for k in t.crew)
  if stale:
    t = replace(t, crew=tuple(k if rules.eligible(r, k, t.safe) else "" for k in t.crew), lock=None)
    s = replace(s, deployment=t)
    p.add_notices("Your collection changed. Select a replacement for each vacant position.")
  p.add_text(intro(m) + f"\n**Bonus Trait**: {m['bonus']} • +3 points per matching crewmember")
  p.add_separator()
  await staging(view, t)
  p.add_separator()
  forecast(p, t)
  state = "On" if t.safe else "Off"
  style = discord.ButtonStyle.success if t.safe else DANGER
  p.add_row(view.go(f"🔘 Safety Protocols • {state}", s.child("mission_safety", deployment=t), style))
  p.add_separator()
  p.add_text(team_text(r, t))
  match_legend(view, (marker(t.mission, i, k) for i, k in enumerate(t.crew) if k))
  full = all(t.crew)
  fill_disabled = full or not rules.recommend(r, t)
  reset = replace(t, crew=("", "", ""), lock=None, clears=t.clears + 1)
  clear = view.go("Clear Team", replace(s, deployment=reset), disabled=not any(t.crew))
  p.add_row(clear, *(view.go(("Change " if t.crew[i] else "Choose ") + role,
                      s.child("mission_pick", deployment=t, qty=i, mode="all", sort_by="recommended")) for i, role in enumerate(ROLES)))

  async def fill(interaction):
    # Preferences may have changed in another open session.
    current = await read(view.actor)
    team = rules.recommend(current, t)
    if not team:
      return s, "Your collection changed. Review the available crew."
    return replace(s, deployment=t.filled(team)), ""

  strategies = {
    "Balanced": "Mix role fit, route coverage, and spare copies.",
    "Preservation": "Favor crew with protective abilities and spare copies.",
    "Mission Success": "Favor high role scores and success abilities.",
    "Recruitment": "Favor traits associated with recruiting Holos.",
    "Wildcard": "Favor unusual abilities and second chances.",
  }
  view.choose("Fill Strategy", [option(k, k, desc, t.strategy == k) for k, desc in strategies.items()],
              lambda value: replace(s, deployment=replace(t, strategy=value)), label="Fill Strategy",
              remember=False, disabled=fill_disabled)
  controls = []
  if not t.safe:
    alternate = replace(t, prefer_duplicates=not t.prefer_duplicates)
    toggle = view.go("🔘 Prefer Duplicates • " + ("On" if t.prefer_duplicates else "Off"),
                     replace(s, deployment=alternate), disabled=fill_disabled)
    controls.append(toggle)
  controls.append(view.go("Fill Recommended", fill, PRIMARY, fill_disabled))
  discord.ui.Container.add_item(p, discord.ui.ActionRow(*controls))
  if not full and fill_disabled:
    p.add_text("-# No complete recommendation is available. Choose positions manually or review Safety Protocols.")
  p.add_row(view.go("Review Deployment", s.child("mission_review", deployment=t), PRIMARY, not full))


async def safety(view):
  p, s = view.panel, view.s
  t = s.deployment
  action = "Disable" if t.safe else "Enable"
  pub.heading(p, f"{action} Safety Protocols?")
  if t.safe:
    message = SAFETY
    team = replace(t, safe=False, safety_changes=t.safety_changes + 1)
  else:
    message = ("Only non-Favorite duplicates can deploy. A casualty still costs one copy, "
               "but your last copy stays safe. Prefer Duplicates will reset.")
    crew = tuple(k if k and rules.eligible(view.r, k, True) else "" for k in t.crew)
    removed = [name(k) for k, kept in zip(t.crew, crew) if k and not kept]
    if removed:
      message += "\n\n**Removed from this team if you confirm:** " + ", ".join(removed)
    team = replace(t, safe=True, prefer_duplicates=False, crew=crew, lock=None, safety_changes=t.safety_changes + 1)
  p.add_text(message + "\n\nThis applies to this deployment only. New missions use your default from Mission Settings.")
  p.add_row(view.go(f"{action} for This Mission", replace(s.back, deployment=team),
                    DANGER if t.safe else discord.ButtonStyle.success))


async def pick(view):
  p, s, r = view.panel, view.s, view.r
  t, i = s.deployment, s.qty
  m = t.mission
  pub.heading(p, f"Choose {ROLES[i]}")
  info = (f"## {m['title']} • {DISCIPLINES[m['discipline']]}\n**Position Traits:** {position_traits(m, i, m['roles'][i])}\n**Bonus Trait:** {m['bonus']}"
          "\n-# ★ Specialty counts as two matches. 1 match +3 pts • 2 matches +8 pts • 3 or more +13 pts. The bonus trait scores separately."
          f"\n\n{'Non-Favorite duplicates only' if t.safe else '⚠️ Last copies and Favorites eligible'} • Other assigned characters are excluded.")
  p.add_text(info)
  keys = [k for k in rules.candidates(r, t, i) if s.accepts(k)]
  if s.mode == "traits":
    keys = [k for k in keys if rules.matches(m, i, k)]
  elif not t.safe and s.mode == "non_favorites":
    keys = [k for k in keys if k not in r.favorites]
  elif s.mode == "unlocked":
    keys = [k for k in keys if r.flags.get(k) != "locked"]
  if s.order != "recommended":
    view.sort_grid(keys)
  page = min(s.page, max(0, (len(keys)-1)//20))
  here = keys[page*20:page*20+20]
  if here:
    view.match_count = len(keys)
    markers = {k: marker(m, i, k) for k in here}
    counts = {k: r.count(k) for k in here}
    favorites = set(here).intersection(r.favorites)
    extras = ["👑 Favorite."] if favorites else []
    match_legend(view, markers.values(), *extras, "🟡 Copies owned.")
    await view.picture(", ".join(map(name, here)), art.roster, here, list(map(name, here)),
                       ROLES[i], f"{len(keys)} Variants / Page {page+1}", (), counts, (), (), None, None,
                       art.VARIANT_BLUE, favorites, markers, keys=here)
  else:
    await view.picture("No matching Holos", art.no_results)
  options = []
  for k in here:
    traits = rules.matches(m, i, k)
    count = "⚠️ Last Copy" if r.count(k) == 1 else f"{r.count(k)} copies"
    if k in r.favorites:
      count = "👑 Favorite • " + count
    detail = f"{rarity_label(CARDS[k]['rarity'])} • {count} • {position_traits(m, i, traits) or 'No matching traits'}"
    options.append(option(k, f"{marker(m, i, k)} {name(k)} • +{rules.points(m, i, k)} pts", detail, k == t.crew[i]))
  modes = {"all": "All Eligible", "traits": "Matching Traits"}
  if not t.safe:
    modes["non_favorites"] = "Non-Favorites"
  modes["unlocked"] = "Unlocked Holos"
  view.search_controls()
  view.choose("Browse Mission Variants", [option(k, v, selected=k == s.mode) for k, v in modes.items()],
              lambda mode: replace(s, mode=mode, page=0), label="Category", remember=False)
  view.choose("Select a Crewmember", options, lambda key: replace(s.back, deployment=t.assign(i, key)),
              label=ROLES[i], remember=False)
  if len(keys) > 20:
    view.pages(len(keys))
  if t.crew[i]:
    p.add_row(view.go("Clear Position", replace(s.back, deployment=t.assign(i, ""))))


def trade_warning(team, affected):
  if not affected:
    return ""
  lines = ["### ⚠️ Pending Trades"]
  for index, key in enumerate(team.crew):
    roles = {role for _, i, role in affected if i == index}
    if "deployed" in roles:
      lines.append(f"**{name(key)}** • Deploying a copy in a pending offer.")
    if "protected" in roles:
      lines.append(f"**{name(key)}** • A copy in a pending offer will be protected aboard.")
  lines.append("Affected trades and gifts can't be accepted until the mission ends.")
  if any(role == "deployed" and i != team.lock for _, i, role in affected):
    lines.append("If a deployed copy in an offer is lost, that offer will be cancelled automatically.")
  return "\n".join(lines)


async def review(view):
  p, s, r = view.panel, view.s, view.r
  t = s.deployment
  expected = db.review(r, t)
  affected = await db.pending_offers(view.actor, expected)
  pub.heading(p, f"{t.mission['title']} • Deployment Review")
  p.add_text(intro(t.mission))
  p.add_separator()
  await staging(view, t)
  last = [name(k) for i, k in enumerate(t.crew) if r.count(k) == 1 and i != t.lock]
  risk = "Last Copies" if len(last) > 1 else "Last Copy"
  p.add_separator()
  forecast(p, t)
  p.add_text("-# Casualty Probability is the chance that at least one member of your Away Team will be lost.")
  safety = "### 🟢 Safety Protocols On" if t.safe else "### ⚠️ Safety Protocols Disabled ⚠️"
  if last:
    safety += (f"\n❗**{risk}** • " + ", ".join(last) +
               "\n\nA loss permanently removes that Variant from your collection and clears its assignments. "
               "Enhancements and Lifetime Archive records are preserved.")
  else:
    safety += "\nA casualty permanently costs one copy. Your last copies are safe."
  favorites = [name(k) for k in t.crew if k in r.favorites]
  if favorites:
    safety += "\n👑 **Selected Favorites:** " + ", ".join(favorites)
  p.add_notices(safety + "\n\nDeployed copies are reserved for three hours. If you send a duplicate, one copy also stays safe aboard.")

  if r.checkpoints:
    p.add_notices("**Checkpoint:** 90 minutes after launch • Moderate as Default will be chosen if unanswered.")
  else:
    p.add_notices("**Checkpoint:** Moderate will be chosen automatically.")
  if affected:
    p.add_notices(trade_warning(t, affected))

  async def launch(interaction):
    await db.launch(view.actor, t, expected, reviewed_offers=affected)
    return replace(home(s), mode="launch"), ""

  p.add_row(view.go("Edit Team", s.back),
            view.go(f"Energize • Risk {risk}" if last else "Energize", launch,
                    DANGER if last else PRIMARY))


async def log(view):
  p, s = view.panel, view.s
  pub.heading(p, "Mission Log")
  total = await db.history_count(view.actor)
  if not total:
    p.add_text("Your completed Away Missions will appear here.")
    return
  page = min(s.page, (total - 1) // 20)
  rows = await db.history(view.actor, page)
  options = []
  for row in rows[:20]:
    day = datetime.fromtimestamp(row["due_at"], timezone.utc).strftime("%b %d, %Y • %H:%M UTC")
    options.append(option(row["id"], row["title"], f"{day} • {grade(row)}"))
  view.choose("Select a Mission Report", options, lambda key: s.child("mission_report", key=key), remember=False)
  if total > 20:
    view.pages(total)
  else:
    p.add_page_count(0, 1)


def loot(result):
  rewards = []
  for key, emoji, title in (
      ("universal", "💽", "Universal Upgrade Unit"),
      ("buffers", "✨", "Pattern Buffer"),
  ):
    n = result[key]
    if n:
      rewards.append(f"{emoji} **{n}** {title}{'s' if n > 1 else ''}")
  for badge in (result["badge"], result.get("extra_badge")):
    if not badge:
      continue
    match = " • ✨ On Your Wishlist" if badge["wanted"] else ""
    rewards.append(f"🛡️ **{badge['name']}** • {PRESTIGE_TIERS[badge['tier']]}{match}")
  rewards.extend(f"{item['emoji']} {item['name']}" for item in result["crystals"])
  return "\n".join(f"* {reward}" for reward in rewards)


async def report(view):
  p, s = view.panel, view.s
  row = await db.read(view.actor, s.key)
  require(row, "That mission report is unavailable.")

  def control(label, concise, page):
    return view.go(pub.report_label(label), replace(s, concise=concise, page=page))

  shortcut = view.go("Away Missions", home(s), PRIMARY) if s.back.kind == "mission_log" else None
  await report_body(p, view.files, row, concise=concise_mode(view), page=s.page, control=control, shortcut=shortcut, reserved=5)
  fit_report(p, 5)


def status_text(result):
  """Display the assigned cooldown duration, including in saved reports."""
  import re

  def duration(match):
    if match[1] == "Injured":
      return f"Injured for {rules.INJURY_HOURS} hours"
    return f"Resting for {rules.REST_HOURS} hours"

  status = re.sub(r"(Resting|Rest|Injured) until <t:\d+:f>", duration, result["status"])
  status = re.sub(r" • ((?:Resting|Injured) for [0-9.]+ hours?)\b", r" • *\1*", status)
  return re.sub(r"(?<!\n)\n-# Enhancement progress", "\n\n-# Enhancement progress", status)


async def report_message(row, *, announcement=None, full=False, concise=None, page=0):
  compact = not full and not announcement
  p = BadgeContainer(color=pub.GOLD)
  files = []
  if concise is None:
    concise = await holos.concise_default(row["owner_id"]) if announcement else False

  def control(label, collapsed, target):
    if announcement:
      return pub.ReportControl(label)
    button = discord.ui.Button(label=pub.report_label(label), style=discord.ButtonStyle.secondary)

    async def change(interaction):
      await interaction.response.defer()
      if label == "Close":
        await interaction.delete_original_response()
        return
      payload = await report_message(row, full=True, concise=collapsed, page=target)
      await interaction.edit_original_response(attachments=[], **payload)

    button.callback = change
    return button

  shortcut = discord.ui.Button(label="Report Announcement", url=announcement) if announcement else None
  await report_body(p, files, row, compact=compact, concise=concise, page=page,
                    control=None if compact else control, shortcut=shortcut, reserved=4 if announcement else 0,
                    allow_close=full and not announcement)
  if compact:
    keys = [*row["deployment"]["crew"], row["result"].get("holo")]
    pub.details_controls(p, [k for k in keys if k in CARDS], pub.ViewReport(), pub.OpenHolodeck())
  fit_report(p, 4 if announcement else 0)
  view = pub.public(p) if compact or announcement else discord.ui.DesignerView(p, timeout=900)
  return dict(view=view, files=files, allowed_mentions=discord.AllowedMentions.none())


def component_count(item):
  return 1 + sum(component_count(c) for c in item.get("components", ())) + int(bool(item.get("accessory")))


def fit_report(panel, reserved):
  """Trim decorative dividers only when nested components would exceed the message budget."""
  data = panel.to_component_dict()
  excess = component_count(data) + reserved - 40
  if excess <= 0:
    return
  # Preserve section headings and both boundaries of the applied effects.
  story_dividers = []
  for i in range(len(panel.items) - 2, 1, -1):
    item = panel.items[i]
    if not isinstance(item, discord.ui.Separator) or isinstance(panel.items[i+1], discord.ui.ActionRow):
      continue
    if any(data["components"][n].get("content", "").startswith("### Abilities & Complications")
           for n in (i-1, i+1)):
      continue
    if data["components"][i+1].get("content", "").startswith("### Recruited"):
      continue
    if data["components"][i+1].get("content", "").startswith("> "):
      story_dividers.append(item)
      continue
    if any(data["components"][n].get("accessory") for n in (i-1, i+1)):
      continue
    panel.remove_item(item)
    excess -= 1
    if not excess:
      return
  for item in story_dividers[:excess]:
    panel.remove_item(item)


async def report_body(p, files, row, *, compact=False, concise=False, page=0, control=None, shortcut=None, reserved=0,
                      allow_close=False):
  a, result = row["deployment"], row["result"]
  m = a["mission"]
  decision = a.get("checkpoint")
  outcome = (cp.TITLES if decision else OUTCOMES)[result["outcome"]]
  pub.heading(p, "Mission Report")
  title = f"## {m['title']} • {outcome}" + ("" if decision else f"\n> {m['brief']}")
  if compact:
    title += f"\n**Away team deployed by** <@{row['owner_id']}>"
  odds = deployment_probabilities(a)
  difficulty, _, level = DIFFICULTIES[m["difficulty"]].partition(" ")
  p.add_text(
    f"{title}\n-# **Difficulty:** {difficulty} {level} • **{DISCIPLINES[m['discipline']]}** • <t:{row['due_at']}:f>\n"
    f"-# {odds}"
  )
  if not compact:
    p.add_separator()
    await beam(p, files, a["crew"], result["returning"])
  opening = None
  if decision:
    if "before_interaction" in decision:
      event = decision["interaction"]
      left, right = event["traits"]
      before = decision["before_interaction"]
      gain = decision["success"] - before
      scene = (event["text"].rstrip() + "\n\n`[Fade To Black]` "
               '"Space, the final frontier. These are the voyages..."')
      section(p, files, "previously_on", "Previously On...",
              f"## Previously On... • Bonus {gain:+.1f}%\n### {left} + {right}\n"
              f"-# Success before bonus: {before:.1f}%")
      if not concise:
        p.add_notices(quote(scene))
    if not compact:
      mission_context(p, files, a)
      if not concise:
        p.add_notices(quote(story_text(m["opening"], a["names"])))
        opening = p.items[-1]
    choice_section(p, files, a, final=True)
    action = m["paths"][decision["choice"]]["body"]
    prefix = "" if compact else story_text(action, a["names"]) + "\n\n"
    if not concise:
      p.add_notices(quote(prefix + result["narrative"]))
      ending = p.items[-1]
  elif not compact and not concise:
    p.add_notices(quote(result["narrative"]))
  p.add_separator()
  keys = a["crew"]
  injured = result.get("injured", ())
  alt = [("💀" if i in result["lost"] else "🩼 Injured" if i in injured else "✅") + " " + name(k) for i, k in enumerate(keys)]
  grid = None
  if decision:
    applied = result.get("applied", ())
    grid = {
      "difficulty": difficulty, "route": cp.ROUTES[decision["choice"]], "roles": ROLES,
      "success": decision["success"], "casualty": decision["casualty"],
      "effects": {e["seat"]: (EFFECT_ICONS.get(e["key"], ""), e["title"], e["kind"])
                  for e in decision.get("effects", ()) if e["key"] in applied},
    }
  data = await art.render(art.mission_portraits, keys, result["lost"], result["outcome"],
                          outcome if decision else None, injured, grid)
  filename = "away-team.png"
  files.append(pub.file(data, filename))
  pub.gallery(p, ", ".join(alt), filename)
  if compact:
    last = result.get("last_copies")
    if last is None:
      rows = result.get("status", "").splitlines()[1:4]
      last = [i for i, line in enumerate(rows) if "Was Last Copy" in line]
    crew = ["### Away Team Status"]
    for i, key in enumerate(keys):
      card = CARDS[key]
      symbol = "💀" if i in result["lost"] else "🩼" if i in injured else "✅"
      detail = ""
      if i in last:
        detail = " • **Last copy lost**"
      elif i in result["lost"] and result.get("remaining"):
        detail = f" • {result['remaining'][i]} remaining"
      if result.get("rescued") == i:
        detail += " • Saved by " + result.get("rescue_effect", "Transporter Lock")
      crew.append(f"{symbol} **{name(key)}** • `{rarity_label(card['rarity'])}` • {card['series']}{detail}")
    p.add_notices("\n".join(crew))
  else:
    p.add_text(status_text(result))
  if decision:
    report_effects(p, decision, result.get("applied", ()), a["names"])
  materials = loot(result)
  inline = False
  if result["holo"]:
    key = result["holo"]
    copies = " ×2" if result.get("extra_acquisition") else ""
    label = result["acquisition"]["label"]
    # Reserve navigation, the controls row and materials before rendering a full card.
    controls = 7 if compact else reserved + (3 + int(shortcut is not None) if control else 0)
    card_cost = 4  # Divider, heading, gallery and caption.
    required = component_count(p.to_component_dict()) + controls + card_cost + (2 if materials else 0)
    inline = required > 40 or len(files) >= 10
    card = CARDS[key]
    line = f"🤝 **{name(key)}**{copies} • `{rarity_label(card['rarity'])}` • {card['series']} • {label}"
    if inline:
      p.add_notices(f"### Recruited\n{line}")
    else:
      card = await art.render(art.single, key, None, "recruited")
      files.append(pub.file(card, "recruited.png"))
      p.add_notices("### Recruited")
      pub.gallery(p, name(key), "recruited.png")
      p.add_text(line)
  reward_text = None
  if materials or not result["holo"]:
    heading = "Commemorative Honor" if result["outcome"] == "lethal" else "Recovered Materials"
    p.add_notices(f"### {heading}\n{materials or 'No materials recovered.'}")
    reward_text = p.items[-1]
  if compact:
    return

  buttons = [control("Full" if concise else "Concise", not concise, 0)] if control else []
  # Reserve the line break between the recruitment caption and materials.
  limit = 3999 if result["holo"] and reward_text is not None else 4000
  if opening is not None and units(p.to_component_dict()) > limit:
    # Keep sections and crew visible on both pages. Repeat rewards when space permits.
    total = units(p.to_component_dict())
    both_over = total - max(units(part.to_component_dict()) for part in (opening, ending)) > limit
    hidden = opening if page else ending
    position = p.items.index(hidden)
    p.remove_item(hidden)
    if isinstance(p.items[position-1], discord.ui.Separator):
      p.remove_item(p.items[position-1])
    if reward_text is not None and units(p.to_component_dict()) > limit:
      if both_over:
        title, *lines = reward_text.content.splitlines()
        split = (len(lines) + 1) // 2
        portion = lines[split:] if page else lines[:split]
        reward_text.content = f"{title} • {page + 1}/2\n" + "\n".join(portion)
      else:
        destination = "Previous" if page else "Next"
        reward_text.content = f"-# See {destination} for recovered materials."
    if control:
      buttons.append(control("Previous" if page else "Next", False, 0 if page else 1))
  footer_cost = reserved + 2 + len(buttons) + int(shortcut is not None)
  if result["holo"] and reward_text is not None and component_count(p.to_component_dict()) + footer_cost > 40:
    caption, divider = p.items[-3:-1]
    caption.content += "\n" + reward_text.content
    p.remove_item(divider)
    p.remove_item(reward_text)
  if shortcut is not None:
    buttons.insert(0, shortcut)
  if buttons:
    # Keep recruitment artwork, separators and pagination ahead of the optional Close button.
    if allow_close and component_count(p.to_component_dict()) + reserved + 2 + len(buttons) < 40:
      buttons.insert(0, control("Close", concise, page))
    p.add_row(*buttons)


SCREENS = {"away": away, "checkpoint_dm": checkpoint_dm, "sickbay": recovery_screen, "ten_forward": recovery_screen, "mission_settings": settings, "orders": orders, "mission_team": team_screen, "mission_safety": safety,
           "mission_pick": pick, "mission_review": review, "mission_log": log, "mission_report": report}
