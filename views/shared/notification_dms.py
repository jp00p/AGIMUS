"""Recipient-controlled notification delivery for embeds and Components V2 cards."""
import json

import discord

from queries import user_settings
from utils.database import AgimusDB


CATEGORIES = {
  "badge_trade": ("Badge Trades", "Offers, cancellations, and completed Badge trades"),
  "crystal_trade": ("Crystal Trades", "Offers, cancellations, and Crystal trade receipts"),
  "trade_dms": ("Holo Trades", "Completed and automatically cancelled Holo trades and gifts"),
  "auto_attach": ("Auto-Attach", "Crystal rules waiting for eligible Badges"),
  "tongo": ("Tongo", "Game cancellations, results, and Liquidation rewards"),
  "buffers": ("Pattern Buffers", "Pattern Buffers earned from XP"),
  "checkpoint_dms": ("Mission Checkpoints", "Reminders when an away team needs a decision"),
  "mission_dms": ("Away Missions", "Mission reports and announcement links"),
  "achievement_dms": ("Holo Achievements", "Newly earned Holodeck achievements"),
  "alerts": ("Activity Alerts", "Activity notices for designated recipients"),
  "replies": ("Restricted Replies", "Explanations when a restricted reply is removed"),
}
GROUPS = (
  ("Trading", ("badge_trade", "crystal_trade", "trade_dms")),
  ("Gameplay", ("auto_attach", "tongo", "buffers", "mission_dms", "checkpoint_dms", "achievement_dms")),
  ("Server", ("alerts", "replies")),
)
DM_LABELS = {
  "all": "All",
  "badge_trade": "Badge Trade",
  "crystal_trade": "Crystal Trade",
  "trade_dms": "Holo Trade",
  "auto_attach": "Auto-Attach",
  "tongo": "Tongo",
  "buffers": "Pattern Buffer",
  "mission_dms": "Away Mission",
  "checkpoint_dms": "Checkpoint",
  "achievement_dms": "Holo Achievement",
  "alerts": "Activity Alert",
  "replies": "Restricted Reply",
}
HOLO = {"trade_dms", "mission_dms", "checkpoint_dms", "achievement_dms"}
CUSTOM = CATEGORIES.keys() - HOLO - {"buffers"}


async def preferences(owner):
  async with AgimusDB(dictionary=True) as db:
    await db.execute("""SELECT u.receive_notifications, u.muted_dm_types, u.pattern_buffer,
                               u.holo_achievement_dms, p.preferences
                        FROM users u LEFT JOIN holo_profiles p ON p.owner_id=u.discord_id
                        WHERE u.discord_id=%s""", (str(owner),))
    row = await db.fetchone()
  muted = json.loads(row["muted_dm_types"] or "{}")
  holo = json.loads(row["preferences"] or "{}")
  flags = {key: key not in muted for key in CUSTOM}
  flags.update(checkpoint_dms=holo.get("checkpoint_dms", True), buffers=bool(row["pattern_buffer"]), achievement_dms=bool(row["holo_achievement_dms"]),
               mission_dms=holo.get("mission_dms", False), trade_dms=holo.get("trade_dms", True))
  return bool(row["receive_notifications"]), flags


async def set_preference(owner, kind, enabled):
  owner = str(owner)
  if kind == "all":
    await user_settings.db_toggle_notifications(owner, enabled)
  elif kind == "buffers":
    await user_settings.db_toggle_pattern_buffer(owner, enabled)
  elif kind in CUSTOM:
    expression = ("JSON_REMOVE(COALESCE(muted_dm_types, JSON_OBJECT()), %s)" if enabled else
                  "JSON_SET(COALESCE(muted_dm_types, JSON_OBJECT()), %s, 1)")
    async with AgimusDB() as db:
      await db.execute(f"UPDATE users SET muted_dm_types={expression} WHERE discord_id=%s",
                       (f"$.{kind}", owner))
  elif kind in HOLO or kind == "every":
    from queries.echelon_xp import xp_transaction
    from queries.trade_transactions import lock_trade_users

    # Serialize with roster edits and preserve unrelated Holodeck settings.
    async with xp_transaction() as db:
      await lock_trade_users(db, owner)
      for key in sorted(HOLO if kind == "every" else {kind}):
        await db.execute("INSERT INTO holo_events(owner_id, event_type, details) VALUES (%s,%s,%s)",
                         (owner, key, json.dumps({"value": enabled})))
      if kind == "every":
        muted = {} if enabled else dict.fromkeys(CUSTOM, 1)
        await db.execute("""UPDATE users SET pattern_buffer=%s,
                            holo_achievement_dms=%s, muted_dm_types=%s WHERE discord_id=%s""",
                         (enabled, enabled, json.dumps(muted), owner))
      elif kind == "achievement_dms":
        await db.execute("UPDATE users SET holo_achievement_dms=%s WHERE discord_id=%s", (enabled, owner))
        return
      await db.execute("SELECT preferences FROM holo_profiles WHERE owner_id=%s FOR UPDATE", (owner,))
      row = await db.fetchone()
      prefs = json.loads(row["preferences"]) if row else {}
      for key in ("trade_dms", "mission_dms", "checkpoint_dms"):
        if kind in ("every", key):
          prefs[key] = enabled
      data = json.dumps(prefs)
      await db.execute("""INSERT INTO holo_profiles(owner_id, preferences) VALUES (%s,%s)
                          ON DUPLICATE KEY UPDATE preferences=%s""", (owner, data, data))
  else:
    raise ValueError("Unknown notification type")


def toggle_label(kind, enabled):
  return f"{DM_LABELS[kind]} DMs {'Enabled' if enabled else 'Disabled'}"


def toggle_style(enabled):
  return discord.ButtonStyle.success if enabled else discord.ButtonStyle.secondary


def control_id(kind, enabled):
  # Encode the desired transition. Repeated clicks on a stale message are idempotent.
  return f"agimus:dm:{'off' if enabled else 'on'}:{kind}"


class DeliveryToggle(discord.ui.Button):
  def __init__(self, kind, enabled):
    self.kind = kind
    self.target = not enabled
    super().__init__(label=toggle_label(kind, enabled), style=toggle_style(enabled),
                     custom_id=control_id(kind, enabled))

  async def callback(self, interaction):
    if interaction.guild_id is not None:
      await interaction.response.send_message("Use these controls in a direct message.", ephemeral=True)
      return
    await interaction.response.defer()
    message = interaction.message
    # The second button identifies the category even when the master switch was clicked.
    category = self.kind
    if category == "all":
      category = next((kind for kind in CATEGORIES if any(
        message.get_component(control_id(kind, state)) for state in (True, False)
      )), None)
    await set_preference(interaction.user.id, self.kind, self.target)
    active, flags = await preferences(interaction.user.id)
    controls = dm_buttons(category, active, flags.get(category))
    original = next((item for item in message.components if isinstance(item, discord.Container)), None)
    if original is None:
      # Legacy plain-text and embed messages keep their original content.
      view = discord.ui.View(*controls, timeout=None, store=False)
    else:
      panel = discord.ui.Container.from_component(original)
      for item in list(panel.items):
        if isinstance(item, discord.ui.ActionRow) and any(
          (getattr(child, "custom_id", None) or "").startswith("agimus:dm:") for child in item.items
        ):
          panel.remove_item(item)
      add_controls(panel, controls)
      view = discord.ui.DesignerView(panel, timeout=None, store=False)
    await interaction.edit_original_response(view=view, allowed_mentions=discord.AllowedMentions.none())


def persistent_controls():
  # Both states remain dispatchable after a restart, including older opt-out buttons.
  view = discord.ui.View(timeout=None)
  for kind in DM_LABELS:
    for enabled in (True, False):
      view.add_item(DeliveryToggle(kind, enabled))
  return view


def dm_buttons(kind, active=True, selected=True):
  controls = [DeliveryToggle("all", active)]
  if kind:
    controls.append(DeliveryToggle(kind, selected))
  return controls


def add_controls(panel, controls):
  if not panel.items or not isinstance(panel.items[-1], discord.ui.Separator):
    panel.add_separator()
  panel.add_row(*controls)


def notification_panel(content, embed):
  """Convert legacy trade receipts and server notices to a single Components V2 card."""
  if embed is None:
    panel = discord.ui.Container(color=discord.Color.blurple())
    panel.add_text("# Activity Alert")
    panel.add_separator()
    panel.add_text(content)
    return panel

  data = embed.to_dict()
  panel = discord.ui.Container(color=data.get("color"))
  if data.get("title"):
    panel.add_text(f"# {data['title']}")
    panel.add_separator()
  if data.get("description"):
    panel.add_text(data["description"])
  for field in data.get("fields", []):
    label = field["name"].strip()
    if label == "\u200b":
      continue
    panel.add_separator()
    panel.add_text(f"### {label}\n{field['value']}")
  image = data.get("image", {}).get("url")
  if image:
    panel.add_gallery(discord.MediaGalleryItem(url=image))
  footer = data.get("footer", {}).get("text")
  if footer:
    panel.add_text(f"-# {footer}")
  return panel


async def send_notification(recipient, kind, content=None, *, embed=None, view=None, **kwargs):
  """Keep public cards untouched. Existing Holodeck senders check both preferences."""
  if kind not in CATEGORIES:
    raise ValueError("Expected a specific notification type")
  if kind not in HOLO:
    async with AgimusDB(dictionary=True) as db:
      await db.execute("SELECT receive_notifications, muted_dm_types, pattern_buffer "
                       "FROM users WHERE discord_id=%s", (str(recipient.id),))
      user = await db.fetchone()
    if not user or not user["receive_notifications"] or kind in json.loads(user["muted_dm_types"] or "{}"):
      return None
    if kind == "buffers" and not user["pattern_buffer"]:
      return None
  if view is None:
    panel = notification_panel(content, embed)
    view = discord.ui.DesignerView(panel, timeout=None, store=False)
  else:
    panel = next(item for item in reversed(view.children) if isinstance(item, discord.ui.Container))
  add_controls(panel, dm_buttons(kind))
  kwargs.setdefault("allowed_mentions", discord.AllowedMentions.none())
  return await recipient.send(view=view, **kwargs)
