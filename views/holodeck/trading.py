"""Private offer and request editor with snapshot-based trade review."""
from views.shared.notification_dms import send_notification
import json
import logging
from dataclasses import dataclass, field, replace

import discord

from queries import holodeck as db
from rendering.holodeck import cards as art
from services.holodeck.catalog import CAPTAIN, CARDS, name, rarity_label
from views.shared.components import BadgeContainer
from . import public as pub

PRIMARY = discord.ButtonStyle.primary
DANGER = discord.ButtonStyle.danger
TITLE = "Holo Trading"


@dataclass(frozen=True)
class Draft:
  partner: str
  offer: dict = field(default_factory=dict)
  request: dict = field(default_factory=dict)
  mutual: bool = False


def limit(roster, key, side):
  if key == CAPTAIN or roster.flags.get(key) == "locked":
    return 0
  return min(10, len(roster.spendable(key)) if side == "offer" else roster.available(key))


def side_title(draft, side):
  action = "Offer to" if side == "offer" else "Request from"
  prefix = "Draft with Matches • " if draft.mutual else ""
  return f"{prefix}{action} <@{draft.partner}>"


def description(key, count):
  return f"**{name(key)}** • `{rarity_label(CARDS[key]['rarity'])}` • `×{count}`"


def warning(entry):
  if not entry["last"]:
    return ""
  impacts = ", ".join(entry["impacts"])
  return "⚠️ Last copy" + (f" • Affects: {impacts}" if impacts else "")


async def add_side(panel, files, heading, rows, empty="", *, levels=None, grid_title=None, lineup=False, subtitle=""):
  """Keep large trades within the component and attachment limits."""
  panel.add_separator()
  panel.add_text(f"## {heading}" + (f"\n{subtitle}" if subtitle else ""))
  if not rows:
    panel.add_text(empty)
    return
  counts = {key: n for key, n, _ in rows}
  keys = list(counts)
  total = sum(counts.values())
  detail = f"{total} Holo{'s' if total != 1 else ''}"
  if lineup:
    data = await art.render(art.trade_lineup, counts, grid_title, detail)
  else:
    # The circular counter shows the quantity in this trade, independent of inventory.
    args = (keys, list(map(name, keys)), grid_title or heading, detail, (), None, (), (), counts, None, "#bfc3ca")
    data = await art.enhanced(art.roster, args, levels or {})
  extension = "webp" if data.startswith(b"RIFF") else "png"
  filename = f"trade-side-{len(files)}.{extension}"
  files.append(pub.file(data, filename))
  pub.gallery(panel, ", ".join(f"{name(k)} ×{n}" for k, n in counts.items()), filename)
  panel.add_text("\n".join(description(k, n) + (f" • {note}" if note else "") for k, n, note in rows))


def channel(i):
  from .hub import destination, BAZAAR
  target = destination(i, BAZAAR)
  db.require(target, f"Cannot announce trades in {pub.location(BAZAAR)}.")
  return target


async def announce(i, sender, recipient, sides, title, notify=False):
  panel = BadgeContainer(color=pub.GOLD)
  banner = "Trade Pending" if notify else "Trade Complete"
  files = [pub.file(await art.render(art.banner, banner), "holo-trading-banner.png")]
  pub.gallery(panel, banner, files[0].filename)
  pub.heading(panel, title)
  if notify:
    action = "offered a gift to" if not sides[1] else "sent a trade offer to"
    panel.add_text(f"<@{sender}> {action} <@{recipient}>.")
  else:
    panel.add_text(f"<@{sender}> and <@{recipient}> completed a trade." if sides[1] else
                   f"<@{recipient}> accepted a gift from <@{sender}>.")
  for owner, side in zip((sender, recipient), sides):
    if side:
      rows = [(entry["key"], len(entry["ids"]), "") for entry in side]
      if notify:
        label = "Gift" if not sides[1] else "Offer" if owner == sender else "Request"
        await add_side(panel, files, f"From <@{owner}>", rows, grid_title=label)
      else:
        receiver = recipient if owner == sender else sender
        label = "Holos Received" if sides[1] else "Gift Received"
        await add_side(panel, files, f"Received by <@{receiver}>", rows, grid_title=label, lineup=True)
  if notify:
    panel.add_notices("Open **Holodeck → Trading** and choose the offer under **Active Trades** to review it.")
    panel.add_row(pub.OpenHolodeck())
  else:
    pub.details_controls(panel, [entry["key"] for side in sides for entry in side], pub.OpenHolodeck())
  mentions = discord.AllowedMentions.none()
  if notify:
    mentions.users = [discord.Object(id=int(recipient))]
  msg = await channel(i).send(view=pub.public(panel), files=files, allowed_mentions=mentions)
  if not notify:
    await receipts(i, sender, recipient, sides, title, msg.jump_url)
  from .hub import Screen
  detail = "Your offer was sent" if notify else "The Holos were transferred"
  return Screen.completion(i, msg, title, f"{detail}.")


async def receipts(i, sender, recipient, sides, title, url):
  enabled = await db.trade_notifications(sender, recipient)
  for index, (owner, partner) in enumerate(((sender, recipient), (recipient, sender))):
    if str(owner) not in enabled:
      continue
    panel = BadgeContainer(color=pub.GOLD)
    pub.heading(panel, title)
    panel.add_text(f"Trade with <@{partner}>." if sides[1] else
                   (f"You received a gift from <@{partner}>." if index else f"You sent a gift to <@{partner}>."))
    files = []
    for heading, side in (("You Gave", sides[index]), ("You Received", sides[1-index])):
      if side:
        rows = [(entry["key"], len(entry["ids"]), "") for entry in side]
        await add_side(panel, files, heading, rows, levels={})
    panel.add_row(discord.ui.Button(label="Trade Announcement", url=url))
    try:
      user = i.guild.get_member(int(owner)) or await i.client.fetch_user(int(owner))
      await send_notification(user, "trade_dms", view=pub.public(panel), files=files, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
      logging.getLogger(__name__).warning("Could not deliver Holo receipt to %s", owner, exc_info=True)


async def trade(v):
  from .hub import option
  s, p = v.s, v.panel
  channel(v.i)
  pending = await db.trades(v.actor)
  outgoing_count = sum(t["sender"] == v.actor for t in pending)
  outgoing = outgoing_count > 0
  await v.section_header(TITLE)
  p.add_text("Choose a crewmate to start a trade or select an offer under **Active Trades**.")
  p.add_text("Each side can include up to `5` variants and `10` copies per variant. "
             "Leave your request empty to send a gift. Your crewmate still needs to accept it.")
  p.add_text("You can offer your last unlocked copy. To unlock a Holo, open **Roster**, choose a character and variant, then select **Duplicates Only** or **Any Copy**.")
  partner_id = s.picks.get("partner")
  defaults = []
  if partner_id and not outgoing and v.i.guild.get_member(partner_id):
    defaults.append(discord.SelectDefaultValue(id=partner_id, type=discord.SelectDefaultValueType.user))
  select = discord.ui.UserSelect(placeholder="Choose a crewmate", disabled=outgoing, default_values=defaults)

  async def start(i):
    async def check(event):
      channel(event)
      member = select.values[0]
      db.require(str(member.id) != v.actor and not member.bot, "Choose another crew member.")
      s.picks["partner"] = member.id
      return s.child("draft", draft=Draft(str(member.id))), ""
    await v.change(i, check)

  select.callback = start
  p.add_labeled_select("New Trade", select)
  matches = await member_matches(v)
  p.add_text("Wishlist matches appear when you each have a Holo the other wants and can request.")
  p.add_row(v.go("View Wishlist Matches", s.child("trade_matches"), PRIMARY, disabled=not matches))
  if outgoing:
    p.add_text("Review or cancel your outgoing trade before starting another.")
  if pending:
    page = min(s.page, (len(pending)-1)//20)
    options = []
    for t in pending[page*20:page*20+20]:
      sent = t["sender"] == v.actor
      partner = v.i.guild.get_member(int(t["recipient"] if sent else t["sender"]))
      label = ("To " if sent else "From ") + (partner.display_name if partner else "Crew Member")
      offer, request = json.loads(t["terms"])
      give, get = (offer, request) if sent else (request, offer)
      parts = []
      for direction, entries in (("Give", give), ("Receive", get)):
        if entries:
          parts.append(f"{direction}: " + ", ".join(name(e["key"]) for e in entries))
      detail = ("Gift • " if not request else "") + " • ".join(parts)
      options.append(option(t["id"], label, detail))
    incoming_count = len(pending) - outgoing_count
    p.add_separator()
    p.add_text(f"## Trades In Progress\n**Incoming:** `{incoming_count or '~'}` • **Outgoing:** `{outgoing_count or '~'}`")
    p.add_text("-# Active Trades")
    v.choose("Review an active trade", options, lambda key: s.child("pending", key=key), compact=True)
    if len(pending) > 20:
      v.pages(len(pending))
  else:
    p.add_notices("## Active Trades\nYou have no active offers.")


async def member_matches(v):
  matches = []
  for owner, give, get in await db.wishlist_matches(v.r):
    member = v.i.guild.get_member(int(owner))
    if member and not member.bot and owner != v.actor:
      matches.append((member, give, get))
  return sorted(matches, key=lambda row: (row[0].display_name.casefold(), row[0].id))


async def trade_matches(v):
  from .hub import option
  channel(v.i)
  s, p = v.s, v.panel
  await v.section_header(TITLE, "Wishlist Matches")
  matches = await member_matches(v)
  if not matches:
    p.add_text("No mutual Wishlist matches are available right now.")
    p.add_row(v.go("Refresh", replace(s, page=0)))
    return
  outgoing = any(t["sender"] == v.actor for t in await db.trades(v.actor))
  page = min(s.page, (len(matches)-1)//20)
  here = matches[page*20:page*20+20]
  p.add_text("Review or cancel your outgoing trade before starting another." if outgoing else
             "Choose a crewmate, then start an empty draft or include one copy of each Wishlist match. "
             "**Draft with Matches** includes up to five variants per side in alphabetical order.")
  lines, options = [], []
  for index, (member, give, get) in enumerate(here, 1):
    counts = f"Give {len(give)} • Get {len(get)}"
    lines.append(f"{index}. {member.mention} • {counts}")
    options.append(option(member.id, f"{index}. {member.display_name}", counts, selected=s.key == str(member.id)))
  for offset in range(0, len(lines), 10):
    p.add_notices("\n".join(lines[offset:offset+10]))

  selected = next((member for member, _, _ in here if str(member.id) == s.key), None)

  def begin(with_matches):

    async def start(i):
      channel(i)
      partner = i.guild.get_member(selected.id) if selected else None
      db.require(partner and not partner.bot, "This crewmate is no longer available.")
      db.require(not any(t["sender"] == v.actor for t in await db.trades(v.actor)),
                 "Review your outgoing trade before starting another.")
      if not with_matches:
        return s.child("draft", draft=Draft(str(partner.id))), ""
      current = await db.read(v.actor)
      other = await db.read(partner.id)
      give = db.matched_variants(current, other)
      get = db.matched_variants(other, current)
      # Reserve one distinct match per side before filling the remaining slots.
      pair = next(((a, b) for a in give for b in get if a != b), None)
      db.require(pair, "No distinct reciprocal Wishlist matches remain.")
      offer = [k for k in give if k != pair[1]][:db.MAX_VARIANTS]
      request = [k for k in get if k not in offer][:db.MAX_VARIANTS]
      d = Draft(str(partner.id), offer=dict.fromkeys(offer, 1),
                request=dict.fromkeys(request, 1), mutual=True)
      db.require_mutual(current, other, d.offer, d.request)
      note = ""
      if len(give) > db.MAX_VARIANTS or len(get) > db.MAX_VARIANTS:
        note = f"Included {len(d.offer)} of {len(give)} offers and {len(d.request)} of {len(get)} requests."
      return s.child("draft", draft=d), note

    return start

  if not outgoing:
    v.choose("Choose a Wishlist Match", options, lambda value: replace(s, key=value, page=page), remember=False)
    p.add_row(v.go("Draft Trade", begin(False), disabled=selected is None),
              v.go("Draft with Matches", begin(True), PRIMARY, disabled=selected is None))
  v.pages(len(matches), v.go("Refresh", replace(s, page=0)))


async def draft(v):
  from .hub import option
  s, d, p = v.s, v.s.draft, v.panel
  await v.section_header(TITLE, f"Trade with <@{d.partner}>")
  partner = await db.read(d.partner) if d.request or d.mutual else None
  summaries = {}
  if d.mutual:
    lines = ["**Draft with Matches** • Keep at least one Wishlist match on each side."]
    for side, label, giver, receiver in (("offer", "They want", v.r, partner),
                                         ("request", "You want", partner, v.r)):
      opposite = d.request if side == "offer" else d.offer
      matches = [k for k in db.matched_variants(giver, receiver) if k not in opposite]
      chosen = getattr(d, side)
      count = sum(k in chosen for k in matches)
      summaries[side] = f"**{label}:** {count} of {len(matches)} possible in draft {side}."
    lines.append("-# Edit either side to see all matches. Remove a variant to free a slot.")
    p.add_text("\n\n".join(lines))
  else:
    p.add_text("Choose what to give and what to request. Remove a fully allocated variant to change its quantity.")
  pending = sum(len(s.picks.get(side, ())) for side in ("offer", "request"))
  if pending:
    p.add_text(f"**{pending} selected for removal** • All drafted copies of each selected variant will be removed.")
  buttons = []
  for side, label in (("offer", "Offer"), ("request", "Request")):
    items = getattr(d, side)
    owner = v.r if side == "offer" else partner
    empty = "No Holos offered yet." if side == "offer" else "Leave this side empty to send a gift."
    if d.mutual:
      empty = f"Select Edit {label} to add a Wishlist match."
    rows = [(k, n, "") for k, n in items.items()]
    await add_side(p, v.files, f"Your {label}", rows, empty, levels=owner.enhancements if items else None,
                   subtitle=summaries.get(side, ""))
    if items:
      selected = s.picks.get(side, ())
      options = [option(k, name(k), f"Copies: {n}", selected=k in selected) for k, n in items.items()]
      menu = discord.ui.Select(placeholder=f"Remove from {label}", options=options,
                               min_values=0, max_values=len(options))

      async def mark(i, side=side, items=items):
        values = tuple(k for k in i.data.get("values", ()) if k in items)
        await v.change(i, replace(s, picks={**s.picks, side: values}))

      menu.callback = mark
      p.add_labeled_select(f"Edit {label}", menu)
    buttons.append(v.go(f"Edit {label}", s.child("grid", by_character=not d.mutual, mode="owned", draft=d, side=side), PRIMARY))
  if pending:
    remaining = {side: {k: n for k, n in getattr(d, side).items() if k not in s.picks.get(side, ())}
                 for side in ("offer", "request")}
    updated = replace(s, draft=replace(d, **remaining), picks={})
    p.add_row(v.go("Cancel", replace(s, picks={})), v.go(f"Remove {pending}", updated, DANGER))
    return
  p.add_row(*buttons)
  p.add_row(v.go("Review Trade", s.child("review", draft=d), PRIMARY, not (d.offer and d.request) if d.mutual else not (d.offer or d.request)))


async def quantity(v):
  from .hub import option
  s, d, p = v.s, v.s.draft, v.panel
  r = await db.read(d.partner) if s.side == "request" else v.r
  count = limit(r, s.key, s.side)
  items = getattr(d, s.side)
  db.require(count, "That Holo is no longer available.")
  db.require(s.key in items or len(items) < 5, "Remove a variant before adding another.")
  await v.section_header(TITLE, side_title(d, s.side))
  p.add_text(f"Choose the total number of copies to {s.side}. This replaces the quantity in your draft.")
  p.add_separator()
  quantity_text = (f"### {name(s.key)}\n`{rarity_label(CARDS[s.key]['rarity'])}` • **Available:** `{count}`")
  if count == r.count(s.key):
    owner_text = "your" if s.side == "offer" else "your crewmate's"
    quantity_text += f"\n\n-# ⚠️ Selecting `{count}` includes {owner_text} last copy."
  p.add_text(quantity_text)
  owner = v.i.guild.get_member(int(d.partner)) if s.side == "request" else v.i.user
  await v.picture(name(s.key), art.single, s.key, await art.owner_plate(owner))

  def add(value):
    new = replace(d, **{s.side: {**items, s.key: int(value)}})
    return replace(s.ancestor("draft"), draft=new)

  v.choose("Choose an Amount", [option(n, f"{n} {'copy' if n == 1 else 'copies'}",
           "⚠️ Last copy" if n == r.count(s.key) else "", selected=n == items.get(s.key))
           for n in range(1, count+1)], add, label="Quantity", remember=False)


async def review(v):
  s, d, p = v.s, v.s.draft, v.panel
  target = channel(v.i)
  if d:
    sender, recipient = v.actor, d.partner
    other = await db.read(recipient)
    if d.mutual:
      db.require_mutual(v.r, other, d.offer, d.request)
    sides = db.terms(v.r, other, d.offer, d.request)
  else:
    current = next((t for t in await db.trades(v.actor) if str(t["id"]) == s.key), None)
    db.require(current, "That trade is no longer active.")
    sender, recipient = current["sender"], current["recipient"]
    sides = json.loads(current["terms"])
    other = await db.read(recipient if sender == v.actor else sender)
  sent = sender == v.actor
  gift = not sides[1]
  noun = "Gift" if gift else "Trade"
  if d:
    subtitle = f"Review {noun} for <@{recipient}>"
    if d.mutual:
      subtitle = "Draft with Matches • " + subtitle
    help_text = "Check both sides before sending. Choose **Back** to edit your draft."
  elif sent:
    subtitle = f"Outgoing {noun} to <@{recipient}>"
    help_text = "Waiting for a response. You can cancel this offer before it's accepted."
  else:
    subtitle = f"Incoming {noun} from <@{sender}>"
    help_text = "Accept to transfer the listed Holos immediately. Decline to leave both collections unchanged."
  await v.section_header(TITLE, subtitle)
  if d or not sent:
    help_text += f"\n\n-# Trade announcements post in {target.mention}."
  p.add_text(help_text)
  give, get = sides if sent else reversed(sides)
  for heading, side in (("You Give", give), ("You Receive", get)):
    rows = [(e["key"], len(e["ids"]), warning(e)) for e in side]
    owner = v.r if heading == "You Give" else other
    await add_side(p, v.files, heading, rows, "Nothing", levels=owner.enhancements)
  if any(line["last"] for line in give):
    p.add_notices("⚠️ Giving away your last copy clears its pinned positions. "
                  "If it was your Prime, another owned variant becomes Prime when available.")

  async def send(i):
    channel(i)
    await db.send_trade(sender, recipient, d.offer, d.request, sides, mutual=d.mutual)
    return await announce(i, sender, recipient, sides, "Holo Gift Offered" if gift else "Holo Trade Offered", True)

  def decide(action):
    async def resolve(i):
      channel(i)
      await db.decide(v.actor, current, action)
      if action == "accepted":
        return await announce(i, sender, recipient, sides, f"Holo {noun} Complete!")
      return s.back, f"{noun} {action}."
    return resolve

  if d:
    p.add_row(v.go("Send Gift" if gift else "Send Offer", send, PRIMARY))
  elif sent:
    p.add_row(v.go(f"Cancel {noun}", decide("cancelled"), DANGER))
  else:
    p.add_row(v.go("Decline", decide("declined"), DANGER), v.go(f"Accept {noun}", decide("accepted"), PRIMARY))


SCREENS = {"trade_matches": trade_matches, "trade": trade, "draft": draft, "review": review, "pending": review, "quantity": quantity}
