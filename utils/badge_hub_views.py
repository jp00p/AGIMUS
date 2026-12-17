from dataclasses import dataclass, replace
from functools import lru_cache, partial
from io import BytesIO
from pathlib import Path

import discord
from PIL import Image

from utils.component_layout import BADGE_ACCENT, badge_metadata
from utils.badge_cards import BadgeContainer, badge_art, report_card
from queries.trade import db_get_active_requestee_trades, db_get_active_requestor_trade
from common.channel_utils import get_channel_id
from common.config_utils import config
from queries.badge_tags import db_get_last_carousel_badge_info, db_get_user_badge_tags
from utils.check_channel_access import perform_channel_check
from queries.badge_info import db_get_all_badge_info
from queries.badge_instances import db_get_badge_instance_by_id, db_get_user_badge_instances
from utils.badge_utils import set_selections
from utils.prestige import PRESTIGE_TIERS, unlocked_prestige_tiers
from utils.string_utils import strip_bullshit


ACTION_ROWS = (
  (("collection", "View Collection"), ("unowned", "Missing Badges")),
  (("sets", "Browse a Set"), ("completion", "Set Progress")),
  (("lookup", "Look Up a Badge"), ("spotlight", "Spotlight a Badge")),
)
ACTION_NAMES = {action: label for row in ACTION_ROWS for action, label in row}
SECTIONS = {"hub": "Badge Hub", "my_badges": "Collection", "tagging": "Tagging", "trading": "Badge Trading", "wishlist": "Wishlist"}
TAG_ROWS = (
  (("tag", "Tag a Badge"), ("carousel", "Tagging Carousel"), ("tagged", "Tagged Collection")),
  (("create", "Create Tag"), ("rename", "Rename Tag"), ("delete", "Delete Tag")),
)
TRADE_ROWS = (
  (("start", "Start a Trade"), ("propose", "Add Badges to Trade")),
  (("send", "Outgoing Trade"), ("incoming", "Incoming Trades")),
)
ACTION_NAMES.update({action: label for row in (*TAG_ROWS, *TRADE_ROWS) for action, label in row})
WISH_ROWS = (
  (("display", "View Wishlist"), ("matches", "Wishlist Matches"), ("dismissals", "Dismissed Matches")),
  (("add", "Add Badge"), ("remove", "Remove Badge"), ("add_set", "Add Set"), ("remove_set", "Remove Set")),
  (("lock", "Lock Badge"), ("unlock", "Unlock Badge"), ("lock_set", "Lock Set"), ("unlock_set", "Unlock Set")),
  (("opt_out", "Match Preferences"), ("clear", "Clear Wishlist")),
)
ACTION_NAMES.update({f"wish_{key}": label for row in WISH_ROWS for key, label in row})
SECTION_HELP = {
  "my_badges": "Browse your collection, check set progress, or put a badge in the spotlight.",
  "tagging": "Organize badges with your own tags, one at a time or by carousel.",
  "trading": "Offer badges to a crewmate and review incoming trades.",
  "wishlist": "Track the badges you want and find crewmates with a match.",
}
BANNERS = Path("./images/badge_hub")


def trading_here(interaction):
  channels = config["commands"]["trade start"]["channels"]
  return interaction.guild is not None and interaction.channel.id in {get_channel_id(name) for name in channels}


async def destination_for(interaction, command, *, posting):
  """Prefer the current allowed channel or thread, then the configured channels in order."""
  guild = interaction.guild
  if not guild:
    return None
  settings = config["commands"].get(command, {})
  if not settings.get("enabled", True):
    return None
  if command.startswith("badges ") and not posting:
    settings = {**settings, "blocked_channels": []}
  allowed = settings.get("channels", [])
  allowed_ids = [cid for name in allowed if (cid := get_channel_id(name))]
  here = interaction.channel
  designated = not allowed or here.id in allowed_ids or getattr(here, "parent_id", None) in allowed_ids
  candidates = []
  if (not posting or designated) and await perform_channel_check(interaction, settings, command):
    candidates.append(here)
  # Private access checks and trading directions can consult other allowed channels.
  if not posting or command.startswith("trade "):
    candidates.extend(guild.get_channel(cid) for cid in allowed_ids)
  for channel in candidates:
    if channel is None or not hasattr(channel, "send"):
      continue
    member_access = channel.permissions_for(interaction.user)
    if not member_access.view_channel or not member_access.read_message_history:
      continue
    if posting:
      bot_access = channel.permissions_for(guild.me)
      permission = "send_messages_in_threads" if isinstance(channel, discord.Thread) else "send_messages"
      if not (getattr(member_access, permission) and getattr(bot_access, permission)
              and bot_access.view_channel and bot_access.embed_links and bot_access.attach_files):
        continue
    return channel
  return None


CATEGORIES = ("affiliation", "franchise", "time_period", "type")
COLORS = ("green", "orange", "purple", "teal")
FILTERS = ("unlocked", "locked", "special", "crystallized")
SORTS = ("date_ascending", "date_descending", "locked_first", "special_first")
PAGE_SIZE = 25


@dataclass(frozen=True)
class BadgeRequest:
  action: str = ""
  prestige: int | None = None
  category: str = ""
  selection: str = ""
  badge: str = ""
  badge_name: str = ""
  filter: str | None = None
  sortby: str | None = None
  color: str | None = None
  full_metadata: bool = False
  section: str = "hub"
  auto_lock: bool = False
  start: str = "resume"
  destination_id: int | None = None


def button(label, callback, *, style=discord.ButtonStyle.secondary, disabled=False):
  item = discord.ui.Button(label=label, style=style, disabled=disabled)
  item.callback = callback
  return item


def close_button(view):
  async def dismiss(interaction):
    await interaction.response.defer()
    view.stop()
    await interaction.delete_original_response()
  return button("Close", dismiss)


def label_for(value):
  return value.replace("_", " ").title()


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


class HubModal(discord.ui.DesignerModal):
  async def on_error(self, error, interaction):
    self.hub.busy = False
    await super().on_error(error, interaction)
    embed = discord.Embed(description="AGIMUS couldn't finish that request. Open the hub to try again.", color=discord.Color.red())
    await interaction.respond(embed=embed, ephemeral=True)


class BadgeSearchModal(HubModal):
  def __init__(self, hub):
    self.hub = hub
    self.query = discord.ui.InputText(value=hub.query, placeholder="Enter part of a name", max_length=100, required=False)
    super().__init__(discord.ui.Label("Name contains", self.query), title="Filter by Name", timeout=300)

  async def callback(self, interaction):
    if await self.hub.interaction_check(interaction):
      await self.hub.go(interaction, query=(self.query.value or "").strip(), page=0)


class TagNameModal(HubModal):
  def __init__(self, hub):
    self.hub = hub
    self.name_input = discord.ui.InputText(min_length=1, max_length=47,
                                           value=hub.request.selection if hub.request.action == "rename" else None)
    super().__init__(discord.ui.Label("Tag name", self.name_input), title=ACTION_NAMES[hub.request.action], timeout=300)

  async def callback(self, interaction):
    if await self.hub.interaction_check(interaction):
      await self.hub.finish_tag(interaction, name=(self.name_input.value or "").strip())


class BadgeHubView(PrivateControls, discord.ui.DesignerView):
  def __init__(self, cog, user_id, tiers, request, *, query="", page=0):
    super().__init__(timeout=600)
    self.cog = cog
    self.user_id = user_id
    self.tiers = tiers
    self.request = request
    self.query = query
    self.page = page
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
      self.card.add_row(*(button(label, partial(callback, action=action), style=discord.ButtonStyle.primary if action in ("collection", "tag") else discord.ButtonStyle.secondary)
                          for action, label in row))

  async def render(self, notice="", *, destination=None, interaction=None):
    r = self.request
    available_tiers = self.tiers
    if r.action in ("wish_matches", "wish_dismissals"):
      matches, dismissed = await self.cog.bot.get_cog("Wishlist").hub_match_availability(self.user_id, self.tiers)
      available_tiers = matches if r.action == "wish_matches" else dismissed
      if not available_tiers:
        self.request = r = BadgeRequest(section="wishlist", prestige=r.prestige)
        notice = "There are no matches to review here."
      elif r.prestige not in available_tiers:
        self.request = r = replace(r, prestige=available_tiers[-1])
    heading = ACTION_NAMES.get(r.action, SECTIONS[r.section])
    if r.badge_name and r.action in ("lookup", "spotlight"):
      heading = r.badge_name
    self.card.add_text(f"# {heading}")
    if (r.action == "lookup" and r.badge_name) or r.action in ("collection", "completion", "sets", "unowned", "spotlight", "tagged", "wish_display", "wish_matches", "wish_dismissals", "wish_opt_out") or r.section == "my_badges":
      self.card.add_text(f"**Prestige Tier:** {PRESTIGE_TIERS[r.prestige]}")
    self.card.add_separator()
    if not r.action:
      self.files.append(self.banner_file())
      self.card.add_gallery(discord.MediaGalleryItem(url=f"attachment://{r.section}.png", description=SECTIONS[r.section]))
    elif not r.badge_name:
      art = discord.File(BANNERS / "actions" / f"{r.action}.png")
      self.files.append(art)
      self.card.add_gallery(discord.MediaGalleryItem(url=f"attachment://{art.filename}", description=ACTION_NAMES[r.action]))
    if notice:
      self.card.add_notices(notice)
    if not r.action and r.section != "hub":
      help_text = {
        "my_badges": "Pick a prestige tier to view your collection or see what's missing. Use `Browse a Set` to see its badges, or check `Set Progress` to see how close you are. `Look Up a Badge` opens its catalog entry. `Spotlight a Badge` lets one of your own badges enjoy a little time on the bridge.",
        "tagging": "Create your own collections with custom tags! Tag a single badge, or open the carousel to work through the catalog at your own pace. `Tagged Collection` shows the results. You can rename or delete a tag here, too.",
        "trading": "Start a trade by picking a crewmate, then choose what to offer and what to request. Add badges while the trade is still a draft. If valid you'll be presented with `Outgoing Trade` to review your outbound trade, and `Incoming Trades` is where you answer someone else's offer.",
        "wishlist": "Add the badges you're chasing one at a time or by the set. Lock the keepers so they stay out of wishlist matches. `Wishlist Matches` finds crewmates with something to swap, and `Dismissed Matches` lets you give a trade a second look.",
      }
      self.card.add_text(help_text[r.section])
    if r.category:
      self.card.add_text(f"**Category:** {label_for(r.category)}")
    if r.badge and r.action in ("lookup", "spotlight", "tag", "wish_add", "wish_remove", "wish_lock", "wish_unlock"):
      row = next((b for b in await db_get_all_badge_info() if b["badge_name"] == r.badge_name), None)
      if row:
        if r.action == "spotlight":
          instance = await db_get_badge_instance_by_id(int(r.badge))
          if instance and instance["active"] and str(instance["owner_discord_id"]) == str(self.user_id) and instance["prestige_level"] == r.prestige:
            row = instance
        art = await badge_art(self.user_id, row, r.prestige) if "badge_instance_id" in row else await self.cog.preview_art(self.user_id, row, r.prestige)
        self.files.append(art)
        self.card.add_badge_preview(discord.MediaGalleryItem(url=f"attachment://{art.filename}"))
    if not r.action:
      if r.section == "hub":
        self.card.add_text("Welcome to the Badge Hub! Choose a station below to browse your badges, get them organized, or find a crewmate who's up for a trade.")
        self.card.add_separator()
        buttons = []
        reasons = {}
        for section, help_text in SECTION_HELP.items():
          self.card.add_text(f"### {SECTIONS[section]}\n{help_text}")
          blocked = False
          if section == "trading":
            channel = await destination_for(interaction, "trade start", posting=True)
            blocked = not trading_here(interaction) or not channel or channel.id != interaction.channel.id
            if blocked:
              reasons["Badge Trading"] = (
                f"Visit [#{channel.name}](https://discord.com/channels/{interaction.guild.id}/{channel.id}) and open `/badges` to trade!"
                if channel else "You need access to an enabled trading channel."
              )
          label = SECTIONS[section]
          buttons.append(button(label, partial(self.open_section, section=section), style=discord.ButtonStyle.primary, disabled=blocked))
        self.card.add_row(*buttons)
        self.card.add_disabled_help(reasons)
        self.card.add_hub_links(self, self.user_id, home=True, prestige=r.prestige)
        self.card.add_row(button("Close", self.close))
      elif r.section == "my_badges":
        self.tier_picker()
        self.card.add_separator()
        self.action_rows(ACTION_ROWS, self.open_action)
      elif r.section == "tagging":
        self.action_rows(TAG_ROWS, self.open_action)
      else:
        if r.section == "wishlist":
          has_matches, has_dismissals = await self.cog.bot.get_cog("Wishlist").hub_match_availability(self.user_id, self.tiers)
          review = []
          if has_dismissals:
            review.append(button("Dismissed Matches", partial(self.open_action, action="wish_dismissals")))
          if has_matches:
            review.append(button("Wishlist Matches", partial(self.open_action, action="wish_matches"), style=discord.ButtonStyle.primary))
          if review:
            self.card.add_row(*review)
          self.action_rows([[(f"wish_{key}", label) for key, label in row] for row in WISH_ROWS[1:]], self.open_action)
          self.card.add_row(button("View Wishlist", partial(self.open_action, action="wish_display"),
                                   style=discord.ButtonStyle.secondary if has_matches else discord.ButtonStyle.primary))
        else:
          draft = await db_get_active_requestor_trade(self.user_id)
          incoming = await db_get_active_requestee_trades(self.user_id)
          for row in TRADE_ROWS:
            controls = []
            for key, label in row:
              if key == "incoming" and not incoming or key == "send" and not draft:
                continue
              if key == "propose" and (not draft or draft["status"] != "pending"):
                continue
              controls.append(button(label, partial(self.open_trade, action=key), disabled=key == "start" and bool(draft),
                                     style=discord.ButtonStyle.primary if key == "start" else discord.ButtonStyle.secondary))
            if controls:
              self.card.add_row(*controls)
    elif r.section == "wishlist":
      key = r.action.removeprefix("wish_")
      if key.endswith("_set") and not r.category:
        self.field("category", "Choose a Set Category", CATEGORIES)
      elif (key.endswith("_set") and not r.selection) or (key in ("add","remove","lock","unlock") and not r.badge):
        await self.render_picker()
      else:
        if key in ("display","matches","dismissals","opt_out"):
          self.tier_picker(available_tiers)
        if r.badge_name:
          self.card.add_notices(badge_metadata(r.badge_name))
        if r.selection:
          self.card.add_text(f"**Set:** {discord.utils.escape_markdown(r.selection)}")
        if key == "clear":
          self.card.add_text("This removes every badge from your wishlist.")
        if key == "opt_out":
          self.card.add_row(button("Opt Out", partial(self.finish_wish, setting="yes")), button("Opt In", partial(self.finish_wish, setting="no")))
        else:
          self.card.add_row(button(ACTION_NAMES[r.action], self.finish_wish, style=discord.ButtonStyle.danger if key=="clear" else discord.ButtonStyle.primary))
    elif r.section == "tagging" and r.action != "tagged":
      await self.render_tag_action()
    else:
      if r.action == "tagged":
        self.tier_picker()
      if r.action == "collection":
        self.field("filter", "Filter Badges", FILTERS, default_label="All Badges")
        self.field("sortby", "Sort Badges", SORTS, default_label="Badge Name")
      if r.prestige == 0 and r.action in ("collection", "unowned", "sets", "completion"):
        self.field("color", "Standard Page Color", COLORS, default_label="Saved Page Color")
      if r.action in ("sets", "completion") and not r.category:
        self.field("category", "Choose a Set Category", CATEGORIES)
      elif r.action == "tagged" and not r.selection:
        await self.render_tag_picker()
      elif (r.action == "sets" and not r.selection) or (r.action in ("lookup", "spotlight") and not r.badge):
        await self.render_picker()
      else:
        self.render_ready(destination)
    if r.section != "hub":
      self.card.add_disabled_help()
      self.card.add_hub_links(self, self.user_id, prestige=r.prestige)
      self.card.add_row(button("⬅️ Back", self.back), button("Close", self.close))
    return self

  async def render_tag_picker(self):
    tags = await db_get_user_badge_tags(self.user_id)
    if not tags:
      self.card.add_text("Create a tag to get started.")
      self.card.add_row(button("Create Tag", partial(self.open_action, action="create")))
      return
    self.choices = [(tag["tag_name"], tag["tag_name"]) for tag in tags[:25]]
    self.select("Choose One of Your Tags", [discord.SelectOption(label=name, value=str(i))
                for i, (name, _) in enumerate(self.choices)], self.pick)

  async def render_tag_action(self):
    r = self.request
    if r.action == "tag" and not r.badge:
      await self.render_picker()
      return
    if r.action in ("rename", "delete") and not r.selection:
      await self.render_tag_picker()
      return
    if r.badge_name:
      self.card.add_notices(badge_metadata(r.badge_name))
    if r.selection:
      self.card.add_text(f"**Tag:** {discord.utils.escape_markdown(r.selection)}")
    if r.action in ("create", "rename"):
      self.card.add_row(button("Enter Tag Name", self.tag_modal, style=discord.ButtonStyle.primary))
    elif r.action == "delete":
      self.card.add_text("Deleting this tag also removes it from your badges.")
      self.card.add_row(button("Delete This Tag", self.finish_tag, style=discord.ButtonStyle.danger))
    else:
      if r.action == "carousel":
        saved = await db_get_last_carousel_badge_info(self.user_id)
        self.card.add_text("`Open Carousel` picks up where you left off, or starts with the first badge.")
        self.card.add_row(button("Restart" if saved else "Resume", partial(self.finish_tag, start="beginning" if saved else "resume"), disabled=not saved),
                          button("Open Carousel", self.finish_tag, style=discord.ButtonStyle.primary))
        return
      self.card.add_text("Auto-lock also adds tagged badges to your wishlist.")
      self.card.add_row(button(f"Auto-Lock: {'On' if r.auto_lock else 'Off'}",
                               partial(self.go, request=replace(r, auto_lock=not r.auto_lock))))
      label = "Choose Tags" if r.action == "tag" else "Open Carousel"
      self.card.add_row(button(label, self.finish_tag, style=discord.ButtonStyle.primary))

  async def tag_modal(self, interaction):
    try:
      await interaction.response.send_modal(TagNameModal(self))
    finally:
      self.busy = False

  async def finish_tag(self, interaction, *, name="", start="resume"):
    await interaction.response.defer()
    r = self.request
    tags = self.cog.bot.get_cog("BadgeTags")
    if r.action == "create":
      await tags.create_tag(interaction, name)
    elif r.action == "rename":
      await tags.rename_tag(interaction, r.selection, name)
    elif r.action == "delete":
      await tags.delete_tag(interaction, r.selection)
    elif r.action == "tag":
      await tags.tag_badge(interaction, r.badge, r.auto_lock, r.prestige)
    else:
      await tags.open_carousel(interaction, start, r.auto_lock)
    self.stop()
    await interaction.delete_original_response()

  async def open_section(self, interaction, *, section):
    await self.go(interaction, request=BadgeRequest(section=section, prestige=self.request.prestige),
                  query="", page=0)

  async def finish_wish(self, interaction, *, setting=None):
    await interaction.response.defer(ephemeral=True, invisible=False)
    r = self.request
    key = r.action[5:]
    ctx = await self.cog.bot.get_application_context(interaction)
    if key in ("display", "matches", "dismissals", "opt_out"):
      command = f"wishlist {key}"
      settings = config["commands"][command]
      if not settings.get("enabled", True) or not await perform_channel_check(interaction, settings, command):
        channels = ", ".join(f"<#{cid}>" for name in settings.get("channels", []) if (cid := get_channel_id(name)))
        message = f"Open the Badge Hub in one of these channels: {channels}." if channels else "This wishlist action is unavailable here."
        await interaction.followup.send(embed=discord.Embed(description=message), ephemeral=True)
        self.busy = False
        return
    args = (r.category, r.selection) if key.endswith("_set") else (r.badge,)
    if key in ("display", "matches", "dismissals", "opt_out"):
      args = (str(r.prestige), setting) if key == "opt_out" else (str(r.prestige),)
    elif key == "clear":
      args = ("yes",)
    await getattr(self.cog.bot.get_cog("Wishlist"), "run_" + key)(ctx, *args)
    await self.private_message.delete()
    self.stop()

  async def open_trade(self, interaction, *, action):
    await self.cog.bot.get_cog("Trade").launch_from_hub(interaction, action)
    self.stop()

  def render_ready(self, destination):
    r = self.request
    details = []
    if r.category and r.selection:
      details.append(f"**Set:** {discord.utils.escape_markdown(r.selection)}")
    if r.action == "tagged":
      details.append(f"**Tag:** {discord.utils.escape_markdown(r.selection)}")
    if r.badge_name and r.action not in ("lookup", "spotlight"):
      self.card.add_notices(badge_metadata(r.badge_name))
    if r.action == "collection":
      details.extend((f"**Filter:** {label_for(r.filter) if r.filter else 'All Badges'}",
                      f"**Sort By:** {label_for(r.sortby) if r.sortby else 'Badge Name'}"))
    if r.color:
      details.append(f"**Page Color:** {r.color.title()}")
    if details:
      self.card.add_text("\n".join(details))
    if r.action == "spotlight":
      self.card.add_row(button(f"Full Metadata: {'On' if r.full_metadata else 'Off'}",
                               partial(self.go, request=replace(r, full_metadata=not r.full_metadata))))
    self.card.add_row(
      button("View Privately", partial(self.launch, public=False), style=discord.ButtonStyle.primary),
      button("Post to Channel", partial(self.launch, public=True), disabled=destination is None),
    )

  async def render_picker(self):
    r = self.request
    if r.action == "sets" or r.action.endswith("_set"):
      choices = [(name, name) for name in await set_selections(r.category)]
      noun = "set"
    elif r.action.startswith("wish_"):
      from cogs import wishlists
      source = getattr(wishlists, r.action[5:] + "_choices")
      choices = [(c.name, c.value) for c in await source(self.user_id, "")]
      noun = "badge"
    elif r.action in ("lookup", "tag"):
      choices = [(row["badge_name"], str(row["id"]) if r.action == "tag" else row["badge_name"]) for row in await db_get_all_badge_info()]
      noun = "badge"
    else:
      rows = await db_get_user_badge_instances(self.user_id, prestige=r.prestige)
      choices = [(row["badge_name"], str(row["badge_instance_id"])) for row in rows]
      noun = "badge"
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
        discord.SelectOption(label=name[:100], value=str(index))
        for index, (name, _) in enumerate(self.choices)
      ], self.pick)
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

  async def go(self, interaction, *, request=None, query=None, page=None):
    await interaction.response.defer()
    r = self.request if request is None else request
    tiers = await unlocked_prestige_tiers(self.user_id)
    notice = ""
    destination = None
    if r.prestige not in tiers:
      query, page = "", 0
      r = BadgeRequest(section=r.section, prestige=tiers[-1])
      notice = "Your available tiers have changed."
    if r.action in ("tagged", "collection", "unowned", "sets", "completion", "lookup", "spotlight"):
      command = "badges collection" if r.action == "tagged" else f"badges {r.action}"
      if not await destination_for(interaction, command, posting=False):
        notice = "You need access to a channel where this badge action is available."
        r = BadgeRequest(section=r.section, prestige=r.prestige)
      else:
        destination = await destination_for(interaction, command, posting=True)
    r = replace(r, destination_id=destination.id if destination else None)
    view = BadgeHubView(self.cog, self.user_id, tiers, r,
                        query=self.query if query is None else query,
                        page=self.page if page is None else page)
    await view.render(notice, destination=destination, interaction=interaction)
    view.private_message = await interaction.edit_original_response(view=view, attachments=[], files=view.files)
    self.stop()

  async def change_tier(self, interaction):
    value = interaction.data["values"][0]
    tier = next((t for t in self.tiers if str(t) == value), self.request.prestige)
    await self.go(interaction, request=replace(self.request, prestige=tier))

  async def open_action(self, interaction, *, action):
    await self.go(interaction, request=BadgeRequest(section=self.request.section, action=action, prestige=self.request.prestige),
                  query="", page=0)

  async def set_field(self, interaction, *, key):
    value = interaction.data["values"][0]
    await self.go(interaction, request=replace(self.request, **{key: None if value == "default" else value}),
                  query="", page=0)

  async def pick(self, interaction):
    value = interaction.data["values"][0]
    if not value.isdecimal() or int(value) >= len(self.choices):
      await self.go(interaction)
      return
    name, selected = self.choices[int(value)]
    if self.request.action.endswith("_set") or self.request.action in ("sets", "rename", "delete", "tagged"):
      request = replace(self.request, selection=selected)
    else:
      request = replace(self.request, badge=selected, badge_name=name)
    await self.go(interaction, request=request)

  async def back(self, interaction):
    r = self.request
    if r.badge or r.selection:
      await self.go(interaction, request=replace(r, badge="", badge_name="", selection=""))
    elif r.category:
      await self.go(interaction, request=replace(r, category=""), page=0, query="")
    else:
      await self.open_section(interaction, section=r.section if r.action else "hub")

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
  def __init__(self, interaction, section, embed, *, file=None, prestige=None):
    super().__init__(timeout=600)
    self.user_id = interaction.user.id
    self.section = section
    self.prestige = prestige
    self.busy = False
    self.card = report_card(embed, [file.filename] if file else [])
    self.content_length = len(self.card.items)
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


async def send_badge_confirmation(interaction, section, embed, *, file=None, prestige=None):
  view = BadgeConfirmationView(interaction, section, embed, file=file, prestige=prestige)
  files = [file] if file else []
  if interaction.response.is_done():
    view.private_message = await interaction.followup.send(view=view, files=files, ephemeral=True, wait=True)
  else:
    await interaction.response.send_message(view=view, files=files, ephemeral=True)
    view.private_message = await interaction.original_response()


class BadgeResultView(PrivateControls, discord.ui.DesignerView):
  def __init__(self, cog, user_id, request, pages=(), *, embed=None, destination=None):
    super().__init__(timeout=600)
    self.cog = cog
    self.user_id = user_id
    self.request = request
    self.pages = pages
    self.embed = embed
    self.page = 0
    self.busy = False
    self.destination = destination
    self.rebuild()

  def rebuild(self):
    self.clear_items()
    card = report_card(self.embed, [name for name, _ in self.current_batch()])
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

  async def turn(self, interaction, *, offset):
    await interaction.response.defer()
    self.page = (self.page + offset) % self.page_count
    self.rebuild()
    self.private_message = await interaction.edit_original_response(view=self, attachments=[], files=self.current_files())
    self.busy = False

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
