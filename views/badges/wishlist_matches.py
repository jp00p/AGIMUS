import asyncio
import math

import discord

from views.shared.components import BADGE_ACCENT, BadgeContainer
from views.badges.hub import BadgeConfirmationView, send_badge_confirmation
from common.logs import logger
from queries.trade_transactions import TradeConflict
from queries.wishlist_trades import pick_wishlist_badges, wishlist_pick_limit
from services.badges.prestige import PRESTIGE_TIERS


#  __      __.__       .__    .__  .__          __ __________                __                     ____   ____.__
# /  \    /  \__| _____|  |__ |  | |__| _______/  |\______   \_____ ________/  |_  ____   __________\   \ /   /|__| ______  _  __
# \   \/\/   /  |/  ___/  |  \|  | |  |/  ___/\   __\     ___/\__  \\_  __ \   __\/    \_/ __ \_  __ \   Y   / |  |/ __ \ \/ \/ /
#  \        /|  |\___ \|   Y  \  |_|  |\___ \  |  | |    |     / __ \|  | \/|  | |   |  \  ___/|  | \/\     /  |  \  ___/\     /
#   \__/\  / |__/____  >___|  /____/__/____  > |__| |____|    (____  /__|   |__| |___|  /\___  >__|    \___/   |__|\___  >\/\_/
#        \/          \/     \/             \/                      \/                 \/     \/                        \/
class WishlistPartnerView(discord.ui.DesignerView):
  PAGE_SIZE = 30

  DETAILS_GIF_MATCHES = "https://i.imgur.com/3Xc47lK.gif"
  DETAILS_GIF_DISMISSALS = "https://i.imgur.com/ZAaiZKB.gif"
  HAS_GIF = "https://i.imgur.com/X446iF1.gif"
  WANTS_GIF = "https://i.imgur.com/X446iF1.gif"

  def __init__(
    self,
    *,
    cog,
    author_id: str,
    prestige_level: int,
    mode: str,
    partners: list[dict]
  ):
    super().__init__(timeout=360)

    self.cog = cog
    self.author_id = str(author_id)
    self.prestige_level = int(prestige_level)
    self.mode = mode  # "matches" | "dismissals"
    self.partners = partners or []

    self.partner_idx = 0
    self.tab = "details"  # "details" | "has" | "wants"
    self.page = 0

    self.message: discord.Message | None = None

    self._lock = asyncio.Lock()
    self._busy = False
    self._pick_select = None
    self._pick_limit = 0
    self._pick_notice = None
    self._status: str | None = None

  async def interaction_check(self, interaction: discord.Interaction) -> bool:
    return str(interaction.user.id) == self.author_id

  def _log_exc(self, label: str):
    try:
      logger.exception(f"[wishlist.partner_view] {label}")
    except Exception:
      pass

  def _partner_overflow_count(self) -> int:
    return len(self.partners or [])

  def _build_fatal_error_container(self, *, title: str, text: str) -> discord.ui.Container:
    container = BadgeContainer(color=discord.Color.red().value)
    container.add_item(discord.ui.TextDisplay(f"# {title}"))
    container.add_item(discord.ui.Separator())
    container.add_item(discord.ui.TextDisplay(text))
    return container

  async def _send_fatal_error(self, ctx: discord.ApplicationContext, *, title: str, text: str):
    try:
      self.clear_items()
    except Exception:
      pass

    self.add_item(self._build_fatal_error_container(title=title, text=text))

    try:
      already_done = bool(ctx.interaction and ctx.interaction.response and ctx.interaction.response.is_done())
      if already_done:
        self.message = await ctx.followup.send(view=self, ephemeral=True)
      else:
        await ctx.respond(view=self, ephemeral=True)
        try:
          self.message = await ctx.interaction.original_response()
        except Exception:
          self.message = None
    except Exception:
      self._log_exc("_send_fatal_error:send_failed")

    try:
      self.stop()
    except Exception:
      pass

  def _current_partner(self) -> dict | None:
    if not self.partners:
      return None
    if self.partner_idx < 0 or self.partner_idx >= len(self.partners):
      return None
    return self.partners[self.partner_idx]

  def _tier_name(self) -> str:
    try:
      return str(PRESTIGE_TIERS[self.prestige_level])
    except Exception:
      return "Unknown"

  def _title_block(self) -> str:
    if self.mode == "matches":
      return f"# Wishlist Matches\n**Prestige Tier:** {self._tier_name()}"
    return f"# Wishlist Dismissals\n**Prestige Tier:** {self._tier_name()}"

  def _get_total_pages_for_tab(self, tab: str) -> int:
    partner = self._current_partner()
    if not partner:
      return 1

    if tab == "has":
      n = len(partner.get("has_lines") or [])
    elif tab == "wants":
      n = len(partner.get("wants_lines") or [])
    else:
      return 1

    return max(1, math.ceil(n / self.PAGE_SIZE))

  def _wrap_state(self):
    if not self.partners:
      self.partner_idx = 0
      self.tab = "details"
      self.page = 0
      return

    if self.partner_idx < 0:
      self.partner_idx = len(self.partners) - 1
    if self.partner_idx >= len(self.partners):
      self.partner_idx = 0

    if self.tab not in ("details", "has", "wants"):
      self.tab = "details"
      self.page = 0

    total_pages = self._get_total_pages_for_tab(self.tab)
    if self.page < 0:
      self.page = total_pages - 1
    if self.page >= total_pages:
      self.page = 0

  def _slice_lines(self, lines: list[str], page: int) -> list[str]:
    start = page * self.PAGE_SIZE
    end = start + self.PAGE_SIZE
    return lines[start:end]

  def _build_partner_options(self) -> list[discord.SelectOption]:
    options = []
    for idx, p in enumerate(self.partners):
      label = p.get("partner_name") or "Unknown"
      desc = f"{len(p.get('has_lines') or [])} has / {len(p.get('wants_lines') or [])} wants"
      options.append(discord.SelectOption(
        label=str(label)[:100],
        description=str(desc)[:100],
        value=str(idx),
        default=(idx == self.partner_idx)
      ))
    return options[:25]

  def _build_tab_options(self) -> list[discord.SelectOption]:
    return [
      discord.SelectOption(label="Details", value="details", default=(self.tab == "details")),
      discord.SelectOption(label="What You Want", value="has", default=(self.tab == "has")),
      discord.SelectOption(label="What They Want", value="wants", default=(self.tab == "wants"))
    ]

  def _dismiss_help_text(self) -> str:
    if self.mode == "matches":
      return (
        "-# Press \"Dismiss Match\" below to hide this badge matchup.\n"
        "-# You may review your Dismissals with `Wishlist` → `Dismissed Matches` to revoke the dismissal."
      )
    return "-# Use `Revoke Dismissal` to restore this Partner and matchup to `Wishlist` → `Wishlist Matches`."

  def _add_gif_gallery(self, container: discord.ui.Container, url: str):
    container.add_gallery(
      discord.MediaGalleryItem(
        url=url,
        description="Mmm, flavor."
      )
    )

  def _details_gif(self) -> str:
    if self.mode == "dismissals":
      return self.DETAILS_GIF_DISMISSALS
    return self.DETAILS_GIF_MATCHES

  def _build_container(self) -> discord.ui.Container:
    self._wrap_state()

    container = BadgeContainer(color=BADGE_ACCENT)
    container.add_item(discord.ui.TextDisplay(self._title_block()))

    if self._status:
      container.add_item(discord.ui.Separator())
      container.add_item(discord.ui.TextDisplay(self._status))

    partner = self._current_partner()
    if not partner:
      container.add_item(discord.ui.Separator())
      container.add_item(discord.ui.TextDisplay(
        "# Nothing Left To Review\nAll partners have been cleared from this view.\n\n-# Session ended."
      ))
      return container

    container.add_item(discord.ui.Separator())
    if self.tab == "details":
      self._add_gif_gallery(container, self._details_gif())
    elif self.tab == "has":
      self._add_gif_gallery(container, self.HAS_GIF)
    elif self.tab == "wants":
      self._add_gif_gallery(container, self.WANTS_GIF)

    container.add_item(discord.ui.Separator())

    partner_select = discord.ui.Select(
      placeholder="Select a partner...",
      min_values=1,
      max_values=1,
      options=self._build_partner_options(),
      disabled=(len(self.partners) <= 1 or self._busy)
    )
    partner_select.callback = self._on_partner_select

    tab_select = discord.ui.Select(
      placeholder="Select a view...",
      min_values=1,
      max_values=1,
      options=self._build_tab_options(),
      disabled=self._busy
    )
    tab_select.callback = self._on_tab_select

    r1 = discord.ui.ActionRow()
    r1.add_item(partner_select)
    container.add_item(r1)

    r2 = discord.ui.ActionRow()
    r2.add_item(tab_select)
    container.add_item(r2)

    if self.tab == "details":
      partner_mention = partner.get("partner_mention") or f"<@{partner.get('partner_id')}>"

      has_total = len(partner.get("has_lines") or [])
      wants_total = len(partner.get("wants_lines") or [])

      has_label = "badge" if has_total == 1 else "badges"
      wants_label = "badge" if wants_total == 1 else "badges"

      container.add_item(discord.ui.Separator())
      container.add_item(discord.ui.TextDisplay(
        "\n".join([
          f"**Partner:** {partner_mention}",
          f"**What You Want:** {has_total} {has_label}",
          f"**What They Want:** {wants_total} {wants_label}",
          "",
          self._dismiss_help_text()
        ])
      ))

    if self.tab in ("has", "wants"):
      container.add_item(discord.ui.Separator())

      if self.tab == "has":
        title = "### Their Inventory"
        lines = partner.get("has_lines") or []
      else:
        title = "### Your Inventory"
        lines = partner.get("wants_lines") or []

      total_pages = self._get_total_pages_for_tab(self.tab)
      page_lines = self._slice_lines(lines, self.page)
      body = "\n".join(page_lines) if page_lines else "_No matching badges._"

      container.add_item(discord.ui.TextDisplay(f"{title}\n{body}"))

      if self.mode == "matches":
        if self._pick_limit:
          container.add_item(self._random_pick_row(partner))
        elif self._pick_notice:
          container.add_notices(self._pick_notice)


      if total_pages > 1:
        container.add_item(discord.ui.Separator())

        prev_disabled = (self.page <= 0)
        next_disabled = (self.page >= max(0, total_pages - 1))

        prev_btn = discord.ui.Button(
          label="Prev",
          style=discord.ButtonStyle.secondary,
          disabled=(prev_disabled or self._busy)
        )
        next_btn = discord.ui.Button(
          label="Next",
          style=discord.ButtonStyle.secondary,
          disabled=(next_disabled or self._busy)
        )
        prev_btn.callback = self._on_prev
        next_btn.callback = self._on_next

        page_row = discord.ui.ActionRow()
        page_row.add_item(prev_btn)
        page_row.add_item(next_btn)
        container.add_item(page_row)
        container.add_page_count(self.page, total_pages)

        container.add_item(discord.ui.Separator())

    close_btn = discord.ui.Button(
      label="Close",
      style=discord.ButtonStyle.secondary,
      disabled=self._busy
    )

    action_label = "Dismiss Match" if self.mode == "matches" else "Revoke Dismissal"
    action_style = discord.ButtonStyle.danger if self.mode == "matches" else discord.ButtonStyle.primary
    action_btn = discord.ui.Button(
      label=action_label,
      style=action_style,
      disabled=self._busy
    )

    close_btn.callback = self._on_close
    action_btn.callback = self._on_action

    action_row = discord.ui.ActionRow()
    action_row.add_item(close_btn)
    action_row.add_item(action_btn)

    container.add_item(discord.ui.Separator())
    container.add_disabled_help()
    container.add_hub_links(self, self.author_id, prestige=self.prestige_level, disabled=self._busy)
    container.add_item(action_row)

    return container

  def _random_pick_row(self, partner):
    side = "request" if self.tab == "has" else "offer"
    partner_id = str(partner["partner_id"])
    visible = tuple(partner[f"{self.tab}_ids"])
    select = discord.ui.Select(
      placeholder=f"{side.title()} random badges…",
      options=[discord.SelectOption(label=f"{side.title()} {n} random badge{'s' if n != 1 else ''}", value=str(n))
               for n in range(1, self._pick_limit + 1)],
      disabled=self._busy
    )
    self._pick_select = select

    async def pick(interaction):
      await interaction.response.defer()
      async with self._lock:
        if select is not self._pick_select:
          await interaction.followup.send(embed=discord.Embed(title="Wishlist Matches", description="Choose a quantity on the current screen."), ephemeral=True)
          return
        quantity = int(interaction.data["values"][0])
        try:
          _, created, names = await pick_wishlist_badges(
            self.author_id, partner_id, self.prestige_level, side, visible, quantity
          )
        except TradeConflict as exc:
          result = discord.Embed(title="Badge Draft", description=str(exc), color=discord.Color.orange())
        else:
          verb = "Requested" if side == "request" else "Offered"
          result = discord.Embed(
            title=f"Badge Draft {'Started' if created else 'Updated'}",
            description=(f"{verb} in your trade with <@{partner_id}>:\n\n" + "\n".join(f"• {name}" for name in names)
                         + "\n\nKeep picking from either screen, or review the draft with `Badge Trading` → `Outgoing Trade`."),
            color=discord.Color.teal()
          )
        await self._edit_in_place(interaction)
        await send_badge_confirmation(interaction, "wishlist", result)

    select.callback = pick
    row = discord.ui.ActionRow()
    row.add_item(select)
    return row

  async def _rebuild(self):
    self._wrap_state()
    self._pick_select = None
    self._pick_limit = 0
    self._pick_notice = None
    partner = self._current_partner()
    if self.mode == "matches" and partner and partner.get("is_agimus"):
      self._pick_notice = "Choose another crewmate to draft a badge trade."
    elif self.mode == "matches" and self.tab in ("has", "wants") and partner:
      side = "request" if self.tab == "has" else "offer"
      try:
        self._pick_limit = await wishlist_pick_limit(
          self.author_id, partner["partner_id"], self.prestige_level, side, partner[f"{self.tab}_ids"]
        )
      except TradeConflict as exc:
        self._pick_notice = str(exc)
      else:
        if not self._pick_limit:
          self._pick_notice = "No eligible random picks remain on this side."
    try:
      self.clear_items()
    except Exception:
      pass
    self.add_item(self._build_container())

  async def _edit_in_place(self, interaction: discord.Interaction):
    await self._rebuild()

    try:
      if not interaction.response.is_done():
        await interaction.response.edit_message(view=self)
        return
    except Exception:
      pass

    try:
      fn = getattr(interaction, "edit_original_response", None)
      if fn:
        await fn(view=self)
        return
    except Exception:
      pass

    try:
      if interaction.message:
        await interaction.message.edit(view=self)
        return
    except Exception:
      pass

    try:
      if self.message:
        await self.message.edit(view=self)
        return
    except Exception:
      self._log_exc("_edit_in_place:all_failed")

  async def start(self, ctx: discord.ApplicationContext):
    if self._partner_overflow_count() > 25:
      try:
        raise RuntimeError(
          f"WishlistPartnerView partner overflow: count={self._partner_overflow_count()} "
          f"mode={self.mode} author_id={self.author_id} prestige_level={self.prestige_level}"
        )
      except Exception:
        self._log_exc("partner_overflow")

      await self._send_fatal_error(
        ctx,
        title="Too Many Matches",
        text=(
          "You have more than 25 partners in this list, which exceeds the Discord dropdown limit.\n\n"
          "Nothing is broken, this view just cannot display that many partners yet.\n"
          "-# Please report this so we can prioritize the fix."
        )
      )
      return

    try:
      await self._rebuild()
    except Exception:
      self._log_exc("start:_rebuild")
      return

    try:
      already_done = bool(ctx.interaction and ctx.interaction.response and ctx.interaction.response.is_done())
      if already_done:
        self.message = await ctx.followup.send(view=self, ephemeral=True)
      else:
        await ctx.respond(view=self, ephemeral=True)
        try:
          self.message = await ctx.interaction.original_response()
        except Exception:
          self.message = None
    except Exception:
      self._log_exc("start:send")

  async def on_timeout(self):
    try:
      self.disable_all_items()
    except Exception:
      pass

    try:
      if self.message:
        await self.message.edit(view=self)
    except Exception:
      pass

    try:
      self.stop()
    except Exception:
      pass

  async def _run_state_change(self, interaction: discord.Interaction, fn):
    if not interaction.response.is_done():
      await interaction.response.defer()
    async with self._lock:
      await fn()
      await self._edit_in_place(interaction)

  async def _run_db_action(self, interaction: discord.Interaction, fn, *, status: str):
    async with self._lock:
      self._busy = True
      self._status = status
      await self._edit_in_place(interaction)

      try:
        await fn()
      finally:
        self._status = None
        self._busy = False
        await self._edit_in_place(interaction)

  async def _show_final_message(self, interaction: discord.Interaction, *, title: str, text: str):
    async with self._lock:
      if not interaction.response.is_done():
        await interaction.response.defer()
      embed = discord.Embed(title=title, description=text, color=discord.Color.blurple())
      view = BadgeConfirmationView(interaction, "wishlist", embed, prestige=self.prestige_level)
      view.private_message = await interaction.edit_original_response(view=view, attachments=[])
      self.stop()

  async def _on_partner_select(self, interaction: discord.Interaction):
    async def _do():
      try:
        vals = (interaction.data or {}).get("values") or []
        self.partner_idx = int(vals[0]) if vals else 0
      except Exception:
        self.partner_idx = 0

      self.tab = "details"
      self.page = 0

    await self._run_state_change(interaction, _do)

  async def _on_tab_select(self, interaction: discord.Interaction):
    async def _do():
      try:
        vals = (interaction.data or {}).get("values") or []
        self.tab = vals[0] if vals else "details"
      except Exception:
        self.tab = "details"

      self.page = 0

    await self._run_state_change(interaction, _do)

  async def _on_prev(self, interaction: discord.Interaction):
    async def _do():
      self.page = max(0, self.page - 1)
    await self._run_state_change(interaction, _do)

  async def _on_next(self, interaction: discord.Interaction):
    async def _do():
      total_pages = self._get_total_pages_for_tab(self.tab)
      self.page = min(total_pages - 1, self.page + 1)
    await self._run_state_change(interaction, _do)

  async def _on_action(self, interaction: discord.Interaction):
    partner = self._current_partner()
    if not partner:
      try:
        if not interaction.response.is_done():
          await interaction.response.defer(invisible=True)
      except Exception:
        pass
      return

    if self.mode == "matches":
      partner_mention = partner.get("partner_mention") or f"<@{partner.get('partner_id')}>"

      async def _do():
        await self.cog._dismiss_partner_match(
          user_id=self.author_id,
          partner_id=str(partner.get("partner_id")),
          prestige_level=self.prestige_level,
          has_ids=partner.get("has_ids") or [],
          wants_ids=partner.get("wants_ids") or []
        )

      await self._run_db_action(interaction, _do, status="Saving...")
      await self._show_final_message(
        interaction,
        title="Match Dismissed",
        text=f"Your match with {partner_mention} has been dismissed successfully."
      )
      return

    async def _do():
      await self.cog._revoke_partner_dismissal(
        user_id=self.author_id,
        partner_id=str(partner.get("partner_id")),
        prestige_level=self.prestige_level
      )

      try:
        self.partners.pop(self.partner_idx)
      except Exception:
        self.partners = [p for i, p in enumerate(self.partners) if i != self.partner_idx]

      if self.partner_idx >= len(self.partners):
        self.partner_idx = max(0, len(self.partners) - 1)

      self.tab = "details"
      self.page = 0

    await self._run_db_action(interaction, _do, status="Saving...")
    if not self.partners:
      await self._show_final_message(interaction, title="Dismissal Revoked",
                                     text="You have no remaining dismissed matches at this tier.")

  async def _on_close(self, interaction: discord.Interaction):
    async with self._lock:
      try:
        if not interaction.response.is_done():
          try:
            await interaction.response.defer(invisible=True)
          except Exception:
            pass
      except Exception:
        pass

      msg = interaction.message or self.message
      try:
        if msg:
          await msg.delete()
      except Exception:
        try:
          await interaction.delete_original_response()
        except Exception:
          pass

      try:
        self.stop()
      except Exception:
        pass
