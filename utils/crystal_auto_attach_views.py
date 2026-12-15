from dataclasses import dataclass, replace
from functools import partial

from utils.component_layout import BadgeContainer
import discord

from queries import crystal_auto_attach as auto
from queries.trade_transactions import TradeConflict
from utils.crystal_trade_views import ICON_DIR, add_button
from utils.database import AgimusDB
from utils.image_utils import generate_badge_collection_images, _get_collection_grid_layout
from utils.prestige import PRESTIGE_TIERS


PRIMARY = discord.ButtonStyle.primary
GREEN = discord.ButtonStyle.success


def scope_label(scope):
  return f"{PRESTIGE_TIERS[scope.prestige]} · {scope.category.replace('_', ' ').title()} → {scope.selection}"


@dataclass(frozen=True)
class Screen:
  name: str = "grid"
  scope: auto.BadgeSet | None = None
  type_id: int | None = None
  rank: int | None = None
  grid_page: int = 0
  page: int = 0
  preview: bool = False
  action: str = "bulk"
  harmonize: bool = False
  save: bool = False
  existing: bool = False
  rule_id: int | None = None


class AutoAttachView(discord.ui.DesignerView):
  def __init__(self, user, screen, note=""):
    super().__init__(timeout=600)
    self.user = user
    self.screen = screen
    self.panel = BadgeContainer(color=discord.Color.teal().value)
    self.add_item(self.panel)
    self.files = []
    self.plan = None
    self.note = note
    self.transition_id = None

  async def interaction_check(self, interaction):
    if interaction.user.id != self.user.id:
      return False
    if self.transition_id is not None:
      await interaction.response.defer()
      return False
    self.transition_id = interaction.id
    self.disable_all_items()
    await interaction.response.edit_message(view=self)
    return True

  async def on_error(self, error, item, interaction):
    await super().on_error(error, item, interaction)
    if interaction.id != self.transition_id:
      return
    recovery = AutoAttachView(self.user, self.screen)
    recovery.heading("Refresh Needed")
    recovery.text("Refresh to check the latest inventory and rule status.")
    destination = "grid" if self.screen.scope else "rules"
    recovery.button(recovery.close_row(), "Refresh", PRIMARY, name=destination, preview=False, page=0)
    if not interaction.response.is_done():
      await interaction.response.defer()
    recovery.message = await interaction.edit_original_response(view=recovery, attachments=[])
    self.stop()

  async def on_timeout(self):
    if self.transition_id is None and self.message is not None:
      self.disable_all_items()
      self.text("Session expired. Reopen `/crystals auto_attach` or `/crystals auto_attach_rules` to continue.")
      try:
        await self.message.edit(view=self)
      except discord.NotFound:
        pass

  def heading(self, title):
    self.text("# Auto Attach Crystals")
    self.panel.add_item(discord.ui.Separator())
    self.text(f"## {title}")
    if self.note:
      self.text(self.note)

  def text(self, message):
    self.panel.add_item(discord.ui.TextDisplay(message))

  def row(self):
    self.panel.add_item(discord.ui.Separator())
    row = discord.ui.ActionRow()
    self.panel.add_item(row)
    return row

  async def close(self, interaction):
    await interaction.delete_original_response()
    self.stop()

  def close_row(self):
    row = self.row()
    add_button(row, "Close", self.close, discord.ButtonStyle.danger)
    return row

  def button(self, row, label, style=discord.ButtonStyle.secondary, **changes):
    add_button(row, label, partial(self.go, **changes), style)

  def select(self, placeholder, options, field, **changes):
    select = discord.ui.Select(placeholder=placeholder, options=options)

    async def picked(interaction):
      await self.go(interaction, **{field: int(interaction.data["values"][0]), **changes})

    select.callback = picked
    self.row().add_item(select)

  def pages(self, page, last, field, *, detail=""):
    if last or detail:
      label = f"Page {page + 1} of {last + 1}"
      self.text(f"-# {detail} · {label}" if detail else f"-# {label}")
    if last:
      row = self.row()
      for label, delta in (("Previous", -1), ("Next", 1)):
        target = page + delta
        add_button(row, label, partial(self.go, **{field: target}), disabled=not 0 <= target <= last)

  async def go(self, interaction, **changes):
    await self.show(interaction, replace(self.screen, **changes))

  async def show(self, interaction, screen, note=""):
    view = await build(self.user, screen, note)
    view.message = await interaction.edit_original_response(view=view, attachments=[], files=view.files)
    self.stop()

  def options(self):
    s = self.screen
    return dict(bulk=s.action in ("bulk", "rule"), existing=s.action == "existing" or (s.action == "bulk" and s.existing),
                harmonize=s.harmonize)

  async def rules(self, rules):
    self.heading("My Rules")
    if not rules:
      self.text("You have no saved rules. Use `/crystals auto_attach` and choose a prestige tier, category, and set to get started.")
      return
    last = (len(rules) - 1) // 25
    page = min(self.screen.page, last)
    options = []
    for r in rules[page * 25:page * 25 + 25]:
      state = "Waiting for more badges" if r["waiting"] else "Active"
      mode = "Attach + Harmonize" if r["harmonize"] else "Attach only"
      options.append(discord.SelectOption(label=f"{r['name']} · {state}"[:100], value=str(r["id"]),
                                          description=f"{scope_label(auto.BadgeSet.from_rule(r))} · {mode}"[:100]))
    self.text("Choose a rule to view its set, edit its Harmonization setting, or stop it. To change its destination, open the new set with `/crystals auto_attach`.")
    self.select("Choose a rule…", options, "rule_id", name="open_rule", page=0)
    self.pages(page, last, "page")

  async def grid(self, rows, crystal, matching):
    s = self.screen
    finished = s.name == "result"
    title = "Updated Set" if finished else "Current Set"
    if s.preview:
      title = f"Preview · Fully Harmonized with {crystal['name']}"
    self.heading(title)
    self.text(f"**{scope_label(s.scope)}**")
    owned = sum(bool(r["in_user_collection"]) for r in rows)
    ownership = f"{owned} of {len(rows)} owned"
    if crystal and not finished:
      self.panel.add_item(discord.ui.Separator())
      heading = f"### {crystal['emoji'] or ''} {crystal['name']} (*x{crystal['copies']}*)"
      detail = discord.ui.TextDisplay("\n".join(filter(None, (heading, crystal["description"]))))
      icon = ICON_DIR / (crystal["icon"] or "")
      if icon.is_file():
        filename = f"selected_crystal{icon.suffix}"
        self.files.append(discord.File(icon, filename=filename))
        thumbnail = discord.ui.Thumbnail(url=f"attachment://{filename}", description=crystal["name"])
        self.panel.add_item(discord.ui.Section(detail, accessory=thumbnail))
      else:
        self.panel.add_item(detail)
      self.panel.add_item(discord.ui.Separator())
    if matching and not finished:
      self.text("**Saved rule** · " + ("Waiting for more badges" if matching["waiting"] else "Active") +
                " · " + ("Attach + Harmonize" if matching["harmonize"] else "Attach only"))
    if owned:
      per_page = _get_collection_grid_layout().badges_per_page
      last = (owned - 1) // per_page
      page = min(s.grid_page, last)
      label = s.scope.selection
      if s.preview:
        rows = [dict(r, crystal_effect=crystal["effect"]) for r in rows]
        label = f"PREVIEW · {label} · {crystal['name']}"
      grid_files = await generate_badge_collection_images(self.user, s.scope.prestige, rows, "sets",
        label, page_number_only=page + 1, owned_only=True)
      self.files.extend(grid_files)
      self.panel.add_gallery(discord.MediaGalleryItem(url=f"attachment://{grid_files[0].filename}", description=title))
      if finished:
        self.text(f"-# {ownership} · Page {page + 1} of {last + 1}")
      else:
        self.pages(page, last, "grid_page", detail=ownership)
    else:
      self.text(f"You don’t own any badges in this set yet.\n-# {ownership}")
    if finished:
      self.button(self.close_row(), "My Rules", PRIMARY, name="rules", page=0, rule_id=None)
      return
    controls = self.row()
    if crystal and owned:
      self.button(controls, "Show Current Set" if s.preview else "Preview Fully Harmonized Set", preview=not s.preview)
    self.button(controls, "Change Crystal" if crystal else "Choose Crystal", PRIMARY, name="pick", page=0)
    if crystal and rows:
      actions = self.row()
      self.button(actions, "Bulk Attach", name="review", action="bulk", save=False, existing=False, page=0)
      self.button(actions, "Harmonize Existing", name="review", action="existing", save=False, existing=False, page=0)
      self.button(actions, "Auto Attach Incoming", PRIMARY, name="review", action="rule", save=True,
                  harmonize=bool(matching["harmonize"]) if matching else s.harmonize, existing=False, page=0)
    if matching:
      self.button(self.row(), "Stop Rule", name="stop", rule_id=matching["id"])
    self.button(self.close_row(), "My Rules", PRIMARY, name="rules", page=0, rule_id=None)

  def picker(self, catalog):
    s = self.screen
    self.heading("Choose a Crystal")
    self.text(scope_label(s.scope))
    catalog = [c for c in catalog if c["copies"] > 0]
    if not catalog:
      self.text("You have no Crystals available to attach.")
    ranks = {c["rank_value"]: c["rarity"] for c in catalog}
    if ranks:
      self.select("Choose a rarity…", [discord.SelectOption(label=n, value=str(i), default=i == s.rank)
                  for i, n in ranks.items()], "rank", page=0)
    items = [c for c in catalog if c["rank_value"] == s.rank]
    if items:
      last = (len(items) - 1) // 25
      page = min(s.page, last)
      self.select("Choose a Crystal…", [discord.SelectOption(label=c["name"], value=str(c["id"]),
        description=f"{c['copies']} available") for c in items[page * 25:page * 25 + 25]], "type_id",
        name="grid", preview=False, page=0, rule_id=None)
      self.pages(page, last, "page")
    self.button(self.close_row(), "Back to Set", name="grid", page=0)

  def review(self, crystal):
    s, p = self.screen, self.plan
    bulk, existing = s.action in ("bulk", "rule"), s.action == "existing"
    saving = s.save
    self.heading(f"Review · {crystal['name']}")
    self.text(f"**{scope_label(s.scope)}**")
    if bulk:
      self.text(f"**{len(p.pairs)} permanent attachments** · {p.available} copies available · {p.targets} eligible badges. "
                f"{p.reserved} copies set aside for trades or Rematerialization.")
      if s.harmonize:
        self.text(f"New attachments will display immediately. {sum(old is not None for _, _, old in p.pairs)} will replace a displayed effect.")
    if existing or (bulk and s.existing):
      self.text(f"**{len(p.switches)} existing attachments** will become the displayed Crystal. This costs zero copies.")
    if saving:
      remaining = p.targets - len(p.pairs)
      self.text(f"**{remaining}** owned badges will still need this Crystal after confirmation." if remaining
                else "This rule will be **Waiting for more badges** after confirmation.")
      mode = "Attach + Harmonize" if s.harmonize else "Attach only"
      self.text(f"**Incoming rule · {mode}**\nApplies to future Crystals from every source. New badges can use available copies from your inventory. AGIMUS will DM when the rule starts waiting for more badges, subject to your notification setting.")
      if p.prior and auto.BadgeSet.from_rule(p.prior) != s.scope:
        self.text(f"**Replaces your current destination** · {scope_label(auto.BadgeSet.from_rule(p.prior))}")
    ids = {b for _, b, _ in p.pairs} | {b for b, _, _ in p.switches}
    names = [r["badge_name"] for r in p.rows if r["badge_instance_id"] in ids]
    if names:
      last = (len(names) - 1) // 10
      page = min(s.page, last)
      self.text("**Badges affected now · A–Z**\n" + "\n".join(names[page * 10:page * 10 + 10]))
      self.pages(page, last, "page")
    if not existing:
      opts = self.row()
      self.button(opts, f"Harmonize new: {'On' if s.harmonize else 'Off'}", harmonize=not s.harmonize, page=0)
      if s.action == "bulk":
        self.button(opts, f"Harmonize existing: {'On' if s.existing else 'Off'}", existing=not s.existing, page=0)
        self.button(opts, f"Save incoming rule: {'On' if s.save else 'Off'}", save=not s.save, page=0)
    actions = self.close_row()
    replace_rule = saving and p.prior and auto.BadgeSet.from_rule(p.prior) != s.scope
    if replace_rule:
      label = "Confirm & Replace Rule"
    elif s.action == "rule":
      label = "Save Rule"
    elif bulk and p.pairs:
      label = f"Attach {'& Harmonize ' if s.harmonize else ''}{len(p.pairs)}"
    elif p.switches:
      label = f"Harmonize {len(p.switches)}"
    else:
      label = "Save Rule" if saving else "No eligible badges"
    self.button(actions, "Back to Set", name="grid", page=0)
    add_button(actions, label, self.confirm, GREEN, disabled=not (p.pairs or p.switches or saving))

  async def confirm(self, interaction):
    s = self.screen
    try:
      plan = await auto.apply_review(str(self.user.id), s.scope, s.type_id, self.plan, save=s.save, **self.options())
    except TradeConflict as exc:
      await self.show(interaction, replace(s, page=0), str(exc))
      return
    activated = len(plan.switches) + (len(plan.pairs) if s.harmonize else 0)
    detail = f"Attached **{len(plan.pairs)}** · Harmonized **{activated}**."
    if s.save:
      detail += " Incoming rule saved."
    changed = {badge for _, badge, _ in plan.pairs} | {badge for badge, _, _ in plan.switches}
    owned = (row for row in plan.rows if row["in_user_collection"])
    first = next((i for i, row in enumerate(owned) if row["badge_instance_id"] in changed), None)
    page = s.grid_page if first is None else first // _get_collection_grid_layout().badges_per_page
    await self.show(interaction, replace(s, name="result", preview=False, page=0, grid_page=page), detail)

  async def remove(self, interaction):
    stopped = await auto.stop_rule(str(self.user.id), self.screen.rule_id)
    await self.show(interaction, Screen(name="rules"), "Rule stopped." if stopped else "That rule was already changed.")


async def build(user, screen, note=""):
  owner = str(user.id)
  async with AgimusDB(dictionary=True) as db:
    rules = await auto.rules_for(db, owner)
  rule = next((r for r in rules if r["id"] == screen.rule_id), None)
  if screen.name in ("open_rule", "stop") and not rule:
    screen, note = Screen(name="rules"), "That rule has changed. Choose a current rule."
  if screen.name == "open_rule":
    screen = Screen(scope=auto.BadgeSet.from_rule(rule), type_id=rule["crystal_type_id"], harmonize=bool(rule["harmonize"]))
  view = AutoAttachView(user, screen, note)
  if screen.name == "rules":
    await view.rules(rules)
    view.close_row()
    return view
  if screen.name == "stop":
    view.heading("Stop Auto Attach?")
    view.text(f"**{rule['name']}** · {scope_label(auto.BadgeSet.from_rule(rule))}\nExisting attachments and displayed effects stay in place.")
    row = view.row()
    add_button(row, "Stop Rule", view.remove, discord.ButtonStyle.danger)
    view.button(row, "Back", name="open_rule")
    view.close_row()
    return view
  catalog = await auto.catalog(owner)
  if screen.name == "pick":
    view.picker(catalog)
    return view
  crystal = next((c for c in catalog if c["id"] == screen.type_id), None)
  if screen.name == "review":
    async with AgimusDB(dictionary=True) as db:
      view.plan = await auto.read_plan(db, owner, screen.scope, screen.type_id, **view.options())
    view.review(crystal)
    return view
  async with AgimusDB(dictionary=True) as db:
    rows = await auto.set_rows(db, owner, screen.scope, screen.type_id)
  matching = next((r for r in rules if r["crystal_type_id"] == screen.type_id and auto.BadgeSet.from_rule(r) == screen.scope), None)
  await view.grid(rows, crystal, matching)
  return view
