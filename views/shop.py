import asyncio

import discord

from views.shared.components import BadgeContainer
from common.db import get_user


def _shop_color() -> discord.Color:
  return discord.Color(0xFFFFFF)

#   _________.__                ____   ____.__               
#  /   _____/|  |__   ____ _____\   \ /   /|__| ______  _  __
#  \_____  \ |  |  \ /  _ \\____ \   Y   / |  |/ __ \ \/ \/ /
#  /        \|   Y  (  <_> )  |_> >     /  |  \  ___/\     / 
# /_______  /|___|  /\____/|   __/ \___/   |__|\___  >\/\_/  
#         \/      \/       |__|                    \/        
class ShopView(discord.ui.DesignerView):
  def __init__(self, *, cog, category: str, user: discord.Member | discord.User):
    super().__init__(timeout=360)
    self.cog = cog
    self.category = category  # photos | stickers | roles | styles
    self.user = user
    self.user_discord_id = str(user.id)

    self._interaction_lock = asyncio.Lock()
    self._ack = False
    self._ui_locked = False

    self.catalog_items: list[dict] = []
    self.owned_names: set[str] = set()
    self.role_owned = False
    self.page = 0

    self.notice: str | None = None
    self.message: discord.Message | None = None

  async def start(self, ctx: discord.ApplicationContext):
    self.catalog_items = self.cog._get_items_for_category(self.category)
    self.owned_names = await self.cog._get_owned_names(self.category, self.user.id)

    player = await get_user(self.user.id)
    self.balance = int(player['score']) if player else 0
    if self.category == "roles":
      self.role_owned = await self.cog._role_is_owned(self.user.id)
    self._rebuild_view()

    self.message = await ctx.followup.send(view=self, ephemeral=True)

  def _current_item(self) -> dict | None:
    if not self.catalog_items:
      return None
    return self.catalog_items[self.page % len(self.catalog_items)]

  def _is_purchased(self, item: dict) -> bool:
    if self.category == "roles":
      # Right now only High Roller is supported.
      return self.role_owned
    return item["name"] in self.owned_names

  def _item_cost(self, item: dict) -> int:
    if self.category == "photos":
      return 100
    if self.category == "stickers":
      return 25
    if self.category == "roles":
      return int(item["price"])
    if self.category == "styles":
      return int(item["price"])
    raise ValueError(f"Unknown shop category: {self.category}")

  def _title_for_category(self) -> str:
    if self.category == "photos":
      return "💳  Profile Photo Shop  💳"
    if self.category == "stickers":
      return "🎖️ Profile Sticker Shop 🎖️"
    if self.category == "roles":
      return "✨ Profile Roles Shop ✨"
    if self.category == "styles":
      return "📱 Profile Styles Shop 📱"
    return "Shop"

  def _build_container(self) -> discord.ui.Container:
    item = self._current_item()

    container = BadgeContainer(color=_shop_color().value)
    container.add_item(discord.ui.TextDisplay(f"# {self._title_for_category()}"))
    container.add_item(discord.ui.Separator())

    if not item:
      container.add_item(discord.ui.TextDisplay("No items found."))
      container.add_item(discord.ui.Separator())
      nav_row, action_row = self._build_controls(disabled=True)
      container.add_item(nav_row)
      container.add_item(action_row)
      return container

    purchased = self._is_purchased(item)
    cost = self._item_cost(item)

    container.add_item(discord.ui.TextDisplay(f"## {item['name']}"))
    if purchased:
      container.add_item(discord.ui.TextDisplay(
        f"> ✅ **Already Purchased** (~~{cost:,} Points~~)"
      ))
    else:
      container.add_item(discord.ui.TextDisplay(
        f"> 💵 **{cost:,} Points**"
      ))

    container.add_item(discord.ui.TextDisplay(
      f"-# You currently have {self.balance:,} Points to spend."
    ))

    container.add_item(discord.ui.Separator())

    preview_url = item.get("preview_url")
    if preview_url:
      container.add_gallery(
        discord.MediaGalleryItem(
          url=preview_url,
          description=item["name"]
        )
      )

    if self.notice:
      container.add_item(discord.ui.TextDisplay(f"-# {self.notice}"))

    container.add_item(discord.ui.Separator())
    nav_row, action_row = self._build_controls(disabled=False, buy_disabled=purchased)
    container.add_item(nav_row)
    container.add_page_count(self.page % len(self.catalog_items), len(self.catalog_items))
    container.add_item(action_row)
    return container

  def _build_controls(
    self,
    *,
    disabled: bool,
    buy_disabled: bool = False
  ) -> tuple[discord.ui.ActionRow, discord.ui.ActionRow]:
    nav_row = discord.ui.ActionRow()

    nav_disabled = disabled or self._ui_locked or (len(self.catalog_items) <= 1)

    prev_btn = discord.ui.Button(
      label="Prev",
      style=discord.ButtonStyle.secondary,
      disabled=nav_disabled
    )
    next_btn = discord.ui.Button(
      label="Next",
      style=discord.ButtonStyle.secondary,
      disabled=nav_disabled
    )

    async def _nav(delta: int, interaction: discord.Interaction):
      async with self._interaction_lock:
        if self._ack:
          return
        self._ack = True
        try:
          await self._lock_ui(interaction)
          self.notice = None
          self.page = (self.page + delta) % len(self.catalog_items)
          # Unlock before rendering the new page so controls are immediately usable.
          self._ui_locked = False
          self._rebuild_view()
          # Revert: do not use self.message.edit here.
          await interaction.followup.edit_message(self.message.id, view=self)
        finally:
          self._ack = False
          self._ui_locked = False

    async def _prev_cb(interaction: discord.Interaction):
      await _nav(-1, interaction)

    async def _next_cb(interaction: discord.Interaction):
      await _nav(1, interaction)

    prev_btn.callback = _prev_cb
    next_btn.callback = _next_cb

    nav_row.add_item(prev_btn)
    nav_row.add_item(next_btn)

    action_row = discord.ui.ActionRow()

    buy_is_disabled = disabled or buy_disabled or self._ui_locked or (self._current_item() is None)
    close_is_disabled = disabled or self._ui_locked

    close_btn = discord.ui.Button(
      label="Close",
      style=discord.ButtonStyle.secondary,
      disabled=close_is_disabled
    )
    buy_btn = discord.ui.Button(
      label="Buy",
      style=discord.ButtonStyle.primary,
      disabled=buy_is_disabled
    )

    async def _buy_cb(interaction: discord.Interaction):
      async with self._interaction_lock:
        if self._ack:
          return
        self._ack = True
        try:
          await self._lock_ui(interaction)

          item = self._current_item()
          if not item:
            return

          details = await self.cog._fire_purchase(
            interaction=interaction,
            category=self.category,
            item=item,
            owned_names=self.owned_names
          )

          # Keep the balance synced to the DB.
          player = await get_user(self.user.id)
          self.balance = int(player["score"]) if player else 0

          self.notice = details.get("notice")

          if details.get("success"):
            if self.category == "roles":
              self.role_owned = True
            else:
              self.owned_names.add(item["name"])

          # Unlock before rendering so the Buy/Prev/Next buttons don't stay disabled.
          self._ui_locked = False
          self._rebuild_view()
          await interaction.followup.edit_message(self.message.id, view=self)
        finally:
          self._ack = False
          self._ui_locked = False

    async def _close_cb(interaction: discord.Interaction):
      async with self._interaction_lock:
        if self._ack:
          return
        self._ack = True
        try:
          await self._lock_ui(interaction)
          await self._render_thanks(interaction)
        finally:
          self._ack = False

    buy_btn.callback = _buy_cb
    close_btn.callback = _close_cb

    # Active actions belong on the right.
    action_row.add_item(close_btn)
    action_row.add_item(buy_btn)
    return nav_row, action_row

  async def _lock_ui(self, interaction: discord.Interaction):
    self._ui_locked = True
    self._rebuild_view()
    if not interaction.response.is_done():
      await interaction.response.edit_message(view=self)

  def _unlock_ui(self):
    # The callback already edited the message; do not edit again here.
    self._ui_locked = False
    self._rebuild_view()

  async def _render_thanks(self, interaction: discord.Interaction):
    thanks = discord.ui.DesignerView(timeout=60)
    container = BadgeContainer(color=_shop_color().value)
    container.add_item(discord.ui.TextDisplay("## Thank you for visiting The Shop!"))
    thanks.add_item(container)
    thanks.disable_all_items()

    await interaction.followup.edit_message(self.message.id, view=thanks)

  def _rebuild_view(self):
    container = self._build_container()
    self.clear_items()
    self.add_item(container)

  async def on_timeout(self):
    async with self._interaction_lock:
      self._ack = True
      self._ui_locked = True
      self._rebuild_view()
      if self.message:
        await self.message.edit(view=self)
