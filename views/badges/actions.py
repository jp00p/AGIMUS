"""Owner-only controls shared by private single-badge screens."""
from functools import partial

import discord

from queries.wishlists import (
  db_badge_action_state, db_remove_badge_info_id_from_wishlist, db_set_copy_lock, db_wishlist_and_lock,
)
from services.badges.prestige import PRESTIGE_TIERS, unlocked_prestige_tiers


class BadgeActions:
  def __init__(self, owner, info_id, tier, *, instance_id=None, action=""):
    self.owner = str(owner)
    self.info_id = int(info_id)
    self.tier = tier
    self.instance_id = instance_id
    self.action = action
    self.status = discord.ui.TextDisplay("Badge Status")
    self.lock = discord.ui.Button()
    self.wish = discord.ui.Button()
    self.lab = discord.ui.Button(label="Crystal Lab")
    self.mixes = discord.ui.Button(label="Crystalixes")
    self.lab.callback = partial(self.open_crystals, section="lab_actions")
    self.mixes.callback = partial(self.open_crystals, section="crystalix")
    self.pending = False

  async def load(self):
    tiers = await unlocked_prestige_tiers(self.owner)
    rows = await db_badge_action_state(self.owner, self.info_id)
    self.copies = {r["prestige_level"]: r for r in rows if r["instance_id"]}
    self.special = not rows or bool(rows[0]["special"])
    self.wishlisted = bool(rows and rows[0]["wishlisted"])
    if self.tier is None:
      self.tier = tiers[-1]
    current = self.copies.get(self.tier)
    if current and self.instance_id is None:
      self.instance_id = current["instance_id"]
    available = current and self.tier in tiers and current["instance_id"] == self.instance_id
    locked = bool(current and current["locked"])
    self.lock.label = f"{'Unlock' if locked else 'Lock'} · {PRESTIGE_TIERS[self.tier]}"
    self.lock.disabled = self.lab.disabled = self.mixes.disabled = not available
    self.lock.callback = partial(self.change, action="unlock" if locked else "lock")
    self.wish.label = "Remove from Wishlist" if self.wishlisted else "Add to Wishlist"
    self.wish.disabled = self.special
    self.wish.callback = partial(self.change, action="remove" if self.wishlisted else "add")
    lines = ["### Badge Status"]
    for tier in tiers:
      copy = self.copies.get(tier)
      state = "🔒 Locked" if copy and copy["locked"] else "🔓 Unlocked" if copy else "Not Owned"
      label = PRESTIGE_TIERS[tier]
      if tier == self.tier:
        label = f"**{label}**"
      lines.append(f"{label}: {state}")
    if self.wishlisted:
      lines.append("📜 On your Wishlist")
    elif not self.special and self.copies:
      lines.append("-# Adding to your Wishlist locks all owned tiers.")
    if self.instance_id and not available:
      lines.append("This copy is no longer available. Reopen the badge to refresh it.")
    self.status.content = "\n".join(lines)
    return self

  def add_to(self, view, card):
    self.view = view
    card.add_separator()
    card.add_item(self.status)
    actions = []
    if self.instance_id:
      actions.append(self.lock)
    if not self.special and self.action not in ("wish_add", "wish_remove"):
      actions.append(self.wish)
    if actions:
      card.add_row(*actions)
    if self.instance_id:
      card.add_row(self.lab, self.mixes)

  async def begin(self, interaction):
    if self.pending or self.view.is_finished() or str(interaction.user.id) != self.owner:
      await interaction.response.defer()
      return False
    self.pending = True
    await interaction.response.defer()
    return True

  async def change(self, interaction, *, action):
    if not await self.begin(interaction):
      return
    try:
      if action in ("lock", "unlock"):
        if self.tier in await unlocked_prestige_tiers(self.owner):
          await db_set_copy_lock(self.owner, self.info_id, self.instance_id, self.tier, action == "lock")
      elif action == "add":
        await db_wishlist_and_lock(self.owner, self.info_id)
      else:
        await db_remove_badge_info_id_from_wishlist(self.owner, self.info_id)
      await self.load()
      await interaction.edit_original_response(view=self.view)
    finally:
      self.pending = False
      if hasattr(self.view, "busy"):
        self.view.busy = False

  async def open_crystals(self, interaction, *, section):
    from views.crystals.hub import CrystalHubView, Screen
    if not await self.begin(interaction):
      return
    screen = Screen(section, self.tier, badge_id=self.instance_id, step="manage" if section == "crystalix" else "")
    view = await CrystalHubView.build(interaction, screen)
    await view.display(interaction)
    self.view.stop()
