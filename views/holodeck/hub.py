"""Private Holodeck navigation, collection and Program controls."""
import asyncio
import logging
import random
from dataclasses import dataclass, field, replace
from functools import partial
from uuid import uuid4

import discord

from views.shared.announcements import announcement_channel
from common.channel_utils import get_channel_id
from common.config_utils import config
from queries import holodeck as db, pattern_buffers
from queries.trade_transactions import TradeConflict
from rendering.holodeck import cards as art
from services.holodeck.portraits import default_portrait
from services.holodeck.catalog import (
  CAPTAIN, CARDS, FAMILIES, PROGRAMS, RARITIES, TEAMS, TITLES, family, memberships, name, program_price, rarity_label
)
from views.crystals.components import PrivateView, button, PRIMARY
from views.shared.components import BadgeContainer
from views.shared.navigation import hub_links
from . import public as pub
from . import missions, trading, wishlist

MODES = {"prime": "Prime Holos", "owned": "Owned Variants", "missing": "Missing Variants",
         "spares": "Duplicates", "recent": "Recent Acquisitions", "archive": "Lifetime Archive",
         "catalog": "Full Catalog"}
CHARACTER_MODES = {
  "catalog": "All Characters", "owned": "Owned Characters", "missing": "Missing Characters",
  "partial": "Incomplete Sets", "complete": "Complete Sets",
}
SEARCH_FIELDS = {
  "all": "All Fields", "name": "Name", "traits": "Affiliation or Trait",
  "series": "Series", "rarity": "Rarity",
}
SERIES_NAMES = {
  "DS9": "Deep Space Nine", "DSC": "Discovery", "ENT": "Enterprise",
  "LDX": "Lower Decks", "TLO": "Timeline Originals", "PIC": "Picard",
  "S31": "Section 31", "SFA": "Starfleet Academy", "SNW": "Strange New Worlds",
  "TAS": "The Animated Series", "TNG": "The Next Generation", "TOS": "The Original Series",
  "VOY": "Voyager", "VST": "Very Short Treks",
}
TRADE_FLAGS = {"locked": "🔒 Locked", "spares": "🔑 Duplicates Only", "open": "🔓 Any Copy"}
DECK = "holodeck-4"
BAZAAR = "bahrats-bazaar"
PROGRAM_GIFS = (
  "https://i.imgur.com/REAq5Kw.gif",
)
PROGRAM_DISPLAY_SECONDS = 2.0
ENHANCEMENT_GIFS = ("https://i.imgur.com/YSwvM4T.gif", "https://i.imgur.com/gRBMTV1.gif")
ENHANCEMENT_DISPLAY_SECONDS = 2.0
ENHANCEMENT_SCOPE = "Enhancements apply to *every copy* of a Variant you ***own or collect later.***"


def enhancement_progress():
  panel = BadgeContainer(color=pub.GOLD)
  pub.heading(panel, "Rendering holographic projection...")
  panel.add_gallery(discord.MediaGalleryItem(url=random.choice(ENHANCEMENT_GIFS), description="Holographic projection"))
  return pub.public(panel)


def program_progress(program, quantity):
  panel = BadgeContainer(color=pub.GOLD)
  pub.heading(panel, "Program in Progress")
  panel.add_text(f"## Program: `{PROGRAMS[program][0]}`")
  panel.add_text(f"Generating `{quantity}` {'Holo' if quantity == 1 else 'Holos'}…")
  panel.add_separator()
  panel.add_gallery(discord.MediaGalleryItem(url=random.choice(PROGRAM_GIFS), description="Holodeck initialization"))
  return pub.public(panel)


@dataclass(frozen=True)
class Screen:
  kind: str = "hub"
  back: "Screen | None" = None
  page: int = 0
  query: str = ""
  mode: str = "prime"
  sort_by: str = "alpha_asc"
  by_character: bool = False
  wish_browse: bool = False
  owned_only: bool = False
  search_by: str = "all"
  program: str = "all"
  qty: int = 1
  qty_selected: bool = False
  key: str = ""
  group: str = ""
  team: str = ""
  preview_layout: bool = False
  slot: str = ""
  draft: "trading.Draft | None" = None
  deployment: "missions.Team | None" = None
  side: str = ""
  receipt_title: str = ""
  receipt_text: str = ""
  # A new child has independent menu history. Rebuilds and Back keep this screen's choices.
  picks: dict = field(default_factory=dict, compare=False, repr=False)

  @classmethod
  def completion(cls, interaction, message, title, detail):
    link = f"Your results were posted at {message.jump_url}"
    if interaction.channel_id == message.channel.id:
      return cls(), link
    return cls("receipt", receipt_title=title, receipt_text=f"{detail}\n\n{link}"), ""

  def ancestor(self, kind):
    screen = self
    while screen and screen.kind != kind:
      screen = screen.back
    if screen is None:
      raise ValueError(f"Missing parent screen: {kind}")
    return screen

  def child(self, kind, **fields):
    if kind in ("grid", "detail"):
      fields.setdefault("owned_only", self.owned_only)
    return Screen(kind, self, **fields)


def destination(i, place=""):
  if place:
    return announcement_channel(i, place)
  channel = i.channel
  if not i.guild or not hasattr(channel, "send"):
    return None
  thread = isinstance(channel, discord.Thread)
  parent = channel.parent_id if thread else channel.id
  policy = config["commands"]["badges collection"]
  blocked = {get_channel_id(item) for item in policy.get("blocked_channels", [])}
  if not policy["enabled"] or parent in blocked or channel.id in blocked:
    return None
  if not channel or (thread and (channel.archived or channel.locked)):
    return None
  send = "send_messages_in_threads" if thread else "send_messages"
  player, bot = channel.permissions_for(i.user), channel.permissions_for(i.guild.me)
  if (player.view_channel and getattr(player, send) and bot.view_channel and getattr(bot, send)
      and bot.attach_files and bot.embed_links):
    return channel
  return None


def option(value, label, detail="", selected=False):
  return discord.SelectOption(label=label[:100], value=str(value), description=detail[:100] or None, default=selected)


def buffers(amount):
  return f"{amount:,} Pattern Buffer{'s' if amount != 1 else ''}"


def programs(current, *, prices=False):
  return [option(k, f"{title} (All)" if k == "all" else title,
                 f"{buffers(program_price(k))} per Holo • {desc}" if prices else desc, k == current)
          for k, (title, _, desc) in PROGRAMS.items()]


def character_label(key):
  group = family(key)
  return "Peanut Hamper" if group == "Hamper" else group


def owned_variants(roster, key):
  return sum(bool(roster.count(k)) for k in FAMILIES[family(key)])


def representatives(roster, keys):
  """Filter by matching variants first, then choose a stable portrait for each character."""
  return [roster.prime.get(group) or default_portrait(group)
          for group in dict.fromkeys(map(family, keys))]


def matches(key, query, search_by="all"):
  if search_by in ("rarity", "series"):
    return query.strip().casefold() == CARDS[key][search_by].casefold()
  if search_by != "all":
    text = CARDS[key][search_by]
    if search_by == "name":
      text += " " + character_label(key)
    return all(word in text.casefold() for word in query.casefold().split())
  fields = ("character", "name", "series", "traits")
  text = " ".join([character_label(key), *(CARDS[key][field] for field in fields)]).casefold()
  ranks = {v.casefold() for v in RARITIES}
  return all(word == CARDS[key]["rarity"].casefold() if word in ranks else word in text
             for word in query.casefold().split())


def caption(r, k):
  status = "Prime" if r.prime.get(family(k)) == k else "Owned" if r.count(k) else "Missing"
  return f'{rarity_label(CARDS[k]["rarity"])} • {status}' + (f" ×{r.count(k)}" if r.count(k)>1 else "")


class Hub(PrivateView):
  def __init__(self, interaction, screen, notice=""):
    super().__init__(interaction.user.id, timeout=300)
    self.i = interaction
    self.s = screen
    self.panel = BadgeContainer(color=pub.GOLD)
    self.add_item(self.panel)
    self.notice = notice
    self.image = None
    self.keys = []
    self.public_grid = None
    self.public_legend = []
    self.pending_legend = None
    self.running_program = False
    self.rendering_preview = False

  def legend(self, *entries, anchor=None):
    """Anchor one page-specific legend to its explanatory text."""
    if entries:
      self.pending_legend = (anchor or self.panel.items[-1], "-# Legend: " + " ".join(entries))

  def finish_legend(self):
    if not self.pending_legend:
      return
    anchor, text = self.pending_legend
    panel = self.panel

    def size(component):
      children = component.get("components", ())
      return 1 + sum(size(child) for child in children) + int(bool(component.get("accessory")))

    # Include navigation, nested controls and section accessories in Discord's limit.
    if size(panel.to_component_dict()) + 2 > 40:
      anchor.content += "\n\n" + text
      return
    index = panel.items.index(anchor) + 1
    for offset, item in enumerate((discord.ui.Separator(), discord.ui.TextDisplay(text))):
      discord.ui.Container.add_item(panel, item)
      panel.items.insert(index + offset, panel.items.pop())

  async def build(self):
    if self.s.kind == "receipt":
      pub.heading(self.panel, self.s.receipt_title)
      self.panel.add_text(self.s.receipt_text)
      self.panel.add_toggle_row(button("Close", self.close), self.go("Back to Holodeck", Screen(), PRIMARY))
      return self
    self.r = await db.read(self.actor)
    if self.s.kind in missions.SCREENS:
      await missions.SCREENS[self.s.kind](self)
    elif self.s.kind in wishlist.SCREENS:
      await wishlist.SCREENS[self.s.kind](self)
    elif self.s.kind in trading.SCREENS:
      await trading.SCREENS[self.s.kind](self)
    else:
      await getattr(self, self.s.kind)()
    if self.notice:
      self.panel.add_notices(self.notice)
    nav = []
    if self.s.back and self.s.kind != "wish_clear":
      nav.append(self.go("Back", self.s.back))
    nav.append(button("Close", self.close))
    if self.s.back and self.s.back.kind != "hub":
      nav.append(self.go("Back to Main", Screen(), PRIMARY))
    if self.s.kind == "hub":
      self.panel.add_row(self.go("Notification Settings", self.s.child("notifications")))
      self.panel.add_row(*hub_links(self, self.actor, holodeck=True, home=True))
    self.panel.add_toggle_row(*nav)
    self.finish_legend()
    return self

  async def on_error(self, error, item, interaction):
    if isinstance(error, discord.NotFound) and error.code == 10062:
      logging.getLogger(__name__).warning(
        "Expired Holodeck interaction on %s after %.2fs", self.s.kind,
        (discord.utils.utcnow() - interaction.created_at).total_seconds())
      self.busy = False
      return
    if self.running_program or self.rendering_preview:
      self.stop()
    else:
      self.busy = False
    await discord.ui.DesignerView.on_error(self, error, item, interaction)
    if isinstance(error, discord.NotFound) and error.code == 10015:
      return
    try:
      await self.report_failure(interaction)
    except discord.NotFound as failure:
      if failure.code not in (10015, 10062):
        raise

  async def report_failure(self, interaction):
    if self.rendering_preview:
      panel = BadgeContainer(color=pub.GOLD)
      pub.heading(panel, "Preview Interrupted")
      panel.add_text("Reopen Enhancements to try the preview again.")
      panel.add_row(pub.OpenHolodeck())
      await interaction.edit_original_response(view=pub.public(panel), attachments=[])
      return
    if self.running_program:
      panel = BadgeContainer(color=pub.GOLD)
      pub.heading(panel, "Program Interrupted")
      panel.add_text("Check Recent Acquisitions and your Pattern Buffer balance before running another Program.")
      panel.add_row(pub.OpenHolodeck())
      await interaction.edit_original_response(view=pub.public(panel), attachments=[])
      return
    send = interaction.followup.send if interaction.response.is_done() else interaction.response.send_message
    if self.s.kind in missions.SCREENS:
      await send("AGIMUS couldn't open that screen. Check Away Missions for your team’s status and saved reports.",
                 ephemeral=True)
      return
    await send("AGIMUS couldn't finish that request. Check Recent and your balance before retrying.", ephemeral=True)

  async def change(self, i, target):
    if not i.response.is_done():
      await i.response.defer()
    try:
      notice = ""
      if callable(target):
        target, notice = await target(i)
      view = await Hub(i, target, notice).build()
    except TradeConflict as error:
      self.busy = False
      await i.followup.send(str(error), ephemeral=True)
      return
    await self.swap(i, view)

  def go(self, label, target, style=discord.ButtonStyle.secondary, disabled=False):
    return button(label, partial(self.change, target=target), style, disabled=disabled)

  def choose(self, placeholder, options, target, *, label=None, remember=True, compact=False):
    if not options:
      if label:
        self.panel.add_labeled_select(label, discord.ui.Select(
          placeholder=placeholder, options=[option("empty", "No matching Holos")], disabled=True))
      return
    if remember and not any(o.default for o in options):
      previous = self.s.picks.get(placeholder)
      for entry in options:
        entry.default = entry.value == previous
    select = discord.ui.Select(placeholder=placeholder, options=options)

    async def selected(i):
      await i.response.defer()
      value = i.data["values"][0]
      if remember:
        self.s.picks[placeholder] = value
      await self.change(i, target(value))

    select.callback = selected
    if label:
      self.panel.add_labeled_select(label, select)
    elif compact:
      discord.ui.Container.add_item(self.panel, discord.ui.ActionRow(select))
    else:
      self.panel.add_row(select)

  def prompt(self, title, label, current, target, limit=50):
    async def open_modal(i):
      field = discord.ui.InputText(value=current, required=False, max_length=limit)
      modal = discord.ui.DesignerModal(discord.ui.Label(label, field), title=title, timeout=300)

      async def submit(event):
        if await self.interaction_check(event):
          await self.change(event, target((field.value or "").strip()))

      modal.callback = submit
      await i.response.send_modal(modal)
      self.busy = False

    return button(title, open_modal)

  def update(self, screen, action, **params):
    async def apply(i):
      await db.edit(self.actor, action, **params)
      return screen, ""
    return apply

  async def picture(self, description, draw, *args, keys=(), levels=None):
    if draw in (art.single,art.roster):
      levels = self.r.enhancements if levels is None else levels
      self.image = await art.enhanced(draw,args,levels)
    else:
      self.image = await art.render(draw, *args)
    filename = "holodeck.webp" if self.image.startswith(b"RIFF") else "holodeck.png"
    self.keys = list(dict.fromkeys(k for k in keys if k))
    self.files.append(pub.file(self.image,filename))
    pub.gallery(self.panel, description,filename)
    if draw in (art.banner, art.cast):
      self.panel.add_separator()

  async def section_header(self, title, subtitle=""):
    """Keep decorative banners separate from the artwork used by Post to Channel."""
    filename = f"{title.lower().replace(' ', '-')}-banner.png"
    self.files.append(pub.file(await art.render(art.banner, title), filename))
    pub.gallery(self.panel, title, filename)
    self.panel.add_separator()
    if subtitle:
      self.panel.add_text(f"## {subtitle}")

  def pages(self, size, *controls, per_page=20):
    total = max(1, (size + per_page - 1) // per_page)
    page = min(self.s.page, total - 1)
    self.panel.add_row(self.go("Previous", replace(self.s, page=page-1), disabled=page == 0),
                       self.go("Next", replace(self.s, page=page+1), disabled=page+1 == total), *controls)
    self.panel.add_page_count(page, total)

  def share(self, title):
    async def post(i):
      if self.s.kind == "detail" and self.r.count(self.s.key):
        current = await db.read(i.user.id)
        db.require(current.count(self.s.key), "This Holo is no longer in your collection.")
      if self.s.kind == "crew":
        current = await db.read(i.user.id)
        team = self.s.team
        lineup = current.lineup(team)
        custom = current.titles.get(team, "").strip()
        if team == "club":
          db.require(any(lineup), "Add a Holo to your Dustbuster Club before posting.")
          image = await art.render(art.cast, team, lineup, i.user.display_name, custom)
        else:
          db.require(any(lineup), "Assign at least one crew member before posting your Bridge Crew.")
          if self.s.preview_layout:
            db.require(lineup == self.r.lineup(team) and custom == self.r.titles.get(team, "").strip(),
                       "Your Bridge Crew changed. Go back and open View Layout again before posting.")
            image = self.image
          else:
            image = await art.render(art.poster, lineup, i.user.display_name, custom)
        return await self.publish(i, "", title, image, [key for key in lineup if key], custom=custom)
      image = await art.enhanced(art.roster,self.public_grid,self.r.enhancements) if self.public_grid else self.image
      return await self.publish(i, "", title, image, self.keys)
    empty_crew = self.s.kind == "crew" and not self.keys
    return self.go("Post to Channel", post, PRIMARY, empty_crew or not destination(self.i))

  async def publish(self, i, place, title, image, keys, *, results=None, custom=""):
    channel = destination(i, place)
    db.require(channel, "This channel is unavailable for posting.")
    panel = BadgeContainer(color=pub.GOLD)
    filename = "holodeck.webp" if image.startswith(b"RIFF") else "holodeck.png"
    files = [pub.file(image,filename)]
    if results:
      await pub.materialized(panel, files, i.user, self.s.program, results)
    else:
      pub.heading(panel, title)
      if self.s.kind == "crew":
        caption = "Landing Party" if self.s.team == "club" else "Senior Staff"
        if custom:
          panel.add_text(f"## {discord.utils.escape_markdown(custom)}")
          panel.add_separator()
        panel.add_text(f"### {i.user.mention}'s {caption}")
      elif self.s.kind == "grid":
        panel.add_text(f"**Shared by {i.user.mention}**")
      elif self.s.kind == "detail" and not self.r.count(self.s.key):
        panel.add_text(f"**Database Preview** • Shared by {i.user.mention}")
      else:
        panel.add_text(f"**Owned By {i.user.mention}**")
      panel.add_separator()
      pub.gallery(panel, ", ".join(map(name, keys)) or title,filename)
      if self.s.kind == "grid" and self.public_legend:
        panel.add_separator()
        panel.add_text("-# Legend: " + " ".join(self.public_legend))
    if len(set(keys)) > 1:
      panel.add_row(pub.InspectMany(keys))
    panel.add_row(*([pub.Inspect(keys[0])] if len(set(keys)) == 1 and self.s.kind != "detail" else []), pub.OpenHolodeck())
    mentions = discord.AllowedMentions.none()
    if results or self.s.kind == "crew":
      mentions.users = [i.user]
    attachments = {"files": files} if results else {"file": files[0]}
    msg = await channel.send(view=pub.public(panel), allowed_mentions=mentions, **attachments)
    if results:
      count = len(results)
      detail = (f"You ran `{title}` and generated **{count} Holo{'s' if count != 1 else ''}**.")
      return Screen.completion(i, msg, "Program Complete", detail)
    return Screen(), f"Your post is at {msg.jump_url}"

  async def earned(self):
    rows = await db.earned_achievements(self.actor)
    p = self.panel
    await self.section_header("Holodeck Achievements")
    if rows:
      page = min(self.s.page, (len(rows)-1)//5)
      p.add_text(f"## {len(rows):,} earned • Most recent first")
      for date, entry in rows[page*5:page*5+5]:
        p.add_notices(f"### {entry['title']}\n{entry['description']}\n\n-# Earned {date:%b %d, %Y}")
      if len(rows) > 5:
        self.pages(len(rows), per_page=5)
    else:
      p.add_text("No achievements earned yet. Collect Holos and enhance your Variants to get started.")

  async def notifications(self):
    p = self.panel
    pub.heading(p, "Notification Settings")
    p.add_text("Choose which Holodeck updates to receive by DM. Notifications must also be enabled in `/settings`.")
    preferences = (
      ("achievement_dms", "Achievements", "Receive a card for new achievements, including those earned retroactively."),
      ("trade_dms", "Holo Trading", "Receive a receipt and a link to the announcement when a trade or gift is completed."),
      ("mission_dms", "Away Missions", "Receive the full mission report and a link to its public announcement."),
    )
    for setting, title, detail in preferences:
      enabled = getattr(self.r, setting)
      p.add_notices(f"## {title}\n{detail}")
      p.add_row(self.go("Notifications On" if enabled else "Notifications Off",
                        self.update(self.s, setting, value=not enabled), PRIMARY if enabled else discord.ButtonStyle.secondary))

  async def enhancements(self):
    s, r, p = self.s, self.r, self.panel
    await self.section_header("Enhancements")
    categories = {"ready": "Ready to Enhance", "upgraded": "Enhanced", "max": "Fully Enhanced"}
    mode = s.mode if s.mode in categories else "ready"
    groups = {}
    for k in r.copies:
      if k == CAPTAIN or not r.count(k):
        continue
      level = r.enhancements.get(k, 0)
      ready = level < len(db.COSTS) and (r.universal_enhancements or r.duplicates(k) >= db.COSTS[level])
      if not {"ready": ready, "upgraded": level, "max": level == len(db.COSTS)}[mode]:
        continue
      if s.query.casefold().strip() in f"{family(k)} {name(k)}".casefold():
        groups.setdefault(family(k), []).append(k)
    help_text = {
      "ready": "Choose a character to see which variants you can upgrade now.",
      "upgraded": "Choose a character to review enhanced variants and see which can advance another tier.",
      "max": "Choose a character to view variants that have reached the final enhancement tier.",
    }[mode]
    info = ""
    if s.query:
      info += f"\n**Search:** {discord.utils.escape_markdown(s.query)}"
    gap = "\n\n" if s.query else "\n"
    if s.group:
      keys = sorted(groups.get(s.group, ()), key=name)
      page = min(s.page, max(0, (len(keys)-1)//20))
      here = keys[page*20:page*20+20]
      primes = set(r.prime.values()).intersection(here)
      prime_hint = "⭐ marks your Prime. " if primes else ""
      p.add_text(f"## {s.group} • {categories[mode]}\n{info}{gap}Choose a Holo below to view its Enhancement.\n\n{ENHANCEMENT_SCOPE}")
      if here:
        self.legend(f"{prime_hint}🟡 counts indicate copies you own.")
        await self.picture("Matching variants", art.roster, here, list(map(name, here)), s.group,
                           art.grid_detail(self.i.user.display_name, len(keys), page), (),
                           {k:r.count(k) for k in here}, primes)
        if len(keys) == 1:
          k = here[0]
          tier = db.ENHANCEMENTS[r.enhancements.get(k, 0)]
          p.add_row(self.go(f"{name(k)} • {tier}", s.child("upgrade", key=k), PRIMARY))
        else:
          options = [option(k, name(k), db.ENHANCEMENTS[r.enhancements.get(k, 0)]) for k in here]
          self.choose("Choose a Variant", options, lambda k: s.child("upgrade", key=k), remember=False)
        if len(keys) > 20:
          self.pages(len(keys))
      else:
        p.add_notices("No variants match this category anymore. Go back to choose another character.")
      return
    p.add_text(info + f"{gap}{help_text}\n\n{ENHANCEMENT_SCOPE}")
    names = sorted(groups, key=str.casefold)
    page = min(s.page, max(0, (len(names)-1)//20))
    if names:
      self.legend("🔵 counts indicate matching variants.")
      here = names[page*20:page*20+20]
      keys = [max(groups[g], key=lambda k: (r.enhancements.get(k, 0), k == r.prime.get(g))) for g in here]
      await self.picture("Matching characters", art.roster, keys, here, categories[mode],
                         f"{self.i.user.display_name} / {len(names)} Characters / Page {page+1}",
                         (), None, (), (), {k:len(groups[family(k)]) for k in keys})
    else:
      await self.picture("No Results", art.no_results)
      if mode == "ready" and not s.query:
        p.add_text("Collect more duplicates or earn Universal Upgrade Units on Away Missions.")
    self.choose("Category", [option(k, label, selected=k == mode) for k,label in categories.items()],
                lambda v: s if v == mode else replace(s, mode=v, page=0, back=s), remember=False)
    if names:
      self.choose("Choose a Character", [option(k, family(k), f"{len(groups[family(k)])} matching") for k in keys],
                  lambda k: s.child("enhancements", group=family(k), mode=mode, query=s.query), remember=False)
    p.add_toggle_row(self.go("Clear",replace(s,query="",page=0,back=s),disabled=not s.query),
                     self.prompt("Search","Character or Variant",s.query,lambda q: replace(s,query=q,page=0,back=s)))
    if len(names) > 20:
      self.pages(len(names))

  async def upgrade(self):
    s, r, p = self.s, self.r, self.panel
    k = s.key
    db.require(k != CAPTAIN and r.count(k), "This Holo is unavailable.")
    level = r.enhancements.get(k,0)
    preview = s.mode in ("preview","copies","universal")
    if preview:
      db.require(level == s.qty and level < len(db.COSTS), "Reopen this Holo to see its current Enhancement.")
    shortfall = 0
    if level < len(db.COSTS) and not r.universal_enhancements:
      shortfall = max(0, db.COSTS[level] - r.duplicates(k))
    if shortfall:
      needed = f"{shortfall} more duplicate{'s' if shortfall != 1 else ''}"
      guidance = (f"You need **{needed}** of this Variant or **1 Universal Upgrade Unit** "
                  "to preview the next holographic projection.")
      db.require(not preview, guidance)
    shown = level + int(preview)
    pub.heading(p, name(k))
    title = "Next Enhancement" if preview else "Current Enhancement"
    effects = (
      "", "Cool transporter beams illuminate the figure from behind.",
      "Antique gold trim frames the card and portrait.",
      "A nebula and starfield take the place of the transporter beams.",
      "Stars drift across the nebula behind a solar halo.",
      "Stars orbit the halo as a golden pulse radiates from the transporter pad.",
      "A holographic sheen sweeps across the card and a Solar Crest pulses in the footer.",
    )
    description = f"\n> {effects[shown]}" if preview else ""
    p.add_text(f"## {title}: *{db.ENHANCEMENTS[shown]}*{description}\n\n{ENHANCEMENT_SCOPE}")
    p.add_separator()
    p.add_text(f"-# **Owned:** {r.count(k)} • **Available duplicates:** {r.duplicates(k)} • **Universal Upgrade Units:** {r.universal_enhancements}")
    p.add_separator()
    await self.picture(name(k), art.single, k, await art.owner_plate(self.i.user), levels={k:shown})
    if level == len(db.COSTS):
      p.add_notices("Fully enhanced.")
      return
    cost = db.COSTS[level]
    price = f"{cost} duplicate{'s' if cost != 1 else ''}"
    if not preview:
      async def show_preview(i):
        if not i.response.is_done():
          await i.response.defer()
        await i.edit_original_response(view=enhancement_progress(), attachments=[])
        self.rendering_preview = True
        clock = asyncio.get_running_loop().time
        ready = clock() + ENHANCEMENT_DISPLAY_SECONDS
        target = s.child("upgrade", key=k, mode="preview", qty=level)
        try:
          view = await Hub(i, target).build()
        except TradeConflict as error:
          view = await Hub(i, Screen("enhancements"), str(error)).build()
        await asyncio.sleep(max(0, ready - clock()))
        await self.swap(i, view)

      if shortfall:
        p.add_notices(guidance)
      p.add_row(button("Preview Next Enhancement", show_preview, PRIMARY, disabled=bool(shortfall)))
    elif s.mode == "preview":
      p.add_row(self.go("Use Universal Upgrade Unit", s.child("upgrade", key=k, mode="universal", qty=level),
                        PRIMARY, not r.universal_enhancements),
                self.go(f"Spend {price}", s.child("upgrade", key=k, mode="copies", qty=level), PRIMARY, r.duplicates(k)<cost))
    else:
      expected = (tuple(r.copies[k]),r.universal_enhancements)
      universal = s.mode == "universal"
      payment = "1 Universal Upgrade Unit" if universal else price
      left = r.count(k) - (0 if universal else cost)
      db.require(left > 0 and (r.universal_enhancements if universal else r.duplicates(k) >= cost), "Review your available upgrades.")
      p.add_notices(f"Spend **{payment}**? You'll keep **{left}** {'copy' if left == 1 else 'copies'}.\n\nThis upgrade is permanent. "
                    "Pending trades are checked again at acceptance.")

      async def commit(i):
        await db.enhance(self.actor, k, level, s.mode, expected)
        return s.back.back, f"Unlocked **{db.ENHANCEMENTS[level+1]}** for **{name(k)}**."

      p.add_row(self.go("Confirm Enhancement", commit, PRIMARY))

  async def hub(self):
    r, p = self.r, self.panel
    await self.picture("Holodeck", art.banner, "Holodeck")
    welcome = "Welcome to the Holodeck! Collect your favorite characters, pick their Prime variants, and put together a crew."
    if not r.last:
      welcome += "\n\nCaptain DeSoto will meet you at your next Echelon Level with a welcome Holo and 3 Pattern Buffers."
    p.add_text(welcome)
    p.add_separator()
    sections = (
      ("Achievements", "Review your earned achievements."),
      ("Database", "Explore the full catalog, find missing variants, and browse by Program."),
      ("Roster", "Browse your Holos, choose Primes, and manage trade availability."),
      ("Dustbuster Club", "Pick six favorites for a landing party. Multiple Variants are welcome."),
      ("Bridge Crew", "Assign nine stations and share a full-length crew portrait of your Senior Staff."),
      ("Wishlist", "Track a specific Holo, find any version of a character, or collect the whole set."),
      ("Trading", "Swap Holos with a crewmate or review an incoming offer."),
      ("Enhancements", "Upgrade your Holos using duplicates or Universal Upgrade Units."),
      ("Away Missions", "Send three different characters on a mission and review their reports."),
      ("The Arch", "Run a Program to generate up to four Holos. Each Holo costs 1–3 Pattern Buffers depending on the Program."),
    )
    p.add_text("\n".join(f"### {section}\n{help_text}" for section, help_text in sections))
    balance = await pattern_buffers.balance(self.actor)
    p.add_separator()
    p.add_text(f"### `{len(r.prime):,}` Characters • `{len(r.copies):,}` Variants • `{sum(map(len, r.copies.values())):,}` Holos\n"
               f"**Lifetime Archive**: **`{len(r.archive.intersection(CARDS)):,} / {len(CARDS):,}`** • **Pattern Buffers**: **`{balance:,}`**")
    deck, trade = destination(self.i, DECK), destination(self.i, BAZAAR)
    p.add_row(self.go("Achievements", self.s.child("earned"), PRIMARY),
              self.go("Database", self.s.child("grid", by_character=True, mode="catalog"), PRIMARY),
              self.go("Roster", self.s.child("grid", by_character=True, mode="owned", owned_only=True), PRIMARY))
    p.add_row(self.go("Dustbuster Club", self.s.child("crew", team="club"), PRIMARY),
              self.go("Bridge Crew", self.s.child("crew", team="bridge"), PRIMARY))
    p.add_row(self.go("Wishlist", self.s.child("wishlist"), PRIMARY),
              self.go("Trading", self.s.child("trade"), PRIMARY, not trade))
    p.add_row(self.go("Enhancements", self.s.child("enhancements", mode="ready"), PRIMARY),
              self.go("Away Missions", self.s.child("away"), PRIMARY),
              self.go("The Arch", self.s.child("arch"), PRIMARY, not deck))
    p.add_notices("\n\n".join(note for note in (
      f"The Arch needs access to {pub.location(DECK)}." if not deck else "",
      f"Trading needs access to {pub.location(BAZAAR)}." if not trade else "") if note))

  async def arch(self):
    p, s = self.panel, self.s
    title, flavor, description = PROGRAMS[s.program]
    balance = await pattern_buffers.balance(self.actor)
    await self.picture("The Arch", art.banner, "The Arch")
    p.add_text(f"## Program: `{title}`")
    p.add_separator()
    p.add_text(f"*{flavor}*\n\n{description}\n\n-# Results are announced in {pub.location(DECK)}.")
    price = program_price(s.program)
    affordable = min(4, balance // price)
    if s.qty > max(1, affordable):
      self.s = s = replace(s, qty=max(1, affordable))
    total = s.qty * price
    remaining = (f"**Remaining**: `{balance-total:,}`" if balance >= total
                 else f"You need **{buffers(total-balance)}** more.")
    p.add_notices(f"### Pattern Buffers: `{balance:,}`",
                  f"**Per Holo**: `{price}` • **Holos**: `{s.qty}` • **Total**: `{total}` • {remaining}")
    self.choose("Select a Program", programs(s.program if s.program != "all" else None, prices=True),
                lambda k: replace(s, program=k))
    quantities = [option(q, f"{q} Holo{'s' if q > 1 else ''} • {buffers(q * price)}",
                         selected=s.qty_selected and q == s.qty) for q in range(1, affordable + 1)]
    if quantities:
      self.choose("Choose your Amount", quantities, lambda q: replace(s, qty=int(q), qty_selected=True), remember=False)
    else:
      p.add_row(discord.ui.Select(placeholder="Choose your Amount", disabled=True,
                                  options=[option("empty", "Not enough Pattern Buffers")]))
    token = uuid4().hex

    async def run(i):
      db.require(destination(i, DECK), f"Cannot announce results in {pub.location(DECK)}.")
      await i.edit_original_response(view=program_progress(s.program, s.qty), attachments=[])
      self.running_program = True
      ready = asyncio.get_running_loop().time() + PROGRAM_DISPLAY_SECONDS
      try:
        items = await db.generate(self.actor, s.program, s.qty, token)
      except TradeConflict as error:
        return s, str(error)
      items.sort(key=lambda x: -RARITIES.index(x["rarity"]))
      owner = await art.owner_plate(i.user) if len(items) == 1 else None
      if len(items)==1:
        image = await art.enhanced(art.single,(items[0]["symbol"],owner),self.r.enhancements)
      else:
        image = await art.render(art.results, items, owner)
      await asyncio.sleep(max(0, ready - asyncio.get_running_loop().time()))
      try:
        return await self.publish(i, DECK, title, image, [v["symbol"] for v in items], results=items)
      except (discord.HTTPException, TradeConflict):
        return Screen(), ("Your Holos were saved, but AGIMUS couldn't confirm the announcement. "
                          "Open **Roster → Recent Acquisitions** to see your results.")

    browse = s.child("grid", by_character=True, mode="catalog", program=s.program)
    p.add_row(self.go("Browse Program", browse),
              self.go("Run Program", run, PRIMARY, balance < total or not destination(self.i, DECK)))

  async def confirm_character(self):
    s, p = self.s, self.panel
    targets = self.r.character_targets(s.group)
    pub.heading(p, f"Trade Availability • {character_label(FAMILIES[s.group][0])}")
    if not targets:
      p.add_text("No tradable variants remain.")
      return
    count = sum(value != s.mode for value in targets.values())
    locked = sum(value == "locked" for value in targets.values())
    current = self.r.character_defaults.get(s.group)
    copy = (f"Set **{TRADE_FLAGS[s.mode]}** for all current and future variants of this character?\n\n"
               f"**{count} of {len(targets)}** owned variants will change, including any outside your filters. "
               "You can change individual variants afterward without changing this default.")
    preference = self.r.wishlist_trade
    if s.mode != "locked" and preference not in ("defaults", s.mode):
      p.add_text(f"-# New Wishlist matches will use {TRADE_FLAGS[preference]}.")
    if s.mode != "locked" and locked:
      p.add_notices(f"⚠️ This will unlock **{locked}** previously locked variant(s).")
    if s.mode == "open":
      p.add_notices("Crewmates can request your last copy. You still approve each trade.")
    apply = self.update(s.back, "character_trade", group=s.group, value=s.mode, expected=targets, expected_default=current)
    p.add_row(self.go("Apply to Current and Future Variants", apply, PRIMARY, not count and current == s.mode))

  def sort_grid(self, keys):
    """Sort the complete filtered list before slicing pages."""
    order = self.s.sort_by
    if order == "recent" and self.s.mode == "recent":
      return
    label = character_label if self.s.by_character or self.s.kind == "wishlist" else name
    keys.sort(key=lambda k: label(k).casefold(), reverse=order == "alpha_desc")
    if self.s.by_character and order.startswith("variants_"):
      keys.sort(key=lambda k: owned_variants(self.r, k), reverse=order == "variants_desc")
    if order.startswith("rarity_"):
      keys.sort(key=lambda k: RARITIES.index(CARDS[k]["rarity"]), reverse=order == "rarity_desc")

  def sort_menu(self):
    s = self.s
    orders = {
      "alpha_asc": "Alphabetical (A → Z)",
      "alpha_desc": "Alphabetical (Z → A)",
    }
    if s.by_character:
      orders.update(variants_desc="Most Variants Owned", variants_asc="Fewest Variants Owned")
    else:
      orders.update(rarity_desc="Rarity (High → Low)", rarity_asc="Rarity (Low → High)")
    if s.mode == "recent":
      orders["recent"] = "Newest First"
    options = [option(k, f"Sort By • {label}" if k == s.sort_by else label, selected=k == s.sort_by)
               for k, label in orders.items()]
    self.choose("Sort By", options, lambda order: replace(s, sort_by=order, page=0), remember=False)

  async def grid(self):
    s, p, r = self.s, self.panel, self.r
    characters = s.by_character
    categories = CHARACTER_MODES if characters else MODES
    if s.owned_only:
      categories = {k: v for k, v in categories.items() if k not in ("missing", "archive", "catalog")}
    if characters and s.owned_only:
      categories.update(recent="Recent Acquisitions", spares="Duplicates")
    title = categories[s.mode]
    if s.wish_browse:
      title = "Find Holos"
    if s.side:
      r = await db.read(s.draft.partner) if s.side == "request" else r
      title = "Your Offer" if s.side == "offer" else "Your Request"
    elif s.slot:
      title = s.slot
    elif s.group:
      title = f"{character_label(FAMILIES[s.group][0])} Variants"
    roster = not (s.side or s.slot or s.group)
    database = roster and not (s.owned_only or s.wish_browse)
    if roster:
      await self.section_header("Wishlist" if s.wish_browse else "Roster" if s.owned_only else "Database")
    elif s.side:
      await self.section_header(trading.TITLE, trading.side_title(s.draft, s.side))
    elif s.slot:
      await self.section_header(TITLES[s.team], s.slot)
    else:
      pub.heading(p, discord.utils.escape_markdown(title))
    if s.group and (s.side or s.slot):
      p.add_text(f"### {character_label(FAMILIES[s.group][0])} Variants")
    character_default = None
    if s.side:
      help_text = ("Choose one of your unlocked Holos, then select how many copies to offer." if s.side == "offer"
                   else "Choose from your crewmate's available Holos.")
      selected = getattr(s.draft, s.side)
      opposite = s.draft.request if s.side == "offer" else s.draft.offer
      if len(selected) >= db.MAX_VARIANTS:
        help_text += " All five slots are filled. Change a quantity here or go back to remove a variant."
      elif selected and characters:
        help_text += " Choose **Back** to keep these Holos and edit either side."
    elif s.slot:
      help_text = "Choose a character, then select an owned variant to assign to this position."
    elif characters:
      help_text = ("Select a character to see missing variants." if s.wish_browse else
                   "Select a character to view your variants and change trade availability." if s.owned_only else
                   "Select a character to see all variants. Incomplete sets have at least one owned and one missing variant.")
      help_text += " The menu shows your progress out of the full set."
    elif s.group:
      members = FAMILIES[s.group]
      owned = sum(bool(r.count(k)) for k in members)
      help_text = (f"**{owned}/{len(members)} variants owned.** Your Prime represents this character "
                   "on your Roster and in Bridge positions set to Follow Prime.")
      if r.character_targets(s.group):
        help_text += "\n\nChoose a variant to view its card and change its trade availability. Use **Trade Availability** below to set all current and future variants."
        if s.group in r.character_defaults:
          character_default = TRADE_FLAGS[r.character_defaults[s.group]]
    else:
      help_text = {
        "prime": "Your chosen version of each character. Open a Holo and choose View Variants to change your Prime.",
        "owned": "Every variant you own. Select a Holo to view its card, make it Prime, or set trade availability.",
        "missing": "Variants you don't own. Choose a Holo to view its card or add it to your Wishlist.",
        "spares": "Variants you own more than once.",
        "recent": "Recent acquisitions appear once per variant. Choose Newest First for chronological order.",
        "archive": "Every variant you've collected, including Holos you've since traded away.",
        "catalog": "Browse every Holo. Select one to see its card and collection status.",
      }[s.mode]
    mark_primes = bool(s.group) or (roster and not s.wish_browse and (characters or s.mode in ("owned", "catalog")))
    if s.side:
      help_text += (" Choose a character to see eligible variants." if characters else
                    " The menu shows how many are available to trade.")
    has_fields = s.wish_browse or s.owned_only or database or (s.group and not (s.side or s.slot))
    if has_fields:
      help_text += "\n\nSearch all fields together (e.g. `Kirk Rare`) or choose a field below."
    elif roster or s.side:
      help_text += "\n\nSearch by name, series, trait, or rarity. Combine terms like `Kirk Rare` to narrow the results."
    show_flags = not (characters or s.side or s.slot or s.wish_browse)
    if s.query:
      help_text += f"\n\n**Active search • {SEARCH_FIELDS[s.search_by]}**: {discord.utils.escape_markdown(s.query)}"
    if roster:
      help_text = ("## Characters" if characters else "## All Variants") + "\n" + help_text
    if s.program != "all":
      help_text += f"\n\nProgram: `{PROGRAMS[s.program][0]}`"
    if character_default:
      help_text += f"\n\n**Character default**: {character_default}"
    if characters and s.mode not in ("recent", "spares"):
      keys = []
      for group, members in FAMILIES.items():
        owned = sum(bool(r.count(k)) for k in members)
        if s.wish_browse:
          keys.extend(k for k in members if k != CAPTAIN)
        elif {"catalog": True, "owned": owned > 0, "missing": owned == 0,
              "partial": 0 < owned < len(members), "complete": owned == len(members)}[s.mode]:
          keys.extend(members)
    elif s.mode == "recent":
      keys = list(dict.fromkeys(x["symbol"] for x in await db.recent(self.actor)))
    else:
      source = FAMILIES[s.group] if s.group else CARDS
      include = {
        "prime": lambda k: r.prime.get(family(k)) == k,
        "owned": lambda k: r.count(k),
        "missing": lambda k: not r.count(k) and k != CAPTAIN,
        "spares": lambda k: r.count(k) > 1,
        "archive": lambda k: k in r.archive,
        "catalog": lambda k: True,
      }[s.mode]
      keys = list(filter(include, source))
    if s.owned_only or s.slot:
      keys = [k for k in keys if r.count(k)]
    if s.side:
      keys = [k for k in keys if k not in opposite and trading.limit(r, k, s.side)]
      if len(selected) >= db.MAX_VARIANTS:
        keys = [k for k in keys if k in selected]

    if not s.wish_browse and s.program != "all":
      keys = [k for k in keys if s.program in memberships(k)]
    if s.query:
      keys = [k for k in keys if matches(k, s.query, s.search_by)]
    eligible = keys
    grouped = {}
    if characters:
      for k in eligible:
        grouped.setdefault(family(k), []).append(k)
      if s.side or s.slot:
        keys = [r.prime[g] if r.prime.get(g) in variants else variants[0] for g, variants in grouped.items()]
      elif s.wish_browse:
        keys = []
        for group, members in grouped.items():
          members = [k for k in members if not r.count(k)] or members
          preferred = default_portrait(group)
          keys.append(preferred if preferred in members else min(members, key=lambda k: RARITIES.index(CARDS[k]["rarity"])))
      else:
        keys = representatives(r, eligible)
    self.sort_grid(keys)
    page = min(s.page, max(0, (len(keys)-1)//20))
    here = keys[20*page:20*page+20]
    p.add_text(help_text)
    help_item = p.items[-1]
    if s.side and selected:
      chosen = ", ".join(f"{name(k)} ×{n}" for k, n in selected.items())
      p.add_notices(f"**Current {s.side.title()}:** {chosen}")
    if roster or s.side:
      p.add_separator()
    if here:
      # Request grids show personal ownership. Trade availability belongs to the selector.
      counts = {k: self.r.count(k) for k in here}
      missing = {k for k in here if not counts[k]}
      primes = {k for k in here if self.r.prime.get(family(k)) == k} if mark_primes else set()
      descriptions = [f"{name(k)} ×{counts[k]}" + (" (Prime)" if k in primes else "") for k in here]
      wishes = {k for k in missing if self.r.wants(k)}
      variants = None
      labels = [name(k) for k in here]
      detail_text = art.grid_detail(self.i.user.display_name, len(keys), page)
      if characters:
        labels = [character_label(k) for k in here]
        variants = {k: owned_variants(r, k) for k in here}
        if s.wish_browse:
          wishes = {k for k in here if any(r.wants(v) for v in grouped[family(k)])}
        if s.side:
          variants = {k: len(grouped[family(k)]) for k in here}
          descriptions = [f"{character_label(k)} • {variants[k]} matching" for k in here]
        else:
          descriptions = [f"{character_label(k)} • {variants[k]}/{len(FAMILIES[family(k)])} variants owned" for k in here]
        detail_text = f"{self.i.user.display_name} / {len(keys):,} Characters / Page {page+1}"
      if missing:
        subject = "characters" if characters else "variants"
        self.public_legend.append(f"Grey portraits indicate missing {subject}.")
      if primes - missing:
        self.public_legend.append("⭐ marks the owner's Prime.")
      if variants is not None and any(variants.values()):
        self.public_legend.append("🔵 counts indicate distinct variants owned.")
      elif variants is None and any(counts.values()):
        self.public_legend.append("🟡 counts indicate copies owned.")
      grid_args = (here, labels, title, detail_text, missing, counts, primes)
      flags = {}
      if show_flags:
        flags = {k: [r.flags.get(k, "spares")] for k in here if counts[k] and k != CAPTAIN}
      legend = []
      if missing:
        legend.append("Grey portraits are missing from your collection.")
      if primes - missing:
        legend.append("⭐ marks your Prime.")
      if wishes & missing:
        legend.append("✨ marks missing Wishlist matches.")
      elif characters:
        if s.side:
          menu_match = s.side == "request" and any(
            self.r.wants(v) for k in here for v in grouped[family(k)])
        else:
          menu_match = any(r.wants(v) and not r.count(v) for k in here for v in FAMILIES[family(k)])
        if menu_match:
          legend.append("✨ marks Wishlist matches in the menu.")
      elif any(self.r.wants(k) for k in here):
        legend.append("✨ marks Wishlist matches in the menu.")
      if characters and any(variants.values()):
        legend.append("🟢 counts indicate eligible variants." if s.side else
                      "🔵 counts indicate distinct variants you own.")
      elif not characters and any(counts.values()):
        legend.append("🟡 counts include the copy you keep." if s.mode == "spares" else
                      "🟡 counts indicate copies you own.")
      visible_flags = {flag for group in flags.values() for flag in group}
      legend.extend(f"{label}." for flag, label in TRADE_FLAGS.items() if flag in visible_flags)
      self.legend(*legend, anchor=help_item)
      grid_args = (*grid_args, wishes, variants, flags)
      if s.side and characters:
        grid_args = (*grid_args, art.TRADE_GREEN)
      if (wishes or flags) and not (s.side or s.slot):
        self.public_grid = (*grid_args[:7], (), variants)
      await self.picture(", ".join(descriptions), art.roster, *grid_args, keys=here, levels=r.enhancements)
    elif s.owned_only and not r.copies:
      welcome = "" if r.last else "You'll receive your first Holo at your next Echelon Level. "
      p.add_notices(f"Your Roster is empty. {welcome}"
                    "Explore the **Database** or spend Pattern Buffers at **The Arch** to generate Holos.")
    elif s.side and not s.query:
      p.add_notices("You have no available Holos to offer." if s.side == "offer" else
                    "Your crewmate has no Holos available to request. Only duplicates are requestable by default. They can change this by choosing a character and variant in Roster.")
    else:
      await self.picture("No Results", art.no_results)
    prime_picker = s.group and not (s.side or s.slot) and any(r.count(k) for k in here)
    if prime_picker:
      prime = r.prime.get(s.group)
      self.choose("Choose your Prime", [option(k, ("⭐ " if k == prime else "") + name(k), rarity_label(CARDS[k]["rarity"]))
                  for k in here if r.count(k)], lambda k: self.update(s, "prime", key=k), remember=False)
    if roster and not s.wish_browse:
      self.choose("Choose a Category", [option(k, f"Category • {v}" if database and k == s.mode else v, selected=k == s.mode) for k,v in categories.items()],
                  lambda mode: replace(s, mode=mode, page=0, sort_by="alpha_asc" if s.sort_by == "recent" else s.sort_by),
                  label=None if database else "Category", remember=False)
    if database:
      self.choose("Choose a Program", programs(s.program if s.program != "all" else None),
                  lambda k: replace(s, program=k, page=0), compact=True)
    if characters:
      self.sort_menu()

    def detail(k):
      if characters:
        if s.wish_browse:
          return s.child("wish_find", group=family(k), query=s.query, search_by=s.search_by)
        mode = "owned" if s.owned_only or s.slot or s.side else "catalog"
        return s.child("grid", mode=mode, group=family(k), side=s.side, draft=s.draft,
                       team=s.team, slot=s.slot, program=s.program, query=s.query, search_by=s.search_by)
      if s.side:
        return s.child("quantity", key=k, draft=s.draft, side=s.side)
      if s.slot:
        return s.child("assignment", slot=s.slot, key=k, team=s.team)
      return s.child("detail", key=k)

    def choice(k):
      if characters:
        if s.side:
          mark = "✨ " if s.side == "request" and any(self.r.wants(v) for v in grouped[family(k)]) else ""
          return option(k, character_label(k), f"{mark}{variants[k]} matching variant{'s' if variants[k] != 1 else ''}")
        members = FAMILIES[family(k)]
        owned = variants[k]
        mark = "✨ " if any(r.wants(v) and not r.count(v) for v in members) else ""
        star = "⭐ " if r.prime.get(family(k)) == k else ""
        return option(k, character_label(k), f"{mark}{owned}/{len(members)} variants owned • {star}{name(k)}")
      match = "✨ " if self.r.wants(k) else ""
      if s.side:
        info = f"{rarity_label(CARDS[k]['rarity'])} • Available: {trading.limit(r, k, s.side)}"
        if k in selected:
          info += f" • In draft: {selected[k]}"
      else:
        info = caption(r, k)
      if show_flags and r.count(k) and k != CAPTAIN:
        info += f" • {TRADE_FLAGS[r.flags.get(k, 'spares')]} • {r.available(k)} of {r.count(k)} requestable"
      return option(k, name(k), match + info)

    self.choose("Choose a Character" if characters else "Choose a Variant", [choice(k) for k in here], detail,
                label="Character" if characters else "Variant" if roster or s.side else None, remember=False,
                compact=bool(prime_picker))
    if not characters:
      self.sort_menu()
    if s.side and characters and len(selected) < db.MAX_VARIANTS:
      pool = [k for k in eligible if k not in selected]
      if s.draft.mutual:
        receiver = self.r if s.side == "request" else await db.read(s.draft.partner)
        pool = [k for k in pool if db.matches_wish(r, receiver, k)]
      count = min(len(pool), db.MAX_VARIANTS - len(selected))
      if count:
        def pick_random(value):
          picks = random.sample(pool, int(value))
          items = {**selected, **dict.fromkeys(picks, 1)}
          draft = replace(s.draft, **{s.side: items})
          return replace(s, draft=draft, back=replace(s.back, draft=draft), page=0)

        self.choose(f"{s.side.title()} Random Holos", [
          option(str(n), f"{n} random Holo{'s' if n > 1 else ''}", "One copy per variant from the filtered results")
          for n in range(1, count + 1)
        ], pick_random, remember=False)
    if has_fields:
      self.choose("Search By", [option(k, f"Search By • {label}" if k == s.search_by else label,
                                      selected=k == s.search_by) for k, label in SEARCH_FIELDS.items()],
                  lambda field: replace(s, search_by=field, query=s.query if field == s.search_by else "", page=0),
                  label="Search", remember=False)
    clear = self.go("Clear", replace(s, query="", page=0, search_by="all", picks={},
                                     program="all" if database else s.program),
                    disabled=not s.query and s.search_by == "all" and (not database or s.program == "all"))
    if s.search_by in ("series", "rarity"):
      if s.search_by == "series":
        series = sorted({card["series"] for card in CARDS.values()})
        choices = [(code, f"{code} - {SERIES_NAMES[code]}") for code in series]
      else:
        choices = [(rank, rarity_label(rank)) for rank in RARITIES]
      self.choose(f"Choose a {SEARCH_FIELDS[s.search_by]}", [
        option(value, label, selected=value == s.query) for value, label in choices
      ], lambda value: replace(s, query=value, page=0), remember=False, compact=True)
      discord.ui.Container.add_item(p, discord.ui.ActionRow(clear))
    else:
      label = SEARCH_FIELDS[s.search_by] if s.search_by != "all" else "Name, series, trait, or rarity"
      search = self.prompt("Search", label, s.query, lambda q: replace(s, page=0, query=q))
      if not has_fields:
        p.add_separator()
      discord.ui.Container.add_item(p, discord.ui.ActionRow(clear, search))
    actions = []
    if database:
      toggle = replace(s, by_character=not characters, mode="catalog", page=0, picks={}, sort_by="alpha_asc")
      actions.append(self.go("All Variants" if characters else "By Character", toggle, PRIMARY))
    if s.group and not (s.slot or s.side or s.wish_browse) and r.character_targets(s.group):
      self.choose("Trade Availability • Current and Future Variants", [option(k, label) for k, label in TRADE_FLAGS.items()],
                  lambda value: s.child("confirm_character", group=s.group, mode=value), remember=False)
    if here and not (s.slot or s.side or s.wish_browse):
      actions.append(self.share(title))
    self.pages(len(keys), *actions)

  async def detail(self):
    s, p, r = self.s, self.panel, self.r
    key = s.key
    group = family(key)
    siblings = FAMILIES[group]
    owned = r.count(key)
    prime = r.prime.get(group)
    count = sum(bool(r.count(k)) for k in siblings)
    if s.owned_only and not owned:
      pub.heading(p, "Roster")
      p.add_notices("You no longer own this Holo. Open Database to look it up.")
      return
    status = "Prime" if prime == key else "Owned" if owned else "Missing"
    if owned > 1:
      status += f" ×{owned}"
    if r.wants(key):
      status = "On your Wishlist"
    pub.heading(p, name(key))
    p.add_text(f"`{rarity_label(CARDS[key]['rarity'])}` • {CARDS[key]['series']} • **{status}**")
    p.add_separator()
    await self.picture(name(key), art.single, key, await art.owner_plate(self.i.user) if owned else None, keys=[key])
    if key == CAPTAIN:
      p.add_notices("### Welcome Holo\nYou receive Captain DeSoto when you unlock the Holodeck. "
                    "He can't be traded, wishlisted, or generated by a Program.")
    actions = []
    if len(siblings) > 1:
      progress = f"**{character_label(key)}:** {count} of {len(siblings)} variants collected"
      if prime and prime != key:
        progress += f"\n**Current Prime:** {name(prime)}"
      p.add_notices(progress)
      variants = s.back if s.back and s.back.group == group else s.child("grid", mode="owned" if s.owned_only else "catalog", group=group)
      if not s.owned_only or count > 1:
        actions.append(self.go("View Variants", variants))
      if owned and prime != key:
        actions.append(self.go("Make Prime", self.update(s, "prime", key=key), PRIMARY))
    if owned and key != CAPTAIN:
      actions.append(self.go("Enhance Holo" if r.enhancements.get(key,0) < len(db.COSTS) else "View Enhancement", s.child("upgrade", key=key)))
    actions.append(self.share(name(key)))
    if key != CAPTAIN and not owned:
      actions.append(self.go("Manage Wishlist Entry" if r.wants(key) else "Add to Wishlist", s.child("wish_edit", key=key)))
    if actions:
      p.add_row(*actions)
    if key == CAPTAIN:
      return
    if owned:
      flag = r.flags.get(key, "spares")
      available = r.available(key)
      explanation = {
        "locked": "Choose **Duplicates Only** to unlock this Holo while keeping your last copy off request lists, or **Any Copy** to allow requests for it.",
        "spares": "You can offer any copy. Choose Any Copy to let others request your last one.",
        "open": "Crewmates can request your last copy. You still approve every trade.",
      }[flag]
      p.add_notices(f"### Trade Availability\n**{TRADE_FLAGS[flag]} • {owned} owned • {available} requestable**\n{explanation}")
      p.add_toggle_row(*(
        self.go("🔒 Lock" if value == "locked" else label, self.update(s, "flag", key=key, value=value),
                PRIMARY if value == flag else discord.ButtonStyle.secondary, value == flag)
        for value, label in TRADE_FLAGS.items()
      ))

  async def crew(self):
    s, p, r = self.s, self.panel, self.r
    team = s.team
    keys = r.lineup(team)
    custom = r.titles.get(team, "").strip()
    if team == "bridge" and s.preview_layout:
      await self.section_header(TITLES[team], "Layout Preview")
      if any(keys):
        await self.picture("Bridge Crew layout", art.poster, keys, self.i.user.display_name, custom, keys=keys)
        p.add_row(self.share(TITLES[team]))
      else:
        p.add_notices("Assign a crew member to preview your Bridge Crew.")
      return
    await self.section_header(TITLES[team])
    p.add_text("Different variants of a character can serve together. Each variant can occupy one station. "
               "Use View Layout to preview your group portrait before posting." if team == "bridge"
               else "Choose a position to add, move, or remove a favorite. Different variants of the same character can join the Club.")
    p.add_separator()
    await self.picture(TITLES[team], art.cast, team, keys, self.i.user.display_name, custom, keys=keys)
    placeholder = "Choose a Position" if team == "club" else "Choose a position"
    self.choose(placeholder, [option(slot, slot, name(k) if k else "Open") for slot, k in zip(TEAMS[team], keys)],
                lambda slot: s.child("position", team=team, slot=slot), remember=team != "club")
    rename = self.prompt("Rename", "Leave blank to remove the custom name", r.titles.get(team, ""),
                         lambda t: self.update(s, "title", team=team, title=t), 32)
    actions = [rename]
    if team == "bridge":
      layout = s.child("crew", team=team, preview_layout=True)
      actions.append(self.go("View Layout", layout, disabled=not any(keys)))
    p.add_row(*actions, self.share(TITLES[team]))

  async def position(self):
    s, p, r = self.s, self.panel, self.r
    slots = TEAMS[s.team]
    keys = r.lineup(s.team)
    key = keys[slots.index(s.slot)]
    await self.section_header(TITLES[s.team], s.slot)
    if not key:
      p.add_text("This position is open. Choose a Holo from your collection to fill it.")
    else:
      if s.team == "bridge":
        status = "Pinned variant" if r.teams[s.team][s.slot]["pin"] else "Follows Prime"
        p.add_text(f"**{name(key)}**\n\n-# {status}")
        p.add_text("Select **Choose Holo**, then pick a Holo to pin a variant or follow its Prime. "
                   "You can also swap stations or clear this assignment.")
      else:
        p.add_text(f"**{name(key)}**")
        p.add_text("Choose another Holo to replace this one, swap positions, or clear the assignment. Your collection stays intact.")
        p.add_text("Pinned variant")
      await self.picture(name(key), art.single, key, await art.owner_plate(self.i.user))
    self.choose("Swap positions", [option(slot, slot, name(k) if k else "Open") for slot,k in zip(slots, keys)
                                   if slot != s.slot and (key or k)],
                lambda v: self.update(s.back, "swap", team=s.team, slot=s.slot, other=v), remember=False)
    p.add_row(self.go("Clear Position", self.update(s.back, "seat", team=s.team, slot=s.slot), disabled=not key),
              self.go("Choose Holo", s.child("grid", by_character=True, team=s.team, slot=s.slot, mode="owned"), PRIMARY, not r.copies))

  async def assignment(self):
    s, p = self.s, self.panel
    await self.section_header(TITLES[s.team], s.slot)
    p.add_text(name(s.key))
    await self.picture(name(s.key), art.single, s.key, await art.owner_plate(self.i.user))
    assign = partial(self.update, s.ancestor("crew"), "seat", team=s.team, slot=s.slot, key=s.key)
    choices = [("Pin This Variant", True, s.key)]
    if s.team == "bridge":
      p.add_text("**Pin This Variant** keeps this exact Holo at the station. **Follow Prime** updates the assignment when you change this character's Prime.")
      prime = self.r.prime.get(family(s.key))
      if prime:
        p.add_text(f"**Current Prime:** {name(prime)}")
        choices.append(("Follow Prime", False, prime))
    else:
      p.add_text("Pin this variant to keep it in the Club even if your Prime changes.")

    controls = []
    current = self.r.lineup(s.team)[TEAMS[s.team].index(s.slot)]
    warned = set()
    for label, pin, target in choices:
      expected = (self.r.teams[s.team].copy(), target)
      controls.append(self.go(label, assign(pin=pin, expected=expected), PRIMARY))
      source = self.r.assigned_slot(s.team, target)
      if source and source != s.slot and target not in warned:
        warned.add(target)
        action = f"**{label}**" if len({k for _, _, k in choices}) > 1 else "This assignment"
        notice = f"⚠️ {action} will move **{name(target)}** from **{source}** to **{s.slot}**."
        if current:
          notice += f" **{name(current)}** will take **{source}**."
        else:
          notice += f" **{source}** will be open."
        p.add_notices(notice)
    p.add_row(*controls)
