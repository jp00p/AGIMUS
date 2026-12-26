"""Badge Hub routing, shared Discord controls and report delivery."""
from dataclasses import dataclass, replace
from functools import lru_cache, partial
from io import BytesIO

import discord

from views.shared.loading import check_navigation, loading_page
from PIL import Image

from views.badges.actions import BadgeActions
from views.badges.cards import BadgeContainer, report_card
from views.badges import collection, menus, tagging, wishlist
from views.badges.components import HubModal, button, label_for
from views.badges.menus import ACTION_NAMES, BANNERS, SECTIONS, destination_for
from views.shared.components import BADGE_ACCENT
from services.badges.prestige import PRESTIGE_TIERS, unlocked_prestige_tiers
from utils.string_utils import strip_bullshit


trading_here = menus.trading_here

REPORTS = {
  "collection": collection.collection,
  "unowned": collection.missing,
  "sets": collection.browse_set,
  "completion": collection.progress,
  "tagged": collection.tagged,
  "lookup": collection.lookup,
  "spotlight": collection.spotlight,
}
SCREENS = {
  "hub": menus.home,
  "my_badges": menus.collection,
  "tagging": menus.tagging,
  "trading": menus.trading,
  "wishlist": menus.wishlist,
  **REPORTS,
  "create": tagging.create,
  "rename": tagging.rename,
  "delete": tagging.delete,
  "tag": tagging.tag_badge,
  "carousel": tagging.carousel,
  "wish_display": wishlist.display,
  "wish_matches": wishlist.matches,
  "wish_dismissals": wishlist.matches,
  "wish_add": wishlist.single_badge,
  "wish_remove": wishlist.single_badge,
  "wish_lock": wishlist.single_badge,
  "wish_unlock": wishlist.single_badge,
  "wish_add_set": wishlist.badge_set,
  "wish_remove_set": wishlist.badge_set,
  "wish_lock_set": wishlist.badge_set,
  "wish_unlock_set": wishlist.badge_set,
  "wish_clear": wishlist.clear,
  "wish_opt_out": wishlist.preferences,
}
PAGE_SIZE = 25


@dataclass(frozen=True)
class BadgeRequest:
  action: str = ""
  prestige: int | None = None
  category: str = ""
  selection: str = ""
  badge: str = ""
  badge_name: str = ""
  info_id: int | None = None
  filter: str | None = None
  sortby: str | None = None
  color: str | None = None
  full_metadata: bool = False
  section: str = "hub"
  auto_lock: bool = False
  start: str = "resume"
  destination_id: int | None = None
  last_category: str = ""
  last_pick: str = ""


def close_button(view):
  async def dismiss(interaction):
    await interaction.response.defer()
    view.stop()
    await interaction.delete_original_response()
  return button("Close", dismiss)


async def acknowledge_launch(interaction):
  if interaction.type == discord.InteractionType.application_command:
    await interaction.response.defer(ephemeral=True)
  else:
    await interaction.response.defer()


async def fresh_private_message(interaction, **kwargs):
  """Finish a slash deferral, or move a component flow to a new private message."""
  if interaction.type == discord.InteractionType.application_command:
    return await interaction.edit_original_response(**kwargs)
  message = await interaction.followup.send(ephemeral=True, wait=True, **kwargs)
  try:
    await interaction.delete_original_response()
  except discord.NotFound:
    pass
  return message


class PrivateControls:
  private_message = None

  async def interaction_check(self, interaction):
    if interaction.user.id != self.user_id or self.is_finished():
      await interaction.response.send_message(embed=discord.Embed(description="Open your own menu with `/badges`."), ephemeral=True)
      return False
    if self.busy:
      await interaction.response.defer()
      return False
    self.busy = True
    return True

  async def on_error(self, error, item, interaction):
    self.busy = False
    await super().on_error(error, item, interaction)
    message = "AGIMUS couldn't finish that request. Use `/badges` to browse again."
    if interaction.response.is_done():
      await interaction.followup.send(embed=discord.Embed(description=message, color=discord.Color.red()), ephemeral=True)
    else:
      await interaction.response.send_message(embed=discord.Embed(description=message, color=discord.Color.red()), ephemeral=True)

  async def close(self, interaction):
    await interaction.response.defer()
    self.stop()
    await interaction.delete_original_response()


class BadgeSearchModal(HubModal):
  def __init__(self, hub):
    self.hub = hub
    self.query = discord.ui.InputText(value=hub.query, placeholder="Enter part of a name", max_length=100, required=False)
    super().__init__(discord.ui.Label("Name contains", self.query), title="Filter by Name", timeout=300)

  async def callback(self, interaction):
    if await self.hub.interaction_check(interaction):
      await self.hub.go(interaction, query=(self.query.value or "").strip(), page=0)


class BadgeHubView(PrivateControls, discord.ui.DesignerView):
  def __init__(self, cog, user_id, tiers, request, *, query="", page=0):
    super().__init__(timeout=600)
    self.cog = cog
    self.user_id = user_id
    self.tiers = tiers
    self.request = request
    self.query = query
    self.page = page
    self.notice = ""
    self.destination = None
    self.choices = []
    self.busy = False
    self.files = []
    self.card = BadgeContainer(color=BADGE_ACCENT)
    self.add_item(self.card)

  def select(self, placeholder, choices, callback):
    item = discord.ui.Select(placeholder=placeholder, options=choices)
    item.callback = callback
    self.card.add_row(item)

  def field(self, key, placeholder, values, *, default_label=None):
    current = getattr(self.request, key)
    if key == "category" and not current:
      current = self.request.last_category
    choices = [discord.SelectOption(label=label_for(v), value=v, default=v == current) for v in values]
    if default_label:
      choices.insert(0, discord.SelectOption(label=default_label, value="default", default=current is None))
    self.select(placeholder, choices, partial(self.set_field, key=key))

  @staticmethod
  @lru_cache(maxsize=5)
  def section_banner(section):
    """Lay out the title between the LCARS rail and the icon controls."""
    with Image.open(BANNERS / f"{section}.png") as source:
      if source.size != (810, 345):
        return (BANNERS / f"{section}.png").read_bytes()
      banner = source.convert("RGB")
    title_box = (100, 90, 470, 219)
    title = banner.crop(title_box)
    bounds = title.convert("L").point(lambda value: 255 if value > 24 else 0).getbbox()
    if bounds:
      title = title.crop((bounds[0] - 4, 0, bounds[2] + 4, title.height))
      banner.paste("black", title_box)
      banner.paste(title, ((91 + 473 - title.width) // 2, title_box[1]))
    data = BytesIO()
    banner.save(data, format="PNG")
    return data.getvalue()

  def banner_file(self):
    section = self.request.section
    return discord.File(BytesIO(self.section_banner(section)), filename=f"{section}.png")

  def tier_picker(self, tiers=None):
    tiers = self.tiers if tiers is None else tiers
    if len(tiers) > 1:
      self.select("Prestige Tier", [
        discord.SelectOption(label=PRESTIGE_TIERS[t], value=str(t), default=t == self.request.prestige)
        for t in tiers
      ], self.change_tier)

  def action_rows(self, rows, callback):
    for index, row in enumerate(rows):
      if index:
        self.card.add_separator()
      controls = []
      for action, label in row:
        style = discord.ButtonStyle.primary if action in ("collection", "tag") else discord.ButtonStyle.secondary
        controls.append(button(label, partial(callback, action=action), style=style))
      self.card.add_row(*controls)

  def heading(self, *, title=None, tier=False):
    request = self.request
    heading = title or ACTION_NAMES.get(request.action, SECTIONS[request.section])
    self.card.add_text(f"# {heading}")
    if tier:
      self.card.add_text(f"**Prestige Tier:** {PRESTIGE_TIERS[request.prestige]}")
    self.card.add_separator()
    if not request.action:
      self.files.append(self.banner_file())
      self.card.add_gallery(discord.MediaGalleryItem(url=f"attachment://{request.section}.png", description=SECTIONS[request.section]))
    elif not request.badge_name:
      art = discord.File(BANNERS / "actions" / f"{request.action}.png")
      self.files.append(art)
      self.card.add_gallery(discord.MediaGalleryItem(url=f"attachment://{art.filename}", description=ACTION_NAMES[request.action]))
    if self.notice:
      self.card.add_notices(self.notice)
    if request.category:
      self.card.add_text(f"**Category:** {label_for(request.category)}")

  async def render(self, notice="", *, destination=None, interaction=None):
    self.notice = notice
    self.destination = destination
    screen = SCREENS[self.request.action or self.request.section]
    await screen(self, interaction)
    if self.request.section != "hub":
      self.card.add_disabled_help()
      self.card.add_hub_links(self, self.user_id, prestige=self.request.prestige)
      self.card.add_row(button("⬅️ Back", self.back), button("Close", self.close))
    return self

  async def open_section(self, interaction, *, section):
    await self.go(interaction, request=BadgeRequest(section=section, prestige=self.request.prestige),
                  query="", page=0)

  async def open_trade(self, interaction, *, action):
    await self.cog.bot.get_cog("Trade").launch_from_hub(interaction, action)
    self.stop()

  def picker(self, noun, choices, *, selection=False):
    if self.query:
      term = strip_bullshit(self.query.casefold())
      choices = [(name, value) for name, value in choices if term in strip_bullshit(name.casefold())]
      self.card.add_text(f"**Filter:** **{discord.utils.escape_markdown(self.query)}**")
    pages = max(1, (len(choices) + PAGE_SIZE - 1) // PAGE_SIZE)
    self.page = min(max(0, self.page), pages - 1)
    offset = self.page * PAGE_SIZE
    self.choices = choices[offset:offset + PAGE_SIZE]
    if self.choices:
      label = f"Choose a Filtered {noun.title()}" if self.query else f"Choose a {noun.title()}"
      self.select(label, [
        discord.SelectOption(label=name[:100], value=str(index), default=ident == self.request.last_pick)
        for index, (name, ident) in enumerate(self.choices)
      ], partial(self.pick, selection=selection))
    else:
      self.card.add_text("No matches for this filter." if self.query else f"No {noun}s available here.")
    controls = []
    if self.query:
      controls.append(button("Clear Filter", partial(self.go, query="", page=0)))
    if pages > 1:
      controls.extend([
        button("Previous", partial(self.go, page=self.page - 1), disabled=self.page == 0),
        button("Next", partial(self.go, page=self.page + 1), disabled=self.page + 1 == pages),
      ])
    controls.append(button("Filter", self.search))
    self.card.add_row(*controls)
    if pages > 1:
      self.card.add_page_count(self.page, pages)

  async def search(self, interaction):
    try:
      await interaction.response.send_modal(BadgeSearchModal(self))
    finally:
      self.busy = False

  @loading_page
  async def go(self, interaction, *, request=None, query=None, page=None):
    request = self.request if request is None else request
    tiers = await unlocked_prestige_tiers(self.user_id)
    notice = ""
    destination = None
    if request.prestige not in tiers:
      query, page = "", 0
      request = BadgeRequest(section=request.section, prestige=tiers[-1])
      notice = "Your available tiers have changed."
    if request.action in REPORTS:
      command = "badges collection" if request.action == "tagged" else f"badges {request.action}"
      if not await destination_for(interaction, command, posting=False):
        notice = "You need access to a channel where this badge action is available."
        request = BadgeRequest(section=request.section, prestige=request.prestige)
      else:
        destination = await destination_for(interaction, command, posting=True)
    request = replace(request, destination_id=destination.id if destination else None)
    view = BadgeHubView(self.cog, self.user_id, tiers, request,
                        query=self.query if query is None else query,
                        page=self.page if page is None else page)
    await view.render(notice, destination=destination, interaction=interaction)
    check_navigation(self)
    view.private_message = await interaction.edit_original_response(view=view, attachments=[], files=view.files)
    self.stop()

  async def change_tier(self, interaction):
    value = interaction.data["values"][0]
    tier = next((t for t in self.tiers if str(t) == value), self.request.prestige)
    await self.go(interaction, request=replace(self.request, prestige=tier, last_pick="", last_category=""))

  async def open_action(self, interaction, *, action):
    await self.go(interaction, request=BadgeRequest(section=self.request.section, action=action, prestige=self.request.prestige),
                  query="", page=0)

  async def set_field(self, interaction, *, key):
    value = interaction.data["values"][0]
    request = replace(self.request, **{key: None if value == "default" else value})
    if key == "category" and value != request.last_category:
      request = replace(request, last_pick="")
    await self.go(interaction, request=request, query="", page=0)

  async def pick(self, interaction, *, selection=False):
    value = interaction.data["values"][0]
    if not value.isdecimal() or int(value) >= len(self.choices):
      await self.go(interaction)
      return
    name, selected = self.choices[int(value)]
    if selection:
      request = replace(self.request, selection=selected)
    else:
      request = replace(self.request, badge=selected, badge_name=name)
    await self.go(interaction, request=request)

  async def back(self, interaction):
    request = self.request
    if request.badge or request.selection:
      await self.go(interaction, request=replace(request, last_pick=request.badge or request.selection,
                                                 badge="", badge_name="", info_id=None, selection=""))
    elif request.category:
      await self.go(interaction, request=replace(request, category="", last_category=request.category), page=0, query="")
    else:
      await self.open_section(interaction, section=request.section if request.action else "hub")

  async def launch(self, interaction, *, public):
    await self.cog.run_report(interaction, self.request, public=public)
    self.stop()

  async def on_timeout(self):
    if self.private_message and not self.busy:
      try:
        await self.private_message.delete()
      except discord.NotFound:
        pass


class BadgeConfirmationView(PrivateControls, discord.ui.DesignerView):
  def __init__(self, interaction, section, embed, *, file=None, prestige=None, actions=None):
    super().__init__(timeout=600)
    self.user_id = interaction.user.id
    self.section = section
    self.prestige = prestige
    self.busy = False
    self.card = report_card(embed, [file.filename] if file else [])
    self.content_length = len(self.card.items)
    if actions:
      actions.add_to(self, self.card)
    self.card.add_hub_links(self, self.user_id, prestige=prestige)
    self.card.add_row(button(f"Back to {SECTIONS[section]}", self.back, style=discord.ButtonStyle.primary),
                      button("Close", self.close))
    self.add_item(self.card)

  async def back(self, interaction):
    await interaction.client.get_cog("Badges").open_hub(interaction, self.prestige, section=self.section)
    self.stop()

  async def on_timeout(self):
    if self.private_message and not self.busy:
      while len(self.card.items) > self.content_length:
        self.card.remove_item(self.card.items[-1])
      try:
        await self.private_message.edit(view=discord.ui.DesignerView(self.card, store=False))
      except discord.NotFound:
        pass


async def send_badge_confirmation(interaction, section, embed, *, file=None, prestige=None, info_id=None):
  actions = await BadgeActions(interaction.user.id, info_id, prestige).load() if info_id else None
  view = BadgeConfirmationView(interaction, section, embed, file=file, prestige=prestige, actions=actions)
  files = [file] if file else []
  if interaction.response.is_done():
    view.private_message = await interaction.followup.send(view=view, files=files, ephemeral=True, wait=True)
  else:
    await interaction.response.send_message(view=view, files=files, ephemeral=True)
    view.private_message = await interaction.original_response()


class BadgeResultView(PrivateControls, discord.ui.DesignerView):
  def __init__(self, cog, user_id, request, pages=(), *, embed=None, destination=None, actions=None, page=0):
    super().__init__(timeout=600)
    self.cog = cog
    self.user_id = user_id
    self.request = request
    self.pages = pages
    self.embed = embed
    self.page = page
    self.busy = False
    self.destination = destination
    self.actions = actions
    self.rebuild()

  def rebuild(self):
    self.clear_items()
    card = report_card(self.embed, [name for name, _ in self.current_batch()])
    if self.actions:
      self.actions.add_to(self, card)
    if self.page_count > 1:
      card.add_row(button("Previous", partial(self.turn, offset=-1)),
                   button("Next", partial(self.turn, offset=1)))
      card.add_page_count(self.page, self.page_count)
    label = f"Post to #{self.destination.name}"[:80] if self.destination else "Post to Channel"
    actions = [button(label, self.publish, disabled=self.destination is None)]
    card.add_row(*actions, button(f"Back to {SECTIONS[self.request.section]}", self.home, style=discord.ButtonStyle.primary))
    card.add_disabled_help()
    card.add_hub_links(self, self.user_id, prestige=self.request.prestige)
    card.add_row(button("Close", self.close))
    self.add_item(card)

  @property
  def page_count(self):
    return (len(self.pages) + 4) // 5

  def current_batch(self):
    return self.pages[self.page * 5:self.page * 5 + 5]

  def current_files(self):
    return [discord.File(BytesIO(data), filename=name) for name, data in self.current_batch()]

  @loading_page
  async def turn(self, interaction, *, offset):
    page = (self.page + offset) % self.page_count
    view = BadgeResultView(self.cog, self.user_id, self.request, self.pages, embed=self.embed,
                           destination=self.destination, actions=self.actions, page=page)
    check_navigation(self)
    view.private_message = await interaction.edit_original_response(view=view, attachments=[], files=view.current_files())
    self.stop()
    self.pages = ()

  async def home(self, interaction):
    await self.cog.open_hub(interaction, self.request.prestige, section=self.request.section)
    self.stop()
    self.pages = ()

  async def publish(self, interaction):
    await self.cog.run_report(interaction, self.request, public=True, preview=(self.embed, self.pages))
    self.stop()
    self.pages = ()

  async def on_timeout(self):
    if self.busy:
      return
    static = discord.ui.DesignerView(report_card(self.embed, [name for name, _ in self.current_batch()]), store=False) if self.pages else None
    self.pages = ()
    if self.private_message:
      try:
        await self.private_message.edit(view=static)
      except discord.NotFound:
        pass
