import random
from dataclasses import dataclass, replace
from functools import partial

import discord

from views.shared.loading import check_navigation, loading_page

from queries.trade import db_get_active_requestor_trade, db_get_trade_offered_badge_instances, db_get_trade_requested_badge_instances, save_badge_selections
from queries.trade_transactions import TradeConflict
from queries.wishlist_trades import MAX_BADGES_PER_SIDE
from views.shared.components import BADGE_ACCENT
from views.badges.cards import BadgeContainer
from views.badges.hub import ACTION_NAMES, BANNERS, BadgeSearchModal, PAGE_SIZE, PrivateControls, button, destination_for, send_badge_confirmation
from services.badges.trading import trade_badge_choices
from services.badges.prestige import PRESTIGE_TIERS, unlocked_prestige_tiers
from utils.string_utils import strip_bullshit


class TradeChannelView(PrivateControls, discord.ui.DesignerView):
  """Choose a trading partner in the private Bazaar interface."""
  def __init__(self, cog, user_id):
    super().__init__(timeout=600)
    self.cog = cog
    self.user_id = user_id
    self.busy = False
    card = BadgeContainer(color=BADGE_ACCENT)
    card.add_text("# Start a Trade")
    card.add_separator()
    self.banner = discord.File(BANNERS / "actions/start.png")
    card.add_gallery(discord.MediaGalleryItem(url="attachment://start.png"))
    card.add_text("Choose a crewmate to start your draft.")
    self.partner_menu = discord.ui.Select(select_type=discord.ComponentType.user_select, placeholder="Choose Your Trading Partner")
    self.partner_menu.callback = self.open
    card.add_row(self.partner_menu)
    card.add_hub_links(self, self.user_id)
    card.add_row(button("Close", self.close))
    self.add_item(card)

  async def open(self, interaction):
    await interaction.response.defer(ephemeral=True, invisible=False)
    try:
      destination = await destination_for(interaction, "trade start", posting=True)
      if not destination:
        await send_badge_confirmation(interaction, "trading", discord.Embed(title="Trading is unavailable here."))
        return
      partner_id = int(interaction.data["values"][0])
      partner = interaction.guild.get_member(partner_id) or await interaction.guild.fetch_member(partner_id)
      if await self.cog._is_trade_initialization_valid(interaction, partner):
        await TradeDraftView.open_new(self.cog, interaction, partner)
        await self.private_message.delete()
        self.stop()
    finally:
      self.busy = False

  async def on_timeout(self):
    if self.private_message:
      try:
        await self.private_message.delete()
      except discord.NotFound:
        pass


@dataclass(frozen=True)
class DraftChoices:
  tier: int
  offer: tuple[tuple[str, int], ...] = ()
  request: tuple[tuple[str, int], ...] = ()
  side: str = ""
  matches: bool = True


class TradeDraftView(PrivateControls, discord.ui.DesignerView):
  def __init__(self, cog, user_id, partner, choices, draft=None, *, query="", page=0):
    super().__init__(timeout=600)
    self.cog = cog
    self.user_id = user_id
    self.partner = partner
    self.choices = choices
    self.draft = draft
    self.query = query
    self.page = page
    self.options = []
    self.busy = False
    self.card = BadgeContainer(color=BADGE_ACCENT)
    self.add_item(self.card)

  @classmethod
  async def open_new(cls, cog, interaction, partner):
    tiers = await cls.shared_tiers(interaction.user.id, partner.id)
    view = cls(cog, interaction.user.id, partner, DraftChoices(tier=tiers[-1]))
    await view.render(tiers)
    view.private_message = await interaction.followup.send(view=view, file=view.banner, ephemeral=True, wait=True)

  @classmethod
  async def open_pending(cls, cog, interaction, *, expected_id=None):
    draft = await db_get_active_requestor_trade(interaction.user.id)
    if (not draft or draft["status"] != "pending"
        or (expected_id is not None and str(draft["id"]) != str(expected_id))):
      await send_badge_confirmation(interaction, "trading", discord.Embed(title="No Pending Draft", description="Open your outgoing trade to check its status."))
      return
    partner = await interaction.guild.fetch_member(int(draft["requestee_id"]))
    tiers = await cls.shared_tiers(interaction.user.id, partner.id)
    if draft["prestige_level"] not in tiers:
      await send_badge_confirmation(interaction, "trading", discord.Embed(title="This tier is no longer available for this trade."))
      return
    view = cls(cog, interaction.user.id, partner, DraftChoices(tier=draft["prestige_level"]), draft)
    await view.render(tiers)
    view.private_message = await interaction.followup.send(view=view, file=view.banner, ephemeral=True, wait=True)

  @staticmethod
  async def shared_tiers(actor_id, partner_id):
    own = await unlocked_prestige_tiers(actor_id)
    other = await unlocked_prestige_tiers(partner_id)
    return tuple(tier for tier in own if tier in other)

  async def render(self, tiers):
    choice = self.choices
    action = "propose" if self.draft else "start"
    self.card.add_text(f"# {ACTION_NAMES[action]}")
    self.card.add_separator()
    self.banner = discord.File(BANNERS / "actions" / f"{action}.png")
    self.card.add_gallery(discord.MediaGalleryItem(url=f"attachment://{self.banner.filename}", description=ACTION_NAMES[action]))
    self.card.add_text(f"**Trading Partner:** {self.partner.mention}")
    current = {"offer": [], "request": []}
    if self.draft:
      current["offer"] = await db_get_trade_offered_badge_instances(self.draft)
      current["request"] = await db_get_trade_requested_badge_instances(self.draft)
      for side, title in (("offer","Already Offered"), ("request","Already Requested")):
        self.card.add_text(f"**{title}:** " + (", ".join(row["badge_name"] for row in current[side]) or "None"))
    self.remaining = {side: MAX_BADGES_PER_SIDE - len(rows) for side, rows in current.items()}
    if choice.side:
      await self.render_picker()
      self.card.add_separator()
      self.card.add_disabled_help()
      self.card.add_hub_links(self, self.user_id, prestige=choice.tier)
      self.card.add_row(button("⬅️ Back", partial(self.browse, side="")), button("Close", self.close))
      return
    if self.draft or len(tiers) == 1:
      self.card.add_text(f"**Prestige Tier:** {PRESTIGE_TIERS[choice.tier]}")
    else:
      menu = discord.ui.Select(placeholder="Choose a Shared Prestige Tier", options=[
        discord.SelectOption(label=PRESTIGE_TIERS[tier], value=str(tier), default=choice.tier == tier) for tier in tiers])
      menu.callback = self.select_tier
      self.card.add_row(menu)
    self.card.add_separator()
    self.card.add_text(f"**Adding to Offer:** {', '.join(n for n, _ in choice.offer) or 'None selected'}\n"
                       f"**Adding to Request:** {', '.join(n for n, _ in choice.request) or 'None selected'}")
    pending = [(side, name, value) for side in ("offer", "request") for name, value in getattr(choice, side)]
    if pending:
      menu = discord.ui.Select(placeholder="Remove a selected badge", options=[
        discord.SelectOption(label=f"{side.title()} • {name}"[:100], value=str(i))
        for i, (side, name, _) in enumerate(pending)
      ])

      async def remove(interaction):
        side, _, value = pending[int(interaction.data["values"][0])]
        kept = tuple(pair for pair in getattr(choice, side) if pair[1] != value)
        await self.go(interaction, choices=replace(choice, **{side: kept}))

      menu.callback = remove
      self.card.add_row(menu)
    self.card.add_row(button("Choose Offer", partial(self.browse, side="offer")),
                      button("Choose Request", partial(self.browse, side="request")))
    self.card.add_row(button(f"Wishlist Matches: {'On' if choice.matches else 'Off'}",
                             partial(self.go, choices=replace(choice, matches=not choice.matches))))
    self.card.add_separator()
    ready = bool(choice.offer or choice.request) if self.draft else bool(choice.offer)
    self.card.add_row(button("Add to Trade" if self.draft else "Create Draft", self.submit,
                             style=discord.ButtonStyle.primary, disabled=not ready))
    self.card.add_disabled_help()
    self.card.add_hub_links(self, self.user_id, prestige=choice.tier)
    self.card.add_row(button("Close", self.close))

  async def render_picker(self):
    choice = self.choices
    if getattr(choice, choice.side):
      names = ", ".join(name for name, _ in getattr(choice, choice.side))
      self.card.add_text(f"**{choice.side.title()}:** {names}\nChoose **Back** to keep these selections and edit either side.")
    entries = await trade_badge_choices(self.user_id, self.partner.id, choice.tier, choice.side,
                                        draft=self.draft, matches=choice.matches)
    if self.query:
      needle = strip_bullshit(self.query.casefold())
      entries = [entry for entry in entries if needle in strip_bullshit(entry[0].casefold())]
      self.card.add_text(f"**Filter:** {discord.utils.escape_markdown(self.query)}")
    pages = max(1, (len(entries) + PAGE_SIZE - 1) // PAGE_SIZE)
    self.page = min(max(0, self.page), pages - 1)
    self.options = entries[self.page * PAGE_SIZE:(self.page + 1) * PAGE_SIZE]
    kept = [item for item in getattr(choice, choice.side) if item not in self.options]
    limit = min(len(self.options), self.remaining[choice.side] - len(kept))
    if limit > 0:
      label = "Choose Filtered Badges" if self.query else "Choose Badges"
      label += f" to {choice.side.title()}"
      menu = discord.ui.Select(min_values=0, max_values=limit, placeholder=label, options=[
        discord.SelectOption(label=name[:100], value=str(i), default=self.options[i] in getattr(choice, choice.side)) for i, (name, _) in enumerate(self.options)])
      menu.callback = self.pick
      self.card.add_row(menu)
    else:
      self.card.add_text("No eligible badges match these choices.")
    controls = []
    if self.query:
      controls.append(button("Clear Filter", partial(self.go, query="", page=0)))
    if pages > 1:
      controls.extend((button("Previous", partial(self.go, page=self.page - 1), disabled=self.page == 0),
                       button("Next", partial(self.go, page=self.page + 1), disabled=self.page + 1 == pages)))
    if getattr(choice, choice.side):
      controls.append(button("Clear Selection", partial(self.go, choices=replace(choice, side="", **{choice.side: ()}))))
    controls.append(button("Filter", self.search))
    self.card.add_row(*controls)
    if pages > 1:
      self.card.add_page_count(self.page, pages)
    selected = getattr(choice, choice.side)
    pool = [entry for entry in entries if entry not in selected]
    count = min(len(pool), self.remaining[choice.side] - len(selected))
    if choice.matches and count > 0:
      menu = discord.ui.Select(placeholder=f"{choice.side.title()} Random Wishlist Badges", options=[
        discord.SelectOption(label=f"{n} random badge" if n == 1 else f"{n} random badges", value=str(n))
        for n in range(1, count + 1)
      ])
      async def pick_random(interaction):
        n = int(interaction.data["values"][0])
        picks = selected + tuple(random.sample(pool, n))
        await self.go(interaction, choices=replace(choice, **{choice.side: picks}), page=0, query="")
      menu.callback = pick_random
      self.card.add_row(menu)

  async def search(self, interaction):
    try:
      await interaction.response.send_modal(BadgeSearchModal(self))
    finally:
      self.busy = False

  async def browse(self, interaction, *, side):
    await self.go(interaction, choices=replace(self.choices, side=side), query="", page=0)

  async def select_tier(self, interaction):
    tier = int(interaction.data["values"][0])
    await self.go(interaction, choices=DraftChoices(tier=tier))

  async def pick(self, interaction):
    side = self.choices.side
    picked = tuple(self.options[int(i)] for i in interaction.data["values"])
    kept = tuple(item for item in getattr(self.choices, side) if item not in self.options)
    choices = replace(self.choices, side="", **{side: kept + picked})
    await self.go(interaction, choices=choices, page=0, query="")

  @loading_page
  async def go(self, interaction, *, choices=None, query=None, page=None):
    choices = choices or self.choices
    tiers = await self.shared_tiers(self.user_id, self.partner.id)
    if choices.tier not in tiers:
      if self.draft:
        await send_badge_confirmation(interaction, "trading", discord.Embed(title="This tier is no longer available for this trade."))
        await interaction.delete_original_response()
        self.stop()
        return
      choices = DraftChoices(tier=tiers[-1])
    view = TradeDraftView(self.cog, self.user_id, self.partner, choices, self.draft,
                          query=self.query if query is None else query, page=self.page if page is None else page)
    await view.render(tiers)
    check_navigation(self)
    view.private_message = await interaction.edit_original_response(view=view, attachments=[], files=[view.banner])
    self.stop()

  async def submit(self, interaction):
    await interaction.response.defer()
    c = self.choices
    command = "trade propose" if self.draft else "trade start"
    destination = await destination_for(interaction, command, posting=True)
    if not destination:
      await send_badge_confirmation(interaction, "trading", discord.Embed(title="Trading is unavailable here."))
    else:
      try:
        await save_badge_selections(self.user_id, self.partner.id, c.tier,
          {side: [value for _, value in getattr(c, side)] for side in ("offer","request")},
          self.draft["id"] if self.draft else None)
      except TradeConflict as error:
        await send_badge_confirmation(interaction, "trading", discord.Embed(title="Badge Trade", description=str(error)))
      else:
        await self.cog.show_outgoing(interaction)
    await interaction.delete_original_response()
    self.stop()

  async def on_timeout(self):
    if self.private_message and not self.busy:
      try:
        await self.private_message.delete()
      except discord.NotFound:
        pass
