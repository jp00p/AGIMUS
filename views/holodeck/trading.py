"""Private offer and request editor with snapshot-based trade review."""
import asyncio
import json
import logging
from dataclasses import dataclass, field, replace
from types import SimpleNamespace

import discord

from common.channel_utils import get_channel_id
from queries import holodeck as db
from rendering.holodeck import cards as art
from services.holodeck.catalog import CARDS, name, rarity_label
from views.shared.components import BadgeContainer
from views.shared.notification_dms import send_notification
from . import public as pub

PRIMARY = discord.ButtonStyle.primary
DANGER = discord.ButtonStyle.danger
TITLE = "Holo Trading"
FULL = "All three outgoing slots are in use. Cancel an offer or wait for a response to free a slot."


@dataclass(frozen=True)
class Draft:
  partner: str
  offer: dict = field(default_factory=dict)
  request: dict = field(default_factory=dict)
  from_matches: bool = False
  full_sides: frozenset = frozenset()
  previous: int | None = None
  original: tuple = ()

  def wishlist_only(self, side):
    return (self.from_matches or self.previous is not None) and side not in self.full_sides

  def scope(self, side, value):
    sides = self.full_sides | {side} if value == "all" else self.full_sides - {side}
    return replace(self, full_sides=sides)


def limit(roster, key, side):
  return db.trade_limit(roster, key, side == "offer")


def side_title(draft, side):
  action = "Offer to" if side == "offer" else "Request from"
  return f"{action} <@{draft.partner}>"


def description(key, count):
  return f"**{name(key)}** • `{rarity_label(CARDS[key]['rarity'])}` • `×{count}`"


def warning(entry, owner, pending_offer=False):
  if not entry["last"]:
    return ""
  key = entry["key"]
  if owner.uncommitted(key) > (0 if pending_offer else len(entry["ids"])):
    return ""
  affected = entry["impacts"]
  impacts = ", ".join(affected)
  if len(affected) > 3:
    impacts = ("Prime • " if "Prime" in affected else "") + f"{len(affected) - int('Prime' in affected)} lineup positions"
  combined = len(entry["ids"]) < owner.count(key)
  text = "⚠️ Last copy if all offers go through" if combined else "⚠️ Last copy"
  return text + (f" • Affects: {impacts}" if impacts else "")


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
  if not i.guild:
    # A DM has no Member. Resolve the same guild and permissions used by server trades.
    channel_id = get_channel_id(BAZAAR)
    target = i.client.get_channel(channel_id) if channel_id else None
    member = target.guild.get_member(i.user.id) if target else None
    db.require(member, "Open Holo Trading on the server to review this offer.")
    i = SimpleNamespace(guild=target.guild, user=member)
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
    panel.add_notices("Open **Holodeck → Trading** and choose the offer under **Incoming Trades** to review it.")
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
      user = i.client.get_user(int(owner)) or await i.client.fetch_user(int(owner))
      await send_notification(user, "trade_dms", view=pub.public(panel), files=files, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
      logging.getLogger(__name__).warning("Could not deliver Holo receipt to %s", owner, exc_info=True)


async def trade(v):
  from .hub import option
  s, p = v.s, v.panel
  channel(v.i)
  if await db.sweep_trades(v.actor):
    v.r = await db.read(v.actor)
  pending = await db.trades(v.actor)
  outgoing_count = sum(t["sender"] == v.actor for t in pending)
  full = outgoing_count >= db.MAX_OUTGOING
  await v.section_header(TITLE)
  p.add_text(f"You can send up to `{db.MAX_OUTGOING}` trades or gifts at a time, one per crewmate.")
  p.add_text("Each side can include up to `5` Variants and `10` copies per Variant. "
             "Leave your request empty to send a gift. Your crewmate still needs to accept it.")
  p.add_text("You can offer your last unlocked copy. To unlock a Holo, open **Roster**, choose a Character and Variant, then select **Duplicates Only** or **Any Copy**.")
  partner_id = s.picks.get("partner")
  defaults = []
  if partner_id and not full and not v.r.has_offer(partner_id) and v.i.guild.get_member(partner_id):
    defaults.append(discord.SelectDefaultValue(id=partner_id, type=discord.SelectDefaultValueType.user))
  select = discord.ui.UserSelect(placeholder="Select a Crewmate", disabled=full, default_values=defaults)

  async def start(i):
    async def check(event):
      channel(event)
      member = select.values[0]
      db.require(str(member.id) != v.actor and not member.bot, "Choose another crew member.")
      (await db.read(v.actor)).require_slot(member.id)
      s.picks["partner"] = member.id
      return s.child("draft", draft=Draft(str(member.id))), ""
    await v.change(i, check)

  select.callback = start
  p.add_separator()
  p.add_text("## Start Trade")
  p.add_labeled_select("New Trade", select)
  if full:
    p.add_text(FULL)
  elif outgoing_count:
    p.add_text("-# You can offer the same copy to multiple crewmates. If another trade takes that copy, AGIMUS will use an eligible replacement or cancel the offer.")
  incoming = [t for t in pending if t["sender"] != v.actor]
  outgoing = [t for t in pending if t["sender"] == v.actor]
  if pending:
    p.add_separator()
    p.add_text(f"## Trades In Progress\n**Incoming:** `{len(incoming)}` • "
               f"**Outgoing:** `{outgoing_count} / {db.MAX_OUTGOING}`")
  for sent, title, rows in ((False, "Incoming", incoming), (True, "Outgoing", outgoing)):
    if not rows:
      continue
    page = min(s.page, (len(rows)-1)//20)
    options = []
    for t in rows[page*20:page*20+20]:
      partner = v.i.guild.get_member(int(t["recipient"] if sent else t["sender"]))
      label = ("To " if sent else "From ") + (partner.display_name if partner else "Crew Member")
      offer, request = json.loads(t["terms"])
      give, get = (offer, request) if sent else (request, offer)
      parts = []
      for direction, entries in (("Give", give), ("Receive", get)):
        if entries:
          parts.append(f"{direction}: " + ", ".join(name(e["key"]) for e in entries))
      prefix = "Counter-Offer • " if t.get("is_counter") else "Gift • " if not request else ""
      detail = prefix + " • ".join(parts)
      options.append(option(t["id"], label, detail))
    p.add_text(f"-# {title} Trades")
    v.choose(f"Review an {title.lower()} trade", options, lambda key: s.child("pending", key=key), compact=True)
    if len(rows) > 20:
      v.pages(len(rows))
  p.add_separator()
  p.add_text("## Trade Matches")
  p.add_text("Find crewmates who have a Holo on your Wishlist and want one you can offer.")
  p.add_row(v.go("View Trade Matches", s.child("trade_matches"), PRIMARY, disabled=not await member_matches(v)))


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
  await v.section_header(TITLE, "Trade Matches")
  matches = await member_matches(v)
  if not matches:
    p.add_text("No trade matches are available right now.")
    p.add_row(v.go("Refresh", replace(s, page=0)))
    return
  full = len(v.r.outgoing) >= db.MAX_OUTGOING
  page = min(s.page, (len(matches)-1)//20)
  here = matches[page*20:page*20+20]
  p.add_text(FULL if full else
             "**Draft** starts empty. **Draft With Results** adds one copy of up to five matching Variants per side in alphabetical order. "
             "Both start with Wishlist filters on. Switch either side to **Full Collection** to see all eligible Holos.")
  lines, options = [], []
  for index, (member, give, get) in enumerate(here, 1):
    counts = f"Give {len(give)} • Get {len(get)}"
    if v.r.has_offer(member.id):
      counts += " • Offer pending"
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
      current = await db.read(v.actor)
      current.require_slot(partner.id)
      if not with_matches:
        return s.child("draft", draft=Draft(str(partner.id), from_matches=True)), ""
      other = await db.read(partner.id)
      give = db.matched_variants(current, other)
      get = db.matched_variants(other, current)
      # Reserve one distinct match per side before filling the remaining slots.
      pair = next(((a, b) for a in give for b in get if a != b), None)
      db.require(pair, "These results have changed. Refresh Trade Matches.")
      offer = [k for k in give if k != pair[1]][:db.MAX_VARIANTS]
      request = [k for k in get if k not in offer][:db.MAX_VARIANTS]
      d = Draft(str(partner.id), offer=dict.fromkeys(offer, 1),
                request=dict.fromkeys(request, 1), from_matches=True)
      note = ""
      if len(give) > db.MAX_VARIANTS or len(get) > db.MAX_VARIANTS:
        note = f"Included {len(d.offer)} of {len(give)} offers and {len(d.request)} of {len(get)} requests."
      return s.child("draft", draft=d), note

    return start

  blocked = full or selected is None or v.r.has_offer(selected.id)
  v.choose("Select a Trade Match", options, lambda value: replace(s, key=value, page=page), remember=False)
  p.add_row(v.go("Draft", begin(False), disabled=blocked),
            v.go("Draft With Results", begin(True), PRIMARY, disabled=blocked))
  v.pages(len(matches), v.go("Refresh", replace(s, page=0)))


async def partner_inventory(draft, actor):
  roster = await db.read(draft.partner)
  db.release_counter_reservation(roster, draft.previous, actor)
  return roster


def changes(before, after):
  lines = []
  for label, old, new in zip(("You Give", "You Receive"), before, after):
    entries = []
    for key in sorted(old.keys() | new.keys(), key=name):
      start, end = old.get(key, 0), new.get(key, 0)
      if start != end:
        action = "Added" if not start else "Removed" if not end else "Quantity"
        entries.append(f"• {action} **{name(key)}** • ×{start} → ×{end}")
    if entries:
      lines.append(f"### {label}\n" + "\n".join(entries))
  return "\n".join(lines)


def perspective(trade, actor):
  sides = db.trade_quantities(json.loads(trade["terms"]))
  return sides if actor == trade["sender"] else sides[::-1]


async def offer_history(v):
  s, p = v.s, v.panel
  active = next((t for t in await db.trades(v.actor) if str(t["id"]) == s.key), None)
  db.require(active, "This negotiation has changed. Reopen Holo Trading.")
  trade = active
  for _ in range(s.page):
    trade = await db.previous_offer(trade)
    db.require(trade, "This offer is no longer available.")
  older = await db.previous_offer(trade)
  await v.section_header(TITLE, "Offer History", page_title=True)
  status = "Replaced" if s.page else "Current"
  p.add_text(f"## {status} Offer from <@{trade['sender']}>\n-# Read only • Latest first")
  amounts = perspective(trade, v.actor)
  if older:
    p.add_separator()
    p.add_text("## What Changed\n" + changes(perspective(older, v.actor), amounts))
  for label, items in zip(("You Give", "You Receive"), amounts):
    await add_side(p, v.files, label, [(k, n, "") for k, n in items.items()])
  p.add_row(v.go("Newer", replace(s, page=max(0, s.page-1)), disabled=not s.page),
            v.go("Older", replace(s, page=s.page+1), disabled=not older))


async def offer_details(p, files, sides, viewer, other, sent, help_text, *, before=(), exclude=None):
  """Render both sides from the viewer's perspective using the reviewed inventory snapshot."""
  timers = [owner.recovery_until(line["key"]) for owner, side in zip((viewer, other) if sent else (other, viewer), sides)
            for line in side if owner.recovery_until(line["key"])]
  if timers:
    help_text += f"\n-# Away Mission cooldowns carry over • {len(timers)} affected • Latest expiry <t:{max(timers)}:R>"
  giver = viewer if sent else other
  shared, separate = [], []
  for entry in sides[0]:
    key = entry["key"]
    promised = giver.promised(key, exclude)
    if promised.intersection(entry["ids"]):
      shared.append(name(key))
    elif promised and sent and exclude is None:
      separate.append(name(key))
  if shared:
    help_text += ("\n\n⚠️ **Competing offers** • " + ", ".join(shared)
                  + "\nThe first acceptance wins. Other offers stay open only if eligible copies of the same Variants remain.")
  if separate:
    help_text += ("\n\n⚠️ **Also offered elsewhere** • " + ", ".join(separate)
                  + "\nSeparate copies are available for these Variants.")
  p.add_text(help_text)
  give, get = sides if sent else reversed(sides)
  if before:
    after = db.trade_quantities((give, get))
    p.add_separator()
    p.add_text("## What Changed\n" + changes(before, after))
  reviewed_last = set()
  for heading, side in (("You Give", give), ("You Receive", get)):
    owner = viewer if heading == "You Give" else other
    rows = [(e["key"], len(e["ids"]), warning(e, owner, exclude is not None and owner is giver)) for e in side]
    if heading == "You Give":
      reviewed_last = {key for key, _, note in rows if note}
    await add_side(p, files, heading, rows, "Nothing", levels=owner.enhancements)
  if reviewed_last:
    p.add_notices("⚠️ Giving away your last copy clears its pinned positions. "
                  "If it was your Prime, another owned Variant becomes Prime when available.")
  return reviewed_last


async def notify_offer(i, trade_id, sides, proposer, recipient, before=()):
  """Send the recipient one snapshot after the offer or replacement commits."""
  sender, owner = proposer.owner, recipient.owner
  if owner not in await db.trade_notifications(sender, owner):
    return
  noun = "Counter-Offer" if before else "Trade" if sides[1] else "Gift"
  panel = BadgeContainer(color=pub.GOLD)
  files = [pub.file(await art.render(art.banner, TITLE), "holo-trading-banner.png")]
  pub.gallery(panel, TITLE, files[0].filename)
  panel.add_separator()
  panel.add_text(f"# Incoming {noun} from <@{sender}>")
  help_text = "Review the current offer before accepting or declining."
  if before:
    help_text = "This counter-offer replaces the previous offer. " + help_text
  # The roster snapshots predate the new reservation, just like the draft review.
  await offer_details(panel, files, sides, recipient, proposer, False, help_text, before=before)
  if 0 < trade_id <= 0xFFFFFFFF:
    panel.add_row(pub.ReviewOffer(trade_id))
  else:
    panel.add_notices("Open **Holodeck → Trading → Incoming Trades** on the server to respond.")
  try:
    user = i.client.get_user(int(owner)) or await i.client.fetch_user(int(owner))
    await send_notification(user, "trade_dms", view=pub.public(panel), files=files)
  except discord.HTTPException:
    logging.getLogger(__name__).warning("Could not deliver incoming Holo offer to %s", owner, exc_info=True)


async def draft(v):
  from .hub import option
  s, d, p = v.s, v.s.draft, v.panel
  title = "Counter-Offer for" if d.previous else "Trade with"
  await v.section_header(TITLE, f"{title} <@{d.partner}>", page_title=True)
  partner = await partner_inventory(d, v.actor) if d.previous or d.request or d.from_matches else None
  summaries = {}
  if d.previous:
    p.add_text("Edit either side privately. The current offer stays open until you send. "
               "Choose **Back** to discard your draft.")
    unavailable = [name(k) for k, n in d.request.items() if partner.available(k) < n]
    if unavailable:
      p.add_text("⚠️ Remove or reduce these requests to respect your crewmate's current availability: "
                 + ", ".join(unavailable))
  elif d.from_matches:
    p.add_text("Edit either side to switch between Wishlisted and Full Collection. Your selections stay in the draft.")
    for side, label, giver, receiver in (("offer", "They want", v.r, partner),
                                         ("request", "You want", partner, v.r)):
      opposite = d.request if side == "offer" else d.offer
      matches = [k for k in db.matched_variants(giver, receiver) if k not in opposite]
      chosen = getattr(d, side)
      count = sum(k in chosen for k in matches)
      summaries[side] = f"**{label}:** {count} of {len(matches)} possible in draft {side}."
  else:
    p.add_text("Choose what to give and what to request. Select a drafted Variant in the picker to change its quantity.")
  pending = sum(len(s.picks.get(side, ())) for side in ("offer", "request"))
  if pending:
    p.add_text(f"**{pending} selected for removal** • All drafted copies of each selected variant will be removed.")
  for side, label in (("offer", "Offer"), ("request", "Request")):
    items = getattr(d, side)
    owner = v.r if side == "offer" else partner
    empty = "No Holos offered yet." if side == "offer" else "Leave this side empty to send a gift."
    if d.previous and side == "request":
      empty = "Choose at least one Holo to request."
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
    if not pending:
      grid = s.child("grid", by_character=not d.from_matches, mode="owned", draft=d, side=side)
      discord.ui.Container.add_item(p, discord.ui.ActionRow(v.go(f"Edit {label}", grid, PRIMARY)))
  if pending:
    remaining = {side: {k: n for k, n in getattr(d, side).items() if k not in s.picks.get(side, ())}
                 for side in ("offer", "request")}
    updated = replace(s, draft=replace(d, **remaining), picks={})
    p.add_row(v.go("Cancel", replace(s, picks={})), v.go(f"Remove {pending}", updated, DANGER))
    return
  if d.previous:
    changed = d.original != (d.offer, d.request)
    if not changed:
      p.add_notices("Change at least one Variant or quantity to review your counter-offer.")
    disabled = not (changed and d.offer and d.request) or bool(unavailable)
    p.add_row(v.go("Review Counter-Offer", s.child("review", draft=d), PRIMARY, disabled))
  else:
    p.add_row(v.go("Review Trade", s.child("review", draft=d), PRIMARY, not (d.offer or d.request)))


async def quantity(v):
  from .hub import option
  s, d, p = v.s, v.s.draft, v.panel
  r = await partner_inventory(d, v.actor) if s.side == "request" else v.r
  count = limit(r, s.key, s.side)
  items = getattr(d, s.side)
  db.require(count, "That Holo is no longer available.")
  await v.section_header(TITLE, side_title(d, s.side), page_title=True)
  p.add_text(f"Select the total number of copies to include in your {s.side}.")
  p.add_separator()
  quantity_text = (f"### {name(s.key)}\n`{rarity_label(CARDS[s.key]['rarity'])}` • **Available:** `{count}`"
                   f" • **Currently in Draft:** `{items.get(s.key, 0)}`")
  p.add_text(quantity_text)
  p.add_separator()
  owner = channel(v.i).guild.get_member(int(d.partner)) if s.side == "request" else v.i.user
  await v.picture(name(s.key), art.single, s.key, await art.owner_plate(owner))
  p.add_notices(f"### Traits\n-# {CARDS[s.key]['traits']}")
  p.add_separator()

  replacing = s.key not in items and len(items) >= db.MAX_VARIANTS
  notes = []
  if replacing:
    notes.append(f"All five slots are filled. Choose which Variant to replace with **{name(s.key)}**. "
                 "Your draft changes only after you select a quantity.")
  remaining = r.uncommitted(s.key)
  free = len(r.trade_copies(s.key))
  if s.side == "offer" and r.promised(s.key):
    if count > free:
      threshold = f"Selecting more than `{free}`" if free else "Any quantity"
      notes.append(f"⚠️ Already offered elsewhere. {threshold} reuses a copy. "
                   "If another trade takes that copy, AGIMUS will use an eligible replacement or cancel the offer.")
    else:
      notes.append("⚠️ Already offered elsewhere. These copies are separate, so both offers can be accepted.")
    if count == r.count(s.key):
      remaining = count
    elif count > free:
      remaining = 0
  if 0 < remaining <= count:
    owner_text = "your" if s.side == "offer" else "your crewmate's"
    condition = " if all offers go through" if remaining < r.count(s.key) else ""
    notes.append(f"-# ⚠️ Selecting `{remaining}` includes {owner_text} last copy{condition}.")
  if notes:
    p.add_text("\n\n".join(notes))

  if replacing:
    def swap(key):
      return replace(s, picks={"replace": key})

    v.choose("Replace a Variant", [option(k, name(k), f"Copies: {n}", selected=k == s.picks.get("replace"))
                                  for k, n in items.items()], swap, label="Replace", remember=False)
    if s.picks.get("replace") not in items:
      return
    items = {k: n for k, n in items.items() if k != s.picks["replace"]}

  def add(value):
    new = replace(d, **{s.side: {**items, s.key: int(value)}})
    return replace(s.ancestor("draft"), draft=new)

  def quantity_note(n):
    warnings = []
    if n == remaining:
      warnings.append("Last copy")
    if s.side == "offer" and n > free:
      warnings.append("Competing offer")
    return "⚠️ " + " • ".join(warnings) if warnings else ""

  v.choose("Select a Quantity", [option(n, f"{n} {'copy' if n == 1 else 'copies'}",
           quantity_note(n), selected=n == items.get(s.key))
           for n in range(1, count+1)], add, label="Quantity", remember=False)


def mission_notice(blocks, sent):
  lines = ["The recipient can accept after the mission ends." if sent else
           "Refresh after the mission ends to accept this offer."]
  for key, role, due in blocks:
    state = "🚀 On an Away Mission" if role == "deployed" else "🛡️ Protected During an Away Mission"
    lines.append(f"### {name(key)}")
    lines.append(f"**Reason:** {state}.")
    if due:
      lines.append(f"**Expected Return:** <t:{due}:R>")
  action = "cancel" if sent else "decline"
  footer = f"You can still {action} this offer."
  if any(role == "deployed" for _, role, _ in blocks):
    footer = "If a deployed copy in this offer is lost, the offer will be cancelled automatically. " + footer
  return "\n".join([*lines, "", footer])


async def review(v):
  s, d, p = v.s, v.s.draft, v.panel
  target = channel(v.i)
  previous = None
  if d:
    sender, recipient = v.actor, d.partner
    other = await partner_inventory(d, sender)
    sides = db.terms(v.r, other, d.offer, d.request)
  else:
    current = next((t for t in await db.trades(v.actor) if str(t["id"]) == s.key), None)
    db.require(current, "That trade is no longer active.")
    if s.mode == "incoming_dm":
      db.require(current["recipient"] == v.actor, "This offer is unavailable.")
    previous = await db.previous_offer(current)
    sender, recipient = current["sender"], current["recipient"]
    sides = json.loads(current["terms"])
    other = await db.read(recipient if sender == v.actor else sender)
  sent = sender == v.actor
  problem = ""
  blocks = []
  if not d:
    a, b = (v.r, other) if sent else (other, v.r)
    if db.cancellation_reason(a, b, sides):
      reason = await db.recheck_trade(current)
      if reason:
        await v.section_header(TITLE, "Offer Cancelled")
        p.add_text(f"## Reason\n{reason}")
        return
      return await v.section_header(TITLE, "This offer changed. Reopen Trading.")
    blocks = db.mission_blocks(a, b, sides)
    problem = mission_notice(blocks, sent) if blocks else db.trade_problem(a, b, current["id"], sides)
  gift = not sides[1]
  noun = "Counter-Offer" if previous or (d and d.previous) else "Gift" if gift else "Trade"
  if d:
    subtitle = f"Review {noun} for <@{recipient}>"
    help_text = "Check both sides before sending. Choose **Back** to edit your draft."
  elif sent:
    subtitle = f"Outgoing {noun} to <@{recipient}>"
    help_text = "Waiting for a response. You can cancel this offer before it's accepted."
  else:
    subtitle = f"Incoming {noun} from <@{sender}>"
    help_text = "Accept to transfer the listed Holos immediately. Decline to leave both collections unchanged."
  await v.section_header(TITLE, subtitle, page_title=True)
  if problem:
    p.add_separator()
    if not blocks:
      action = "cancel" if sent else "decline"
      problem += f" You can still {action} this offer."
    help_text = f"## ⚠️ {noun} Temporarily Unavailable\n{problem}"
  elif d and d.previous:
    help_text += "\n\nSending replaces the current offer privately. Only your crewmate can accept."
  elif previous and not sent:
    help_text += f" Only the completed trade posts in {target.mention}."
  elif d or not sent:
    help_text += f"\n\n-# Trade announcements post in {target.mention}."
  before = d.original if d else perspective(previous, v.actor) if previous else ()
  reviewed_last = await offer_details(p, v.files, sides, v.r, other, sent, help_text,
                                      before=before, exclude=None if d else current["id"])

  async def send(i):
    channel(i)
    if d.previous:
      new_id = await db.send_counter(sender, recipient, d.previous, d.offer, d.request, sides)
      await notify_offer(i, new_id, sides, v.r, other, d.original[::-1])
      if not i.guild:
        from .hub import Screen
        return Screen("pending", key=str(new_id)), "Counter-offer sent."
      return s.ancestor("trade").child("pending", key=str(new_id)), "Counter-offer sent."
    new_id = await db.send_trade(sender, recipient, d.offer, d.request, sides)
    title = "Holo Gift Offered" if gift else "Holo Trade Offered"
    result, _ = await asyncio.gather(
      announce(i, sender, recipient, sides, title, True),
      notify_offer(i, new_id, sides, v.r, other),
    )
    return result

  def decide(action):
    async def resolve(i):
      channel(i)
      reason = await db.decide(v.actor, current, action, reviewed_last=reviewed_last)
      if not reason and action == "accepted":
        return await announce(i, sender, recipient, sides, "Holo Gift Complete!" if gift else "Holo Trade Complete!")
      notice = f"**{noun} Cancelled** • {reason}" if reason else f"{noun} {action}."
      if not i.guild:
        from .hub import Screen
        return Screen("receipt", receipt_title="Holo Trading", receipt_text=notice), ""
      return s.ancestor("trade"), notice
    return resolve

  if d:
    label = "Send Counter-Offer" if d.previous else "Send Gift" if gift else "Send Offer"
    p.add_row(v.go(label, send, PRIMARY))
    return

  if previous and s.mode == "confirm_end":
    label = "Cancel Counter-Offer" if sent else "Decline Counter-Offer"
    p.add_notices("This ends the negotiation. Earlier offers stay closed and no Holos will change hands.")
    p.add_row(v.go(label, decide("cancelled" if sent else "declined"), DANGER))
    return
  end = s.child("pending", key=s.key, mode="confirm_end") if previous else None
  p.add_row(v.go("Refresh", s))
  if sent:
    p.add_row(v.go(f"Cancel {noun}", end or decide("cancelled"), DANGER))
  else:
    controls = [v.go("Decline", end or decide("declined"), DANGER)]
    if all(sides):
      async def counter(i):
        roster = await db.read(v.actor)
        roster.require_slot(sender)
        offer, request = perspective(current, v.actor)
        edit = Draft(sender, offer.copy(), request.copy(), previous=current["id"],
                     original=(offer, request), full_sides=frozenset(("offer", "request")))
        return s.child("draft", draft=edit), ""
      controls.append(v.go("Counter Offer", counter))
    controls.append(v.go("Accept Gift" if gift else "Accept Trade", decide("accepted"), PRIMARY,
                          disabled=bool(problem)))
    p.add_row(*controls)
  if previous:
    p.add_row(v.go("Offer History", s.child("offer_history", key=s.key)))


SCREENS = {"offer_history": offer_history, "trade_matches": trade_matches, "trade": trade, "draft": draft, "review": review, "pending": review, "quantity": quantity}
