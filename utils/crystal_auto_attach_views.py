from dataclasses import dataclass, replace
from functools import partial
from typing import TYPE_CHECKING

from utils.component_layout import BadgeContainer
import discord

from queries import crystal_auto_attach as auto
from queries.trade_transactions import TradeConflict
from utils.crystal_trade_views import ICON_DIR, add_button
from utils.database import AgimusDB
from utils.image_utils import generate_badge_collection_images, _get_collection_grid_layout
from utils.prestige import PRESTIGE_TIERS, unlocked_prestige_tiers
from utils.crystal_ui import PRIMARY, PrivateView, banner, permitted, directions, rarity_label

if TYPE_CHECKING:
  from utils.crystal_hub_views import Screen as HubScreen


def scope_label(scope):
  return f"{PRESTIGE_TIERS[scope.prestige]} · {scope.category.replace('_', ' ').title()} → {scope.selection}"


@dataclass(frozen=True)
class Screen:
  name: str = "grid"
  origin: "HubScreen | None" = None
  previous: "Screen | None" = None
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


class AutoAttachView(PrivateView):
  def __init__(self, user, screen, note=""):
    super().__init__(user.id)
    self.user = user
    self.screen = screen
    self.prestige = screen.scope.prestige if screen.scope else (screen.origin.prestige if screen.origin else None)
    self.panel = BadgeContainer(color=discord.Color.teal().value)
    self.add_item(self.panel)
    self.plan = None
    self.note = note

  async def interaction_check(self, interaction):
    if not await super().interaction_check(interaction):
      return False
    await interaction.response.defer()
    command = "crystals auto_attach_rules" if self.screen.name == "rules" else "crystals auto_attach"
    if not await permitted(interaction, command):
      await self.home(interaction, notice=directions(command))
      return False
    return True

  async def home(self, interaction, *, notice=""):
    await self.return_to(interaction, "auto", prestige=self.prestige, notice=notice)

  async def back(self, interaction):
    s = self.screen
    if s.previous:
      await self.show(interaction, s.previous)
    elif s.origin:
      from utils.crystal_hub_views import CrystalHubView
      await self.swap(interaction, await CrystalHubView.build(interaction, s.origin))
    else:
      await self.return_to(interaction, "auto")

  def heading(self, title):
    self.text(f"# {title}")
    if self.screen.name in ("rules", "pick", "stop"):
      key = "rules" if self.screen.name != "pick" else "choose"
      banner(self.panel, self.files, key, title)
    if self.note:
      self.panel.add_notices(self.note)

  def text(self, message):
    self.panel.add_item(discord.ui.TextDisplay(message))

  def row(self):
    row = discord.ui.ActionRow()
    self.panel.add_item(row)
    return row

  def navigation(self, *, receipt=False):
    if receipt:
      self.nav(self.panel, self.home, "Back to Auto Attach")
    else:
      self.nav(self.panel, self.back)

  def button(self, row, label, style=discord.ButtonStyle.secondary, **changes):
    add_button(row, label, partial(self.go, **changes), style)

  def select(self, placeholder, options, field, **changes):
    select = discord.ui.Select(placeholder=placeholder, options=options)

    async def picked(interaction):
      await self.go(interaction, **{field: int(interaction.data["values"][0]), **changes})

    select.callback = picked
    self.row().add_item(select)

  def pages(self, page, last, field, *, detail=""):
    if detail:
      self.panel.add_notices(f"-# {detail}")
    if last:
      row = self.row()
      for label, delta in (("Previous", -1), ("Next", 1)):
        target = page + delta
        add_button(row, label, partial(self.go, **{field: target}), disabled=not 0 <= target <= last)
    if last or detail:
      self.panel.add_page_count(page, last + 1)

  async def go(self, interaction, **changes):
    if changes.get("name") and changes["name"] != self.screen.name:
      changes["previous"] = self.screen
    await self.show(interaction, replace(self.screen, **changes))

  async def show(self, interaction, screen, note=""):
    view = await build(self.user, screen, note)
    await self.swap(interaction, view)

  def options(self):
    s = self.screen
    return dict(bulk=s.action in ("bulk", "rule"), existing=s.action == "existing" or (s.action == "bulk" and s.existing),
                harmonize=s.harmonize)

  async def rules(self, rules):
    self.heading("My Rules")
    if not rules:
      self.text("You have no saved rules. Use `Choose a Set` in Auto Attach to get started.")
      return
    last = (len(rules) - 1) // 25
    page = min(self.screen.page, last)
    options = []
    for r in rules[page * 25:page * 25 + 25]:
      state = "Waiting for more badges" if r["waiting"] else "Active"
      mode = "Attach + Harmonize" if r["harmonize"] else "Attach only"
      options.append(discord.SelectOption(label=f"{r['name']} · {state}"[:100], value=str(r["id"]),
                                          description=f"{scope_label(auto.BadgeSet.from_rule(r))} · {mode}"[:100]))
    self.text("Choose a Rule to view its set, edit its Harmonization setting, or stop it. To change its destination, use `Choose a Set` in Auto Attach.")
    self.select("Choose a Rule…", options, "rule_id", name="open_rule", page=0)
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
        rows = [r if r.get("active_crystalix_id") or r.get("attached") == 0
                else dict(r, crystal_effect=crystal["effect"]) for r in rows]
        label = f"PREVIEW · {label} · {crystal['name']}"
      grid_files = await generate_badge_collection_images(self.user, s.scope.prestige, rows, "sets",
        label, page_number_only=page + 1, owned_only=True)
      self.files.extend(grid_files)
      self.panel.add_badge_preview(discord.MediaGalleryItem(url=f"attachment://{grid_files[0].filename}", description=title))
      if finished:
        self.panel.add_notices(f"-# {ownership} · `Page {page + 1} of {last + 1}`")
      else:
        self.pages(page, last, "grid_page", detail=ownership)
    else:
      self.text(f"You don't own any badges in this set yet.\n-# {ownership}")
    if finished:
      self.navigation(receipt=True)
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
    show_rules = not s.previous or s.previous.name != "rules"
    if matching or show_rules:
      rules = self.row()
      if matching:
        self.button(rules, "Stop Rule", discord.ButtonStyle.danger, name="stop", rule_id=matching["id"])
      if show_rules:
        self.button(rules, "My Rules", name="rules", page=0, rule_id=None)
    self.navigation()

  def picker(self, catalog):
    s = self.screen
    self.heading("Choose a Crystal")
    self.text(scope_label(s.scope))
    catalog = [c for c in catalog if c["copies"] > 0]
    if not catalog:
      self.text("You have no Crystals available to attach.")
    ranks = {c["rank_value"]: c["rarity"] for c in catalog}
    if ranks:
      self.select("Choose a Rarity…", [discord.SelectOption(label=rarity_label(n), value=str(i), default=i == s.rank)
                  for i, n in sorted(ranks.items())], "rank", page=0)
    items = [c for c in catalog if c["rank_value"] == s.rank]
    if items:
      last = (len(items) - 1) // 25
      page = min(s.page, last)
      self.select("Choose a Crystal…", [discord.SelectOption(label=c["name"][:100], value=str(c["id"]),
        description=f"{c['copies']} available") for c in items[page * 25:page * 25 + 25]], "type_id",
        name="grid", preview=False, page=0, rule_id=None)
      self.pages(page, last, "page")
    self.navigation()

  def review(self, crystal):
    s, p = self.screen, self.plan
    bulk, existing = s.action in ("bulk", "rule"), s.action == "existing"
    saving = s.save
    self.heading(f"Review · {crystal['name']}")
    self.text(f"**{scope_label(s.scope)}**")
    if bulk:
      self.panel.add_notices(f"⚠️ **Attaching a copy is permanent.** This will attach {len(p.pairs)} "
                             f"{'copy' if len(p.pairs) == 1 else 'copies'}. ⚠️")
      self.text(f"{p.available} available · {p.targets} eligible badges · "
                f"{p.reserved} set aside for trades or Rematerialization.")
      if s.harmonize:
        self.text(f"New attachments will display unless a Crystalix is active. {sum(old is not None for _, _, old in p.pairs)} will replace a displayed effect.")
    if existing or (bulk and s.existing):
      self.text(f"**{len(p.switches)} existing attachments** will become the displayed Crystal. This costs zero copies.")
    if saving:
      remaining = p.targets - len(p.pairs)
      self.text(f"**{remaining}** owned badges will still need this Crystal after confirmation." if remaining
                else "This rule will be **Waiting for more badges** after confirmation.")
      mode = "Attach + Harmonize" if s.harmonize else "Attach only"
      self.text(f"**Incoming rule · {mode}**\nReturned components stay in inventory when you Unvix. New badges can use available copies from your inventory. AGIMUS will DM when the rule starts waiting for more badges, subject to your notification setting.")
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
      self.button(opts, f"Harmonize New · {'On' if s.harmonize else 'Off'}", harmonize=not s.harmonize, page=0)
      if s.action == "bulk":
        self.button(opts, f"Harmonize Existing · {'On' if s.existing else 'Off'}", existing=not s.existing, page=0)
        self.button(opts, f"Save Incoming Rule · {'On' if s.save else 'Off'}", save=not s.save, page=0)
    actions = self.row()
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
      label = "Save Rule" if saving else "No Eligible Badges"
    enabled = bool(p.pairs or p.switches or saving)
    add_button(actions, label, self.confirm, PRIMARY, disabled=not enabled)
    if not enabled:
      self.panel.add_notices("No badges can be updated with these settings. Choose another Crystal or change the options.")
    self.navigation()

  async def confirm(self, interaction):
    s = self.screen
    if s.scope.prestige not in await unlocked_prestige_tiers(self.user.id):
      await self.home(interaction, notice="Choose an available prestige tier.")
      return
    try:
      plan = await auto.apply_review(str(self.user.id), s.scope, s.type_id, self.plan, save=s.save, **self.options())
    except TradeConflict as exc:
      await self.show(interaction, replace(s, page=0), str(exc))
      return
    protected = {r["badge_instance_id"] for r in plan.rows if r.get("active_crystalix_id")}
    activated = len(plan.switches) + sum(s.harmonize and bid not in protected for _, bid, _ in plan.pairs)
    detail = f"**{self.selected_name}** · Attached **{len(plan.pairs)}** · Harmonized **{activated}**."
    if s.save:
      detail += " Incoming rule saved."
    changed = {badge for _, badge, _ in plan.pairs} | {badge for badge, _, _ in plan.switches}
    owned = (row for row in plan.rows if row["in_user_collection"])
    first = next((i for i, row in enumerate(owned) if row["badge_instance_id"] in changed), None)
    page = s.grid_page if first is None else first // _get_collection_grid_layout().badges_per_page
    await self.show(interaction, replace(s, name="result", preview=False, page=0, grid_page=page), detail)

  async def remove(self, interaction):
    stopped = await auto.stop_rule(str(self.user.id), self.screen.rule_id)
    view = AutoAttachView(self.user, self.screen)
    view.heading("Rule Stopped" if stopped else "Rule Changed")
    view.text(f"**{self.selected_name}** · {scope_label(self.screen.scope)}")
    view.navigation(receipt=True)
    await self.swap(interaction, view)


async def build(user, screen, note=""):
  owner = str(user.id)
  async with AgimusDB(dictionary=True) as db:
    rules = await auto.rules_for(db, owner)
  rule = next((r for r in rules if r["id"] == screen.rule_id), None)
  if screen.name in ("open_rule", "stop") and not rule:
    screen, note = Screen(name="rules", origin=screen.origin), "That rule has changed. Choose a current rule."
  if screen.name == "open_rule":
    screen = Screen(origin=screen.origin, previous=screen.previous, scope=auto.BadgeSet.from_rule(rule), type_id=rule["crystal_type_id"], harmonize=bool(rule["harmonize"]))
  if screen.scope and screen.scope.prestige not in await unlocked_prestige_tiers(user.id):
    screen, note = Screen(name="rules", origin=screen.origin), "That tier is no longer available."
  view = AutoAttachView(user, screen, note)
  if screen.name == "rules":
    await view.rules(rules)
    view.navigation()
    return view
  if screen.name == "stop":
    view.heading("Stop Auto Attach?")
    view.text(f"**{rule['name']}** · {scope_label(auto.BadgeSet.from_rule(rule))}\nExisting attachments and displayed effects stay in place.")
    row = view.row()
    add_button(row, "Stop Rule", view.remove, discord.ButtonStyle.danger)
    view.selected_name = rule["name"]
    view.navigation()
    return view
  catalog = await auto.catalog(owner)
  if screen.name == "pick":
    view.picker(catalog)
    return view
  crystal = next((c for c in catalog if c["id"] == screen.type_id), None)
  if screen.name == "review":
    async with AgimusDB(dictionary=True) as db:
      view.plan = await auto.read_plan(db, owner, screen.scope, screen.type_id, **view.options())
    view.selected_name = crystal["name"]
    view.review(crystal)
    return view
  async with AgimusDB(dictionary=True) as db:
    rows = await auto.set_rows(db, owner, screen.scope, screen.type_id)
  matching = next((r for r in rules if r["crystal_type_id"] == screen.type_id and auto.BadgeSet.from_rule(r) == screen.scope), None)
  await view.grid(rows, crystal, matching)
  return view
