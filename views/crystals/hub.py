"""Crystals Hub routing, navigation and shared Discord controls."""
from dataclasses import dataclass, field, replace
from functools import partial

import discord

from views.shared.loading import loading

from queries import badge_instances as badges
from views.crystals import rules as sets, crystalixes
from views.shared.components import BadgeContainer, badge_metadata
from views.crystals import auto_attach, lab, manifest, rematerialization, replicator, review, trading
from views.crystals.common import ACCESS, CRYSTALIX, INCOMING, OUTGOING, PAGE_SIZE, REMATERIALIZE, REPLICATE, SECTIONS, SECTION_ROWS, normalized
from views.crystals.components import PRIMARY, PrivateView, banner, button, destination, directions, permitted
from rendering.badges.slots import generate_badge_preview
from services.badges.prestige import PRESTIGE_TIERS, unlocked_prestige_tiers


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
  editing_rule: sets.Screen | None = None
  picks: dict = field(default_factory=dict, compare=False, repr=False)

  def child(self, name, **fields):
    return Screen(name, self.prestige, previous=self, **fields)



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


#   ___                          _
#  | _ \___ ____ __  ___ _ _  __| |
#  |   / -_|_-< '_ \/ _ \ ' \/ _` |
#  |_|_\___/__/ .__/\___/_||_\__,_|
#             |_|
async def home(view, interaction, notice):
  screen, panel = view.screen, view.panel
  view.heading("Crystals Hub", "hub", notice=notice)
  panel.add_text("Welcome to the Crystals Hub! Choose a station below to browse your inventory, give your Badges a new look, or swap Crystals with a crewmate.")
  panel.add_separator()
  restrictions = {}
  for section, command in (("replicate", REPLICATE), ("rematerialize", REMATERIALIZE)):
    if not await destination(interaction, command):
      restrictions[SECTIONS[section][0]] = directions(command, interaction)
  if not (await destination(interaction, OUTGOING) or await destination(interaction, INCOMING)):
    restrictions["Crystal Trading"] = directions(OUTGOING, interaction)
  if not await permitted(interaction, CRYSTALIX):
    restrictions["Crystalixes"] = directions(CRYSTALIX, interaction)
  controls = {}
  for name, (title, detail) in SECTIONS.items():
    panel.add_text(f"## {title}\n{detail}")
    controls[name] = view.link(title, screen.child(name), PRIMARY, disabled=title in restrictions)
  for row in SECTION_ROWS:
    panel.add_row(*(controls[name] for name in row))
  panel.add_disabled_help(restrictions)


SCREENS = {
  "hub": home,
  "manifest": manifest.render,
  "collection": lab.start,
  "badge_first": lab.badge_first,
  "crystal_first": lab.crystal_first,
  "lab_actions": lab.actions,
  "attach": lab.attachment_picker,
  "effects": lab.effects,
  "target": lab.badge_picker,
  "harmonize": lab.badge_picker,
  "attune": review.attach,
  "activate": review.activate,
  "auto": auto_attach.menu,
  "sets": auto_attach.choose_set,
  "replicate": replicator.render,
  "rematerialize": rematerialization.render,
  "trading": trading.menu,
  "partner": trading.partner,
  "inbox": trading.inbox,
  "crystalix": crystalixes.render,
}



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
class CrystalHubView(PrivateView):
  def __init__(self, user, screen, tiers):
    super().__init__(user.id, timeout=300 if screen.name in ("trading", "partner", "inbox", "crystalix") else 600)
    self.user = user
    self.screen = screen
    self.prestige = screen.prestige
    self.tiers = tiers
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
      view.heading("Action Unavailable", "hub", notice=directions(command))
    else:
      await SCREENS[screen.name](view, interaction, notice)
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
    if interaction.response.is_done():
      await self.swap(interaction, await self.build(interaction, screen, notice))
      return
    async with loading(self, interaction, screen.name):
      await self.swap(interaction, await self.build(interaction, screen, notice))

  async def back(self, interaction):
    screen = self.screen
    if screen.editing_rule:
      async with loading(self, interaction, "edit_rule"):
        await self.swap(interaction, await sets.build(self.user, screen.editing_rule))
      return
    previous = screen.previous or Screen(prestige=screen.prestige)
    if previous.name in ("collection", "hub") or (previous.name == "crystalix" and not previous.step):
      previous = replace(previous, prestige=screen.prestige)
    await self.move(interaction, previous)

  async def update(self, interaction, **changes):
    await self.move(interaction, replace(self.screen, **changes))

  def link(self, label, screen, style=discord.ButtonStyle.secondary, *, disabled=False):
    return button(label, partial(self.move, screen=screen), style, disabled=disabled)

  def select(self, placeholder, choices, callback, *, disabled=False, identities=None):
    # Paged pickers submit row offsets, which can point at different items after filtering.
    screen = self.screen
    key = (screen.prestige, screen.step, screen.category, placeholder)
    values = {o.value: identities[i] if identities is not None else o.value for i, o in enumerate(choices)}
    if not disabled and not any(o.default for o in choices) and key in screen.picks:
      for option in choices:
        option.default = values[option.value] == screen.picks[key]
    control = discord.ui.Select(placeholder=placeholder, options=choices, disabled=disabled)

    async def selected(interaction):
      value = interaction.data["values"][0]
      if value not in values:
        await self.move(interaction, self.screen, "Choose a current option.")
        return
      screen.picks[key] = values[value]
      await callback(interaction, value)

    control.callback = selected
    self.panel.add_row(control)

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
    screen = self.screen
    last = max(0, (size - 1) // per_page)
    page = screen.page
    controls = []
    filtered = f"**Filter** · {discord.utils.escape_markdown(screen.query)}" if screen.query else ""
    self.panel.add_notices(filtered)
    if last:
      controls.extend([
        button("Previous", partial(self.update, page=page - 1), disabled=page == 0),
        button("Next", partial(self.update, page=page + 1), disabled=page == last),
      ])
    if screen.query:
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
    identities = [value["crystal_type_id"] if isinstance(value, dict) else value for _, value, _ in subset]
    self.select(placeholder, choices, picked, identities=identities)
    if not compact or self.screen.query or len(items) > PAGE_SIZE:
      self.pages(len(matches))

  def starting_point(self, callback, *, badge_hint="Choose a Badge and explore its effects.", disabled=False):
    if not disabled:
      self.panel.add_text("Would you like to start with a Badge or a Crystal?")
    self.select("Choose a Starting Point", [
      discord.SelectOption(label="Badge First", value="badge_first", description=badge_hint),
      discord.SelectOption(label="Crystal First", value="crystal_first", description="Choose a Crystal and find a Badge to use it on."),
    ], callback, disabled=disabled)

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

  async def owned_badge(self, *, on_missing=None):
    screen = self.screen
    badge = await badges.db_get_badge_instance_by_id(screen.badge_id)
    if (badge and badge["active"] and str(badge["owner_discord_id"]) == self.actor
        and badge["prestige_level"] == screen.prestige):
      return badge
    message = "That Badge is no longer in your collection. Go back to choose another."
    if on_missing:
      on_missing(message, error=True)
    else:
      self.panel.add_notices(message)
    return None

  async def pick_rank(self, interaction, rank):
    await self.update(interaction, rank=int(rank), page=0, query="")

  async def pick_type(self, interaction, value):
    screen = self.screen
    await self.move(interaction, screen.child("attune" if screen.badge_id else "target", type_id=int(value), badge_id=screen.badge_id))

  async def receipt(self, interaction, title, text, section="collection"):
    view = CrystalHubView(self.user, self.screen, self.tiers)
    view.heading(title)
    view.panel.add_text(text)
    label = SECTIONS[section][0]
    view.receipt_nav(view.panel, partial(view.return_to, section=section, prestige=self.screen.prestige), f"Back to {label}")
    await self.swap(interaction, view)
