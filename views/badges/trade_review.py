import asyncio
import io
from pathlib import Path

import discord

from views.shared.components import BADGE_ACCENT, BadgeContainer, badge_metadata
from views.badges.hub import send_badge_confirmation
from common.channel_utils import get_channel_id
from common.logs import logger
from queries.crystal_instances import db_get_attuned_crystals
from queries.trade import db_get_trade_offered_badge_instances, db_get_trade_requested_badge_instances
from views.badges.trading import TradeDraftView
from queries.trade import remove_draft_badge
from queries.trade_transactions import TradeConflict
from queries.wishlist_trades import MAX_BADGES_PER_SIDE
from views.badges.hub import ACTION_NAMES, close_button
from rendering.badges.slots import generate_badge_preview
from services.badges.prestige import PRESTIGE_TIERS
from utils.string_utils import strip_bullshit


def _trade_color_ok() -> discord.Color:
  # Unified non-error color for Trade UX.
  return discord.Color.dark_purple()


def _trade_color_error() -> discord.Color:
  return discord.Color.red()


def _pick_active_crystal(
  crystals: list[dict] | None,
  *,
  active_crystal_id: int | None
) -> dict | None:
  """The active pointer references the attachment, not the inventory copy."""
  return next((c for c in crystals or [] if c["badge_crystal_id"] == active_crystal_id), None)


# ___________                  .___       _________ __          __               ____   ____.__
# \__    ___/___________     __| _/____  /   _____//  |______ _/  |_ __ __  _____\   \ /   /|__| ______  _  __
#   |    |  \_  __ \__  \   / __ |/ __ \ \_____  \\   __\__  \\   __\  |  \/  ___/\   Y   / |  |/ __ \ \/ \/ /
#   |    |   |  | \// __ \_/ /_/ \  ___/ /        \|  |  / __ \|  | |  |  /\___ \  \     /  |  \  ___/\     /
#   |____|   |__|  (____  /\____ |\___  >_______  /|__| (____  /__| |____//____  >  \___/   |__|\___  >\/\_/
#                       \/      \/    \/        \/           \/                \/                   \/
class TradeStatusView(discord.ui.DesignerView):
  HOME_ASSET_DIR = "./images/trades/assets"

  def __init__(
    self,
    *,
    cog,
    active_trade: dict,
    mode: str
  ):
    super().__init__(timeout=360)

    self.cog = cog
    self.active_trade = active_trade
    self.mode = mode  # incoming | outgoing | view_only

    self.pages: list[dict] = []
    self.page = 0

    self._interaction_lock = asyncio.Lock()
    self._ack = False
    self._ui_locked = False
    self.message = None

  async def start(self, interaction: discord.Interaction):
    self.owner = interaction.user.id
    await self._build_pages()
    await self._render(interaction, first=True)

  async def _build_pages(self):
    prestige_tier = PRESTIGE_TIERS.get(int(self.active_trade.get("prestige_level") or 0)) or "Unknown"

    offered_instances = await db_get_trade_offered_badge_instances(self.active_trade)
    requested_instances = await db_get_trade_requested_badge_instances(self.active_trade)
    self.lines = [(side, row) for side, rows in (("offer", offered_instances), ("request", requested_instances))
                  for row in rows]
    self.full = min(len(offered_instances), len(requested_instances)) >= MAX_BADGES_PER_SIDE
    self.active_trade["reviewed_terms"] = tuple(
      (side, instance_id)
      for side, instances in (("offer", offered_instances), ("request", requested_instances))
      for instance_id in sorted(b["badge_instance_id"] for b in instances)
    )


    requestor_id = str(self.active_trade.get("requestor_id") or "")
    requestee_id = str(self.active_trade.get("requestee_id") or "")

    offered_meta = await self._build_badge_meta(offered_instances, owner_id=requestor_id)
    requested_meta = await self._build_badge_meta(requested_instances, owner_id=requestee_id)

    has_any_crystals = any((m.get("crystal_count") or 0) > 0 for m in (offered_meta + requested_meta))

    offered_names = "\n".join([
      f"- {m['badge_name']}{' `(⚠️)`' if (m.get('crystal_count') or 0) > 0 else ''}"
      for m in offered_meta
    ]) or "(none)"

    requested_names = "\n".join([
      f"- {m['badge_name']}{' `(⚠️)`' if (m.get('crystal_count') or 0) > 0 else ''}"
      for m in requested_meta
    ]) or "(none)"

    home_asset = "trade_offer.png" if self.active_trade.get("status") == "active" else "trade_pending.png"
    home_path = f"{self.HOME_ASSET_DIR}/{home_asset}"
    home_bytes = self._read_file_bytes(home_path)

    self.pages = [
      {
        "key": "home",
        "title": "Trade Summary",
        "prestige_tier": prestige_tier,
        "requestor_mention": f"<@{requestor_id}>",
        "requestee_mention": f"<@{requestee_id}>",
        "offered_names": offered_names,
        "requested_names": requested_names,
        "has_any_crystals": has_any_crystals,
        "file_bytes": home_bytes,
        "filename": home_asset
      },
      {
        "key": "offered",
        "title": "Offered Badges",
        "badges": offered_meta,
        "requestor_mention": f"<@{requestor_id}>"
      },
      {
        "key": "requested",
        "title": "Requested Badges",
        "badges": requested_meta,
        "requestee_mention": f"<@{requestee_id}>"
      }
    ]

  async def _build_badge_meta(self, instances: list[dict], *, owner_id: str) -> list[dict]:
    out: list[dict] = []

    for b in (instances or []):
      badge_instance_id = int(b.get("badge_instance_id") or 0)
      badge_name = b.get("badge_name") or "Unknown Badge"

      crystals = []
      try:
        crystals = await db_get_attuned_crystals(badge_instance_id, include_mixed=True)
      except Exception:
        crystals = []

      crystal_count = len(crystals or [])

      slotted = _pick_active_crystal(crystals, active_crystal_id=b.get("active_crystal_id"))

      preview_bytes, preview_filename = await self._try_build_badge_preview_bytes(
        owner_id=owner_id,
        badge=b,
        badge_instance_id=badge_instance_id,
        crystal=slotted
      )

      out.append({
        "badge_instance_id": badge_instance_id,
        "badge_name": badge_name,
        "crystal_count": crystal_count,
        "thumb_bytes": preview_bytes,
        "thumb_filename": f"badge_{len(out) + 1}_{preview_filename}" if preview_filename else None
      })

    return out

  async def _try_build_badge_preview_bytes(
    self,
    *,
    owner_id: str,
    badge: dict,
    badge_instance_id: int,
    crystal: dict | None
  ) -> tuple[bytes | None, str | None]:
    if not owner_id or not badge_instance_id or not badge:
      return None, None

    try:
      file, _url = await generate_badge_preview(
        owner_id,
        badge,
        crystal=crystal,
        theme=None,
        disable_overlays=False
      )
      if not file:
        return None, None

      filename = getattr(file, "filename", None)
      fp = getattr(file, "fp", None)
      if not filename or not fp:
        return None, None

      try:
        fp.seek(0)
      except Exception:
        pass

      data = fp.read()
      if not data:
        return None, None

      ext = "png"
      try:
        if "." in filename:
          ext = filename.rsplit(".", 1)[-1].lower() or "png"
      except Exception:
        ext = "png"

      safe_name = f"badge_preview.{ext}"
      return data, safe_name
    except Exception:
      return None, None

  def _read_file_bytes(self, path: str | None) -> bytes | None:
    if not path:
      return None
    try:
      with open(path, "rb") as rf:
        return rf.read()
    except Exception:
      return None

  def _build_file_from_bytes(self, file_bytes: bytes | None, filename: str) -> discord.File | None:
    if not file_bytes or not filename:
      return None
    fp = io.BytesIO(file_bytes)
    try:
      fp.seek(0)
    except Exception:
      pass
    return discord.File(fp=fp, filename=filename)

  def _is_component_interaction(self, interaction: discord.Interaction | None) -> bool:
    try:
      return bool(interaction and getattr(interaction, "message", None))
    except Exception:
      return False

  async def _ack_interaction(self, interaction: discord.Interaction) -> bool:
    if interaction.response.is_done():
      return True

    if self._is_component_interaction(interaction):
      try:
        fn = getattr(interaction.response, "defer_update", None)
        if fn:
          await fn()
          return True
      except Exception:
        pass

    try:
      await interaction.response.defer(ephemeral=True)
      return True
    except TypeError:
      pass
    except Exception:
      return False
    try:
      await interaction.response.defer()
      return True
    except Exception:
      return False

  def _build_body_text(self, page: dict) -> str:
    key = page.get("key")
    if key != "home":
      return ""

    prestige_tier = page.get("prestige_tier") or "Unknown"
    requestor_mention = page.get("requestor_mention") or ""
    requestee_mention = page.get("requestee_mention") or ""

    if self.mode == "outgoing":
      header = f"You are making a ***{prestige_tier}*** offer to {requestee_mention}."
    else:
      header = f"{requestor_mention} has made a ***{prestige_tier}*** offer to {requestee_mention}."

    lines = [
      header,
      "### Offered",
      page.get("offered_names") or "`(none)`",
      "### Requested",
      page.get("requested_names") or "`(none)`"
    ]
    return "\n".join([l for l in lines if l is not None]).strip()

  def _build_controls(self) -> tuple[discord.ui.ActionRow, discord.ui.ActionRow]:
    nav = discord.ui.ActionRow()

    nav_disabled = self._ui_locked or (len(self.pages) <= 1)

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
          ok = await self._lock_interaction(interaction)
          if not ok:
            return

          self.page = (self.page + delta) % len(self.pages)
          await self._render(interaction)
        finally:
          self._ack = False

    async def _prev_cb(interaction: discord.Interaction):
      await _nav(-1, interaction)

    async def _next_cb(interaction: discord.Interaction):
      await _nav(1, interaction)

    prev_btn.callback = _prev_cb
    next_btn.callback = _next_cb

    nav.add_item(prev_btn)
    nav.add_item(next_btn)

    actions = discord.ui.ActionRow()

    close_btn = discord.ui.Button(
      label="Close",
      style=discord.ButtonStyle.secondary,
      disabled=self._ui_locked
    )

    async def _close_cb(interaction: discord.Interaction):
      async with self._interaction_lock:
        if self._ack:
          return
        self._ack = True
        try:
          ok = await self._lock_interaction(interaction)
          if not ok:
            return
        finally:
          try:
            await self._delete_message(interaction)
          except Exception:
            pass
          self._ack = False

    close_btn.callback = _close_cb
    actions.add_item(close_btn)

    if self.mode == "incoming":
      decline_btn = discord.ui.Button(
        label="Decline",
        style=discord.ButtonStyle.danger,
        disabled=self._ui_locked
      )
      accept_btn = discord.ui.Button(
        label="Accept",
        style=discord.ButtonStyle.blurple,
        disabled=self._ui_locked
      )

      async def _decline_cb(interaction: discord.Interaction):
        async with self._interaction_lock:
          if self._ack:
            return
          self._ack = True
          try:
            ok = await self._lock_interaction(interaction)
            if not ok:
              return
            await self.cog._decline_trade_callback(interaction, self.active_trade)
          finally:
            try:
              await self._delete_message(interaction)
            except Exception:
              pass
            self._ack = False

      async def _accept_cb(interaction: discord.Interaction):
        async with self._interaction_lock:
          if self._ack:
            return
          self._ack = True
          try:
            ok = await self._lock_interaction(interaction)
            if not ok:
              return
            await self.cog._accept_trade_callback(interaction, self.active_trade)
          finally:
            try:
              await self._delete_message(interaction)
            except Exception:
              pass
            self._ack = False

      decline_btn.callback = _decline_cb
      accept_btn.callback = _accept_cb

      actions.add_item(decline_btn)
      actions.add_item(accept_btn)

    if self.mode == "outgoing":
      cancel_btn = discord.ui.Button(
        label="Cancel Trade",
        style=discord.ButtonStyle.danger,
        disabled=self._ui_locked
      )
      send_btn = discord.ui.Button(
        label="Send",
        style=discord.ButtonStyle.primary,
        disabled=self._ui_locked or not self.lines
      )

      async def _send_cb(interaction: discord.Interaction):
        task = asyncio.current_task()
        self.cog.pending_sends.add(task)
        try:
          await send_reviewed(interaction)
        finally:
          self.cog.pending_sends.discard(task)

      async def send_reviewed(interaction):
        async with self._interaction_lock:
          if self._ack:
            return
          self._ack = True
          try:
            ok = await self._lock_interaction(interaction)
            if not ok:
              return
            await self.cog._send_trade_callback(interaction, self.active_trade)
          finally:
            try:
              await self._delete_message(interaction)
            except Exception:
              pass
            self._ack = False

      async def _cancel_cb(interaction: discord.Interaction):
        async with self._interaction_lock:
          if self._ack:
            return
          self._ack = True
          try:
            ok = await self._lock_interaction(interaction)
            if not ok:
              return
            await self.cog._cancel_trade_callback(interaction, self.active_trade)
          finally:
            try:
              await self._delete_message(interaction)
            except Exception:
              pass
            self._ack = False

      send_btn.callback = _send_cb
      cancel_btn.callback = _cancel_cb

      async def add_badges(interaction):
        await interaction.response.defer()
        await TradeDraftView.open_pending(self.cog, interaction, expected_id=self.active_trade["id"])
        await self._delete_message(interaction)
        self.stop()

      add_btn = discord.ui.Button(label=ACTION_NAMES["propose"], disabled=self._ui_locked or self.full)
      add_btn.callback = add_badges
      actions.add_item(add_btn)
      actions.add_item(cancel_btn)
      actions.add_item(send_btn)

    elif self.mode == "view_only":
      cancel_btn = discord.ui.Button(
        label="Cancel Trade",
        style=discord.ButtonStyle.danger,
        disabled=self._ui_locked
      )

      async def _cancel_cb(interaction: discord.Interaction):
        async with self._interaction_lock:
          if self._ack:
            return
          self._ack = True
          try:
            ok = await self._lock_interaction(interaction)
            if not ok:
              return
            await self.cog._cancel_trade_callback(interaction, self.active_trade)
          finally:
            try:
              await self._delete_message(interaction)
            except Exception:
              pass
            self._ack = False

      cancel_btn.callback = _cancel_cb
      actions.add_item(cancel_btn)

    return nav, actions

  def _build_container_for_page(self, page: dict) -> discord.ui.Container:
    container = BadgeContainer(color=BADGE_ACCENT)

    container.add_item(discord.ui.TextDisplay(f"# {page.get('title') or 'Trade'}"))
    container.add_item(discord.ui.Separator())

    key = page.get("key")

    if key == "home":
      banner = "incoming.png" if self.mode == "incoming" else "send.png"
      container.add_gallery(discord.MediaGalleryItem(url=f"attachment://{banner}"))
      body = self._build_body_text(page)
      if self.mode in ("incoming", "outgoing"):
        body += f"\n-# Offers and completed trades are announced in <#{get_channel_id('bahrats-bazaar')}>."
      container.add_item(discord.ui.TextDisplay(body))
      container.add_item(discord.ui.Separator())

      if page.get("file_bytes") and page.get("filename"):
        try:
          container.add_gallery(
            discord.MediaGalleryItem(
              url=f"attachment://{page['filename']}",
              description="Trade"
            )
          )
        except Exception:
          pass

      if self.mode == "outgoing" and self.lines:
        lines = tuple(self.lines)
        menu = discord.ui.Select(placeholder="Remove a badge from the draft", disabled=self._ui_locked, options=[
          discord.SelectOption(label=f"{side.title()} • {row['badge_name']}"[:100], value=str(i))
          for i, (side, row) in enumerate(lines)
        ])

        async def remove(interaction):
          await interaction.response.defer()
          async with self._interaction_lock:
            side, row = lines[int(interaction.data["values"][0])]
            try:
              await remove_draft_badge(interaction.user.id, self.active_trade, side, row["badge_instance_id"])
            except TradeConflict as exc:
              await interaction.followup.send(str(exc), ephemeral=True)
              return
            await self.cog.show_outgoing(interaction)
            await self._delete_message(interaction)
            self.stop()

        menu.callback = remove
        container.add_row(menu)

      if page.get("has_any_crystals"):
        container.add_notices("Badges marked ⚠️ have Crystals attached.")

      container.add_item(discord.ui.Separator())
      nav_row, action_row = self._build_controls()
      container.add_item(nav_row)
      container.add_page_count(self.page, len(self.pages))
      container.add_hub_links(self, self.owner, prestige=self.active_trade["prestige_level"], disabled=self._ui_locked)
      container.add_item(action_row)
      return container

    badges = page.get("badges") or []

    rendered_any = False
    for b in badges[:6]:
      title = b.get("badge_name") or "Unknown Badge"
      crystal_count = int(b.get("crystal_count") or 0)

      thumb_name = b.get("thumb_filename")
      has_thumb = bool(thumb_name and b.get("thumb_bytes"))

      count = f"\nAttuned Crystals: {crystal_count}" if crystal_count else ""
      detail = discord.ui.TextDisplay(f"{badge_metadata(title)}{count}")
      if not has_thumb:
        container.add_item(detail)
        container.add_item(discord.ui.Separator())
        rendered_any = True
        continue

      section = discord.ui.Section(detail)
      section.set_thumbnail(
        url=f"attachment://{thumb_name}",
        description="Badge"
      )

      container.add_item(section)
      rendered_any = True

    if not rendered_any:
      container.add_item(discord.ui.TextDisplay("`(none)`"))

    container.add_item(discord.ui.Separator())
    nav_row, action_row = self._build_controls()
    container.add_item(nav_row)
    container.add_page_count(self.page, len(self.pages))
    container.add_hub_links(self, self.owner, prestige=self.active_trade["prestige_level"], disabled=self._ui_locked)
    container.add_item(action_row)
    return container

  def _rebuild_view(self):
    page = self.pages[self.page]
    container = self._build_container_for_page(page)
    self.clear_items()
    self.add_item(container)

  def _build_files_for_page(self, page: dict) -> list[discord.File]:
    files: list[discord.File] = []

    if page.get("key") == "home":
      banner = "incoming.png" if self.mode == "incoming" else "send.png"
      files.append(discord.File(Path("images/badge_hub/actions") / banner))
      dfile = self._build_file_from_bytes(page.get("file_bytes"), page.get("filename") or "trade_home.png")
      if dfile:
        files.append(dfile)
      return files

    for b in (page.get("badges") or [])[:6]:
      thumb_bytes = b.get("thumb_bytes")
      thumb_name = b.get("thumb_filename")
      if not thumb_bytes or not thumb_name:
        continue

      dfile = self._build_file_from_bytes(thumb_bytes, thumb_name)
      if dfile:
        files.append(dfile)

    return files

  async def _lock_interaction(self, interaction: discord.Interaction) -> bool:
    self._ui_locked = True
    self._rebuild_view()

    if self._is_component_interaction(interaction) and not interaction.response.is_done():
      try:
        await interaction.response.edit_message(view=self)
        return True
      except Exception:
        pass

    try:
      msg = None
      try:
        msg = interaction.message if interaction else None
      except Exception:
        msg = None
      if not msg:
        msg = self.message
      if msg:
        await msg.edit(view=self)
    except Exception:
      pass

    return await self._ack_interaction(interaction)

  async def _unlock_new_message(self):
    self._ui_locked = False
    self._rebuild_view()
    try:
      if self.message:
        await self.message.edit(view=self)
    except Exception:
      pass

  async def _delete_message(self, interaction: discord.Interaction | None):
    msg = None
    try:
      msg = interaction.message if interaction else None
    except Exception:
      msg = None

    if not msg:
      msg = self.message

    if not msg:
      return

    try:
      await msg.delete()
      if msg == self.message:
        self.message = None
      return
    except Exception:
      pass

    try:
      if interaction:
        await interaction.followup.delete_message(msg.id)
        if msg == self.message:
          self.message = None
    except Exception:
      pass

  async def _render(self, interaction: discord.Interaction, *, first: bool = False):
    page = self.pages[self.page]
    files = self._build_files_for_page(page)

    self._rebuild_view()

    if first:
      self._ui_locked = False
      self._rebuild_view()

      try:
        if not interaction.response.is_done():
          await interaction.response.defer(ephemeral=True)
      except Exception:
        pass

      try:
        if files:
          try:
            self.message = await interaction.followup.send(view=self, files=files, ephemeral=True)
          except TypeError:
            if len(files) == 1:
              self.message = await interaction.followup.send(view=self, file=files[0], ephemeral=True)
            else:
              self.message = await interaction.followup.send(view=self, file=discord.File("images/badge_hub/actions/incoming.png"), ephemeral=True)
        else:
          self.message = await interaction.followup.send(view=self, file=discord.File("images/badge_hub/actions/incoming.png"), ephemeral=True)
      except Exception:
        logger.exception("[trade] TradeStatusView:_render:first send failed")
      return

    try:
      await self._delete_message(interaction)
    except Exception:
      pass

    try:
      if files:
        try:
          self.message = await interaction.followup.send(view=self, files=files, ephemeral=True)
        except TypeError:
          if len(files) == 1:
            self.message = await interaction.followup.send(view=self, file=files[0], ephemeral=True)
          else:
            self.message = await interaction.followup.send(view=self, file=discord.File("images/badge_hub/actions/incoming.png"), ephemeral=True)
      else:
        self.message = await interaction.followup.send(view=self, file=discord.File("images/badge_hub/actions/incoming.png"), ephemeral=True)
    except Exception:
      logger.exception("[trade] TradeStatusView:_render resend failed")
      return

    await self._unlock_new_message()

  async def on_timeout(self):
    try:
      async with self._interaction_lock:
        self._ack = True
        self._ui_locked = True
        try:
          self._rebuild_view()
        except Exception:
          pass

        try:
          if self.message:
            await self.message.edit(view=self)
        except Exception:
          pass
    finally:
      pass


# ___________                  .___     .___                            .__                _________      .__                 __ ____   ____.__
# \__    ___/___________     __| _/____ |   | ____   ____  ____   _____ |__| ____    ____ /   _____/ ____ |  |   ____   _____/  |\   \ /   /|__| ______  _  __
#   |    |  \_  __ \__  \   / __ |/ __ \|   |/    \_/ ___\/  _ \ /     \|  |/    \  / ___\\_____  \_/ __ \|  | _/ __ \_/ ___\   __\   Y   / |  |/ __ \ \/ \/ /
#   |    |   |  | \// __ \_/ /_/ \  ___/|   |   |  \  \__(  <_> )  Y Y  \  |   |  \/ /_/  >        \  ___/|  |_\  ___/\  \___|  |  \     /  |  \  ___/\     /
#   |____|   |__|  (____  /\____ |\___  >___|___|  /\___  >____/|__|_|  /__|___|  /\___  /_______  /\___  >____/\___  >\___  >__|   \___/   |__|\___  >\/\_/
#                       \/      \/    \/         \/     \/            \/        \//_____/        \/     \/          \/     \/                       \/
class TradeIncomingSelectView(discord.ui.DesignerView):

  def __init__(self, *, cog, requestor_ids: list[int]):
    super().__init__(timeout=360)
    self.cog = cog
    self.requestor_ids = requestor_ids

    self._interaction_lock = asyncio.Lock()
    self._ack = False
    self._ui_locked = False
    self.message = None

  def _is_component_interaction(self, interaction: discord.Interaction | None) -> bool:
    try:
      return bool(interaction and getattr(interaction, "message", None))
    except Exception:
      return False

  async def _ack_interaction(self, interaction: discord.Interaction) -> bool:
    if interaction.response.is_done():
      return True

    if self._is_component_interaction(interaction):
      try:
        fn = getattr(interaction.response, "defer_update", None)
        if fn:
          await fn()
          return True
      except Exception:
        pass

    try:
      await interaction.response.defer(ephemeral=True)
      return True
    except TypeError:
      pass
    except Exception:
      return False

    try:
      await interaction.response.defer()
      return True
    except Exception:
      return False

  async def _delete_message(self, interaction: discord.Interaction | None):
    msg = None
    try:
      msg = interaction.message if interaction else None
    except Exception:
      msg = None

    if not msg:
      msg = self.message

    if not msg:
      return

    try:
      await msg.delete()
      if msg == self.message:
        self.message = None
      return
    except Exception:
      pass

    try:
      if interaction:
        await interaction.followup.delete_message(msg.id)
        if msg == self.message:
          self.message = None
    except Exception:
      pass

  async def on_timeout(self):
    try:
      async with self._interaction_lock:
        self._ack = True
        self._ui_locked = True
        try:
          self._rebuild_view()
        except Exception:
          pass

        try:
          if self.message:
            await self.message.edit(view=self)
        except Exception:
          pass
    finally:
      pass

  def _rebuild_view(self):
    requestor_ids = [int(i) for i in (self.requestor_ids or [])]
    requestor_ids = list(dict.fromkeys(requestor_ids))

    container = BadgeContainer(color=BADGE_ACCENT)
    container.add_item(discord.ui.TextDisplay("# Incoming Trade Requests"))
    container.add_item(discord.ui.Separator())
    container.add_gallery(discord.MediaGalleryItem(url="attachment://incoming.png"))
    container.add_item(discord.ui.TextDisplay("Choose a crewmate to review their offer."))

    row = discord.ui.ActionRow()
    select = discord.ui.Select(
      placeholder="Select a user...",
      min_values=1,
      max_values=1,
      options=[discord.SelectOption(label="(timed out)", value="na")],
      disabled=True
    )

    row.add_item(select)
    container.add_item(row)

    self.clear_items()
    self.add_item(container)

  async def start(self, interaction: discord.Interaction):
    requestor_ids = [int(i) for i in (self.requestor_ids or [])]
    requestor_ids = list(dict.fromkeys(requestor_ids))

    if len(requestor_ids) > 25:
      logger.exception("[trade] too many incoming requestors: %s", len(requestor_ids))

      err_view = discord.ui.DesignerView(timeout=60)
      container = BadgeContainer(color=_trade_color_error().value)
      container.add_item(discord.ui.TextDisplay("# Trade System Error"))
      container.add_item(discord.ui.Separator())
      container.add_item(discord.ui.TextDisplay(
        "You have more than 25 incoming trade partners.\nPlease resolve some pending trades and try again."
      ))
      err_view.add_item(container)
      try:
        err_view.disable_all_items()
      except Exception:
        pass

      try:
        await interaction.followup.send(view=err_view, ephemeral=True)
      except Exception:
        logger.exception("[trade] TradeIncomingSelectView: failed to send error view")

      raise ValueError("Too many incoming trade partners (>25)")

    ok = await self._ack_interaction(interaction)
    if not ok:
      return

    guild = getattr(interaction, "guild", None) or getattr(self.cog.bot, "current_guild", None)
    options: list[discord.SelectOption] = []

    for rid in requestor_ids:
      member = None
      try:
        if guild:
          member = guild.get_member(int(rid))
          if not member:
            member = await guild.fetch_member(int(rid))
      except Exception:
        member = None

      if member:
        label = strip_bullshit(member.display_name)[:100]
        options.append(discord.SelectOption(label=label, value=str(rid)))

    if not options:
      await send_badge_confirmation(interaction, "trading", discord.Embed(
          title="Error fetching users",
          description="We couldn't find any of the users who have open trades with you. They may have left the server.",
          color=_trade_color_error()
        ))
      return

    container = BadgeContainer(color=BADGE_ACCENT)
    container.add_item(discord.ui.TextDisplay("# Incoming Trade Requests"))
    container.add_item(discord.ui.Separator())
    container.add_gallery(discord.MediaGalleryItem(url="attachment://incoming.png"))
    container.add_item(discord.ui.TextDisplay("Choose a crewmate to review their offer."))

    row = discord.ui.ActionRow()
    select = discord.ui.Select(
      placeholder="Select a user...",
      min_values=1,
      max_values=1,
      options=options[:25],
      disabled=self._ui_locked
    )

    async def _select_cb(ix: discord.Interaction):
      async with self._interaction_lock:
        if self._ack or self._ui_locked:
          return
        self._ack = True
        try:
          ok2 = await self._ack_interaction(ix)
          if not ok2:
            return

          vals = (ix.data or {}).get("values") or []
          if not vals:
            return

          try:
            await self._delete_message(ix)
          except Exception:
            pass

          await self.cog._send_pending_trade_interface(ix, int(vals[0]))
        finally:
          self._ack = False

    select.callback = _select_cb
    row.add_item(select)
    container.add_item(row)
    container.add_hub_links(self, interaction.user.id)
    container.add_row(close_button(self))

    self.clear_items()
    self.add_item(container)

    try:
      self.message = await interaction.followup.send(view=self, file=discord.File("images/badge_hub/actions/incoming.png"), ephemeral=True)
    except Exception:
      logger.exception("[trade] TradeIncomingSelectView:start send failed")
      self.message = None
