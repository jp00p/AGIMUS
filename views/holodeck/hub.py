"""Private Holodeck navigation, collection and Program controls."""
import asyncio
import random
from contextlib import suppress
from dataclasses import dataclass, field, replace
from functools import partial
from uuid import uuid4
from weakref import ref

import aiohttp
import discord
from async_timeout import timeout

from views.shared.loading import RECOVERY_SECONDS, check_navigation, loading, navigation_stage, send_snapshot

from views.shared.announcements import announcement_channel
from common.channel_utils import get_channel_id
from common.config_utils import config
from common.logs import logger
from queries import holodeck as db, pattern_buffers
from queries.trade_transactions import TradeConflict
from rendering.holodeck import cards as art
from services.holodeck.search import character_label, matches, relevance
from services.holodeck.portraits import default_portrait
from services.holodeck.catalog import LINEUP_LIMIT, lineup_id, lineup_kind, lineup_title
from services.holodeck.catalog import (
  CAPTAIN, CARDS, FAMILIES, PROGRAMS, RARITIES, TEAMS, TITLES, family, memberships, name, program_price, rarity_label
)
from views.crystals.components import PrivateView, button, PRIMARY
from views.shared.components import BadgeContainer
from views.shared import notification_dms as dms
from views.shared.navigation import hub_links
from . import public as pub
from .gallery import Gallery, GRID_SIZE, MISSING_LEGEND, missing_counts
from .diagnostics import CONTROL_PREFIX, Trace
from . import missions, trading, wishlist

MODES = {"catalog": "Full Catalog", "prime": "Prime Holos", "owned": "Owned Variants", "missing": "Missing Variants",
         "spares": "Duplicates", "recent": "Recent Acquisitions", "archive": "Lifetime Archive"}
CHARACTER_MODES = {
  "catalog": "All Characters", "owned": "Owned Characters", "missing": "Missing Characters",
  "partial": "Incomplete Sets", "complete": "Complete Sets",
}
SEARCH_FIELDS = {
  "all": "All Fields", "name": "Name", "traits": "Affiliation or Trait",
}
SERIES_NAMES = {
  "DS9": "Deep Space Nine", "DSC": "Discovery", "ENT": "Enterprise",
  "LDX": "Lower Decks", "TLO": "Timeline Originals", "PIC": "Picard",
  "S31": "Section 31", "SFA": "Starfleet Academy", "SNW": "Strange New Worlds",
  "TAS": "The Animated Series", "TNG": "The Next Generation", "TOS": "The Original Series",
  "VOY": "Voyager", "VST": "Very Short Treks",
}
TRADE_FLAGS = {"locked": "🔒 Locked", "spares": "🔑 Duplicates Only", "open": "🔓 Any Copy"}
ROSTER_CHARACTERS = {
  "owned": "Owned Characters", "partial": "Incomplete Sets", "complete": "Complete Sets", "spares": "Duplicates",
}
AVAILABILITY_FILTERS = {
  "unlocked": ("open", "spares"), "any_copy": ("open",), "duplicates_only": ("spares",), "locked": ("locked",),
}
ROSTER_VARIANTS = {
  "owned": "Owned Variants", "favorites": "Favorites", "recent": "Recent Acquisitions", "spares": "Duplicates",
}
AVAILABILITY_LABELS = {
  "all": "All Availability", "unlocked": "🔀 Unlocked", "any_copy": TRADE_FLAGS["open"],
  "duplicates_only": TRADE_FLAGS["spares"], "locked": TRADE_FLAGS["locked"],
}
AVAILABILITY_DESCRIPTIONS = {
  "all": "Show every trade setting, including Locked.",
  "unlocked": "Any Copy OR Duplicates Only",
  "any_copy": "Crewmates can request your last copy.",
  "duplicates_only": "Crewmates can only request extra copies.",
  "locked": "You can’t offer these Holos, and crewmates can’t request them.",
}
DECK = "holodeck-4"
BAZAAR = "bahrats-bazaar"
PROGRAM_GIFS = (
  "https://i.imgur.com/REAq5Kw.gif",
)
PROGRAM_DISPLAY_SECONDS = 2.0
ENHANCEMENT_GIFS = ("https://i.imgur.com/YSwvM4T.gif", "https://i.imgur.com/gRBMTV1.gif")
ENHANCEMENT_DISPLAY_SECONDS = 2.0
RENDER_TIMEOUT_SECONDS = 30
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
  concise: bool | None = None
  sort_by: str = "alpha_asc"
  by_character: bool = False
  wish_browse: bool = False
  owned_only: bool = False
  availability: str = "all"
  search_by: str = "all"
  series: tuple[str, ...] = ()
  rarity: tuple[str, ...] = ()
  program: str = "all"
  program_pool: str = ""
  qty: int = 1
  qty_selected: bool = False
  key: str = ""
  group: str = ""
  team: str = ""
  selected_bridge: str = "bridge"
  selected_club: str = "club"
  preview_layout: bool = False
  slot: str = ""
  draft: "trading.Draft | None" = None
  deployment: "missions.Team | None" = None
  side: str = ""
  receipt_title: str = ""
  receipt_text: str = ""
  # A new child has independent menu history. Rebuilds and Back keep this screen's choices.
  picks: dict = field(default_factory=dict, compare=False, repr=False)

  # A search can be sorted independently without replacing the unfiltered order.
  search_sort: str = ""

  @property
  def order(self):
    return self.search_sort or ("relevance" if self.query else self.sort_by)

  @property
  def filtered(self):
    return bool(self.query or self.series or self.rarity)

  @property
  def share_availability(self):
    return (self.kind == "grid" and self.owned_only and not self.by_character
            and not (self.group or self.side or self.slot or self.wish_browse or self.program_pool))

  def accepts(self, key):
    card = CARDS[key]
    return ((not self.series or card["series"] in self.series)
            and (not self.rarity or card["rarity"] in self.rarity)
            and (not self.query or matches(key, self.query, self.search_by)))

  def filters(self):
    return dict(query=self.query, search_by=self.search_by, series=self.series, rarity=self.rarity)

  def summary(self, artwork=False):
    parts = []
    if self.query:
      field = SEARCH_FIELDS.get(self.search_by, self.search_by.title())
      if artwork:
        value = self.query if len(self.query) <= 27 else self.query[:26] + "…"
        parts.append(f"{field}: {value}")
      else:
        parts.append(f"*{field}*: {discord.utils.escape_markdown(self.query)}")
    parts.extend(", ".join(values) for values in (self.series, self.rarity) if values)
    return " • ".join(parts)

  def search_scope(self):
    if self.side and self.draft.from_matches:
      if self.draft.wishlist_only(self.side):
        return "their Wishlist" if self.side == "offer" else "your Wishlist"
      return "all eligible Holos"
    if self.kind == "enhancements":
      return "the current Enhancement category"
    if self.wish_browse:
      return "Add Holos"
    if self.program_pool:
      return PROGRAMS[self.program_pool][0]
    return "the current Roster category" if self.owned_only else "the current Database category"

  def sort(self, order):
    if self.filtered:
      return replace(self, search_sort=order, page=0)
    return replace(self, sort_by=order, page=0)

  def score(self, key):
    return relevance(key, self.query, self.search_by)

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
    if kind == "wishlist":
      fields.setdefault("by_character", True)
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


def programs(current):
  return [option(k, title, f"{buffers(program_price(k))} per Holo • {desc}", k == current)
          for k, (title, _, desc) in PROGRAMS.items()]


def owned_variants(roster, key):
  return sum(bool(roster.count(k)) for k in FAMILIES[family(key)])


def character_summary(roster, key):
  group = family(key)
  prime = roster.prime.get(group)
  collected = f"{owned_variants(roster, key)}/{len(FAMILIES[group])} Collected"
  summary = f"**Character:** {character_label(key)} • **Variants:** {collected}"
  if prime:
    summary += f" • **Prime:** {name(prime)}"
  return summary


def representatives(roster, keys):
  """Filter by matching variants first, then choose a stable portrait for each character."""
  return [roster.prime.get(group) or default_portrait(group)
          for group in dict.fromkeys(map(family, keys))]


def caption(r, k):
  status = "Prime" if r.prime.get(family(k)) == k else "Owned" if r.count(k) else "Missing"
  return f'{rarity_label(CARDS[k]["rarity"])} • {status}' + (f" ×{r.count(k)}" if r.count(k)>1 else "")


SNAPSHOT_DELAY = 0.65


class Hub(PrivateView):
  def __init__(self, interaction, screen, notice=""):
    super().__init__(interaction.user.id, timeout=300)
    self.i = interaction
    self.navigation_revision = 0
    self.s = screen
    self.panel = BadgeContainer(color=pub.GOLD)
    self.add_item(self.panel)
    self.notice = notice
    self.keys = []
    self.shared_keys = ()
    self.character_count = 0
    self.match_count = 0
    self.shared_copies = 0
    self.post_title = None
    self.pending_legend = None
    self.action_pending = False
    self.running_program = False
    self.rendering_preview = False

  def legend(self, *entries, anchor=None):
    """Anchor one page-specific legend to its explanatory text."""
    if entries:
      self.pending_legend = (anchor or self.panel.items[-1], "-# Legend: " + " ".join(entries))

  def finish_layout(self):
    panel = self.panel

    def size(component):
      children = component.get("components", ())
      return 1 + sum(size(child) for child in children) + int(bool(component.get("accessory")))

    # Include navigation, nested controls and section accessories in Discord's limit.
    remaining = 40 - size(panel.to_component_dict())
    # Keep controls and separators intact by combining adjacent text when needed.
    for left, right in reversed(list(zip(panel.items, panel.items[1:]))):
      if remaining >= 0:
        break
      if isinstance(left, discord.ui.TextDisplay) and isinstance(right, discord.ui.TextDisplay):
        if self.pending_legend and self.pending_legend[0] is right:
          self.pending_legend = (left, self.pending_legend[1])
        left.content += "\n" + right.content
        panel.remove_item(right)
        remaining += 1
    if remaining < 0 and not (self.s.kind == "grid" and self.s.group and not (self.s.side or self.s.slot)):
      # Preserve all controls and the footer. Trim only decorative dividers above it.
      dividers = [item for item in panel.items[:-4] if isinstance(item, discord.ui.Separator)]
      for divider in reversed(dividers[remaining:]):
        panel.remove_item(divider)
    if not self.pending_legend:
      return
    anchor, text = self.pending_legend
    if remaining < 2:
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
    navigation_stage("roster read")
    self.r = await db.read(self.actor)
    navigation_stage("layout")
    if self.s.kind in missions.SCREENS:
      await missions.SCREENS[self.s.kind](self)
    elif self.s.kind in wishlist.SCREENS:
      await wishlist.SCREENS[self.s.kind](self)
    elif self.s.kind in trading.SCREENS:
      await trading.SCREENS[self.s.kind](self)
    else:
      await getattr(self, self.s.kind)()
    if self.notice and self.s.kind != "detail":
      self.panel.add_notices(self.notice)
    nav = []
    if self.s.back and self.s.kind != "mission_review":
      nav.append(self.go("Back", self.s.back))
    nav.append(button("Close", self.close))
    if self.s.back and self.s.back.back is not None:
      nav.append(self.go("Back to Main", Screen(), PRIMARY))
    if self.s.kind == "hub":
      self.panel.add_row(self.go("Notification Settings", self.s.child("notifications")))
      links = list(hub_links(self, self.actor, holodeck=True, home=True))
      if links:
        self.panel.add_row(*links)
    if self.post_title:
      self.panel.add_row(self.share(self.post_title))
    self.panel.add_toggle_row(*nav)
    self.finish_layout()
    for item in self.walk_children():
      cid = getattr(item, "custom_id", None)
      if cid and len(cid) == 32 and all(c in "0123456789abcdef" for c in cid):
        item.custom_id = CONTROL_PREFIX + cid
    return self

  async def interaction_check(self, interaction):
    if self.busy or self.is_finished():
      logger.warning("HoloNav ignored click=%s screen=%s busy=%s retired=%s",
                     getattr(interaction, "id", "-"), self.s.kind, self.busy, self.is_finished())
    accepted = await super().interaction_check(interaction)
    if accepted:
      self.navigation_revision += 1
    return accepted

  async def swap(self, interaction, view):
    trace = getattr(self, "_holo_trace", None)
    if trace and isinstance(view, Hub):
      trace.mark(f"ready screen={view.s.kind}")
    if isinstance(view, Hub) and trace and not interaction.response.is_done():
      # Large uploads need an acknowledgement before transmitting the files.
      if sum(f.fp.getbuffer().nbytes for f in view.files) > 512 * 1024:
        await send_snapshot(self, interaction, self.loading_snapshot())
    if isinstance(view, Hub) and trace and not interaction.response.is_done():
      check_navigation(self)
      view.editor = interaction.edit_original_response
      await interaction.response.edit_message(view=view, attachments=[], files=view.files,
                                              allowed_mentions=discord.AllowedMentions.none())
      self.stop()
    else:
      await super().swap(interaction, view)
    if trace and isinstance(view, Hub):
      trace.mark("edit accepted")
      trace.verify_later(view, interaction)
    # The next interaction references this stopped view. Keep history in Screen.back
    # without retaining the previous interaction, editor, and rendered attachments.
    self.i = self.editor = self.message = None
    self.files.clear()
    self.r = None
    self.keys = self.shared_keys = ()
    self.clear_items()
    self.panel = self.pending_legend = None

  async def on_timeout(self):
    if self.busy or not self.editor:
      return
    # Keep the last screen visible and replace its navigation with a persistent launcher.
    self.disable_all_items()
    panel = self.panel
    if isinstance(panel.items[-1], discord.ui.ActionRow):
      panel.remove_item(panel.items[-1])
    reopen = pub.OpenHolodeck()
    reopen.label = "Session Expired • Open Holodeck"
    discord.ui.Container.add_item(panel, discord.ui.ActionRow(reopen))
    with suppress(discord.NotFound):
      await self.editor(view=pub.public(panel), allowed_mentions=discord.AllowedMentions.none())

  async def on_error(self, error, item, interaction):
    if isinstance(error, discord.NotFound) and error.code == 10062:
      logger.warning(
        "Expired Holodeck interaction on %s after %.2fs", self.s.kind,
        (discord.utils.utcnow() - interaction.created_at).total_seconds())
      self.busy = False
      return
    if self.running_program or self.rendering_preview:
      self.stop()
    else:
      self.busy = False
    logger.error("Holodeck screen %s, control %s failed", self.s.kind,
                                      getattr(item, "label", None) or getattr(item, "placeholder", None),
                                      exc_info=(type(error), error, error.__traceback__))
    await discord.ui.DesignerView.on_error(self, error, item, interaction)
    if not (self.running_program or self.rendering_preview):
      if self.is_finished() or (isinstance(error, discord.NotFound) and error.code == 10015):
        return
    try:
      await self.report_failure(interaction)
    except discord.NotFound as failure:
      if failure.code not in (10015, 10062):
        raise
      Trace(self, interaction, "recovery").report("failure notice expired", failure)

  async def report_failure(self, interaction):
    if self.rendering_preview or self.running_program:
      if self.rendering_preview:
        card = pub.notice_card("Preview Interrupted", "Reopen Enhancements to try the preview again.")
      else:
        card = pub.notice_card("Program Interrupted",
                               "Check Recent Acquisitions and your Pattern Buffer balance before running another Program.")
      await self.show_recovery(interaction, card)
      return
    send = interaction.followup.send if interaction.response.is_done() else interaction.response.send_message
    if self.s.kind in missions.SCREENS:
      title, detail = "Away Missions", "Check your team and saved reports before retrying."
    elif self.s.kind in wishlist.SCREENS or self.s.kind == "detail":
      title, detail = "Holo Details Unavailable", "Check your Roster or Wishlist to see whether your changes were saved."
    else:
      title, detail = "Holodeck Interrupted", "Reopen the Holodeck to review your latest collection."
    buttons = [pub.Inspect(self.s.key)] if self.s.key in CARDS else []
    await send(view=pub.notice_card(title, detail, *buttons), ephemeral=True)

  def loading_snapshot(self):
    """Keep late message updates and temporary controls out of the live view."""
    snapshot = discord.ui.DesignerView.from_dict(self.to_components(), timeout=None)
    snapshot.disable_all_items()
    for control in snapshot.walk_children():
      if getattr(control, "custom_id", None):
        control.custom_id = uuid4().hex
    panel, = snapshot.children
    snapshot.remove_item(panel)
    return pub.public(panel)

  async def recover_navigation(self, interaction, acknowledged):
    """Restore a read-only page or replace an uncertain action with a safe launcher."""
    editor = interaction.edit_original_response if acknowledged else self.editor
    if editor is not None and not self.action_pending:
      try:
        async with timeout(RECOVERY_SECONDS):
          # A lost final response can leave the new files on the old controls.
          payload = {}
          if self._navigation_stage == "Discord edit":
            payload = dict(attachments=[], files=[pub.file(f.fp.getvalue(), f.filename) for f in self.files])
          await editor(view=self, allowed_mentions=discord.AllowedMentions.none(), **payload)
        if getattr(self, "_holo_trace", None):
          self._holo_trace.mark("previous screen restored")
          if acknowledged:
            self._holo_trace.verify_later(self, interaction)
        return
      except (asyncio.TimeoutError, discord.HTTPException, aiohttp.ClientError, OSError) as error:
        if getattr(self, "_holo_trace", None):
          self._holo_trace.capture("Could not restore Holodeck screen", error)
        else:
          logger.exception("Could not restore Holodeck screen %s", self.s.kind)

    self.stop()
    card = pub.notice_card("Holodeck Interrupted", "Reopen the Holodeck and check your latest changes before trying again.")
    await self.show_recovery(interaction, card)

  async def show_recovery(self, interaction, card):
    """Try the current token, the previous screen's token, then a private follow-up."""
    acknowledged = interaction.response.is_done()
    editor = interaction.edit_original_response if acknowledged else self.editor
    for edit in dict.fromkeys((editor, self.editor)):
      if not edit:
        continue
      try:
        async with timeout(RECOVERY_SECONDS):
          await edit(view=card, attachments=[], allowed_mentions=discord.AllowedMentions.none())
        if getattr(self, "_holo_trace", None):
          self._holo_trace.mark("recovery launcher displayed")
        return
      except (asyncio.TimeoutError, discord.HTTPException, aiohttp.ClientError, OSError) as error:
        if getattr(self, "_holo_trace", None):
          self._holo_trace.capture("Holodeck recovery edit failed", error)
        else:
          logger.exception("Holodeck recovery edit failed on %s", self.s.kind)
    send = interaction.followup.send if acknowledged else interaction.response.send_message
    async with timeout(RECOVERY_SECONDS):
      await send(view=card, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    if getattr(self, "_holo_trace", None):
      self._holo_trace.mark("private recovery follow-up sent")

  async def run_action(self, interaction, action):
    """Allow a slow write to finish once while providing a way out of the busy screen."""
    finished = asyncio.Event()

    async def watch():
      try:
        await asyncio.wait_for(finished.wait(), RENDER_TIMEOUT_SECONDS)
      except asyncio.TimeoutError:
        logger.debug("Slow Holodeck action on %s", self.s.kind)
        card = pub.notice_card("Still Processing", "This action is still running. Check your collection before trying again.")
        try:
          await self.show_recovery(interaction, card)
        except (asyncio.TimeoutError, discord.HTTPException, aiohttp.ClientError, OSError) as error:
          # A failed progress notice must not discard a completed action's result.
          if getattr(self, "_holo_trace", None):
            self._holo_trace.capture("Could not display slow Holodeck action", error)
          else:
            logger.exception("Could not display slow Holodeck action on %s", self.s.kind)

    monitor = asyncio.create_task(watch())
    try:
      return await action(interaction)
    finally:
      # The destination edit must always be last, even at the timeout boundary.
      finished.set()
      await monitor

  async def change(self, i, target):
    trace = Trace(self, i, getattr(target, "kind", "action"))
    self._holo_trace = trace
    alarm = asyncio.get_running_loop().call_later(8, trace.pending)
    try:
      await self._change(i, target)
      if trace.errors:
        trace.report("callback returned after handled error")
      else:
        trace.mark("callback returned")
    except (Exception, asyncio.CancelledError) as error:
      trace.report("callback failed", error)
      raise
    finally:
      alarm.cancel()
      self._holo_trace = None

  async def build_page(self, interaction, target):
    """Keep fast reads to one edit and join any loading edit before swapping."""
    built = asyncio.Event()

    async def show_if_slow():
      try:
        await asyncio.wait_for(built.wait(), SNAPSHOT_DELAY)
      except asyncio.TimeoutError:
        if not built.is_set():
          async with timeout(RECOVERY_SECONDS):
            await send_snapshot(self, interaction, self.loading_snapshot())
          navigation_stage("building destination")

    monitor = asyncio.create_task(show_if_slow())
    try:
      return await Hub(interaction, target).build()
    finally:
      built.set()
      await monitor

  async def _change(self, i, target):
    try:
      if self.s.kind == "arch" and callable(target):
        # Running a Program has its own progress display.
        target, notice = await self.run_action(i, target)
        async with timeout(RENDER_TIMEOUT_SECONDS):
          await self.swap(i, await Hub(i, target, notice).build())
        return

      delay = not callable(target) and SNAPSHOT_DELAY > 0
      async with loading(self, i, getattr(target, "kind", "action"), timed=not callable(target),
                         snapshot=None if delay else self.loading_snapshot(),
                         recover=self.recover_navigation, delay_snapshot=delay):
        if callable(target):
          self.action_pending = True
          navigation_stage("action")
          try:
            target, notice = await self.run_action(i, target)
          except TradeConflict:
            self.action_pending = False
            raise
          # Bound only the render after the action. Never cancel or repeat the write.
          async with timeout(RENDER_TIMEOUT_SECONDS):
            await self.swap(i, await Hub(i, target, notice).build())
        else:
          page = await self.build_page(i, target) if delay else await Hub(i, target).build()
          await self.swap(i, page)
    except TradeConflict as error:
      self.busy = False
      if self.s.kind == "detail" and not self.is_finished():
        await self.swap(i, await Hub(i, self.s, str(error)).build())
      else:
        send = i.followup.send if i.response.is_done() else i.response.send_message
        await send(view=pub.notice_card("Action Unavailable", str(error)), ephemeral=True)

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
      await self.show_form(i, title, [discord.ui.Label(label, field)],
                           lambda: target((field.value or "").strip()))
    return button(title, open_modal)

  async def show_form(self, interaction, title, inputs, target):
    owner = ref(self)
    modal = discord.ui.DesignerModal(*inputs, title=title, timeout=300)

    async def submit(event):
      view = owner()
      if view is None or view.is_finished():
        await event.response.send_message(view=pub.notice_card("Screen Expired", "Reopen the Holodeck to continue."), ephemeral=True)
        return
      if await view.interaction_check(event):
        try:
          await view.change(event, target())
        finally:
          if not view.is_finished():
            view.busy = False

    modal.callback = submit
    await interaction.response.send_modal(modal)
    self.busy = False

  def update(self, screen, action, **params):
    async def apply(i):
      await db.edit(self.actor, action, **params)
      return screen, ""
    return apply

  def query_header(self, summary):
    if not summary:
      return ""
    parts = [summary]
    for count, label in ((self.character_count, "Character"), (self.match_count, "Variant")):
      if count:
        parts.append(f"{count:,} {label}{'s' if count != 1 else ''}")
    return "  /  ".join(parts)

  async def picture(self, description, draw, *args, keys=(), levels=None):
    navigation_stage("image render")
    if draw == art.no_results and self.s.filtered:
      args = (self.s.summary(True),)
    if draw in (art.single,art.roster):
      levels = self.r.enhancements if levels is None else levels
      summary = self.s.summary(True) if draw == art.roster else ""
      if draw == art.roster and self.s.side and self.s.draft.wishlist_only(self.s.side):
        member = self.i.guild.get_member(int(self.s.draft.partner)) if self.i.guild else None
        owner = " ".join(member.display_name.split()) if member else "Their"
        scope = "Your Wishlist" if self.s.side == "request" else (
          f"{owner}’s Wishlist" if member else "Their Wishlist")
        summary = "  /  ".join(filter(None, (scope, summary)))
      summary = self.query_header(summary)
      image = await art.enhanced(draw, args, levels, summary=summary)
    else:
      image = await art.render(draw, *args)
    filename = "holodeck.webp" if image.startswith(b"RIFF") else "holodeck.png"
    self.keys = list(dict.fromkeys(k for k in keys if k))
    self.files.append(pub.file(image,filename))
    pub.gallery(self.panel, description,filename)
    if draw in (art.banner, art.cast):
      self.panel.add_separator()

  @property
  def current_art(self):
    return self.files[-1].fp.getvalue()

  async def section_header(self, title, subtitle="", *, page_title=False):
    """Keep decorative banners separate from the artwork used by Post to Channel."""
    filename = f"{title.lower().replace(' ', '-')}-banner.png"
    navigation_stage("banner render")
    self.files.append(pub.file(await art.render(art.banner, title), filename))
    navigation_stage("layout")
    pub.gallery(self.panel, title, filename)
    self.panel.add_separator()
    if subtitle:
      self.panel.add_text(("# " if page_title else "## ") + subtitle)

  def pages(self, size, *controls, per_page=20):
    total = max(1, (size + per_page - 1) // per_page)
    if total == 1:
      if controls:
        self.panel.add_row(*controls)
      return
    page = min(self.s.page, total - 1)
    paging = (self.go("Previous", replace(self.s, page=page-1), disabled=page == 0),
              self.go("Next", replace(self.s, page=page+1), disabled=page+1 == total))
    self.panel.add_row(*paging, *controls)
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
        if lineup_kind(team) == "club":
          db.require(any(lineup), "Add a Holo to your Dustbuster Club before posting.")
          image = await art.render(art.cast, team, lineup, i.user.display_name, custom)
        else:
          db.require(any(lineup), "Assign at least one crew member before posting your Bridge Crew.")
          if self.s.preview_layout:
            db.require(lineup == self.r.lineup(team) and custom == self.r.titles.get(team, "").strip(),
                       "Your Bridge Crew changed. Go back and open View Layout again before posting.")
            image = self.current_art
          else:
            image = await art.render(art.poster, lineup, i.user.display_name, custom, team)
        return await self.publish(i, "", title, image, [key for key in lineup if key], custom=custom)
      if self.s.kind in ("wishlist", "wish_find"):
        channel = destination(i)
        db.require(channel, "This channel is unavailable for posting.")
        current = await db.read(i.user.id)
        if self.s.kind == "wishlist":
          changed = wishlist.tracked(current) != wishlist.tracked(self.r)
        else:
          def snapshot(roster):
            return [(k, roster.wants(k), roster.count(k)) for k in FAMILIES[self.s.group]]
          changed = snapshot(current) != snapshot(self.r)
        if changed:
          return self.s, "Your Wishlist changed. Review the refreshed grid before posting."
        message = await wishlist.shared_gallery(self).send(channel)
        return self.s, f"Your post is at {message.jump_url}"
      if self.s.kind == "grid":
        channel = destination(i)
        db.require(channel, "This channel is unavailable for posting.")
        if self.s.share_availability:
          current = await db.read(i.user.id)
          if any(current.count(k) != self.r.count(k) or
                 current.flags.get(k, "spares") != self.r.flags.get(k, "spares") for k in self.shared_keys):
            return self.s, "Your collection changed. Review the refreshed grid before posting."
        message = await self.collection_gallery(title).send(channel)
        return self.s, f"Your post is at {message.jump_url}"
      return await self.publish(i, "", title, self.current_art, self.keys)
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
        caption = "Landing Party" if lineup_kind(self.s.team) == "club" else "Senior Staff"
        if custom:
          panel.add_text(f"## {discord.utils.escape_markdown(custom)}")
          panel.add_separator()
        panel.add_text(f"### {i.user.mention}'s {caption}")
      elif self.s.kind == "detail" and not self.r.count(self.s.key):
        panel.add_text(f"**Database Preview** • Shared by {i.user.mention}")
      else:
        panel.add_text(f"**Owned By {i.user.mention}**")
      panel.add_separator()
      pub.gallery(panel, ", ".join(map(name, keys)) or title,filename)
    pub.details_controls(panel, keys, pub.OpenHolodeck())
    mentions = discord.AllowedMentions.none()
    if results or self.s.kind == "crew":
      mentions.users = [i.user]
    attachments = {"files": files} if results else {"file": files[0]}
    msg = await channel.send(view=pub.public(panel), allowed_mentions=mentions, **attachments)
    if results:
      count = len(results)
      detail = (f"You ran `{title}` and generated **{count} Holo{'s' if count != 1 else ''}**.")
      return Screen.completion(i, msg, "Program Complete", detail)
    return self.s, f"Your post is at {msg.jump_url}"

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
    active, flags = await dms.preferences(self.actor)
    p.add_text("Choose your Holodeck DMs here. Manage every category in `/settings` → **Notifications**.")

    def control(kind, enabled):
      async def toggle(i):
        await dms.set_preference(self.actor, kind, not enabled)
        return self.s, ""
      return self.go(dms.toggle_label(kind, enabled), toggle, dms.toggle_style(enabled))

    for kind in ("achievement_dms", "trade_dms", "mission_dms", "checkpoint_dms"):
      title, detail = dms.CATEGORIES[kind]
      p.add_notices(f"## {title}\n{detail}")
      p.add_row(control(kind, flags[kind]))
    p.add_notices("## Delivery\nThis switch pauses or resumes all AGIMUS DMs without changing your category choices.")
    p.add_row(control("all", active))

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
      ready = level < len(db.COSTS) and (db.can_use_units(r, k) or r.duplicates(k) >= db.COSTS[level])
      if not {"ready": ready, "upgraded": level, "max": level == len(db.COSTS)}[mode]:
        continue
      if s.accepts(k):
        groups.setdefault(family(k), []).append(k)
    help_text = {
      "ready": "Select a Character to see which Variants you can upgrade now.",
      "upgraded": "Select a Character to review enhanced Variants and see which can advance another tier.",
      "max": "Select a Character to view Variants that have reached the final enhancement tier.",
    }[mode]
    info = f"**Universal Upgrade Units:** `{r.universal_enhancements}`"
    if s.group:
      label = character_label(FAMILIES[s.group][0])
      keys = groups.get(s.group, [])
      self.match_count = len(keys)
      self.sort_grid(keys)
      page = min(s.page, max(0, (len(keys)-1)//20))
      here = keys[page*20:page*20+20]
      primes = set(r.prime.values()).intersection(here)
      prime_hint = "⭐ marks your Prime. " if primes else ""
      p.add_text(f"## {label} • {categories[mode]}\n{info}\nSelect a Holo below to view its Enhancement.\n\n{ENHANCEMENT_SCOPE}")
      if here:
        wishes = {k for k in here if r.wants(k)}
        wish_hint = "✨ marks Wishlisted Variants. " if wishes else ""
        self.legend(f"{prime_hint}{wish_hint}🟡 counts indicate copies you own.")
        await self.picture("Matching Variants", art.roster, here, list(map(name, here)), label,
                           art.grid_detail(self.i.user.display_name, len(keys), page), (),
                           {k:r.count(k) for k in here}, primes, wishes)
        self.search_controls()
        if len(keys) == 1:
          k = here[0]
          tier = db.ENHANCEMENTS[r.enhancements.get(k, 0)]
          p.add_row(self.go(f"{name(k)} • {tier}", s.child("upgrade", key=k), PRIMARY))
        else:
          options = [option(k, name(k), db.ENHANCEMENTS[r.enhancements.get(k, 0)]) for k in here]
          self.choose("Select a Variant", options, lambda k: s.child("upgrade", key=k), label="Variant", remember=False)
        if len(keys) > 20:
          self.pages(len(keys))
      else:
        if s.filtered:
          p.add_notices(f"No {label} variants match **{discord.utils.escape_markdown(s.query)}**." if s.query
                        else "No Variants match this category.")
          self.search_controls()
        else:
          p.add_notices("No Variants match this category anymore. Go back to choose another Character.")
      return
    p.add_text(info + f"\n{help_text}\n\n{ENHANCEMENT_SCOPE}")
    p.add_row(self.go("Use Universal Upgrade Units", s.child("unit_picker"), PRIMARY,
                      disabled=not any(db.can_use_units(r, k) for k in r.copies)))
    names = sorted(groups, key=str.casefold, reverse=s.order == "alpha_desc")
    if s.order == "relevance":
      names.sort(key=lambda group: min(map(s.score, groups[group])))
    elif s.order.startswith("variants_"):
      names.sort(key=lambda group: len(groups[group]), reverse=s.order == "variants_desc")
    page = min(s.page, max(0, (len(names)-1)//20))
    if names:
      here = names[page*20:page*20+20]
      keys = [max(groups[g], key=lambda k: (r.enhancements.get(k, 0), k == r.prime.get(g))) for g in here]
      gaps = missing_counts(r, keys)
      legend = ["🔵 counts indicate matching Variants."]
      if gaps:
        legend.append(MISSING_LEGEND)
      self.legend(*legend)
      self.character_count = len(names)
      self.match_count = sum(map(len, groups.values()))
      await self.picture("Matching Characters", art.roster, keys, list(map(character_label, keys)), categories[mode],
                         f"{self.i.user.display_name} / {len(names)} Character{'s' if len(names) != 1 else ''} / Page {page+1}",
                         (), None, (), (), {k:len(groups[family(k)]) for k in keys},
                         None, art.VARIANT_BLUE, (), None, gaps)
    else:
      await self.picture("No Results", art.no_results)
      if s.query:
        p.add_text(f"**No matches** for **{discord.utils.escape_markdown(s.query)}** in {categories[mode]}.")
      if mode == "ready" and not s.filtered:
        p.add_text("Collect more duplicates or earn Universal Upgrade Units on Away Missions.")
    self.search_controls()
    self.choose("Select a Category", [option(k, label, selected=k == mode) for k,label in categories.items()],
                lambda v: replace(s, mode=v, page=0), label="Category", remember=False)
    if names:
      self.choose("Select a Character", [option(k, character_label(k), f"{len(groups[family(k)])} matching") for k in keys],
                  lambda k: s.child("enhancements", group=family(k), mode=mode, **s.filters()), label="Character", remember=False)
    if len(names) > 20:
      self.pages(len(names))

  async def unit_picker(self):
    s, r, p = self.s, self.r, self.panel
    pub.heading(p, "Universal Upgrade Units")
    p.add_text(f"**Available:** `{r.universal_enhancements}` • Unit costs vary by tier. You keep every copy.")
    if not r.universal_enhancements:
      p.add_notices("No units remaining. Earn more on Away Missions.")
      return
    keys = [k for k in r.copies if db.can_use_units(r, k) and s.accepts(k)]
    self.sort_grid(keys)
    page = min(s.page, max(0, (len(keys)-1)//20))
    here = keys[20*page:20*page+20]
    if here:
      self.match_count = len(keys)
      await self.picture("Eligible Variants", art.roster, here, list(map(name, here)), "Eligible Variants",
                         art.grid_detail(self.i.user.display_name, len(keys), page))
    else:
      p.add_notices("No eligible Variants match this search." if s.filtered else "No Variants can be upgraded with your available units.")
    self.search_controls()
    if here:
      def unit_option(k):
        level = r.enhancements.get(k, 0)
        units = db.UNIT_COSTS[level]
        return option(k, name(k), f"{db.ENHANCEMENTS[level + 1]} • {units} Unit{'s' if units != 1 else ''}")

      self.choose("Select a Variant to preview", [
        unit_option(k) for k in here
      ], lambda k: s.child("upgrade", key=k, mode="preview", qty=r.enhancements.get(k, 0)), label="Variant", remember=False)
    if len(keys) > 20:
      self.pages(len(keys))

  def enhancement_shortfall(self, key, level):
    if level >= len(db.COSTS) or db.can_use_units(self.r, key):
      return 0
    return max(0, db.COSTS[level] - self.r.duplicates(key))

  async def upgrade(self):
    s, r, p = self.s, self.r, self.panel
    k = s.key
    db.require(k != CAPTAIN and r.count(k), "This Holo is unavailable.")
    level = r.enhancements.get(k,0)
    preview = s.mode in ("preview","copies","universal")
    if preview:
      db.require(level == s.qty and level < len(db.COSTS), "Reopen this Holo to see its current Enhancement.")
    shortfall = self.enhancement_shortfall(k, level)
    if shortfall:
      needed = f"{shortfall} more duplicate{'s' if shortfall != 1 else ''}"
      gap = db.UNIT_COSTS[level] - r.universal_enhancements
      guidance = (f"You need **{needed}** of this Variant or **{gap} more Universal Upgrade Unit{'s' if gap != 1 else ''}** "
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
    if not preview and s.back and s.back.kind != "detail":
      p.add_row(self.go("Holo Details", s.child("detail", key=k)))
    if level == len(db.COSTS):
      p.add_notices("Fully enhanced.")
      return
    units = db.UNIT_COSTS[level]
    unit_price = f"{units} Universal Upgrade Unit{'s' if units != 1 else ''}"
    cost = db.COSTS[level]
    price = f"{cost} duplicate{'s' if cost != 1 else ''}"
    if not preview:
      async def show_preview(i):
        async with timeout(RENDER_TIMEOUT_SECONDS):
          self.rendering_preview = True
          await i.response.edit_message(view=enhancement_progress(), attachments=[])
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
    elif s.mode == "preview" and s.back and s.back.kind == "unit_picker":
      p.add_row(self.go(f"Spend {unit_price}", s.child("upgrade", key=k, mode="universal", qty=level),
                        PRIMARY, r.universal_enhancements < units))
    elif s.mode == "preview":
      p.add_row(self.go(f"Spend {unit_price}", s.child("upgrade", key=k, mode="universal", qty=level),
                        PRIMARY, r.universal_enhancements < units),
                self.go(f"Spend {price}", s.child("upgrade", key=k, mode="copies", qty=level), PRIMARY, r.duplicates(k)<cost))
    else:
      expected = (tuple(r.copies[k]),r.universal_enhancements)
      universal = s.mode == "universal"
      payment = unit_price if universal else price
      left = r.count(k) - (0 if universal else cost)
      db.require(left > 0 and (r.universal_enhancements >= units if universal else r.duplicates(k) >= cost), "Review your available upgrades.")
      p.add_notices(f"Spend **{payment}**? You'll keep **{left}** {'copy' if left == 1 else 'copies'}.\n\nThis upgrade is permanent. "
                    "Pending trades are checked again at acceptance.")

      async def commit(i):
        await db.enhance(self.actor, k, level, s.mode, expected)
        return s.back.back, f"Unlocked **{db.ENHANCEMENTS[level+1]}** for **{name(k)}**."

      p.add_row(self.go("Confirm Enhancement", commit, PRIMARY))

  async def hub(self):
    r, p = self.r, self.panel
    await self.picture("Holodeck", art.banner, "Holodeck")
    welcome = "Welcome to the Holodeck! Collect your favorite Characters, pick their Prime Variants, and put together a crew."
    if not r.last:
      welcome += "\n\nCaptain DeSoto will meet you at your next Echelon Level with a welcome Holo and 3 Pattern Buffers."
    p.add_text(welcome)
    p.add_separator()
    # Groups match the button rows below.
    sections = (
      ("Achievements • Database • Roster",
       "Review your earned achievements, explore the catalog to find missing Variants, "
       "and browse your Holos to choose Primes and manage trade availability."),
      ("Dustbuster Club • Bridge Crew",
       "Pick six favorites for a landing party (multiple Variants are welcome), or assign nine stations "
       "and share a full-width portrait of your Senior Staff."),
      ("Wishlist • Trading",
       "Track a specific Holo, any version of a Character, or a whole set. "
       "Swap Holos with a crewmate or review an incoming offer."),
      ("Enhancements • Away Missions • The Arch",
       "Upgrade your Holos using duplicates or Universal Upgrade Units, send three different Characters "
       "on a mission, or run a Program to generate up to four Holos for 1–3 Pattern Buffers each."),
    )
    p.add_text("\n".join(f"### {section}\n{help_text}" for section, help_text in sections))
    navigation_stage("pattern buffer balance")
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
    navigation_stage("pattern buffer balance")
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
    self.choose("Select a Program", programs(s.program), lambda k: replace(s, program=k), remember=False)
    quantities = [option(q, f"{q} Holo{'s' if q > 1 else ''} • {buffers(q * price)}",
                         selected=s.qty_selected and q == s.qty) for q in range(1, affordable + 1)]
    if quantities:
      self.choose("Select a Quantity", quantities, lambda q: replace(s, qty=int(q), qty_selected=True), remember=False)
    else:
      p.add_row(discord.ui.Select(placeholder="Select a Quantity", disabled=True,
                                  options=[option("empty", "Not enough Pattern Buffers")]))
    token = uuid4().hex

    async def run(i):
      db.require(destination(i, DECK), f"Cannot announce results in {pub.location(DECK)}.")
      self.running_program = True
      async with timeout(RECOVERY_SECONDS):
        await i.response.edit_message(view=program_progress(s.program, s.qty), attachments=[])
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
                          "Open **Roster → By Variant → Recent Acquisitions** to see your results.")

    browse = s.child("grid", mode="catalog", program_pool=s.program)
    p.add_row(self.go("Browse Program", browse),
              self.go("Run Program", run, PRIMARY, balance < total or not destination(self.i, DECK)))

  async def confirm_character(self):
    s, p = self.s, self.panel
    targets = self.r.character_targets(s.group)
    pub.heading(p, f"Trade Availability • {character_label(FAMILIES[s.group][0])}")
    if not targets:
      p.add_text("No tradable Variants remain.")
      return
    locked = sum(value == "locked" for value in targets.values())
    current = self.r.character_defaults.get(s.group)
    affected = {k: self.r.count(k) for k, value in targets.items() if value != s.mode}
    copies = sum(affected.values())
    effect = {
      "locked": "Crewmates cannot request these Holos.",
      "spares": "Crewmates can request duplicates only. You keep one copy of each Variant.",
      "open": "Crewmates can request your last copy. You still approve each trade.",
    }[s.mode]
    unit = "Holo" if copies == 1 else "Holos"
    p.add_text(f"Set **{TRADE_FLAGS[s.mode]}** for all current and future variants?\n{effect}\n\n"
               f"**{copies} owned {unit}** affected • **{len(affected)} of {len(targets)}** owned variants will change.\n"
               "This includes Variants outside your filters. You can override individual Variants later.")
    if affected and (s.mode == "locked" or (s.mode == "spares" and "open" in targets.values())):
      p.add_text("⚠️ Pending trades that become invalid will be automatically cancelled.")
    preference = self.r.wishlist_trade
    if s.mode != "locked" and preference not in ("defaults", s.mode):
      p.add_text(f"-# Newly acquired Holos on your Wishlist will use {TRADE_FLAGS[preference]}.")
    if s.mode != "locked" and locked:
      p.add_notices(f"⚠️ This will unlock **{locked}** previously locked variant(s).")
    apply = self.update(s.back, "character_trade", group=s.group, value=s.mode, expected=targets,
                        expected_default=current, expected_counts=affected)
    p.add_row(self.go("Apply to Current and Future Variants", apply, PRIMARY, not affected and current == s.mode))

  def search_controls(self):
    s = self.s
    orders = self.sort_orders()
    lines = ["-# Search & Sorting"]
    if s.filtered:
      lines.append(f"**Active Search •** {s.summary()}")
    lines.append(f"**Sort By •** {orders[s.order]}")
    self.panel.add_notices("\n".join(lines))
    reset = replace(s, query="", series=(), rarity=(), search_by="all", search_sort="", picks={}, page=0)
    clear = self.go("Clear", reset, disabled=not s.filtered and s.search_by == "all")
    discord.ui.Container.add_item(self.panel, discord.ui.ActionRow(clear, button("Open Search & Sort", self.open_search)))

  async def open_search(self, interaction):
    s = self.s
    field = discord.ui.InputText(value=s.query, required=False, max_length=50, placeholder="Enter terms or leave blank to sort or filter")
    inputs = []

    def menu(label, choices, current, fallback=None):
      optional = fallback is not None
      select = discord.ui.Select(
        placeholder=f"{choices[fallback]} • Optional" if optional else None,
        required=not optional, min_values=0 if optional else 1,
        options=[option(k, v, selected=k == current and k != fallback) for k, v in choices.items()])
      inputs.append(discord.ui.Label(label, select))
      return lambda: select.values[0] if select.values else fallback or current

    def multi(label, choices, current, placeholder):
      select = discord.ui.Select(
        placeholder=placeholder, required=False, min_values=0, max_values=len(choices),
        options=[option(k, v, selected=k in current) for k, v in choices.items()])
      inputs.append(discord.ui.Label(f"{label} • Match any", select))
      return select

    by = menu("Search By", SEARCH_FIELDS, s.search_by, "all")
    series = multi("Series", {k: f"{k} • {v}" for k, v in sorted(SERIES_NAMES.items())},
                   s.series, "All Series • Optional")
    rank = multi("Rarity", {k: rarity_label(k) for k in RARITIES}, s.rarity, "All Rarities • Optional")
    orders = self.sort_orders()
    orders.pop("relevance", None)
    order = menu("Sort By", {"auto": f"Relevance or {orders[s.sort_by]}", **orders},
                 s.search_sort or "auto")
    inputs.append(discord.ui.Label("Search", field))

    def result():
      query = (field.value or "").strip()
      sort = order() if order() != "auto" else ""
      filtered = bool(query or series.values or rank.values)
      return replace(s, query=query, search_by=by(), page=0, picks={},
                     series=tuple(series.values or ()), rarity=tuple(rank.values or ()),
                     search_sort=sort if filtered else "", sort_by=s.sort_by if filtered or not sort else sort)

    await self.show_form(interaction, "Search & Sort", inputs, result)

  def sort_grid(self, keys, groups=None):
    """Sort the complete filtered list before slicing pages."""
    order = self.s.order
    if order == "recent" and self.s.mode == "recent":
      return
    grouped = self.s.by_character and self.s.mode not in ("favorites", "recent")
    label = character_label if grouped else name
    keys.sort(key=lambda k: label(k).casefold(), reverse=order == "alpha_desc")
    if order == "relevance":
      # The representative portrait may be a Prime outside the filtered results.
      if groups:
        keys.sort(key=lambda k: min(map(self.s.score, groups[family(k)])))
      else:
        keys.sort(key=self.s.score)
    if self.s.by_character and order.startswith("variants_"):
      if self.s.side and groups:
        keys.sort(key=lambda k: len(groups[family(k)]), reverse=order == "variants_desc")
      else:
        keys.sort(key=lambda k: owned_variants(self.r, k), reverse=order == "variants_desc")
    if order.startswith("rarity_"):
      keys.sort(key=lambda k: RARITIES.index(CARDS[k]["rarity"]), reverse=order == "rarity_desc")

  def sort_orders(self):
    s = self.s
    orders = {
      "alpha_asc": "Alphabetical (A → Z)",
      "alpha_desc": "Alphabetical (Z → A)",
    }
    if s.kind == "mission_pick":
      orders = {"recommended": "Recommended", **orders}
    if (s.kind == "enhancements" or s.side and s.by_character) and not s.group:
      orders.update(variants_desc="Most Matching Variants", variants_asc="Fewest Matching Variants")
    elif s.by_character and s.mode not in ("favorites", "recent"):
      orders.update(variants_desc="Most Variants Owned", variants_asc="Fewest Variants Owned")
    else:
      orders.update(rarity_desc="Rarity (High → Low)", rarity_asc="Rarity (Low → High)")
    if s.mode == "recent":
      orders["recent"] = "Newest First"
    if s.query:
      orders = {"relevance": "Relevance", **orders}
    return orders

  def sort_menu(self, *, compact=False):
    s = self.s
    orders = self.sort_orders()
    options = [option(k, f"Sort By • {label}" if k == s.order else label, selected=k == s.order)
               for k, label in orders.items()]
    self.choose("Sort By", options, s.sort,
                label=None if compact else "Sorting", remember=False, compact=compact)

  def collection_gallery(self, title):
    """Freeze only the sorted results and the fields selected for public display."""
    r, s, keys = self.r, self.s, self.shared_keys
    characters = s.by_character and s.mode not in ("favorites", "recent")
    if s.group:
      title = f"Character • {character_label(keys[0])}"
    display = self.i.user.display_name
    grids = []
    for start in range(0, len(keys), GRID_SIZE):
      page = len(grids)
      here = keys[start:start + GRID_SIZE]
      counts = {k: r.count(k) for k in here}
      missing = {k for k in here if not counts[k]}
      primes = {k for k in here if r.prime.get(family(k)) == k}
      variants = None
      labels = list(map(name, here))
      detail = f"Grid {page+1} of {(len(keys)+GRID_SIZE-1)//GRID_SIZE}"
      if characters:
        labels = list(map(character_label, here))
        variants = {k: owned_variants(r, k) for k in here}
      grids.append((here, labels, title, detail, missing, counts, primes, (), variants))
    levels = {k: r.enhancements[k] for k in keys if k in r.enhancements}
    if s.group:
      counts = [r.count(k) for k in FAMILIES[s.group]]
      owned = sum(bool(n) for n in counts)
      copies = sum(counts)
      summary = art.GridStrip("OWNER:", (
        f"{display}  /  {owned:,}/{len(counts):,} Variants  /  "
        f"{copies:,} Holo{'s' if copies != 1 else ''}"
      ))
    else:
      total = len(keys) if characters else len({family(k) for k in keys})
      variants = self.match_count
      copies = self.shared_copies
      summary = art.GridStrip("OWNER:", (
        f"{display}  /  {total:,} Character{'s' if total != 1 else ''}  /  "
        f"{variants:,} Variant{'s' if variants != 1 else ''}  /  "
        f"{copies:,} Holo{'s' if copies != 1 else ''}"
      ))
    availability = None
    if s.share_availability:
      availability = {k: r.flags.get(k, "spares") for k in keys if k != CAPTAIN}
    return Gallery(title, self.i.user.mention, grids, levels, summary=summary, availability=availability,
                   missing_variants=missing_counts(r, keys) if characters else None,
                   character_key=keys[0] if s.group and keys else None, owner_name=display)

  async def grid(self):
    s, p, r = self.s, self.panel, self.r
    characters = s.by_character and s.mode not in ("favorites", "recent")
    categories = CHARACTER_MODES if s.by_character else MODES
    if s.owned_only:
      categories = ROSTER_CHARACTERS if characters else ROSTER_VARIANTS
    elif s.program_pool:
      categories = {"catalog": "All Variants", "owned": "Owned Variants", "missing": "Missing Variants"}
    title = categories[s.mode]
    if s.share_availability and s.availability != "all":
      title += " • " + AVAILABILITY_LABELS[s.availability].partition(" ")[2]
    if s.wish_browse:
      title = "Add Holos"
    if s.side:
      r = await trading.partner_inventory(s.draft, self.actor) if s.side == "request" else r
      scope_label = "Wishlisted" if s.draft.wishlist_only(s.side) else "Full Collection"
      title = "Add to Offer" if s.side == "offer" else "Add to Request"
      title += f" / {scope_label}"
    elif s.slot:
      title = s.slot
    elif s.group:
      title = f"Manage Character • {character_label(FAMILIES[s.group][0])}"
    roster = not (s.side or s.slot or s.group)
    database = roster and not (s.owned_only or s.wish_browse or s.program_pool)
    if s.program_pool:
      title = PROGRAMS[s.program_pool][0]
      await self.section_header("The Arch", f"Program: `{title}`")
    elif roster:
      await self.section_header("Wishlist" if s.wish_browse else "Roster" if s.owned_only else "Database")
    elif s.side:
      await self.section_header(trading.TITLE, trading.side_title(s.draft, s.side), page_title=True)
    elif s.slot:
      await self.section_header(TITLES[lineup_kind(s.team)], f"{lineup_title(s.team)} • {s.slot}")
    else:
      pub.heading(p, discord.utils.escape_markdown(title))
    if s.group and (s.side or s.slot):
      p.add_text(f"### {character_label(FAMILIES[s.group][0])} Variants")
    character_default = None
    if s.side:
      help_text = ("Choose one of your unlocked Holos, then select how many copies to offer." if s.side == "offer"
                   else "Choose from your crewmate's available Holos.")
      receiver = self.r if s.side == "request" else await trading.partner_inventory(s.draft, self.actor)
      if s.draft.wishlist_only(s.side):
        help_text = ("Showing Holos on their Wishlist." if s.side == "offer" else
                     "Showing Holos on your Wishlist.")
      if r.outgoing:
        help_text += (" You can offer the same copy again. Competing offers need an eligible replacement after the first acceptance." if s.side == "offer"
                      else " Copies already offered in other trades are excluded.")
      selected = getattr(s.draft, s.side)
      opposite = s.draft.request if s.side == "offer" else s.draft.offer
      if selected and characters:
        help_text += " Choose **Back** to keep these Holos and edit either side."
    elif s.slot:
      help_text = "Select a Character, then select an owned Variant to assign to this position."
    elif s.program_pool:
      help_text = "Select a Variant for Holo Details. Go back to The Arch to change Programs."
    elif characters:
      help_text = ("Select a Character to wishlist Variants, including additional copies." if s.wish_browse else
                   "Select a Character to view your Variants and change trade availability." if s.owned_only else
                   "Select a Character to see all Variants. Incomplete sets have at least one owned and one missing Variant.")
      help_text += " The menu shows your progress out of the full set."
    elif s.wish_browse:
      help_text = "Select a Variant to view its card and add it to your Wishlist."
    elif s.group:
      members = FAMILIES[s.group]
      owned = sum(bool(r.count(k)) for k in members)
      help_text = ("Your Prime represents this Character "
                   "on your Roster and in Bridge Crew and Dustbuster Club positions set to Follow Prime.")
      if r.character_targets(s.group):
        help_text += "\n\nSelect a Variant to view its card and change its trade availability. Use **Trade Availability** below to set all current and future Variants."
        if s.group in r.character_defaults:
          character_default = TRADE_FLAGS[r.character_defaults[s.group]]
    else:
      help_text = {
        "prime": "Your chosen version of each Character. Select Manage Character to change your Prime.",
        "owned": "Every Variant you own. Select a Holo to view its card, make it Prime, or set trade availability.",
        "missing": "Variants you don't own. Select a Holo to view its card or add it to your Wishlist.",
        "spares": "Variants you own more than once.",
        "recent": "Recent acquisitions appear once per Variant.",
        "favorites": "Fill Recommended skips every copy of a Favorite. Select an owned Holo to change its Favorite status.",
        "archive": "Every Variant you've collected, including Holos you've since traded away.",
        "catalog": "Browse every Holo. Select one to see its card and collection status.",
      }[s.mode]
    if s.share_availability and s.availability != "all":
      help_text += " " + {
        "unlocked": "Includes Any Copy and Duplicates Only, even when no extras are available.",
        "any_copy": "Crewmates can request your last copy when available.",
        "duplicates_only": "Only extras can be requested. A single copy can still have this setting.",
        "locked": "These Holos cannot be offered or requested while locked.",
      }[s.availability]
    mark_primes = not s.side and (roster or bool(s.group))
    if s.side:
      help_text += (" Select a Character to see eligible Variants." if characters else
                    " The menu shows the total available and any copies in your draft.")
    if not s.group:
      help_text += "\n\nUse **Open Search & Sort** to combine terms like `Kirk Rare` with Series and Rarity filters."
    show_flags = not (characters or s.side or s.slot or s.wish_browse)
    if roster:
      heading = "Characters" if characters else "All Variants"
      if s.wish_browse:
        heading = "Add Holos • Characters" if characters else "Add Holos • Variants"
      if s.owned_only and not characters:
        heading = "Variants"
      elif s.program_pool or s.mode in ("favorites", "recent"):
        heading = categories[s.mode]
      help_text = f"## {heading}\n{help_text}"
    if character_default:
      help_text += f"\n\n**Character default**: {character_default}"
    if characters and s.mode != "spares":
      keys = []
      for group, members in FAMILIES.items():
        owned = sum(bool(r.count(k)) for k in members)
        if s.wish_browse:
          keys.extend(k for k in members if k != CAPTAIN)
        elif {"catalog": True, "owned": owned > 0, "missing": owned == 0,
              "partial": 0 < owned < len(members), "complete": owned == len(members)}[s.mode]:
          keys.extend(members)
    elif s.mode == "favorites":
      keys = [k for k in r.favorites if k in CARDS and r.count(k)]
      if not keys:
        help_text += " Open an owned Holo and choose 👑 Favorite to add it here."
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
        "catalog": lambda k: not s.wish_browse or k != CAPTAIN,
      }[s.mode]
      keys = list(filter(include, source))
    if s.owned_only or s.slot:
      keys = [k for k in keys if r.count(k)]
    if s.share_availability and s.availability != "all":
      allowed = AVAILABILITY_FILTERS[s.availability]
      keys = [k for k in keys if k != CAPTAIN and r.flags.get(k, "spares") in allowed]
    if s.side:
      keys = [k for k in keys if k not in opposite and trading.limit(r, k, s.side) > 0]
      has_more = bool(keys)
      if s.draft.wishlist_only(s.side):
        keys = [k for k in keys if db.matches_wish(r, receiver, k, outgoing=s.side == "offer")]

    if s.program_pool:
      keys = [k for k in keys if k != CAPTAIN and (s.program_pool == "all" or s.program_pool in memberships(k))]
    if s.filtered:
      keys = [k for k in keys if s.accepts(k)]
    eligible = keys
    self.match_count = len(eligible)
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
    self.character_count = len(grouped)
    self.sort_grid(keys, grouped)
    page = min(s.page, max(0, (len(keys)-1)//GRID_SIZE))
    here = keys[GRID_SIZE*page:GRID_SIZE*(page+1)]
    if s.group and not (s.side or s.slot) and self.notice:
      help_text += "\n\n" + self.notice
      self.notice = ""
    if s.query and not here:
      scope = s.group or ("the eligible Holos" if s.side or s.slot else s.search_scope())
      help_text += f"\n\n**No matches** for **{discord.utils.escape_markdown(s.query)}** in {scope}."
    if s.share_availability and self.notice:
      help_text += "\n\n" + self.notice
      self.notice = ""
    if s.share_availability and here:
      help_text += (f"\n\n**Post to Channel** shares all {len(keys):,} matching "
                    f"{'Variant' if len(keys) == 1 else 'Variants'} with copy counts and trade settings"
                    + (", including locked Holos." if any(r.flags.get(k) == "locked" for k in keys) else ".")
                    + " Posting never changes availability.")
    if here and s.side and len(selected) >= db.MAX_VARIANTS:
      help_text += "\n\nAll five Variant slots are filled. Choose a new Variant to replace one, or select a drafted Variant to edit its quantity."
    p.add_text(help_text)
    if s.side and selected:
      chosen = ", ".join(f"{name(k)} ×{n}" for k, n in selected.items())
      p.add_notices(f"**Current {s.side.title()}:** {chosen}")
    legend_anchor = p.items[-1]
    if roster or s.side:
      p.add_separator()
    if here:
      # Request grids show personal ownership. Trade availability belongs to the selector.
      counts = {k: self.r.count(k) for k in here}
      missing = {k for k in here if not counts[k]}
      primes = {k for k in here if self.r.prime.get(family(k)) == k} if mark_primes else set()
      descriptions = [f"{name(k)} ×{counts[k]}" + (" (Prime)" if k in primes else "") for k in here]
      wishlist_owner = receiver if s.side else self.r
      wishes = {k for k in here if wishlist_owner.wants(k)}
      variants = None
      labels = [name(k) for k in here]
      detail_text = art.grid_detail(self.i.user.display_name, len(keys), page)
      if s.group and not (s.side or s.slot):
        detail_text = f"{owned}/{len(members)} owned / Page {page+1}"
      if characters:
        labels = [character_label(k) for k in here]
        variants = {k: owned_variants(r, k) for k in here}
        if s.side or s.wish_browse:
          wishes = {k for k in here if any(wishlist_owner.wants(v) for v in grouped[family(k)])}
        else:
          wishes = {k for k in here if any(r.wants(v) for v in FAMILIES[family(k)])}
        if s.side:
          variants = {k: len(grouped[family(k)]) for k in here}
          descriptions = [f"{character_label(k)} • {variants[k]} matching" for k in here]
        else:
          descriptions = [f"{character_label(k)} • {variants[k]}/{len(FAMILIES[family(k)])} variants owned" for k in here]
        detail_text = f"{self.i.user.display_name} / {len(keys):,} Character{'s' if len(keys) != 1 else ''} / Page {page+1}"
      grid_args = (here, labels, title, detail_text, missing, counts, primes)
      flags = {}
      if show_flags:
        flags = {k: [r.flags.get(k, "spares")] for k in here if counts[k] and k != CAPTAIN}
      legend = []
      if primes - missing:
        legend.append("⭐ marks your Prime.")
      if wishes:
        whose = "their" if s.side == "offer" else "your"
        subject = "Characters with a Variant" if characters else "Holos"
        legend.append(f"✨ marks {subject} on {whose} Wishlist.")
      gaps = missing_counts(r, here) if characters and not s.side else {}
      if characters and any(variants.values()):
        legend.append("🟢 counts indicate eligible Variants." if s.side else
                      "🟡 counts indicate distinct Variants you own.")
        if gaps:
          legend.append(MISSING_LEGEND)
      elif not characters and any(counts.values()):
        legend.append("🟡 counts include the copy you keep." if s.mode == "spares" else
                      "🟡 counts indicate copies you own.")
      visible_flags = {flag for group in flags.values() for flag in group}
      legend.extend(f"{label}." for flag, label in TRADE_FLAGS.items() if flag in visible_flags)
      favorites = set()
      if not (s.side or s.slot or s.wish_browse):
        favorites = {k for k in here if k in r.favorites and r.count(k)}
        if favorites:
          legend.append("👑 marks a favorite Variant.")
      self.legend(*legend, anchor=legend_anchor)
      grid_args = (*grid_args, wishes, variants, flags)
      if characters and not s.side:
        grid_args = (*grid_args, art.GOLD, favorites, None, gaps)
      elif s.side and characters:
        grid_args = (*grid_args, art.TRADE_GREEN)
      elif favorites:
        grid_args = (*grid_args, art.VARIANT_BLUE, favorites)
      await self.picture(", ".join(descriptions), art.roster, *grid_args, keys=here, levels=r.enhancements)
    elif s.owned_only and not r.copies:
      welcome = "" if r.last else "You'll receive your first Holo at your next Echelon Level. "
      p.add_notices(f"Your Roster is empty. {welcome}"
                    "Explore the **Database** or spend Pattern Buffers at **The Arch** to generate Holos.")
    elif s.side and not s.filtered:
      if s.draft.wishlist_only(s.side) and has_more:
        p.add_notices("No Wishlisted Holos are available. Switch to **Full Collection** to browse other eligible Holos.")
      else:
        p.add_notices(f"No Holos are available to {s.side}.")
    else:
      await self.picture("No Results", art.no_results)
    if s.group and not (s.side or s.slot):
      p.add_text(character_summary(r, FAMILIES[s.group][0]))
    manage = s.group and not (s.side or s.slot or s.wish_browse)
    actions = []
    if manage:
      can_manage = any(r.count(k) or k in r.favorites for k in members)
      actions.append(self.go("Character Favorites", s.child("character_favorites", group=s.group),
                             disabled=not can_manage))
      if any(k != CAPTAIN for k in members):
        actions.append(self.go("Character Wishlist", s.child("wish_find", group=s.group)))
      discord.ui.Container.add_item(p, discord.ui.ActionRow(*actions))
    if roster and s.owned_only:
      mode = "spares" if s.mode == "spares" else "owned"
      toggle = replace(s, by_character=not characters, mode=mode, availability="all", page=0, picks={},
                       sort_by="alpha_asc", search_sort="")
      p.add_row(self.go("🔘 By Character" if characters else "🔘 By Variant", toggle, PRIMARY))
    if database or s.wish_browse:
      toggle = replace(s, by_character=not characters, mode="catalog", page=0, picks={}, sort_by="alpha_asc", search_sort="")
      p.add_row(self.go("🔘 By Character" if characters else "🔘 By Variant", toggle, PRIMARY))
    if s.side and not s.group:
      toggle = replace(s, by_character=not characters, page=0, picks={}, sort_by="alpha_asc", search_sort="")
      controls = [self.go("🔘 By Character" if characters else "🔘 By Variant", toggle, PRIMARY)]
      if s.draft.from_matches or s.draft.previous:
        draft = s.draft.scope(s.side, "all" if s.draft.wishlist_only(s.side) else "wishlist")
        target = replace(s, draft=draft, back=replace(s.back, draft=draft), page=0, picks={})
        controls.append(self.go(f"🔘 {scope_label}", target, PRIMARY))
      p.add_row(*controls)
    if manage:
      self.sort_menu()
    else:
      self.search_controls()
    if roster and not s.wish_browse:
      def select_category(mode):
        order = s.sort_by
        if mode == "recent":
          order = "recent"
        elif mode == "favorites" or s.mode in ("favorites", "recent"):
          order = "alpha_asc"
        return replace(s, mode=mode, page=0, sort_by=order, search_sort="" if mode != s.mode else s.search_sort,
                       picks={} if s.owned_only else s.picks)

      self.choose("Select a Category", [option(k, v, selected=k == s.mode) for k, v in categories.items()],
                  select_category, label="Category", remember=False)

      if s.share_availability:
        p.add_text("-# Availability")
        self.choose("Select Availability", [
          option(key, label, AVAILABILITY_DESCRIPTIONS[key], selected=key == s.availability)
          for key, label in AVAILABILITY_LABELS.items()
        ], lambda value: replace(s, availability=value, page=0, picks={}), compact=True, remember=False)

    def detail(k):
      if characters:
        if s.wish_browse:
          return wishlist.character_screen(s, k, **s.filters())
        if not (s.slot or s.side) and len(FAMILIES[family(k)]) == 1:
          return s.child("detail", key=k)
        mode = "owned" if s.slot or s.side else "catalog"
        return s.child("grid", mode=mode, group=family(k), side=s.side, draft=s.draft,
                       team=s.team, slot=s.slot, owned_only=False, **(s.filters() if s.side or s.slot else {}))
      if s.side:
        return s.child("quantity", key=k, draft=s.draft, side=s.side)
      if s.slot:
        return s.child("assignment", slot=s.slot, key=k, team=s.team)
      return s.child("detail", key=k)

    def choice(k):
      if characters:
        if s.side:
          mark = "✨ " if k in wishes else ""
          return option(k, character_label(k), f"{mark}{variants[k]} matching variant{'s' if variants[k] != 1 else ''}")
        members = FAMILIES[family(k)]
        owned = variants[k]
        mark = "✨ " if k in wishes else ""
        star = "⭐ " if r.prime.get(family(k)) == k else ""
        return option(k, character_label(k), f"{mark}{owned}/{len(members)} variants owned • {star}{name(k)}")
      match = "✨ " if k in wishes else ""
      if s.side:
        info = f"{rarity_label(CARDS[k]['rarity'])} • Available: {trading.limit(r, k, s.side)}"
        if k in selected:
          info += f" • In draft: {selected[k]}"
      else:
        info = caption(r, k)
      if show_flags and r.count(k) and k != CAPTAIN:
        info += f" • {TRADE_FLAGS[r.flags.get(k, 'spares')]} • {r.available(k)} of {r.count(k)} requestable"
      return option(k, name(k), match + info)

    if s.side and not s.group and not s.draft.from_matches and len(selected) < db.MAX_VARIANTS:
      pool = [k for k in eligible if k not in selected]
      count = min(len(pool), db.MAX_VARIANTS - len(selected))
      if count:
        def pick_random(value):
          picks = random.sample(pool, int(value))
          items = {**selected, **dict.fromkeys(picks, 1)}
          draft = replace(s.draft, **{s.side: items})
          return replace(s.ancestor("draft"), draft=draft, picks={})

        self.choose("Add Random Holos", [
          option(str(n), f"{n} random Holo{'s' if n > 1 else ''}", "One copy per Variant from the filtered results")
          for n in range(1, count + 1)
        ], pick_random, remember=False)
    label = "Character" if characters else "Manage Variants" if manage else "Variant"
    choices = here
    self.choose("Select a Character" if characters else "Select a Variant", [choice(k) for k in choices], detail,
                label=label, remember=False)
    if manage and any(r.count(k) for k in here):
      prime = r.prime.get(s.group)
      self.choose("Select your Prime", [option(k, ("⭐ " if k == prime else "") + name(k), rarity_label(CARDS[k]["rarity"]))
                  for k in here if r.count(k)], lambda k: self.update(s, "prime", key=k), remember=False, compact=True)
    if manage and r.character_targets(s.group):
      self.choose("Trade Availability • Current and Future Variants", [option(k, label) for k, label in TRADE_FLAGS.items()],
                  lambda value: s.child("confirm_character", group=s.group, mode=value), remember=False, compact=True)
    if here and (s.owned_only or s.group) and not (s.slot or s.side or s.wish_browse):
      self.shared_keys = tuple(keys)
      # A representative Prime may fall outside the filtered variants.
      self.shared_copies = sum(r.count(k) for k in eligible)
      self.post_title = title.replace("Favorites", "Owned Variants", 1) if s.mode == "favorites" else title
    self.pages(len(keys), per_page=GRID_SIZE)
    if s.wish_browse:
      targets = {k: k for k in eligible if not r.wants(k)}
      preview = s.child("wish_add_all", picks=targets)
      p.add_row(self.go("Add All To Wishlist", preview, PRIMARY, disabled=not targets))
      if here and not targets:
        p.add_notices("All matching Variants are already covered by your Wishlist.")


  async def character_favorites(self):
    s, p, r = self.s, self.panel, self.r
    members = FAMILIES[s.group]
    character = character_label(members[0])
    pub.heading(p, f"{character} • Character Favorites")
    owned = {k for k in members if r.count(k)}
    saved = set(members).intersection(r.favorites)
    keys = sorted(owned | saved, key=lambda k: (name(k).casefold(), k))
    page = min(s.page, max(0, (len(keys) - 1) // GRID_SIZE))
    here = keys[page * GRID_SIZE:(page + 1) * GRID_SIZE]
    message = (f"👑 **{len(owned & saved)} of {len(owned)} owned variants favorited**\n"
               "Favorite All includes every currently owned Variant across all pages and filters. "
               "Clear Favorites removes every favorite for this Character.")
    if saved - owned:
      message += f"\n**{len(saved - owned)}** previously owned favorites will also be cleared."
    p.add_text(message)
    if here:
      descriptions = [name(k) + (" • Favorite" if k in saved else "") for k in here]
      await self.picture(", ".join(descriptions), art.roster, here, list(map(name, here)), character,
                         f"Favorites / Page {page+1}", saved - owned, None, (), (), None, None,
                         art.VARIANT_BLUE, saved)
      self.choose("Select a Variant", [
        option(k, name(k), "👑 Favorite" if k in saved else "Owned") for k in here
      ], lambda k: s.child("detail", key=k), label="Variant", remember=False)
    change = partial(self.update, replace(s, page=0), "character_favorites", group=s.group,
                     expected=(owned, saved))
    p.add_row(self.go("Favorite All", change(value=True), PRIMARY, disabled=not (owned - saved)),
              self.go("Clear Favorites", change(value=False), disabled=not saved))
    self.pages(len(keys), per_page=GRID_SIZE)

  async def detail(self):
    s, p, r = self.s, self.panel, self.r
    key = s.key
    group = family(key)
    siblings = FAMILIES[group]
    owned = r.count(key)
    prime = r.prime.get(group)
    status = "⭐ Prime" if prime == key else "Owned" if owned else "Missing"
    if owned > 1:
      status += f" ×{owned}"
    if r.wants(key):
      status = f"{status} • On your Wishlist" if owned else "On your Wishlist"
    status_line = f"**{status}**"
    if key in r.favorites:
      status_line += " • **👑 Favorite**"
    pub.heading(p, name(key))
    p.add_text(f"`{rarity_label(CARDS[key]['rarity'])}` • {CARDS[key]['series']} • {status_line}\n"
               f"-# {CARDS[key]['traits']}")
    if self.notice:
      p.add_notices(self.notice)
    p.add_separator()
    navigation_stage("owner artwork" if owned else "catalog artwork")
    await self.picture(name(key), art.single, key, await art.owner_plate(self.i.user) if owned else None, keys=[key])

    metadata = []
    if owned and key in r.deployment.get("crew", ()):
      status = "🚀 **On an Away Mission**" + (" • 1 copy deployed" if owned > 1 else "")
      if r.mission_due:
        status += f" • **Expected Return:** <t:{r.mission_due}:R>"
      metadata.append(status)
    if len(siblings) > 1:
      metadata.append(character_summary(r, key))
    if key == CAPTAIN:
      metadata.append("### Welcome Holo\nCaptain DeSoto can't be traded, wishlisted, enhanced, or generated by a Program.")
    elif not owned:
      titles = [PROGRAMS[k][0] for k in dict.fromkeys(["all", *memberships(key)])]
      metadata.append("**Available In:** " + " • ".join(titles))
    if metadata:
      p.add_notices(*metadata)

    actions = []
    if owned:
      favorite = key in r.favorites
      actions.append(self.go("❌ Unfavorite" if favorite else "👑 Favorite",
                             self.update(s, "favorite", key=key, value=not favorite)))
      if len(siblings) > 1 and prime != key:
        actions.append(self.go("Make Prime", self.update(s, "prime", key=key), PRIMARY))
    if key != CAPTAIN:
      saved = r.wants(key)

      async def toggle(i):
        await db.edit(self.actor, "wish", target=key, example=key, remove=saved)
        return s, "Removed from your Wishlist." if saved else "Added to your Wishlist."

      actions.insert(0, self.go("❌ Unwishlist" if saved else "✨ Wishlist", toggle,
                                discord.ButtonStyle.secondary if saved else PRIMARY))
    if len(siblings) > 1:
      parent = s.back
      character = (parent if parent and parent.kind == "grid" and parent.group == group
                   and not parent.filtered and parent.mode == "catalog"
                   else s.child("grid", mode="catalog", group=group, owned_only=False))
      actions.insert(0, self.go("Manage Character", character))
    self.post_title = name(key)
    if actions:
      p.add_toggle_row(*actions)
    if not owned and key != CAPTAIN:
      p.add_row(self.go("My Wishlist", wishlist.wishlist_home(s, fallback=s.child("wishlist"))))

    if owned and key != CAPTAIN:
      level = r.enhancements.get(key, 0)
      p.add_notices(f"### Enhancement\n{db.ENHANCEMENTS[level]} • {r.duplicates(key)} available duplicates • "
                    f"{r.universal_enhancements} Universal Upgrade Units")
      p.add_row(self.go("Enhance Holo" if level < len(db.COSTS) else "View Enhancement",
                        s.child("upgrade", key=key), disabled=bool(self.enhancement_shortfall(key, level))))
      flag = r.flags.get(key, "spares")
      availability = {
        "locked": "Unlock this Variant to offer it or accept requests.",
        "spares": "You can offer any copy. Crewmates can only request duplicates.",
        "open": "Crewmates can request your last copy. You still approve trades.",
      }
      offered = owned - r.uncommitted(key)
      status = f" • {offered} in outgoing offers" if offered else ""
      p.add_notices(f"### Trade Availability\n{TRADE_FLAGS[flag]} • {r.available(key)} of {owned} requestable{status}\n{availability[flag]}")
      p.add_toggle_row(*(self.go(label, self.update(s, "flag", key=key, value=value),
                                 PRIMARY if value == flag else discord.ButtonStyle.secondary, value == flag)
                         for value, label in TRADE_FLAGS.items()))
    if owned:
      seats = [f"{lineup_title(t)} • {slot}" for t in sorted(r.teams) if (slot := r.assigned_slot(t, key))]
      if len(seats) > 4:
        seats = seats[:3] + [f"and {len(seats) - 3} more"]
      if seats:
        p.add_notices("### Assignments\n" + "\n".join(seats))
      p.add_row(self.go("Manage Assignments", s.child("assignments", key=key)))

  def lineup_selector(self, current, target, key=None):
    kind = lineup_kind(current)
    teams = self.r.lineup_ids(kind)
    if len(teams) < 2:
      return
    options = []
    for team in teams:
      slot = self.r.assigned_slot(team, key) if key else None
      count = sum(bool(k) for k in self.r.lineup(team))
      detail = f"Assigned • {slot}" if slot else f"{count} / {len(TEAMS[kind])} positions filled"
      options.append(option(team, lineup_title(team, self.r.titles.get(team, "")), detail, team == current))
    self.choose("Select " + TITLES[kind], options, target, remember=False)

  async def assignments(self):
    s, r, p = self.s, self.r, self.panel
    db.require(r.count(s.key), "This Holo is no longer in your Roster.")
    pub.heading(p, "Manage Assignments")
    p.add_text(f"## {character_label(s.key)}")
    p.add_separator()
    await self.picture(name(s.key), art.single, s.key, await art.owner_plate(self.i.user))
    p.add_notices("Select a position to review an assignment. Clear Position removes this Holo only from the selected lineup.")
    for kind in ("bridge", "club"):
      field_name = "selected_" + kind
      team = getattr(s, field_name)
      self.lineup_selector(team, lambda value, field=field_name: replace(s, **{field: value}), s.key)
      current = r.assigned_slot(team, s.key)
      crew = s.child("crew", team=team)

      def choose_position(slot, crew=crew):
        return crew.child("assignment", team=crew.team, slot=slot, key=s.key)

      self.choose("Select a Position for " + TITLES[kind], [
        option(slot, slot, name(k) if k else "Open", selected=slot == current)
        for slot, k in zip(TEAMS[kind], r.lineup(team))
      ], choose_position, label=lineup_title(team), remember=False)
      clear = self.update(s, "seat", team=team, slot=current, expected_key=s.key)
      discord.ui.Container.add_item(p, discord.ui.ActionRow(self.go("Clear Position", clear, disabled=not current)))

  async def crew(self):
    s, p, r = self.s, self.panel, self.r
    team = s.team
    kind = lineup_kind(team)
    keys = r.lineup(team)
    custom = r.titles.get(team, "").strip()
    if kind == "bridge" and s.preview_layout:
      await self.section_header(TITLES[kind], "Layout Preview")
      if any(keys):
        await self.picture("Bridge Crew layout", art.poster, keys, self.i.user.display_name, custom, team, keys=keys)
        self.post_title = lineup_title(team)
      else:
        p.add_notices("Assign a crew member to preview your Bridge Crew.")
      return
    await self.section_header(TITLES[kind])
    p.add_text("Different Variants of a Character can serve together. Each Variant can occupy one station. "
               "Use View Layout to preview your group portrait before posting." if kind == "bridge"
               else "Pin a Variant or follow its Prime. Different Variants of the same Character can join the Club.")
    p.add_separator()
    await self.picture(TITLES[kind], art.cast, team, keys, self.i.user.display_name, custom, keys=keys)
    self.choose("Select a Position", [option(slot, slot, name(k) if k else "Open") for slot, k in zip(TEAMS[kind], keys)],
                lambda slot: s.child("position", team=team, slot=slot))
    self.lineup_selector(team, lambda value: replace(s, team=value, picks={}))
    rename = self.prompt("Rename", "Leave blank to remove the custom name", r.titles.get(team, ""),
                         lambda t: self.update(s, "title", team=team, title=t), 32)
    number = len(r.lineup_ids(kind)) + 1
    full = number > LINEUP_LIMIT
    new_team = lineup_id(kind, min(number, LINEUP_LIMIT))
    create = self.update(replace(s, team=new_team, picks={}), "new_lineup", team=new_team)
    actions = [rename, self.go("New Crew" if kind == "bridge" else "New Club", create, PRIMARY, full)]
    if kind == "bridge":
      layout = s.child("crew", team=team, preview_layout=True)
      actions.append(self.go("View Layout", layout, disabled=not any(keys)))
    p.add_row(*actions)
    self.post_title = lineup_title(team)

  async def position(self):
    s, p, r = self.s, self.panel, self.r
    slots = TEAMS[lineup_kind(s.team)]
    keys = r.lineup(s.team)
    key = keys[slots.index(s.slot)]
    await self.section_header(TITLES[lineup_kind(s.team)], f"{lineup_title(s.team)} • {s.slot}")
    if not key:
      p.add_text("This position is open. Select a Holo from your collection to fill it.")
    else:
      status = "Pinned Variant" if r.teams[s.team][s.slot]["pin"] else "Follows Prime"
      p.add_text(f"**{name(key)}**\n\n-# {status}")
      p.add_text("Select **Choose Holo** to pin a Variant or follow its Prime. "
                 "You can also swap positions or clear this assignment.")
      await self.picture(name(key), art.single, key, await art.owner_plate(self.i.user))
    self.choose("Select a Position to Swap", [option(slot, slot, name(k) if k else "Open") for slot,k in zip(slots, keys)
                                   if slot != s.slot and (key or k)],
                lambda v: self.update(s.back, "swap", team=s.team, slot=s.slot, other=v), remember=False)
    p.add_row(self.go("Clear Position", self.update(s.back, "seat", team=s.team, slot=s.slot), disabled=not key),
              self.go("Choose Holo", s.child("grid", by_character=True, team=s.team, slot=s.slot, mode="owned"), PRIMARY, not r.copies))

  async def assignment(self):
    s, p = self.s, self.panel
    await self.section_header(TITLES[lineup_kind(s.team)], f"{lineup_title(s.team)} • {s.slot}")
    p.add_text(name(s.key))
    await self.picture(name(s.key), art.single, s.key, await art.owner_plate(self.i.user))
    if s.back.kind == "crew" and self.r.lineup(s.team)[TEAMS[lineup_kind(s.team)].index(s.slot)]:
      current_key = self.r.lineup(s.team)[TEAMS[lineup_kind(s.team)].index(s.slot)]
      p.add_notices(f"**{s.slot}** is currently occupied by **{name(current_key)}**.")
    assign = partial(self.update, s.ancestor("crew"), "seat", team=s.team, slot=s.slot, key=s.key)
    choices = [("Pin This Variant", True, s.key)]
    p.add_text("**Pin This Variant** keeps this exact Holo in the position. **Follow Prime** updates the assignment when you change this Character's Prime.")
    prime = self.r.prime.get(family(s.key))
    if prime:
      p.add_text(f"**Current Prime:** {name(prime)}")
      choices.append(("Follow Prime", False, prime))

    controls = []
    current = self.r.lineup(s.team)[TEAMS[lineup_kind(s.team)].index(s.slot)]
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
