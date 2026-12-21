"""Private Crystalix controls and public Vix and Unvix announcements."""
from __future__ import annotations

import asyncio
import random
from dataclasses import replace
from io import BytesIO
from typing import TYPE_CHECKING

import discord

from common.channel_utils import get_channel_id
from common.config_utils import config
from common.logs import logger
from queries import badge_instances, crystalix as mixes
from queries.trade_transactions import TradeConflict
from views.shared.components import BadgeContainer, badge_metadata
from views.crystals.common import CRYSTALIX
from rendering.crystals.crystalix_icons import crystalix_icon
from views.crystals.trade_review import ICON_DIR
from views.crystals.components import PRIMARY, OpenCrystalHub, button, permitted, directions, rarity_label
from rendering.badges.slots import generate_badge_preview
from services.badges.prestige import PRESTIGE_TIERS


if TYPE_CHECKING:
  from views.crystals.hub import CrystalHubView


CRYSTALIX_TAGLINE = "That's a helluva combination!"

PREVIEW_FLAVOR = (
  "The effect is visible, but the pattern is still shifting.",
  "The effect is clear. The pattern is still settling.",
  "You can see the effect as the pattern takes shape.",
  "The effect has come into focus, but the pattern is still changing.",
  "The pattern is still forming around the visible effect.",
  "The effect is steady. The pattern is still in flux.",
  "The effect is visible while the pattern stabilizes.",
  "The effect has settled, but the pattern is still shifting.",
  "The pattern is taking shape. You can already see the effect.",
  "The effect is clear, though the pattern hasn't quite settled.",
)


SOURCE_LABELS = {"inventory": "In Inventory", "attached": "Attuned to Badge"}
SPEND_SECONDS = 5
CHANNEL_REQUIRED = "Vixing and Unvixing require access to #gelrak-v and permission for AGIMUS to post there."
ORCHID_REQUIRED = "You need one Tuvix Orchid to Vix or Unvix."
TRADE_LOCK = "Finish or cancel the active Badge trade before Vixing or Unvixing."
PREVIEW_GIFS =  ("https://i.imgur.com/YSwvM4T.gif", "https://i.imgur.com/gRBMTV1.gif")
VIX_GIF = "https://i.imgur.com/wJrqpDX.gif"
UNVIX_GIF = "https://i.imgur.com/7stuYAN.gif"


async def render(view: CrystalHubView, interaction, notice):
  flow = CrystalixScreens(view)
  if await permitted(interaction, CRYSTALIX):
    await flow.crystalix(interaction, notice)
  else:
    view.heading("Crystalixes", "crystalix")
    flow.crystalix_alert(directions(CRYSTALIX))
  flow.show_crystalix_alerts()


class CrystalixScreens:
  """Keep preview data and spending callbacks local to a single rendered step."""

  def __init__(self, view: CrystalHubView):
    self.view = view
    self.alerts = {}

  def stage(self, step, **changes):
    screen = self.view.screen
    fields = dict(step=step, badge_id=screen.badge_id, ingredients=screen.ingredients, instance=screen.instance)
    # Carry the inventory-only starter through preview until the user removes it.
    if screen.type_id in changes.get("ingredients", screen.ingredients):
      fields["type_id"] = screen.type_id
    return screen.child("crystalix", **(fields | changes))

  def crystalix_alert(self, message, *, error=False):
    if message:
      self.alerts[message] = error or self.alerts.get(message, False)

  def show_crystalix_alerts(self):
    if self.alerts:
      # Group related messages in a single read-only card below the interactive panel.
      error = any(self.alerts.values())
      title = "Crystalix Error" if error else "Crystalix Warning"
      alert = BadgeContainer(color=discord.Color.red() if error else discord.Color.orange())
      alert.add_text(f"# {title}")
      alert.add_separator()
      alert.add_text("\n\n".join(self.alerts))
      self.view.add_item(alert)

  async def crystalix(self, interaction, notice):
    self.crystalix_alert(notice, error=notice != TRADE_LOCK)
    screen = self.view.screen
    account = await mixes.wallet(self.view.actor)
    if not account or not account["enabled"]:
      self.view.heading("Crystalixes", "crystalix")
      self.crystalix_alert("Crystalixes are currently unavailable.", error=True)
      return
    self.auto_harmonize = bool(account["auto"])
    self.balance = account["orchids"]
    blocked = ORCHID_REQUIRED if not self.balance else ""
    if not blocked and not self.reveal_channel(interaction):
      blocked = CHANNEL_REQUIRED
    if blocked and screen.step not in ("", "existing", "manage", "inspect", "reveal", "returned"):
      # Another session may have spent the last Orchid. Back should skip the stale selections.
      self.view.screen = screen = type(screen)("crystalix", prestige=screen.prestige)
    if not screen.badge_id:
      await self.vix_start(blocked)
      return

    if not blocked and screen.step != "returned" and await mixes.in_active_trade(screen.badge_id):
      blocked = TRADE_LOCK
      if screen.step in ("build", "review", "remove", "refund"):
        while screen.previous and screen.step not in ("manage", "badge_first", "crystal_first"):
          screen = screen.previous
        if screen.step != "manage":
          screen = screen.child("crystalix", step="manage", badge_id=self.view.screen.badge_id)
        self.view.screen = screen

    steps = {
      "manage": ("Manage Crystalixes", "manage_crystalixes", self.manage),
      "inspect": ("Crystalix Details", None, self.saved_crystalix),
      "refund": ("Unvix Crystalix", None, self.saved_crystalix),
      "reveal": ("Crystalix Created!", None, self.saved_crystalix),
      "returned": ("Crystals Unvixed!", None, self.returned),
      "build": ("Vix Crystals", "mix", self.ingredients),
      "remove": ("Remove Crystals", None, self.ingredients),
      "review": ("Preview Crystalix", None, self.ingredients),
    }
    title, banner, show = steps[screen.step]
    self.view.heading(title, banner)
    badge = await self.view.owned_badge(on_missing=self.crystalix_alert)
    if not badge:
      return
    self.reviewed_badge = badge
    if screen.step not in ("reveal", "returned"):
      self.view.current_effect(badge)
    await show(interaction, badge, blocked)

  async def returned(self, interaction, badge, blocked):
    screen, panel = self.view.screen, self.view.panel
    panel.add_separator()
    panel.add_text(f"**{screen.result_name}** was Unvixed. The component Crystals are back in your inventory.")
    self.add_announcement_link(interaction)
    home = type(screen)("crystalix", prestige=screen.prestige)
    await self.add_manage_button(home)

  async def manage(self, interaction, badge, blocked):
    bid, panel = self.view.screen.badge_id, self.view.panel
    saved = await mixes.collection(bid)
    if not blocked:
      available = await mixes.available(self.view.actor, bid)
      if not mixes.starting_ranks({p["rarity_rank"] for p in available.values()}):
        blocked = "This Badge needs two compatible Crystals before you can Vix."
    empty = "" if saved else "No Crystalixes on this Badge yet."
    if not saved and not blocked:
      empty += " Choose **Vix Crystals** to start."
    self.crystalix_alert(blocked)
    await self.show_current_badge(interaction, badge, caption=empty)
    if saved:
      await self.list_saved(list(saved.items()), badge["active_crystalix_id"])
    panel.add_row(self.view.link("Vix Crystals", self.stage("build", ingredients=(), instance=None), PRIMARY, disabled=bool(blocked)))

  async def saved_crystalix(self, interaction, badge, blocked):
    screen, panel = self.view.screen, self.view.panel
    parts = (await mixes.collection(screen.badge_id)).get(screen.instance)
    if not parts:
      self.crystalix_alert("This Crystalix is no longer on this Badge.", error=True)
      return
    self.preview_name = parts[0]["mix_name"]
    active = badge["active_crystalix_id"] == screen.instance
    rendered = True
    if screen.step == "reveal":
      panel.add_separator()
      await self.result_row(parts, self.preview_name, panel, self.view.files)
    else:
      if screen.step == "refund":
        await self.show_current_badge(interaction, badge)
      else:
        rendered = await self.composite(interaction, badge, parts)
      await self.saved_row(parts, active)
      self.component_rows(parts, panel, self.view.files)
      if blocked:
        self.crystalix_alert(blocked)
    if screen.step == "refund":
      await self.confirm_unvix(interaction, parts, active)
      return
    await self.saved_actions(interaction, parts, active, rendered, blocked)

  async def confirm_unvix(self, interaction, parts, active):
    warning = "Unvixing costs an Orchid, spend wisely."
    if active:
      warning += "\n\n⚠️ This Crystalix is harmonized. Unvixing it will leave this Badge without an active effect. ⚠️"
    self.crystalix_alert(warning)
    if not self.reveal_channel(interaction):
      self.crystalix_alert("Unvixing requires access to #gelrak-v and permission for AGIMUS to post there.")
      return
    await self.spend(parts, "unmix", "Confirm Unvix", discord.ButtonStyle.danger)

  async def saved_actions(self, interaction, parts, active, rendered, blocked):
    screen, panel = self.view.screen, self.view.panel
    action = "deactivate" if active else "harmonize"
    allowed = await permitted(interaction, "crystals activate")
    if not allowed:
      self.crystalix_alert(directions("crystals activate", interaction))
    if screen.step == "reveal":
      self.add_announcement_link(interaction)
    if allowed and (active or rendered):
      await self.prepare(action, parts)
    controls = []
    if self.balance:
      controls.append(self.view.link("Unvix", self.stage("refund"), disabled=bool(blocked)))
    controls.append(button("Deactivate" if active else "Harmonize", self.finish, PRIMARY,
                           disabled=not allowed or not (active or rendered)))
    panel.add_row(*controls)

  async def ingredients(self, interaction, badge, blocked):
    screen, panel = self.view.screen, self.view.panel
    by_id = await mixes.available(self.view.actor, screen.badge_id)
    if any(i not in by_id or (i == screen.type_id and by_id[i]["link_id"]) for i in screen.ingredients):
      self.crystalix_alert("A selected Crystal is no longer available. Choose your components again.", error=True)
      panel.add_row(self.view.link("Start Over", self.stage("build", ingredients=())))
      return
    parts = [by_id[i] for i in screen.ingredients]
    ranks_used = [p["rarity_rank"] for p in parts]
    if parts and not mixes.compatible(ranks_used):
      self.crystalix_alert("These Crystals can no longer be combined.", error=True)
      panel.add_row(self.view.link("Start Over", self.stage("build", ingredients=())))
      return
    if screen.step == "review":
      await self.review_recipe(interaction, badge, parts)
      return
    await self.show_current_badge(interaction, badge)
    if screen.step == "remove":
      self.removal_picker(parts)
      return
    self.ingredient_picker(parts, by_id, ranks_used)

  def removal_picker(self, parts):
    panel = self.view.panel
    self.component_rows(parts, panel, self.view.files, show_source=True)
    panel.add_separator()
    panel.add_text("Choose one or more Crystals to remove. Selecting them updates the Vixer immediately.")
    remove = discord.ui.Select(
      placeholder="Choose Crystals to Remove", min_values=1, max_values=len(parts),
      options=[discord.SelectOption(label=p["name"], emoji=p["emoji"], description=self.source_label(p),
                                    value=str(p["id"])) for p in parts]
    )
    remove.callback = self.remove_parts
    panel.add_row(remove)

  async def review_recipe(self, interaction, badge, parts):
    screen, panel = self.view.screen, self.view.panel
    key = mixes.key(screen.ingredients)
    recipe = (await mixes.names([key])).get(key)
    if not recipe:
      self.crystalix_alert("This combination is unavailable. Go back to choose different Crystals.", error=True)
      return
    self.preview_name = "Combined Crystal effect on the selected Badge"
    if not await self.composite(interaction, badge, parts):
      return
    self.component_rows(parts, panel, self.view.files, show_source=True)
    panel.add_separator()
    auto = self.auto_harmonize
    if auto:
      outcome = ("This Crystalix will replace the current effect."
                 if badge["active_crystal_id"] or badge["active_crystalix_id"]
                 else "This Crystalix will be automatically harmonized.")
    elif badge["active_crystal_id"] and any(p["link_id"] == badge["active_crystal_id"] for p in parts):
      outcome = "The active Crystal is a component. This Badge will have no active effect."
    else:
      outcome = "This Crystalix will be inactive."
    panel.add_text(f"{random.choice(PREVIEW_FLAVOR)} Vix these Crystals to reveal its name and form.")
    self.crystalix_alert(f"{outcome}\n\n⚠️ Vixing costs an Orchid. If you wish to Unvix later, it will cost another Orchid! ⚠️")
    if not self.reveal_channel(interaction):
      self.crystalix_alert("Vixing requires access to #gelrak-v and permission for AGIMUS to post the reveal there.")
      return
    self.preview_name = recipe["name"]
    await self.spend(parts, "mix", "Confirm Vix", PRIMARY, auto=auto)

  def ingredient_picker(self, parts, by_id, ranks_used):
    screen, panel = self.view.screen, self.view.panel
    candidates = [p for p in by_id.values() if mixes.compatible([*ranks_used, p["rarity_rank"]])]
    options = [(p["name"], p["id"], self.source_label(p)) for p in candidates if p["rarity_rank"] == screen.rank]
    if parts:
      # Keep the preview and navigation within Discord's 40-component limit on crowded pickers.
      paginated = len(options) > 25 or bool(screen.query)
      compact = paginated and (len(parts) >= 3 or (len(parts) == 2 and bool(screen.query)) or bool(self.alerts))
      self.component_rows(parts, panel, self.view.files, show_source=True, compact=compact)
    else:
      panel.add_text("Choose a starting rarity, then select a Crystal.")
    if not parts:
      available_ranks = {p["rarity_rank"] for p in candidates}
      starts = mixes.starting_ranks(available_ranks)
      candidates = [p for p in candidates if p["rarity_rank"] in starts]
      if not candidates:
        self.crystalix_alert("You need two compatible Crystals of different rarities. Check your inventory and the Crystals attuned to this Badge.")
        return
    ranks = {p["rarity_rank"]: p for p in candidates}
    if ranks:
      self.view.select("Choose the Next Rarity" if parts else "Choose a Starting Rarity", [
        discord.SelectOption(label=rarity_label(p["rarity"]), emoji=p["emoji"], value=str(rank), default=rank == screen.rank)
        for rank, p in ranks.items()], self.pick_vix_rank)
    if screen.rank in ranks:
      self.view.picker("Choose a Crystal", options, self.pick_vix_part, "No eligible Crystals.", compact=True)
    actions = []
    if parts:
      actions.append(self.view.link("Remove Crystals", self.stage("remove")))
    if len(parts) >= 2:
      actions.append(button("Preview Crystalix", self.preview_crystalix, PRIMARY))
    if actions:
      panel.add_row(*actions)

  def add_announcement_link(self, interaction):
    url = self.view.screen.announcement
    if url and interaction.channel_id != get_channel_id("gelrak-v"):
      self.view.panel.add_row(discord.ui.Button(label="Go To Announcement", style=discord.ButtonStyle.link, url=url))

  async def show_current_badge(self, interaction, badge, *, caption=""):
    file, url = await self.current_preview(badge)
    if file.fp.getbuffer().nbytes <= interaction.guild.filesize_limit:
      self.view.files.append(file)
      self.view.panel.add_badge_preview(discord.MediaGalleryItem(url=url, description=badge["badge_name"]), caption=caption)
    else:
      file.close()
      self.crystalix_alert("The Badge preview exceeds this server's upload limit.", error=True)
      self.view.panel.add_notices(caption)

  async def current_preview(self, badge, *, removing=None):
    preview = dict(badge)
    if removing and removing == badge.get("active_crystalix_id"):
      preview.update(crystal_effect=None, crystal_icon=None, active_crystalix_id=None, crystal_name=None)
    return await generate_badge_preview(self.view.user.id, preview, theme="teal")

  @staticmethod
  def source_label(part):
    return SOURCE_LABELS["attached" if part["link_id"] else "inventory"]

  async def saved_row(self, parts, active, *, summary=False):
    name = parts[0]["mix_name"]
    status = "Harmonized" if active else "Inactive"
    heading = "###" if summary else "##"
    text = f"{heading} {name} · `[{status}]`\n{CRYSTALIX_TAGLINE}"
    if summary:
      text += "\n\n" + " + ".join(f"{p['emoji']} {p['name']}" for p in parts)
    self.icon_row(self.view.panel, self.view.files, text, name, await crystalix_icon(parts, ICON_DIR))

  async def list_saved(self, entries, active):
    screen = self.view.screen
    # Filter controls and warning cards share the component budget with the thumbnails.
    per_page = 2 if screen.query or self.alerts else 3
    if screen.query:
      query = screen.query.casefold()
      entries = [(ident, parts) for ident, parts in entries
                 if query in parts[0]["mix_name"].casefold() or any(query in p["name"].casefold() for p in parts)]
    if not entries:
      self.view.panel.add_text("No matching combinations.")
      self.view.pages(0, per_page)
      return
    subset = entries[self.view.page_slice(len(entries), per_page)]
    options = []
    for index, (ident, parts) in enumerate(subset):
      name = parts[0]["mix_name"]
      await self.saved_row(parts, active == ident, summary=True)
      options.append(discord.SelectOption(label=name[:100], value=str(index)))

    async def pick(interaction, index):
      ident, _ = subset[int(index)]
      await self.view.move(interaction, self.stage("inspect", instance=ident))

    self.view.select("Choose a Filtered Crystalix" if screen.query else "Inspect a Crystalix", options, pick,
                     identities=[ident for ident, _ in subset])
    if len(entries) > per_page or screen.query:
      self.view.pages(len(entries), per_page)

  @staticmethod
  def icon_row(panel, files, text, label, icon):
    if not icon or not icon.is_file():
      panel.add_text(text)
      return
    filename = f"crystal_{len(files)}{icon.suffix}"
    files.append(discord.File(icon, filename=filename))
    thumbnail = discord.ui.Thumbnail(url=f"attachment://{filename}", description=label)
    panel.add_section(discord.ui.TextDisplay(text), accessory=thumbnail)

  async def result_row(self, parts, name, panel, files):
    icon = await crystalix_icon(parts, ICON_DIR)
    self.icon_row(panel, files, f"# {name}\n{CRYSTALIX_TAGLINE}", name, icon)

  def component_rows(self, parts, panel, files, *, show_source=False, returned=False, compact=False):
    if not panel.items or not isinstance(panel.items[-1], discord.ui.Separator):
      panel.add_separator()
    heading = "## Recovered Crystals" if returned else "## Component Crystals"
    if not compact:
      panel.add_text(heading)
    lines = [heading]
    for part in parts:
      label = part["name"]
      text = f"### {part['emoji']} {label} · {rarity_label(part['rarity'])}"
      if show_source:
        text += f" [{self.source_label(part)}]"
      if part["description"]:
        text += f"\n{part['description'].strip()}"
      if compact:
        lines.append(text)
      else:
        self.icon_row(panel, files, text, label, ICON_DIR / (part["icon"] or ""))
    if compact:
      panel.add_text("\n".join(lines))

  @staticmethod
  def reveal_channel(interaction):
    guild = interaction.guild
    channel = guild.get_channel(get_channel_id("gelrak-v")) if guild else None
    if not channel:
      return None
    player = channel.permissions_for(interaction.user)
    bot = channel.permissions_for(guild.me)
    if (player.view_channel and player.read_message_history and player.send_messages
        and bot.view_channel and bot.send_messages and bot.embed_links and bot.attach_files):
      return channel
    return None

  async def post_reveal(self, channel, *, unvix):
    badge, parts, name = self.reviewed_badge, self.parts, self.preview_name
    card = BadgeContainer(color=discord.Color(0x467899 if unvix else 0x49A9AF))
    title = "# CRYSTALS VIXED!"
    if unvix:
      emoji = config["all_emoji"].get("janeway_lol_lmao", ":janeway_lol_lmao:")
      title = f"# CRYSTALS UNVIXED! {emoji}"
    card.add_text(title)
    card.add_separator()
    if unvix:
      card.add_text(f"The transporter beam splits into {len(parts)} distinct signatures. "
                    f"{self.view.user.mention} has Unvixed **{name}** and recovered the component Crystals!")
    else:
      card.add_text(f"The Orchid vanishes in a flash. {len(parts)} patterns resolve into one. "
                    f"{self.view.user.mention} has Vixed a new Crystalix!")
    card.add_separator()
    files = []
    try:
      if unvix:
        file, url = await self.current_preview(badge, removing=self.view.screen.instance)
        files.append(file)
        description = f"{badge['badge_name']} after Unvixing {name}"
      else:
        await self.result_row(parts, name, card, files)
        filename, data = self.reveal_image
        files.append(discord.File(BytesIO(data), filename=filename))
        url = f"attachment://{filename}"
        description = f"{badge['badge_name']} with {name}"
      badge_info = badge_metadata(badge["badge_name"], PRESTIGE_TIERS[self.view.screen.prestige])
      card.add_badge_preview(discord.MediaGalleryItem(url=url, description=description), heading=badge_info)
      self.component_rows(parts, card, files, returned=unvix)
      card.add_row(OpenCrystalHub())
      return await channel.send(view=discord.ui.DesignerView(card, timeout=None, store=False),
                                files=files, allowed_mentions=discord.AllowedMentions.none())
    finally:
      for file in files:
        file.close()

  async def manageable_badges(self):
    rows = await mixes.existing_badges(self.view.actor)
    return [row for row in rows if row["prestige_level"] in self.view.tiers]

  async def add_manage_button(self, home):
    badges = await self.manageable_badges()
    target = home.child("crystalix", step="existing")
    self.view.panel.add_row(self.view.link("Manage Existing Crystalixes", target, PRIMARY, disabled=not badges))

  async def vix_start(self, blocked):
    starts = {
      "": self.home,
      "existing": self.existing,
      "badge_first": self.first_selection,
      "crystal_first": self.first_selection,
    }
    await starts[self.view.screen.step](blocked)

  async def existing(self, blocked):
    screen, panel = self.view.screen, self.view.panel
    rows = await self.manageable_badges()
    tiers = sorted({row["prestige_level"] for row in rows})
    if not tiers:
      self.view.heading("Manage Existing Crystalixes", "manage_crystalixes")
      panel.add_text("You don't have any Crystalixes on your Badges yet.")
      return
    if screen.prestige not in tiers:
      self.view.screen = screen = replace(screen, prestige=tiers[-1], page=0, query="")
    self.view.heading("Manage Existing Crystalixes", "manage_crystalixes", tier=True)
    self.view.tier_picker(tiers)
    badges = [(row["badge_name"], row["id"], f"{row['total']} Crystalix{'es' if row['total'] != 1 else ''}")
              for row in rows if row["prestige_level"] == screen.prestige]
    self.view.picker("Choose a Badge", badges, self.destination_badge, "No Crystalixes in this tier.")

  async def home(self, blocked):
    screen, panel = self.view.screen, self.view.panel
    self.view.heading("Crystalixes", "crystalix")
    panel.add_text("Combine two to four Crystals of different rarities on one Badge. Vixing and Unvixing each cost one Tuvix Orchid. Previewing and harmonizing are free.")
    panel.add_notices(f"### 🌺 Tuvix Orchids: `{self.balance}`", "Level up or spend Tongo Dividends to get more!")
    inventory = False
    if not blocked:
      has_badges, has_pair, inventory = await mixes.starting_choices(self.view.actor, self.view.tiers, overview=True)
      if not has_badges:
        blocked = "No Badges are available for Vixing."
      elif not has_pair:
        blocked = "No Crystal combinations are available on your Badges."
    if not blocked and not inventory:
      self.crystalix_alert("No inventory Crystals are available to start. Use **Badge First** with attuned Crystals.")
      panel.add_row(self.view.link("Badge First", self.stage("badge_first"), PRIMARY))
    else:
      if blocked:
        self.crystalix_alert(blocked)
      else:
        panel.add_separator()
      self.view.starting_point(self.start_vix, badge_hint="Choose a Badge to Vix Crystals.", disabled=bool(blocked))
    await self.add_manage_button(screen)

  async def first_selection(self, blocked):
    screen = self.view.screen
    badge_first = screen.step == "badge_first"
    title = "Badge First" if badge_first else "Crystal First"
    choices, by_tier = await mixes.starting_choices(self.view.actor, self.view.tiers, screen.type_id, badge_first=badge_first)
    picking_badge = badge_first or screen.type_id is not None
    tiers = sorted(by_tier)
    if picking_badge and tiers and screen.prestige not in tiers:
      self.view.screen = screen = replace(screen, prestige=tiers[-1], page=0, query="")
      self.view.prestige = screen.prestige
    self.view.heading(f"Crystalixes · {title}", "crystalix", tier=picking_badge and bool(tiers))
    if picking_badge:
      await self.first_badge(choices, by_tier, tiers, badge_first)
    else:
      self.inventory_picker(choices)

  async def first_badge(self, choices, by_tier, tiers, badge_first):
    screen, panel = self.view.screen, self.view.panel
    if not tiers:
      if badge_first:
        self.crystalix_alert("No Badges are available for Vixing.")
      else:
        self.crystalix_alert("This Crystal is no longer available in inventory or has no eligible Badges. Go back to choose another.", error=True)
      return
    targets = by_tier[screen.prestige]
    if badge_first:
      eligible = {bid for _, bid in targets}
      rows = await badge_instances.db_get_user_badge_instances(self.view.user.id, prestige=screen.prestige)
      items = [(b["badge_name"], b["badge_instance_id"], b.get("crystal_name") or "")
               for b in rows if b["badge_instance_id"] in eligible]
      callback = self.destination_badge
    else:
      part = next(p for p in choices if p["id"] == screen.type_id)
      self.component_rows([part], panel, self.view.files)
      items = [(name, bid, "") for name, bid in targets]
      callback = self.start_on_badge
    self.view.tier_picker(tiers)
    self.view.picker("Choose a Badge", items, callback, "No eligible Badges in this tier.")

  def inventory_picker(self, choices):
    screen = self.view.screen
    if not choices:
      self.crystalix_alert("No Crystals in your inventory can start a combination. Choose **Badge First** to use attuned Crystals.")
      return
    if screen.rank is None:
      ranks = {p["rarity_rank"]: p for p in choices}
      self.view.select("Choose a Rarity", [
        discord.SelectOption(label=rarity_label(p["rarity"]), emoji=p["emoji"], value=str(rank))
        for rank, p in ranks.items()], self.first_rarity)
      return

    items = [(p["name"], p["id"], "") for p in choices if p["rarity_rank"] == screen.rank]
    self.view.picker("Choose a Crystal", items, self.first_crystal, "No eligible Crystals remain in this rarity.")

  async def start_vix(self, interaction, value):
    await self.view.move(interaction, self.stage(value))

  async def first_rarity(self, interaction, value):
    await self.view.move(interaction, self.stage("crystal_first", rank=int(value)))

  async def first_crystal(self, interaction, value):
    await self.view.move(interaction, self.stage("crystal_first", rank=self.view.screen.rank, type_id=value))

  async def start_on_badge(self, interaction, value):
    await self.view.move(interaction, self.stage("build", badge_id=value, ingredients=(self.view.screen.type_id,)))

  async def destination_badge(self, interaction, value):
    step = "manage" if self.view.screen.step == "existing" else "build"
    await self.view.move(interaction, self.stage(step, badge_id=value))

  async def pick_vix_rank(self, interaction, value):
    await self.view.move(interaction, self.stage("build", rank=int(value)))

  async def pick_vix_part(self, interaction, value):
    await self.view.move(interaction, self.stage("build", ingredients=(*self.view.screen.ingredients, value)))

  async def remove_parts(self, interaction):
    screen = self.view.screen
    values = set(interaction.data.get("values", []))
    if not values or not values.issubset({str(i) for i in screen.ingredients}):
      await self.view.move(interaction, screen.previous, "Choose Crystals from the current selection.")
      return
    remaining = tuple(i for i in screen.ingredients if str(i) not in values)
    starter = screen.type_id if screen.type_id in remaining else None
    await self.view.move(interaction, replace(screen.previous, ingredients=remaining, type_id=starter, rank=None, page=0, query=""))

  async def composite(self, interaction, badge, parts):
    try:
      file, url = await generate_badge_preview(self.view.user.id, dict(badge), crystal={"effect": mixes.effect(parts)}, theme="teal")
    except (OSError, ValueError, RuntimeError):
      logger.exception("Could not render Crystalix preview for badge %s", badge["badge_instance_id"])
      self.crystalix_alert("AGIMUS couldn't render this preview. No Orchid was spent.", error=True)
      return False
    if file.fp.getbuffer().nbytes > interaction.guild.filesize_limit:
      file.close()
      self.crystalix_alert("This preview exceeds the server upload limit. No Orchid was spent.", error=True)
      return False
    if self.view.screen.step == "review":
      self.reveal_image = file.filename, file.fp.getvalue()
    self.view.files.append(file)
    self.view.panel.add_badge_preview(discord.MediaGalleryItem(url=url, description=self.preview_name))
    return True

  async def prepare(self, action, parts, *, auto=False):
    badge = self.reviewed_badge
    state = {
      "badge": self.view.screen.badge_id, "tier": self.view.screen.prestige, "instance": self.view.screen.instance,
      "appearance": [badge[k] for k in ("badge_info_id", "active_crystal_id", "active_crystalix_id")],
      "name": self.preview_name, "parts": mixes.signature(parts), "auto": auto,
      "preview": action == "mix" and bool(self.reveal_image),
    }
    self.parts = parts
    self.operation = action
    self.session_token = await mixes.session(self.view.actor, action, state)

  async def spend(self, parts, action, label, style, *, auto=False):
    await self.prepare(action, parts, auto=auto)
    self.view.panel.add_separator()
    self.view.panel.add_text(f"### 🌺 Tuvix Orchids: `{self.balance}`")
    self.view.panel.add_row(button(label, self.finish, style))

  async def loading(self, interaction, title, detail, gif):
    progress = BadgeContainer(color=discord.Color.teal())
    progress.add_text(f"# {title}")
    progress.add_separator()
    progress.add_text(detail)
    progress.add_gallery(discord.MediaGalleryItem(url=gif))
    view = discord.ui.DesignerView(progress, timeout=None, store=False)
    await interaction.edit_original_response(view=view, attachments=[])

  async def preview_crystalix(self, interaction):
    await interaction.response.defer()
    await self.loading(interaction, "Preview Crystalix", "The pattern is shifting…", random.choice(PREVIEW_GIFS))
    # Render while the animation is visible, allowing two seconds even for cached frames.
    view, _ = await asyncio.gather(self.view.build(interaction, self.stage("review")), asyncio.sleep(2))
    await self.view.swap(interaction, view)

  def management_screen(self):
    manage = self.view.screen
    while manage.previous and manage.step not in ("manage", "badge_first", "crystal_first"):
      manage = manage.previous
    if manage.step in ("badge_first", "crystal_first"):
      # Both creation paths enter the Vixer directly. Receipts lead to badge management.
      manage = manage.child("crystalix", step="manage", badge_id=self.view.screen.badge_id)
    return manage

  async def spend_channel(self, interaction, manage, unvix):
    if not await mixes.ready_to_spend(self.view.actor, self.session_token, SPEND_SECONDS):
      await self.view.move(interaction, manage, "This confirmation is no longer available. No Orchid was spent.")
      return
    if await mixes.in_active_trade(self.view.screen.badge_id):
      await self.view.move(interaction, manage, TRADE_LOCK)
      return
    if not self.reveal_channel(interaction):
      await self.view.move(interaction, manage, "Cannot post in #gelrak-v. No Orchid was spent.")
      return
    if unvix:
      await self.loading(interaction, "Unvixing Crystals…", "The transporter is separating the patterns…", UNVIX_GIF)
    else:
      await self.loading(interaction, "Vixing Crystals…", "The Orchid dissolves into the beam. A new pattern is taking shape…",
                         VIX_GIF)
    await asyncio.sleep(SPEND_SECONDS)
    channel = self.reveal_channel(interaction)
    if not channel:
      await self.view.move(interaction, manage, "Cannot post in #gelrak-v. No Orchid was spent.")
    return channel

  async def finish(self, interaction):
    await interaction.response.defer()
    manage = self.management_screen()
    spending = self.operation in ("mix", "unmix")
    unvix = self.operation == "unmix"
    if spending:
      channel = await self.spend_channel(interaction, manage, unvix)
      if not channel:
        return

    command = "crystals attach" if spending else "crystals activate"
    if not await permitted(interaction, command):
      await self.view.move(interaction, manage, directions(command, interaction))
      return
    try:
      instance = await mixes.commit(self.view.actor, self.session_token, interaction.id)
    except TradeConflict as error:
      await self.view.move(interaction, manage, str(error))
      return
    if not spending:
      await self.view.move(interaction, manage)
      return
    await self.announce_result(interaction, manage, channel, instance, unvix)

  async def announce_result(self, interaction, manage, channel, instance, unvix):
    # Publish only committed actions. Discord failures must never repeat the spend.
    url, notice = "", ""
    try:
      announcement = await self.post_reveal(channel, unvix=unvix)
      url = announcement.jump_url
    except (discord.HTTPException, OSError, ValueError, RuntimeError):
      logger.exception("Crystalix saved but announcement failed for badge %s", manage.badge_id)
      notice = "One Orchid was spent and your changes were saved. AGIMUS couldn't post the announcement in #gelrak-v."
    result = manage.child("crystalix", step="returned" if unvix else "reveal", badge_id=manage.badge_id,
                          instance=instance, result_name=self.preview_name, announcement=url)
    await self.view.move(interaction, result, notice)
