from views.shared.notification_dms import send_notification
from functools import partial
from pathlib import Path

from views.shared.components import BadgeContainer
import discord

from views.shared.loading import loading_page, show_loading

from common.db import get_user
from common.logs import logger
from views.crystals.components import ART, OpenCrystalHub, PrivateView, destination, directions, rarity_label
from queries import crystal_trades as trades
from queries.trade_transactions import TradeConflict


ART_DIR = Path("images/trades/assets")
SCREEN_ART = {
  "offer": ART / "offer.png",
  "request": ART / "request.png",
  "pending": ART / "draft.png",
  "active": ART_DIR / "crystals_notice.gif",
  "complete": ART_DIR / "crystals_trade_successful.gif",
}
ICON_DIR = Path("images/templates/crystals/icons")
TITLES = {"pending": "Crystal Trade Draft", "active": "Crystal Trade Offer", "complete": "Crystal Trade Complete",
          "declined": "Crystal Trade Declined", "canceled": "Crystal Trade Canceled"}
SIDE_TITLES = {"offer": "Offered", "request": "Requested"}
PAGE_SIZE = trades.MAX_TYPES_PER_SIDE
TRADE_UI_TIMEOUT = 5 * 60
INCOMING_HINT = "-# Open `/crystals` → **Crystal Trading** to review incoming offers or start your own."
PUBLIC_REVIEW_ID = "crystals:trade:review"


def grouped(rows, side):
  groups = {}
  for row in rows:
    if row["side"] == side:
      entry = groups.setdefault(row["crystal_type_id"], {**row, "quantity": 0})
      entry["quantity"] += 1
  return list(groups.values())


def line(entry):
  return f"### {entry['emoji'] or ''} **{entry['name']}** ×{entry['quantity']} · {entry['rarity']}"


def participants(trade):
  return f"From <@{trade['requestor_id']}> to <@{trade['requestee_id']}>"


def hint(trade, sender):
  if trade["status"] == "pending":
    return "Offer Crystals from your inventory or request Crystals from your partner."
  if trade["status"] == "active":
    return "Waiting for the recipient to review this offer." if sender else "**Offered** is what you'll receive. **Requested** is what you'll give."
  if trade["unavailable_crystal_id"]:
    return trades.closed_reason(trade)
  return {"complete": "Ownership has been transferred.", "declined": "The recipient declined this offer.",
          "canceled": "The sender withdrew this trade."}[trade["status"]]


def trade_notice(message):
  return discord.Embed(title="Crystal Trading", description=message, color=discord.Color.orange())


def status_receipt(trade):
  status = trade["status"]
  if status == "active":
    title = "Crystal Trade Sent"
    detail = f"Your offer was sent to <@{trade['requestee_id']}>."
  else:
    title = TITLES[status]
    detail = trades.closed_reason(trade) if trade.get("unavailable_crystal_id") else None
  return discord.Embed(title=title, description=detail, color=discord.Color.teal())


def add_button(row, label, callback, style=discord.ButtonStyle.secondary, disabled=False):
  button = discord.ui.Button(label=label, style=style, disabled=disabled)
  button.callback = callback
  row.add_item(button)


def add_art(container, files, status):
  art = SCREEN_ART.get(status)
  if art and art.is_file():
    files.append(discord.File(art))
    container.add_gallery(discord.MediaGalleryItem(url=f"attachment://{art.name}", description=f"Crystal {status.title()}" if status in SIDE_TITLES else TITLES[status]))


def side_page(rows, side):
  if side == "offer":
    return 1
  offer_count = len(grouped(rows, "offer"))
  return 1 + max(1, (offer_count + PAGE_SIZE - 1) // PAGE_SIZE)


def selectable_inventory(inventory, rows, side):
  selected = {r["crystal_type_id"] for r in rows if r["side"] == side}
  return [item for item in inventory if item["side"] == side
          and (len(selected) < trades.MAX_TYPES_PER_SIDE or item["id"] in selected)]


class TradeControls(PrivateView):
  def __init__(self, actor, trade, picks=None):
    super().__init__(actor, timeout=TRADE_UI_TIMEOUT)
    self.picks = picks if picks is not None else {}
    self.command = "crystals trade outgoing" if self.actor == trade["requestor_id"] else "crystals trade incoming"

  async def interaction_check(self, interaction):
    if not await super().interaction_check(interaction):
      return False
    await show_loading(self, interaction)
    self.target = await destination(interaction, self.command)
    if not self.target:
      await self.return_to(interaction, "hub")
      return False
    return True

  @loading_page
  async def back(self, interaction):
    if self.command.endswith("incoming") and "inbox" in self.picks:
      from views.crystals.hub import CrystalHubView
      await self.swap(interaction, await CrystalHubView.build(interaction, self.picks["inbox"]))
      return
    await self.return_to(interaction, "inbox" if self.command.endswith("incoming") else "trading")


class CrystalTradeView(TradeControls):
  def __init__(self, actor, trade, rows, page=0, inventory=(), picks=None):
    super().__init__(actor, trade, picks)
    self.trade = trade
    self.signature = trades.terms(rows)
    self.rows = rows
    pages = [("home", [])]
    sides = {side: grouped(rows, side) for side in SIDE_TITLES}
    for side, entries in sides.items():
      for index in range(0, max(1, len(entries)), PAGE_SIZE):
        pages.append((side, entries[index:index + PAGE_SIZE]))
    self.page = max(0, min(page, len(pages) - 1))
    side, entries = pages[self.page]
    sender = self.actor == trade["requestor_id"]
    container = BadgeContainer(color=discord.Color.teal().value)
    title = TITLES[trade["status"]]
    container.add_item(discord.ui.TextDisplay(f"# {title}\n{participants(trade)}"))
    container.add_item(discord.ui.Separator())
    editing = sender and trade["status"] == "pending"
    self.side = side
    if side == "home" or trade["status"] == "pending":
      add_art(container, self.files, side if trade["status"] == "pending" and side != "home" else trade["status"])
    if side == "home":
      for direction, items in sides.items():
        sample = " · ".join(f"{r['name']} ×{r['quantity']}" for r in items[:PAGE_SIZE]) or "None"
        if len(items) > PAGE_SIZE:
          sample += f" · +{len(items) - PAGE_SIZE} more types"
        container.add_item(discord.ui.TextDisplay(f"**{SIDE_TITLES[direction]}** · {sample}"))
      container.add_item(discord.ui.TextDisplay(hint(trade, sender)))
    else:
      who = trade["requestor_id"] if side == "offer" else trade["requestee_id"]
      container.add_item(discord.ui.TextDisplay(f"## {SIDE_TITLES[side]}\nFrom <@{who}>"))
      container.add_separator()
      remove_options = []
      for entry in entries:
        detail = discord.ui.TextDisplay("\n".join(filter(None, (line(entry), entry.get("description")))))
        icon = ICON_DIR / (entry["icon"] or "")
        if icon.is_file():
          filename = f"crystal_{entry['crystal_type_id']}{icon.suffix}"
          self.files.append(discord.File(icon, filename=filename))
          section = discord.ui.Section(detail)
          section.set_thumbnail(url=f"attachment://{filename}", description=entry["name"])
          container.add_item(section)
        else:
          container.add_item(detail)
        if sender and trade["status"] == "pending":
          type_id = entry["crystal_type_id"]
          remove_options.append(discord.SelectOption(label=f"{entry['name']:.80} ×{entry['quantity']}", value=str(type_id)))
      if remove_options:
        remove = discord.ui.Select(placeholder="Remove a Crystal from the draft", options=remove_options)
        remove.callback = self.remove_type
        container.add_row_with_separator_below(remove)
      if not entries:
        container.add_item(discord.ui.TextDisplay("None"))

    if editing and side == "home":
      select = discord.ui.Select(placeholder="Choose to Offer or Request", options=[
        discord.SelectOption(label="Offer", value="offer", default=self.picks.get("side") == "offer", description="Choose Crystals from your inventory"),
        discord.SelectOption(label="Request", value="request", default=self.picks.get("side") == "request", description="Choose Crystals from your partner's inventory"),
      ])
      select.callback = self.choose_side
      container.add_item(discord.ui.Separator())
      container.add_item(discord.ui.ActionRow(select))
    elif editing:
      container.add_item(discord.ui.TextDisplay(
        f"{len(sides[side])}/{trades.MAX_TYPES_PER_SIDE} types · Up to {trades.MAX_COPIES_PER_TYPE} copies per type"
      ))
      tiers = {item["rarity_rank"]: item["tier"] for item in selectable_inventory(inventory, rows, side)}
      if tiers:
        options = [discord.SelectOption(label=rarity_label(tier), value=str(rank), default=self.picks.get(side) == rank)
                   for rank, tier in sorted(tiers.items())]
        select = discord.ui.Select(placeholder="Choose a tier…", options=options)
        select.callback = self.choose_tier
        container.add_item(discord.ui.Separator())
        container.add_item(discord.ui.ActionRow(select))
      else:
        container.add_notices("No Crystals available on this side.")
      nav = discord.ui.ActionRow()
      if self.page > 0 and pages[self.page - 1][0] == side:
        add_button(nav, "Previous", self.previous)
      if self.page + 1 < len(pages) and pages[self.page + 1][0] == side:
        add_button(nav, "Next", self.next)
      other_side = "request" if side == "offer" else "offer"
      add_button(nav, f"Go to {other_side.title()}", partial(self.open_side, side=other_side))
      add_button(nav, "Review Draft", self.home, discord.ButtonStyle.primary)

      container.add_item(discord.ui.Separator())
      container.add_item(nav)
      side_pages = [i for i, (direction, _) in enumerate(pages) if direction == side]
      if len(side_pages) > 1:
        container.add_page_count(self.page - side_pages[0], len(side_pages))
    else:
      nav = discord.ui.ActionRow()
      add_button(nav, "Previous", self.previous, disabled=self.page == 0)
      add_button(nav, "Next", self.next, disabled=self.page == len(pages) - 1)
      container.add_item(discord.ui.Separator())
      container.add_item(nav)
      container.add_page_count(self.page, len(pages))
    self.destination_note = None
    if side == "home" and (editing or (not sender and trade["status"] == "active")):
      self.destination_note = discord.ui.TextDisplay("Review both sides before posting.")
      container.add_separator()
      container.add_item(self.destination_note)
    actions = discord.ui.ActionRow()
    if sender and side == "home" and (trade["status"] == "active" or editing):
      add_button(actions, "Cancel Trade", self.cancel_offer, discord.ButtonStyle.danger)
      if trade["status"] == "pending":
        if not rows:
          container.add_text("-# Add an offered or requested Crystal to enable `Send Trade`.")
        add_button(actions, "Send Trade", self.send_offer, discord.ButtonStyle.primary, disabled=not rows)
    elif not sender and side == "home" and trade["status"] == "active":
      add_button(actions, "Decline", self.decline_offer, discord.ButtonStyle.danger)
      add_button(actions, "Accept", self.accept_offer, discord.ButtonStyle.success)
    if actions.children:
      container.add_item(discord.ui.Separator())
      container.add_item(actions)
    self.nav(container, self.home if side != "home" else self.back)
    self.add_item(container)

  def show_destination(self, channel):
    if self.destination_note is not None:
      action = "Send Trade" if self.trade["status"] == "pending" else "Accept"
      self.destination_note.content = f"-# `{action}` posts the trade in {channel.mention}."

  async def display(self, interaction):
    target = await destination(interaction, self.command)
    if not target:
      await self.return_to(interaction, "hub", notice=directions(self.command))
      return
    self.show_destination(target)
    await super().display(interaction)

  async def home(self, interaction):
    await self.navigate(interaction, -self.page)

  async def choose_side(self, interaction):
    await self.open_side(interaction, side=interaction.data["values"][0])

  @loading_page
  async def open_side(self, interaction, *, side):
    self.picks["side"] = side
    trade, rows = await trades.get_trade(self.trade["id"], self.actor)
    await self.replace(interaction, trade, rows, side_page(rows, side))

  @loading_page
  async def choose_tier(self, interaction):
    rank = int(interaction.data["values"][0])
    self.picks[self.side] = rank
    await open_picker(interaction, self.trade["id"], self.side, rank, picks=self.picks)
    self.stop()

  @loading_page
  async def navigate(self, interaction, delta):
    trade, rows = await trades.get_trade(self.trade["id"], self.actor)
    await self.replace(interaction, trade, rows, self.page + delta)

  async def replace(self, interaction, trade, rows, page=0):
    view = await build_review(self.actor, trade, rows, page, picks=self.picks)
    await self.swap(interaction, view)

  async def remove_type(self, interaction):
    side = self.side
    type_id = int(interaction.data["values"][0])
    reviewed_ids = tuple(r["instance_id"] for r in self.rows if r["side"] == side and r["crystal_type_id"] == type_id)
    try:
      trade, rows = await trades.remove_type(self.trade["id"], interaction.user.id, side, type_id, reviewed_ids)
    except TradeConflict as exc:
      trade, rows = await trades.get_trade(self.trade["id"], interaction.user.id)
      await self.replace(interaction, trade, rows)
      await interaction.followup.send(embed=trade_notice(str(exc)), ephemeral=True)
      return
    await self.replace(interaction, trade, rows, side_page(rows, side))

  async def previous(self, interaction):
    await self.navigate(interaction, -1)

  async def next(self, interaction):
    await self.navigate(interaction, 1)

  async def apply(self, interaction, action):
    try:
      trade, rows, changed = await trades.act_on_trade(self.trade["id"], self.actor, action, self.signature)
    except TradeConflict as exc:
      await self.return_to(interaction, "trading", notice=str(exc))
      return
    if trade.get("canceled_trades"):
      interaction.client.dispatch("crystal_trades_unavailable", trade["canceled_trades"])
    links, failed = await announce(interaction, trade, rows, action, self.target) if changed else ([], False)
    receipt = PrivateView(self.actor, timeout=TRADE_UI_TIMEOUT)
    panel = BadgeContainer(color=discord.Color.teal().value)
    panel.add_text(f"# {status_receipt(trade).title}\n{participants(trade)}")
    for side, label in SIDE_TITLES.items():
      detail = " · ".join(f"{r['name']} ×{r['quantity']}" for r in grouped(rows, side))
      panel.add_text(f"**{label}** · {detail or 'None'}")
    if not changed:
      panel.add_notices(trades.closed_reason(trade))
    if failed:
      panel.add_notices(f"The trade was saved. Discord accepted {len(links)} public posts before posting failed.")
    for index, url in enumerate(links, 1):
      label = f"Part {index}" if len(links) > 1 else "Your trade"
      panel.add_text(f"{label} was posted at {url}")
    receipt.receipt_nav(panel, partial(receipt.return_to, section="trading"), "Back to Crystal Trading")
    receipt.add_item(panel)
    await self.swap(interaction, receipt)

  async def send_offer(self, interaction):
    await self.apply(interaction, "send")

  async def accept_offer(self, interaction):
    await self.apply(interaction, "accept")

  async def decline_offer(self, interaction):
    await self.apply(interaction, "decline")

  async def cancel_offer(self, interaction):
    await self.apply(interaction, "cancel")


async def build_review(actor, trade, rows, page=0, *, picks=None):
  inventory = ()
  if trade["status"] == "pending" and page and str(actor) == trade["requestor_id"]:
    inventory = await trades.draft_inventory(trade["id"], actor)
  return CrystalTradeView(actor, trade, rows, page, inventory, picks)


async def open_picker(interaction, trade_id, side, rank, type_id=None, page=0, *, picks=None):
  actor = interaction.user.id
  trade, rows = await trades.get_trade(trade_id, actor)
  if trade["status"] != "pending" or trade["requestor_id"] != str(actor):
    view = await build_review(actor, trade, rows, picks=picks)
    await view.display(interaction)
    return
  inventory = await trades.draft_inventory(trade_id, actor)
  items = [item for item in selectable_inventory(inventory, rows, side) if item["rarity_rank"] == rank]
  view = InventoryPicker(actor, trade, rows, side, rank, items, type_id, page, picks)
  await view.display(interaction)


class InventoryPicker(TradeControls):
  def __init__(self, actor, trade, rows, side, rank, items, type_id, page, picks=None):
    super().__init__(actor, trade, picks)
    self.trade_id = trade["id"]
    self.side = side
    self.rank = rank
    self.type_id = type_id
    self.type_page = page
    self.reviewed_ids = tuple(sorted(r["instance_id"] for r in rows
                                     if r["side"] == side and r["crystal_type_id"] == type_id))
    owner = trade[trades.SIDES[side][1]]
    tier = items[0]["tier"] if items else "Inventory"
    panel = BadgeContainer(color=discord.Color.teal().value)
    panel.add_item(discord.ui.TextDisplay(f"# {side.title()} Crystals · {tier}\nInventory of <@{owner}>"))
    panel.add_separator()
    add_art(panel, self.files, side)
    item = next((entry for entry in items if entry["id"] == type_id), None)
    count = len(items) if type_id is None else (min(item["quantity"], trades.MAX_COPIES_PER_TYPE) if item else 0)
    last = max(0, (count - 1) // 25)
    self.page = max(0, min(page, last))
    start = self.page * 25
    if count:
      if type_id is None:
        options = [discord.SelectOption(label=entry["name"][:100], value=str(entry["id"]),
                                        default=entry["id"] == self.picks.get((side, rank)),
                                        description=f"{entry['quantity']} available")
                   for entry in items[start:start + 25]]
        select = discord.ui.Select(placeholder="Choose a Crystal…", options=options)
        select.callback = self.choose_type
      else:
        panel.add_item(discord.ui.TextDisplay(
          f"**{item['name']}** · {item['quantity']} available · {len(self.reviewed_ids)} in draft\n"
          "Choose how many copies of this Crystal to include."
        ))
        options = [discord.SelectOption(label=str(n), value=str(n), default=n == len(self.reviewed_ids))
                   for n in range(start + 1, min(count, start + 25) + 1)]
        select = discord.ui.Select(placeholder="Set quantity…", options=options)
        select.callback = self.save
      panel.add_item(discord.ui.Separator())
      panel.add_item(discord.ui.ActionRow(select))
    else:
      panel.add_notices("This selection is no longer available.")
    if last:
      nav = discord.ui.ActionRow()
      add_button(nav, "Previous", partial(self.flip, page=self.page - 1), disabled=self.page == 0)
      add_button(nav, "Next", partial(self.flip, page=self.page + 1), disabled=self.page == last)
      if last > 1:
        add_button(nav, "Last", partial(self.flip, page=last), disabled=self.page == last)
      panel.add_item(discord.ui.Separator())
      panel.add_item(nav)
      panel.add_page_count(self.page, last + 1)
    review = discord.ui.ActionRow()
    add_button(review, "Review Draft", partial(self.review, home=True), discord.ButtonStyle.primary)
    panel.add_item(review)
    self.nav(panel, self.back_to_types if type_id is not None else self.review)
    self.add_item(panel)

  @loading_page
  async def browse(self, interaction, type_id, page=0):
    await open_picker(interaction, self.trade_id, self.side, self.rank, type_id, page, picks=self.picks)
    self.stop()

  async def flip(self, interaction, *, page):
    await self.browse(interaction, self.type_id, page)

  async def back_to_types(self, interaction):
    await self.browse(interaction, None, self.type_page)

  async def choose_type(self, interaction):
    selected = int(interaction.data["values"][0])
    self.picks[self.side, self.rank] = selected
    await self.browse(interaction, selected, self.page)

  async def review(self, interaction, *, home=False):
    await self.show_review(interaction, *await trades.get_trade(self.trade_id, self.actor), home=home)

  async def show_review(self, interaction, trade, rows, *, home=False):
    page = 0 if home or trade["status"] != "pending" else side_page(rows, self.side)
    view = await build_review(self.actor, trade, rows, page, picks=self.picks)
    await self.swap(interaction, view)

  async def save(self, interaction):
    quantity = int(interaction.data["values"][0])
    try:
      result = await trades.set_quantity(self.trade_id, self.actor, self.side, self.type_id, quantity,
                                         reviewed_ids=self.reviewed_ids)
    except TradeConflict as exc:
      await self.show_review(interaction, *await trades.get_trade(self.trade_id, self.actor))
      await interaction.followup.send(embed=trade_notice(str(exc)), ephemeral=True)
      return
    await self.show_review(interaction, *result)


class PublicOfferReview(discord.ui.View):
  def __init__(self):
    super().__init__(timeout=None)

  @discord.ui.button(label="Review Offer", style=discord.ButtonStyle.primary, custom_id=PUBLIC_REVIEW_ID)
  async def open(self, button, interaction):
    await interaction.response.defer(ephemeral=True, invisible=False)
    if interaction.message.embeds:
      # Offers posted before the Components V2 layout stored the ID in the title.
      trade_id = int(interaction.message.embeds[0].title.rsplit("#", 1)[1])
    else:
      trade_id = interaction.message.components[0].get_component(PUBLIC_REVIEW_ID).id
    try:
      trade, rows = await trades.get_trade(trade_id, interaction.user.id)
    except TradeConflict as exc:
      await interaction.followup.send(embed=trade_notice(str(exc)), ephemeral=True)
      return
    await send_review(interaction, interaction.user.id, trade, rows)


def receipt_parts(trade, rows, detail, labels, footer="", *, public=False, message_link=""):
  header = f"# {TITLES[trade['status']]}"
  # Reserve space for both side headings and the optional footer on every page.
  fixed_text = header + detail + footer + message_link + "".join(f"## {label}" for label in labels.values())
  limit = 4000 - len(fixed_text.encode("utf-16-le")) // 2
  pages = [[]]
  used = 0
  for side, label in labels.items():
    for entry in grouped(rows, side) or [None]:
      text = "None"
      if entry:
        text = f"### {entry['emoji'] or ''} {entry['name']} (*x{entry['quantity']}*)"
        if entry["description"]:
          text += f"\n{entry['description']}"
      # Keep even an unusually long catalog description across continuation pages.
      while text:
        room = limit - used
        piece = text.encode("utf-16-le")[:room * 2].decode("utf-16-le", errors="ignore")
        if len(pages[-1]) == (9 if public else 8) or not piece or (piece != text and pages[-1]):
          pages.append([])
          used = 0
          continue
        pages[-1].append((label, piece, entry))
        used += len(piece.encode("utf-16-le")) // 2
        text = text[len(piece):]
        entry = None

  for index, page in enumerate(pages):
    panel = BadgeContainer(color=discord.Color.teal().value)
    panel.add_item(discord.ui.TextDisplay(header))
    panel.add_item(discord.ui.Separator())
    panel.add_item(discord.ui.TextDisplay(detail))
    files = []
    if public and index == 0:
      add_art(panel, files, trade["status"])
    last_label = None
    for label, text, entry in page:
      if label != last_label:
        panel.add_item(discord.ui.Separator())
        panel.add_item(discord.ui.TextDisplay(f"## {label}"))
        last_label = label
      item = discord.ui.TextDisplay(text)
      icon = ICON_DIR / (entry["icon"] or "") if entry else None
      if icon and icon.is_file():
        filename = f"crystal_{len(files)}{icon.suffix}"
        files.append(discord.File(icon, filename=filename))
        thumb = discord.ui.Thumbnail(url=f"attachment://{filename}", description=entry["name"])
        item = discord.ui.Section(item, accessory=thumb)
      panel.add_item(item)
    if index == len(pages) - 1:
      # Nine thumbnail sections with both headings and artwork leave room for the launcher only.
      hint_text = "" if public and len(page) == 9 else footer
      for text in filter(None, (hint_text, message_link)):
        panel.add_item(discord.ui.Separator())
        panel.add_item(discord.ui.TextDisplay(text))
    if public:
      panel.add_row(OpenCrystalHub())
    yield discord.ui.DesignerView(panel, timeout=None, store=False), files


async def announce(interaction, trade, rows, action, channel):
  if action == "cancel" and trade["previous_status"] == "pending":
    return [], False
  recipient = trade["requestee_id"] if action in ("send", "cancel") else trade["requestor_id"]
  links = []
  failed = False
  if action in ("send", "accept"):
    footer = INCOMING_HINT if action == "send" else ""
    for view, files in receipt_parts(trade, rows, participants(trade), SIDE_TITLES, footer, public=True):
      try:
        message = await channel.send(view=view, files=files, allowed_mentions=discord.AllowedMentions.none())
      except discord.HTTPException:
        logger.exception("Discord rejected a Crystal trade announcement")
        failed = True
        break
      links.append(message.jump_url)

  if action == "send":
    detail = f"<@{trade['requestor_id']}> sent you a Crystal Offer."
  elif action == "accept":
    detail = f"<@{trade['requestee_id']}> accepted your offer. The Crystals have been transferred."
  elif action == "decline":
    detail = f"<@{trade['requestee_id']}> declined your offer."
  else:
    detail = f"<@{trade['requestor_id']}> withdrew the offer."
  footer = INCOMING_HINT if action == "send" else ""
  try:
    await notify_trader(interaction.client, recipient, trade, rows, detail, footer, message_link=links[0] if links else "")
  except discord.HTTPException:
    logger.exception("Discord rejected the trader notification")
  return links, failed


async def notify_trader(bot, recipient, trade, rows, detail, footer="", *, message_link=""):
  user = await get_user(int(recipient))
  if not user or not user["receive_notifications"]:
    return
  giving, receiving = {
    "active": ("You would give", "You would receive"),
    "complete": ("You gave", "You received"),
    "declined": ("You would have given", "You would have received"),
    "canceled": ("You would have given", "You would have received"),
  }[trade["status"]]
  sender = str(recipient) == str(trade["requestor_id"])
  labels = {"offer": giving if sender else receiving, "request": receiving if sender else giving}
  try:
    target = bot.get_user(int(recipient)) or await bot.fetch_user(int(recipient))
    for view, files in receipt_parts(trade, rows, detail, labels, footer, message_link=message_link):
      await send_notification(target, "crystal_trade", view=view, files=files)
  except (discord.Forbidden, discord.NotFound):
    pass


async def notify_unavailable(bot, canceled):
  for row in canceled:
    # A draft is private until its sender explicitly sends it.
    recipients = [row["requestor_id"]]
    if row["status"] == "active":
      recipients.append(row["requestee_id"])
    trade, rows = await trades.get_trade(row["trade_id"], row["requestor_id"])
    detail = (f"{participants(row)}\n**{row['name']}** is no longer available "
              "from its original owner.")
    for recipient in recipients:
      await notify_trader(bot, recipient, trade, rows, detail)


async def send_review(ctx, actor, trade, rows):
  if trade["status"] in ("pending", "active"):
    view = await build_review(actor, trade, rows)
    target = await destination(ctx, view.command)
    if not target:
      await ctx.followup.send(embed=trade_notice(directions(view.command)), ephemeral=True)
      return
    view.show_destination(target)
    view.message = await ctx.followup.send(view=view, files=view.files, ephemeral=True, wait=True)
  else:
    await ctx.followup.send(embed=status_receipt(trade), ephemeral=True)
