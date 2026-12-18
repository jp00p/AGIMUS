from dataclasses import dataclass, replace
from functools import partial

import discord

from common.db import get_user
from queries import badge_instances as badges
from queries import crystal_auto_attach as auto
from queries import crystal_instances as crystals
from queries import crystal_trades as trades
from queries.trade_transactions import TradeConflict
from utils import crystal_auto_attach_views as sets
from utils import crystal_trade_views as trading
from utils.badge_utils import set_selections
from utils.component_layout import BadgeContainer, badge_metadata
from utils.crystalix_views import CrystalixScreens
from utils.crystal_instances import attune_crystal_to_badge, change_harmonization
from utils.crystal_ui import PRIMARY, PrivateView, banner, button, destination, directions, permitted, rarity_label
from utils.image_utils import generate_badge_preview, generate_crystal_manifest_images
from utils.prestige import PRESTIGE_TIERS, unlocked_prestige_tiers
from utils.string_utils import strip_bullshit


SECTIONS = {
  "manifest": ("Manifest", "Browse your Crystal inventory by rarity and name."),
  "collection": ("Crystal Lab", "Attach a Crystal to a badge or harmonize one you've already attached."),
  "crystalix": ("Crystalixes", "Vix Crystals on a badge or manage your Crystalixes."),
  "auto": ("Auto Attach", "Work with a badge set or manage rules for incoming Crystals."),
  "replicate": ("Replicator", "Redeem Pattern Buffers for up to nine random Crystals at a time."),
  "trading": ("Crystal Trading", "Swap Crystals with a crewmate or review incoming offers."),
}
OUTGOING = "crystals trade outgoing"
INCOMING = "crystals trade incoming"
REPLICATE = "crystals replicate"
ACCESS = {
  "crystalix": "crystals attach",
  "attach": "crystals attach", "target": "crystals attach", "harmonize": "crystals activate",
  "effects": "crystals activate", "sets": "crystals auto_attach", "rules": "crystals auto_attach_rules",
}
PAGE_SIZE = 25
MANIFEST_SIZE = 7


@dataclass(frozen=True)
class Screen:
  name: str = "hub"
  prestige: int | None = None
  page: int = 0
  query: str = ""
  rank: int | None = None
  badge_id: int | None = None
  type_id: int | None = None
  category: str = ""
  quantity: int = 1
  previous: "Screen | None" = None
  step: str = ""
  ingredients: tuple[int, ...] = ()
  instance: int | None = None
  announcement: str = ""
  result_name: str = ""

  def child(self, name, **fields):
    return Screen(name, self.prestige, previous=self, **fields)


def normalized(value):
  return strip_bullshit(value.casefold())


#    _____          __                                     .__          __
#   /  _  \  __ ___/  |_  ____   ____  ____   _____ ______ |  |   _____/  |_  ____   ______
#  /  /_\  \|  |  \   __\/  _ \_/ ___\/  _ \ /     \\____ \|  | _/ __ \   __\/ __ \ /  ___/
# /    |    \  |  /|  | (  <_> )  \__(  <_> )  Y Y  \  |_> >  |_\  ___/|  | \  ___/ \___ \
# \____|__  /____/ |__|  \____/ \___  >____/|__|_|  /   __/|____/\___  >__|  \___  >____  >
#         \/                        \/            \/|__|             \/          \/     \/
class NameFilter(discord.ui.DesignerModal):
  def __init__(self, hub):
    self.hub = hub
    self.query = discord.ui.InputText(value=hub.screen.query, max_length=100, required=False)
    super().__init__(discord.ui.Label("Name contains", self.query), title="Filter by Name", timeout=300)

  async def callback(self, interaction):
    if await self.hub.interaction_check(interaction):
      await self.hub.update(interaction, query=(self.query.value or "").strip(), page=0)

  async def on_error(self, error, interaction):
    await self.hub.on_error(error, self.query, interaction)


#  __   ___
#  \ \ / (_)_____ __ __
#   \ V /| / -_) V  V /
#    \_/ |_\___|\_/\_/
# _________                         __         .__      _____                .__  _____                __ ____   ____.__
# \_   ___ \_______ ___.__. _______/  |______  |  |    /     \ _____    ____ |__|/ ____\____   _______/  |\   \ /   /|__| ______  _  __
# /    \  \/\_  __ <   |  |/  ___/\   __\__  \ |  |   /  \ /  \\__  \  /    \|  \   __\/ __ \ /  ___/\   __\   Y   / |  |/ __ \ \/ \/ /
# \     \____|  | \/\___  |\___ \  |  |  / __ \|  |__/    Y    \/ __ \|   |  \  ||  | \  ___/ \___ \  |  |  \     /  |  \  ___/\     /
#  \______  /|__|   / ____/____  > |__| (____  /____/\____|__  (____  /___|  /__||__|  \___  >____  > |__|   \___/   |__|\___  >\/\_/
#         \/        \/         \/            \/              \/     \/     \/              \/     \/                         \/
class CrystalHubView(CrystalixScreens, PrivateView):
  def __init__(self, user, screen, tiers):
    super().__init__(user.id, timeout=300 if screen.name in ("trading", "partner", "inbox", "crystalix") else 600)
    self.user = user
    self.screen = screen
    self.prestige = screen.prestige
    self.tiers = tiers
    self.alerts = {}
    self.panel = BadgeContainer(color=discord.Color(0x49A9AF))
    self.add_item(self.panel)

  @classmethod
  async def build(cls, interaction, screen, notice=""):
    tiers = await unlocked_prestige_tiers(interaction.user.id)
    if screen.prestige is None:
      screen = replace(screen, prestige=tiers[-1])
    if screen.name == "inbox" and not screen.previous:
      screen = replace(screen, previous=Screen("trading", screen.prestige))
    if screen.prestige not in tiers:
      screen = Screen(prestige=tiers[-1])
      notice = "Choose one of your available prestige tiers."
    view = cls(interaction.user, screen, tiers)
    command = ACCESS.get(screen.name)
    if command and not await permitted(interaction, command):
      if screen.name == "crystalix":
        view.heading("Crystalixes", "crystalix")
        view.crystalix_alert(directions(command))
      else:
        view.heading("Action Unavailable", "hub", notice=directions(command))
    else:
      await view.render(interaction, notice)
    if screen.name == "crystalix":
      view.show_crystalix_alerts()
    view.navigation()
    return view

  def heading(self, title, key=None, *, tier=False, notice=""):
    self.panel.add_text(f"# {title}")
    if tier:
      self.panel.add_text(f"**Prestige Tier:** {PRESTIGE_TIERS[self.screen.prestige]}")
    if key:
      banner(self.panel, self.files, key, title)
    if notice:
      self.panel.add_notices(notice)

  def navigation(self):
    if self.screen.name == "hub":
      self.panel.add_hub_links(self, self.actor, crystals=True, home=True, prestige=self.prestige)
      self.panel.add_row(button("Close", self.close))
    else:
      self.nav(self.panel, self.back)

  async def move(self, interaction, screen, notice=""):
    if not interaction.response.is_done():
      await interaction.response.defer()
    await self.swap(interaction, await self.build(interaction, screen, notice))

  async def back(self, interaction):
    s = self.screen
    previous = s.previous or Screen(prestige=s.prestige)
    if previous.name in ("collection", "hub") or (previous.name == "crystalix" and not previous.step):
      previous = replace(previous, prestige=s.prestige)
    await self.move(interaction, previous)

  async def update(self, interaction, **changes):
    await self.move(interaction, replace(self.screen, **changes))

  def link(self, label, screen, style=discord.ButtonStyle.secondary, *, disabled=False):
    return button(label, partial(self.move, screen=screen), style, disabled=disabled)

  def select(self, placeholder, choices, callback, *, disabled=False):
    control = discord.ui.Select(placeholder=placeholder, options=choices, disabled=disabled)

    async def selected(interaction):
      value = interaction.data["values"][0]
      if value not in {choice.value for choice in choices}:
        await self.move(interaction, self.screen, "Choose a current option.")
        return
      await callback(interaction, value)

    control.callback = selected
    self.panel.add_row(control)

  async def action_row(self, interaction, *actions):
    controls, reasons = [], []
    for action, label, style in actions:
      command = ACCESS[action]
      blocked = not await permitted(interaction, command)
      if blocked:
        reasons.append(f"-# `{label}` is disabled. {directions(command)}")
      if action == "rules":
        controls.append(button(label, self.rules, style, disabled=blocked))
      else:
        controls.append(self.link(label, self.screen.child(action), style, disabled=blocked))
    self.panel.add_row(*controls)
    self.panel.add_notices("\n\n".join(reasons))

  def tier_picker(self, tiers=None):
    tiers = self.tiers if tiers is None else tiers
    if len(tiers) > 1:
      async def change(interaction, value):
        await self.update(interaction, prestige=int(value), page=0, query="")
      self.select("Choose a Prestige Tier", [
        discord.SelectOption(label=PRESTIGE_TIERS[t], value=str(t), default=t == self.screen.prestige)
        for t in tiers], change)

  async def search(self, interaction):
    await interaction.response.send_modal(NameFilter(self))
    self.busy = False

  def page_slice(self, size, per_page=PAGE_SIZE):
    last = max(0, (size - 1) // per_page)
    page = min(last, self.screen.page)
    self.screen = replace(self.screen, page=page)
    return slice(page * per_page, (page + 1) * per_page)

  def pages(self, size, per_page=PAGE_SIZE):
    s = self.screen
    last = max(0, (size - 1) // per_page)
    page = s.page
    controls = []
    filtered = f"**Filter** · {discord.utils.escape_markdown(s.query)}" if s.query else ""
    self.panel.add_notices(filtered)
    if last:
      controls.extend([
        button("Previous", partial(self.update, page=page - 1), disabled=page == 0),
        button("Next", partial(self.update, page=page + 1), disabled=page == last),
      ])
    if s.query:
      controls.append(button("Clear Filter", partial(self.update, query="", page=0)))
    controls.append(button("Filter", self.search))
    self.panel.add_row(*controls)
    if last:
      self.panel.add_page_count(page, last + 1)

  def picker(self, placeholder, items, callback, empty, *, compact=False):
    if not items:
      self.panel.add_text(empty)
      return
    matches = [item for item in items if normalized(self.screen.query) in normalized(item[0])]
    subset = matches[self.page_slice(len(matches))]
    if not subset:
      self.panel.add_text("No matches. Try another name or use `Clear Filter`.")
      self.pages(len(matches))
      return
    choices = [discord.SelectOption(label=name[:100], value=str(index), description=detail[:100] or None)
               for index, (name, value, detail) in enumerate(subset)]

    async def picked(interaction, index):
      await callback(interaction, subset[int(index)][1])

    if self.screen.query:
      noun = placeholder.removeprefix("Choose a ").removeprefix("Choose an ")
      placeholder = f"Choose a Filtered {noun}"
    self.select(placeholder, choices, picked)
    if not compact or self.screen.query or len(items) > PAGE_SIZE:
      self.pages(len(matches))

  #   ___                          _
  #  | _ \___ ____ __  ___ _ _  __| |
  #  |   / -_|_-< '_ \/ _ \ ' \/ _` |
  #  |_|_\___/__/ .__/\___/_||_\__,_|
  #             |_|
  async def render(self, interaction, notice):
    s, panel = self.screen, self.panel
    if s.name == "hub":
      self.heading("Crystals Hub", "hub", notice=notice)
      panel.add_text("Welcome to the Crystals Hub! Choose a station below to browse your inventory, give your badges a new look, or swap Crystals with a crewmate.")
      panel.add_separator()
      restrictions = {}
      if not await destination(interaction, REPLICATE):
        restrictions["Replicator"] = directions(REPLICATE, interaction)
      if not (await destination(interaction, OUTGOING) or await destination(interaction, INCOMING)):
        restrictions["Crystal Trading"] = directions(OUTGOING, interaction)
      if not await permitted(interaction, ACCESS["crystalix"]):
        restrictions["Crystalixes"] = directions(ACCESS["crystalix"], interaction)
      controls = []
      for name, (title, detail) in SECTIONS.items():
        panel.add_text(f"## {title}\n{detail}")
        controls.append(self.link(title, s.child(name), PRIMARY, disabled=title in restrictions))
      panel.add_row(*controls[:3])
      panel.add_row(*controls[3:])
      panel.add_disabled_help(restrictions)
    elif s.name == "crystalix":
      await self.crystalix(interaction, notice)
    elif s.name == "collection":
      self.heading("Crystal Lab", "collection", notice=notice)
      self.starting_point(self.start_lab)
    elif s.name in ("badge_first", "crystal_first"):
      await self.lab_picker(notice)
    elif s.name == "lab_actions":
      await self.lab_actions(interaction, notice)
    elif s.name == "attach":
      await self.attachment_picker(notice)
    elif s.name == "auto":
      self.heading("Auto Attach", "auto", tier=True, notice=notice)
      panel.add_text("Choose a set to preview, bulk attach, or harmonize existing Crystals. "
                     "Save a rule to attach future copies automatically, or use `My Rules` to edit or stop one.")
      self.tier_picker()
      await self.action_row(interaction, ("rules", "My Rules", discord.ButtonStyle.secondary),
                            ("sets", "Choose a Set", PRIMARY))
    elif s.name == "sets":
      self.heading("Choose a Set", "sets", tier=True, notice=notice)
      self.select("Choose a Category", [
        discord.SelectOption(label=k.replace("_", " ").title(), value=k, default=k == s.category)
        for k in auto.SET_FILTERS], self.category)
      if s.category:
        names = await set_selections(s.category)
        self.picker("Choose a Set", [(n, n, "") for n in names if n], self.open_set, "No sets in this category.")
    elif s.name == "replicate":
      await self.replicator(interaction, notice)
    elif s.name in ("trading", "partner", "inbox"):
      await self.trade_menu(interaction, notice)
    elif s.name in ("target", "harmonize"):
      await self.badge_picker(notice)
    elif s.name == "manifest":
      await self.manifest(interaction, notice)
    elif s.name == "effects":
      await self.effects(notice)
    elif s.name in ("attune", "activate"):
      await self.review(interaction, notice)

  async def category(self, interaction, value):
    await self.update(interaction, category=value, page=0, query="")

  async def rules(self, interaction):
    await interaction.response.defer()
    if not await permitted(interaction, ACCESS["rules"]):
      await self.move(interaction, self.screen, directions(ACCESS["rules"]))
      return
    view = await sets.build(self.user, sets.Screen(name="rules", origin=self.screen))
    await self.swap(interaction, view)

  async def open_set(self, interaction, name):
    await interaction.response.defer()
    s = self.screen
    if not await permitted(interaction, ACCESS["sets"]) or s.prestige not in await unlocked_prestige_tiers(self.user.id):
      await self.return_to(interaction, "auto", notice="Choose an available set.")
      return
    user = await get_user(self.user.id)
    if not user:
      await self.move(interaction, s, "Your user record has not been created yet.")
      return
    scope = auto.BadgeSet(s.prestige, s.category, name)
    screen = sets.Screen(scope=scope, harmonize=bool(user["crystal_autoharmonize"]), origin=s)
    await self.swap(interaction, await sets.build(self.user, screen))

  async def trade_menu(self, interaction, notice):
    s, panel = self.screen, self.panel
    outgoing = await destination(interaction, OUTGOING)
    incoming = await destination(interaction, INCOMING)
    if s.name == "partner" and outgoing:
      self.heading("Start a Trade", "partner", notice=notice)
      panel.add_text("Choose a crewmate to open a private draft. Nothing is posted until you select `Send Trade`.")
      partner = discord.ui.UserSelect(placeholder="Choose a Crewmate")
      partner.callback = partial(self.start_trade, partner=partner)
      panel.add_row(partner)
      return
    if s.name == "inbox" and incoming:
      self.heading("Incoming Trades", "inbox", notice=notice)
      offers = await trades.incoming(self.user.id)
      if offers:
        self.select("Choose a Crystal Offer", [discord.SelectOption(label=(o["name"] or "Crewmember")[:100],
                    value=str(o["id"])) for o in offers], self.open_trade)
      else:
        panel.add_notices(await trades.last_unavailable(self.user.id, received=True) or "No incoming offers.")
      return
    self.heading("Crystal Trading", "trading", notice=notice)
    if not (outgoing or incoming):
      panel.add_notices(directions(OUTGOING, interaction))
      return
    panel.add_text("Choose `Offer` for your Crystals and `Request` for your partner's. "
                   "Leave one side empty for a gift. Review both sides before you send.")
    current = await trades.outgoing_id(self.user.id) if outgoing else None
    offers = await trades.incoming(self.user.id) if incoming else []
    controls = []
    if current:
      controls.append(button("Outgoing Trade", partial(self.open_trade, value=current), PRIMARY))
    elif outgoing:
      controls.append(self.link("Start a Trade", s.child("partner"), PRIMARY))
    if offers:
      controls.append(self.link("Incoming Trades", s.child("inbox")))
      panel.add_text(f"**Incoming offers** · {len(offers)}")
    if controls:
      panel.add_row(*controls)
    notes = []
    for allowed, exists, received in ((outgoing, current, False), (incoming, offers, True)):
      if not allowed:
        command = INCOMING if received else OUTGOING
        notes.append(directions(command))
      elif not exists:
        notes.append(await trades.last_unavailable(self.user.id, received=received))
    panel.add_notices(*notes)

  async def start_trade(self, interaction, *, partner):
    member = partner.values[0]
    await interaction.response.defer()
    if (not isinstance(member, discord.Member) or member.bot or member.id == self.user.id
        or str(member.id) != interaction.data["values"][0]):
      await self.move(interaction, self.screen, "Choose another crewmate. Bots can't receive offers.")
      return
    if not await destination(interaction, OUTGOING):
      await self.return_to(interaction, "hub")
      return
    try:
      trade_id = await trades.start_trade(self.user.id, member.id)
    except TradeConflict as exc:
      await self.return_to(interaction, "trading", notice=str(exc))
      return
    await self.open_trade(interaction, trade_id)

  async def open_trade(self, interaction, value):
    if not interaction.response.is_done():
      await interaction.response.defer()
    command = INCOMING if self.screen.name == "inbox" else OUTGOING
    if not await destination(interaction, command):
      await self.return_to(interaction, "hub")
      return
    trade, rows = await trades.get_trade(int(value), self.user.id)
    if trade["status"] not in ("pending", "active"):
      await self.return_to(interaction, "trading", notice=trades.closed_reason(trade))
      return
    await self.swap(interaction, await trading.build_review(self.user.id, trade, rows))

  def starting_point(self, callback, *, badge_hint="Choose a badge and explore its effects.", disabled=False):
    if not disabled:
      self.panel.add_text("Would you like to start with a badge or a Crystal?")
    self.select("Choose a Starting Point", [
      discord.SelectOption(label="Badge First", value="badge_first", description=badge_hint),
      discord.SelectOption(label="Crystal First", value="crystal_first", description="Choose a Crystal and find a badge to use it on."),
    ], callback, disabled=disabled)

  async def start_lab(self, interaction, value):
    await self.move(interaction, self.screen.child(value))

  async def lab_picker(self, notice):
    s = self.screen
    badge_first = s.name == "badge_first"
    title = "Badge First" if badge_first else "Crystal First"
    self.heading(f"Crystal Lab · {title}", "collection", tier=True, notice=notice)
    if s.rank is None:
      self.tier_picker()
    if badge_first:
      rows = await badges.db_get_user_badge_instances(self.user.id, prestige=s.prestige)
      self.picker("Choose a Badge", [(b["badge_name"], b["badge_instance_id"], "") for b in rows],
                  self.pick_lab_item, "You don't own any badges in this tier.")
    else:
      catalog = await crystals.db_get_lab_crystals(self.user.id, s.prestige)
      if not catalog:
        self.panel.add_text("No Crystals in inventory or attached to badges in this tier.")
        return
      if s.rank is None:
        ranks = {c["rarity_rank"]: rarity_label(c["rarity_name"]) for c in catalog}
        self.select("Choose a Rarity", [
          discord.SelectOption(label=name, value=str(rank)) for rank, name in sorted(ranks.items())
        ], self.pick_lab_rank)
        return
      items = [c for c in catalog if c["rarity_rank"] == s.rank]
      if not items:
        self.panel.add_text("No Crystals left in this rarity. Go back to choose another.")
        return
      rarity = rarity_label(items[0]["rarity_name"])
      self.picker(f"Choose a Crystal · {rarity}", [
        (c["crystal_name"], c["crystal_type_id"], f"{c['available']} available · {c['attached']} attached")
        for c in items], self.pick_lab_item, "No Crystals in this rarity.", compact=True)

  async def pick_lab_rank(self, interaction, value):
    await self.move(interaction, self.screen.child("crystal_first", rank=int(value)))

  async def pick_lab_item(self, interaction, value):
    field = "badge_id" if self.screen.name == "badge_first" else "type_id"
    await self.move(interaction, self.screen.child("lab_actions", **{field: value}))

  async def lab_actions(self, interaction, notice):
    s = self.screen
    self.heading("Crystal Lab", tier=s.badge_id is None, notice=notice)
    reasons = {}
    if s.badge_id is not None:
      badge = await self.owned_badge()
      if not badge:
        return
      self.current_effect(badge)
      await self.show_badge(badge, f"Current appearance of {badge['badge_name']}")
      attached = set(await crystals.db_get_attuned_crystal_type_ids(s.badge_id))
      catalog = await crystals.db_get_lab_crystals(self.user.id, s.prestige)
      available = [c for c in catalog if c["available"]]
      if not any(c["crystal_type_id"] not in attached for c in available):
        reasons["Attach Crystal"] = "No new Crystal types available for this badge."
      if not attached or not await crystals.db_get_attuned_crystals(s.badge_id):
        reasons["Harmonize Crystal"] = "This badge has no individually attached Crystals."
      harmonize = s.child("effects", badge_id=s.badge_id)
      attach = s.child("attach", badge_id=s.badge_id)
    else:
      crystal = await self.selected_type()
      if not crystal:
        self.panel.add_notices("That Crystal is no longer available in this tier. Go back to choose another.")
        return
      self.crystal_detail(crystal)
      if not crystal["attached"]:
        reasons["Harmonize Crystal"] = "No matching attachments in this tier."
      if not crystal["available"]:
        reasons["Attach Crystal"] = "No copies available in your inventory."
      harmonize = s.child("harmonize", type_id=s.type_id)
      attach = s.child("target", type_id=s.type_id)

    for action, label in (("harmonize", "Harmonize Crystal"), ("attach", "Attach Crystal")):
      if not await permitted(interaction, ACCESS[action]):
        reasons[label] = directions(ACCESS[action], interaction)
    self.panel.add_row(
      self.link("Harmonize Crystal", harmonize, disabled="Harmonize Crystal" in reasons),
      self.link("Attach Crystal", attach, PRIMARY, disabled="Attach Crystal" in reasons),
    )
    self.panel.add_disabled_help(reasons)

  async def attachment_picker(self, notice):
    s = self.screen
    self.heading("Attach Crystal", notice=notice)
    badge = await self.owned_badge()
    if not badge:
      return
    self.current_effect(badge)
    await self.show_badge(badge, f"Current appearance of {badge['badge_name']}")
    attached = set(await crystals.db_get_attuned_crystal_type_ids(s.badge_id))
    catalog = await crystals.db_get_lab_crystals(self.user.id, s.prestige)
    eligible = [c for c in catalog if c["available"] and c["crystal_type_id"] not in attached]
    self.badge_crystal_picker(eligible, attach=True)

  def badge_crystal_picker(self, eligible, *, attach):
    if not eligible:
      self.panel.add_text("No new Crystal types available for this badge." if attach else
                          "No other effects are attached to this badge.")
      return

    groups = {}
    for crystal in eligible:
      groups.setdefault(crystal["rarity_rank"], []).append(crystal)

    options = []
    for rank, items in sorted(groups.items()):
      first = items[0]
      rarity = rarity_label(first["rarity_name"])
      count = len(items)
      label = f"{rarity} · {count} {'type' if count == 1 else 'types'}"
      options.append(discord.SelectOption(label=label, value=str(rank), emoji=first.get("emoji") or None,
                                          default=rank == self.screen.rank))
    self.select("Choose a Rarity", options, self.pick_rank)
    if self.screen.rank not in groups:
      return

    choices = [(c["crystal_name"], c["crystal_type_id"], f"{c['available']} available" if attach else "")
               for c in groups[self.screen.rank]]
    self.picker("Choose a Crystal to Attach" if attach else "Choose a Crystal to Harmonize",
                choices, self.pick_type if attach else self.pick_effect, "No eligible Crystals in this rarity.")

  def crystal_detail(self, crystal):
    name = crystal["crystal_name"]
    self.panel.add_separator()
    detail = discord.ui.TextDisplay(
      f"### {crystal['emoji'] or ''} {name} · {crystal['rarity_name']}\n{crystal['description']}\n\n"
      f"**{crystal['available']}** available · **{crystal['attached']}** attached in this tier")
    icon = trading.ICON_DIR / (crystal["icon"] or "")
    if icon.is_file():
      filename = f"selected_crystal{icon.suffix}"
      self.files.append(discord.File(icon, filename=filename))
      thumb = discord.ui.Thumbnail(url=f"attachment://{filename}", description=name)
      self.panel.add_item(discord.ui.Section(detail, accessory=thumb))
    else:
      self.panel.add_item(detail)

  async def selected_type(self):
    catalog = await crystals.db_get_lab_crystals(self.user.id, self.screen.prestige)
    return next((c for c in catalog if c["crystal_type_id"] == self.screen.type_id), None)

  async def badge_picker(self, notice):
    s = self.screen
    if s.name == "target":
      title, art = "Attach Crystal", "attach"
      rows = await badges.db_get_badge_instances_without_crystal_type(self.user.id, s.type_id, s.prestige)
    else:
      title, art = "Harmonize Crystal", "harmonize"
      rows = await badges.db_get_badge_instances_with_attuned_crystals(
        self.user.id, s.prestige, crystal_type_id=s.type_id)
    self.heading(title, art, tier=True, notice=notice)
    self.tier_picker()
    if s.type_id:
      crystal = await self.selected_type()
      if not crystal or (s.name == "target" and not crystal["available"]):
        self.panel.add_notices("That Crystal is no longer available. Go back to refresh your selection.")
        return
      self.crystal_detail(crystal)
    self.picker("Choose a Badge", [(b["badge_name"], b["badge_instance_id"], "") for b in rows],
                self.pick_badge, "No eligible badges in this tier.")

  async def pick_badge(self, interaction, badge_id):
    s = self.screen
    action = "attune" if s.name == "target" else "activate"
    await self.move(interaction, s.child(action, badge_id=badge_id, type_id=s.type_id))

  async def show_badge(self, badge, description, *, crystal=None, clear=False):
    preview = dict(badge)
    if clear or crystal:
      preview.update(crystal_effect=None, crystal_icon=None, active_crystal_id=None, crystal_instance_id=None)
    file, url = await generate_badge_preview(self.user.id, preview, crystal=crystal)
    self.files.append(file)
    self.panel.add_badge_preview(discord.MediaGalleryItem(url=url, description=description))

  def current_effect(self, badge):
    details = badge_metadata(badge["badge_name"], PRESTIGE_TIERS[self.screen.prestige])
    self.panel.add_notices(f"{details}\n**Currently Harmonized:** {badge.get('crystal_name') or 'None'}")
    self.panel.add_separator()

  async def owned_badge(self):
    s = self.screen
    badge = await badges.db_get_badge_instance_by_id(s.badge_id)
    if (badge and badge["active"] and str(badge["owner_discord_id"]) == self.actor
        and badge["prestige_level"] == s.prestige):
      return badge
    message = "That badge is no longer in your collection. Go back to choose another."
    if s.name == "crystalix":
      self.crystalix_alert(message, error=True)
    else:
      self.panel.add_notices(message)
    return None

  #    _____                .__  _____                __
  #   /     \ _____    ____ |__|/ ____\____   _______/  |_
  #  /  \ /  \\__  \  /    \|  \   __\/ __ \ /  ___/\   __\
  # /    Y    \/ __ \|   |  \  ||  | \  ___/ \___ \  |  |
  # \____|__  (____  /___|  /__||__|  \___  >____  > |__|
  #         \/     \/     \/              \/     \/
  async def manifest(self, interaction, notice):
    s = self.screen
    self.heading("Crystal Manifest", "manifest", tier=True, notice=notice)
    self.panel.add_text("-# Browse your Crystals by rarity or filter by name. Select a Crystal below the manifest to preview its effect before attaching it.")
    self.panel.add_separator()
    badge = None
    attached = set()
    if s.badge_id:
      badge = await self.owned_badge()
      if not badge:
        return
      attached = set(await crystals.db_get_attuned_crystal_type_ids(s.badge_id))

    inventory = await crystals.db_get_user_unattuned_crystals(self.user.id)
    if not inventory:
      self.panel.add_text("Your Crystal inventory is empty. Redeem Pattern Buffers at the Replicator or trade with a crewmate.")
      return
    grouped = {}
    for item in inventory:
      types = grouped.setdefault(item["rarity_rank"], {})
      row = types.setdefault(item["crystal_type_id"], dict(item, instance_count=0))
      row["instance_count"] += 1
    rank = s.rank if s.rank in grouped else min(grouped)
    if rank != s.rank:
      self.screen = s = replace(s, rank=rank, page=0, query="")
    options = []
    for key, types in sorted(grouped.items()):
      name = rarity_label(next(iter(types.values()))["rarity_name"])
      count = f"{len(types)} {'type' if len(types) == 1 else 'types'}"
      options.append(discord.SelectOption(label=f"{name} · {count}", value=str(key), default=rank == key))
    items = sorted(grouped[rank].values(), key=lambda item: item["crystal_name"].casefold())
    if badge:
      rarity = rarity_label(items[0]["rarity_name"])
      self.panel.add_text(f"Previewing **{rarity}** effects on **{badge['badge_name']}**.")
    items = [c for c in items if normalized(s.query) in normalized(c["crystal_name"])]
    subset = items[self.page_slice(len(items), MANIFEST_SIZE)]
    if subset:
      first = subset[0]
      images = await generate_crystal_manifest_images(self.user, items, first["rarity_name"], first["emoji"],
        preview_badge=badge, page_number_only=self.screen.page + 1)
      data, filename = images[0]
      self.files.append(discord.File(data, filename=filename))
      gallery = self.panel.add_badge_preview if badge else self.panel.add_gallery
      gallery(discord.MediaGalleryItem(url=f"attachment://{filename}", description=first["rarity_name"]))
    else:
      self.panel.add_text("No matching Crystals. Use `Clear Filter` to see all types in this rarity.")
    self.select("Choose a Rarity", options, self.pick_rank)
    if subset and await permitted(interaction, ACCESS["attach"]):
      available = [c for c in subset if c["crystal_type_id"] not in attached]
      if available:
        label = "Choose a Filtered Crystal" if s.query else "Choose a Crystal to Preview and Attach"
        self.select(label, [
          discord.SelectOption(label=c["crystal_name"][:100], description=f"{c['instance_count']} available",
                               value=str(c["crystal_type_id"])) for c in available], self.pick_type)
      if len(available) != len(subset):
        self.panel.add_notices("Types already attached to this badge are excluded from the menu.")
    elif subset:
      self.panel.add_notices(directions(ACCESS["attach"]))
    self.pages(len(items), MANIFEST_SIZE)

  async def pick_rank(self, interaction, rank):
    await self.update(interaction, rank=int(rank), page=0, query="")

  async def pick_type(self, interaction, value):
    s = self.screen
    await self.move(interaction, s.child("attune" if s.badge_id else "target", type_id=int(value), badge_id=s.badge_id))

  #   ___ ___                                    .__
  #  /   |   \_____ _______  _____   ____   ____ |__|_______ ____
  # /    ~    \__  \\_  __ \/     \ /  _ \ /    \|  \___   // __ \
  # \    Y    // __ \|  | \/  Y Y  (  <_> )   |  \  |/    /\  ___/
  #  \___|_  /(____  /__|  |__|_|  /\____/|___|  /__/_____ \\___  >
  #        \/      \/            \/            \/         \/    \/
  async def effects(self, notice):
    s = self.screen
    self.heading("Harmonize Crystal", "harmonize", notice=notice)
    badge = await self.owned_badge()
    if not badge:
      return
    self.current_effect(badge)
    await self.show_badge(badge, f"Current appearance of {badge['badge_name']}")
    items = await crystals.db_get_attuned_crystals(s.badge_id)
    eligible = [c for c in items if c["badge_crystal_id"] != badge["active_crystal_id"]]
    self.badge_crystal_picker(eligible, attach=False)
    if badge["active_crystal_id"] is not None:
      self.panel.add_row(self.link("Deactivate Effect", s.child("activate", badge_id=s.badge_id)))

  async def pick_effect(self, interaction, type_id):
    await self.move(interaction, self.screen.child("activate", badge_id=self.screen.badge_id, type_id=type_id))

  #    _____   __    __
  #   /  _  \_/  |__/  |_ __ __  ____   ____
  #  /  /_\  \   __\   __\  |  \/    \_/ __ \
  # /    |    \  |  |  | |  |  /   |  \  ___/
  # \____|__  /__|  |__| |____/|___|  /\___  >
  #         \/                      \/     \/
  async def review(self, interaction, notice):
    s = self.screen
    attach = s.name == "attune"
    title = "Attach Crystal" if attach else ("Harmonize Crystal" if s.type_id else "Deactivate Effect")
    self.heading(title, notice=notice)
    self.command = ACCESS["attach" if attach else "harmonize"]
    if not await permitted(interaction, self.command):
      self.panel.add_notices(directions(self.command))
      return
    badge = await self.owned_badge()
    if not badge:
      return
    active = badge["active_crystal_id"]
    attached = await crystals.db_get_attuned_crystals(s.badge_id)
    match = next((c for c in attached if c["crystal_type_id"] == s.type_id), None)
    if attach:
      copy = await crystals.db_get_unattuned_crystals_by_type(self.user.id, s.type_id)
      if not copy or match or s.type_id in await crystals.db_get_attuned_crystal_type_ids(s.badge_id):
        self.panel.add_notices("This Crystal is no longer available or already attached. Go back to refresh your selection.")
        return
      match = copy
      self.auto_harmonize = bool((await get_user(self.user.id))["crystal_autoharmonize"])
    elif match and match["badge_crystal_id"] == active:
      self.current_effect(badge)
      await self.show_badge(badge, f"Current appearance of {badge['badge_name']}")
      self.panel.add_row(self.link("Deactivate Effect", s.child("activate", badge_id=s.badge_id)))
      return
    elif (s.type_id and not match) or (not s.type_id and active is None):
      self.panel.add_notices("The displayed effect or attachments changed. Go back to review this badge.")
      return
    self.badge, self.crystal = badge, match
    self.current_effect(badge)
    if match:
      self.panel.add_text(f"### {match['emoji'] or ''} {match['crystal_name']} · {match['rarity_name']}\n{match['description']}")
    await self.show_badge(badge, title, crystal=match, clear=True)
    if attach:
      mode = ("Auto-Harmonize is on. This effect will display immediately." if self.auto_harmonize else
              "Auto-Harmonize is off. The preview shows how the badge will look once harmonized.")
      if badge.get("active_crystalix_id"):
        mode = "Your active Crystalix will stay harmonized."
      self.panel.add_notices(f"⚠️ **Attaching a copy is permanent.** Any open trades using this copy will be canceled.\n{mode} ⚠️")
      label = "Attach & Harmonize" if self.auto_harmonize and not badge.get("active_crystalix_id") else "Attach Crystal"
    else:
      self.panel.add_text("Only the displayed effect changes. All Crystals stay attached.")
      label = "Harmonize Crystal" if match else "Deactivate Effect"
    self.panel.add_row(button(label, self.commit, PRIMARY))

  async def commit(self, interaction):
    await interaction.response.defer()
    s, badge, crystal = self.screen, self.badge, self.crystal
    if (not await permitted(interaction, self.command)
        or s.prestige not in await unlocked_prestige_tiers(self.user.id)):
      await self.return_to(interaction, "collection", notice="That selection is no longer available here.")
      return
    if s.name == "attune":
      canceled = await attune_crystal_to_badge(crystal["crystal_instance_id"], s.badge_id, self.user.id,
        harmonize=self.auto_harmonize, expected_active=badge["active_crystal_id"], prestige=s.prestige,
        expected_mix=badge.get("active_crystalix_id"))
      changed = canceled is not None
      if canceled:
        interaction.client.dispatch("crystal_trades_unavailable", canceled)
      title = "Crystal Attached & Harmonized" if self.auto_harmonize and not badge.get("active_crystalix_id") else "Crystal Attached"
    else:
      link = crystal["badge_crystal_id"] if crystal else None
      changed = await change_harmonization(self.user.id, s.badge_id, s.prestige, badge["active_crystal_id"], link,
                                           expected_mix=badge.get("active_crystalix_id"))
      title = "Crystal Harmonized" if crystal else "Effect Deactivated"
    if not changed:
      await self.move(interaction, s, "Your inventory, settings, or displayed effect changed. Review the current selection.")
      return
    name = crystal["crystal_name"] if crystal else badge["crystal_name"]
    origin = s
    while origin.previous and origin.previous.name != "hub":
      origin = origin.previous
    section = "manifest" if origin.name == "manifest" else "collection"
    await self.receipt(interaction, title, f"**{name}** · **{badge['badge_name']}** [{PRESTIGE_TIERS[s.prestige]}]", section)

  async def receipt(self, interaction, title, text, section="collection"):
    view = CrystalHubView(self.user, self.screen, self.tiers)
    view.heading(title)
    view.panel.add_text(text)
    label = SECTIONS[section][0]
    view.nav(view.panel, partial(view.return_to, section=section, prestige=self.screen.prestige), f"Back to {label}")
    await self.swap(interaction, view)

  async def replicator(self, interaction, notice):
    self.heading("Replicator", "replicate")
    count = await crystals.db_get_user_crystal_buffer_count(self.user.id)
    available = await crystals.db_get_user_unattuned_crystal_count(self.user.id)
    attached = await crystals.db_get_user_attuned_badge_count(self.user.id)
    self.panel.add_text(f"**{count:,}** Pattern Buffers available\n**{available:,}** Crystals in inventory · **{attached:,}** badges with Crystals")
    target = await destination(interaction, REPLICATE)
    if not count or not target:
      if not count:
        self.panel.add_separator()
        self.panel.add_gallery(discord.MediaGalleryItem(
          url="https://i.imgur.com/q6Wls8n.gif", description="No Pattern Buffers"))
      self.panel.add_notices(
        notice,
        "Earn more Pattern Buffers by leveling up or spending Tongo dividends." if not count else "",
        directions(REPLICATE, interaction) if not target else "",
      )
      return
    self.panel.add_notices(notice)
    maximum = min(count, crystals.MAX_REPLICATION_QUANTITY)
    qty = self.screen.quantity
    if qty > maximum:
      self.panel.add_text("Your balance changed. Choose a new quantity.")
      self.screen = replace(self.screen, quantity=1)
      qty = 1
    self.panel.add_text(f"Redeem **{qty}** for **{qty}** random Crystal{'s' if qty != 1 else ''}. "
                        f"**{count - qty:,}** buffers will remain. Results post in {target.mention}.")
    self.panel.add_separator()
    self.panel.add_gallery(discord.MediaGalleryItem(
      url="https://i.imgur.com/bbdDUfo.gif", description="Crystal Replicator"))
    self.select("Choose Quantity", [discord.SelectOption(label=f"{n} Crystal{'s' if n != 1 else ''}",
                value=str(n), default=n == qty) for n in range(1, maximum + 1)], self.quantity)
    self.panel.add_row(button(f"Replicate ({qty})", partial(self.engage, target_id=target.id), PRIMARY))

  async def quantity(self, interaction, value):
    await self.update(interaction, quantity=int(value))

  async def engage(self, interaction, *, target_id):
    await interaction.response.defer()
    target = await destination(interaction, REPLICATE)
    if not target or target.id != target_id:
      await self.move(interaction, self.screen, "The posting destination changed. No buffers were spent.")
      return
    cog = interaction.client.get_cog("Crystals")
    result = await cog.replicate(interaction, target, self.screen.quantity)
    if result is None:
      await self.move(interaction, replace(self.screen, quantity=1), "Your balance changed. No buffers were spent.")
      return
    await self.receipt(interaction, "Replication Complete", result, section="replicate")
