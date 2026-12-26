from dataclasses import dataclass, field, replace
from functools import partial
from typing import TYPE_CHECKING

from views.shared.components import BadgeContainer
import discord

from views.shared.loading import loading_page, show_loading

from queries import crystal_auto_attach as auto
from services.crystals.auto_attach import BadgeSet, rule_settings
from queries.trade_transactions import TradeConflict
from views.crystals.trade_review import ICON_DIR, add_button
from utils.database import AgimusDB
from rendering.badges.collection import generate_badge_collection_images
from rendering.badges.layout import _get_collection_grid_layout
from services.badges.prestige import PRESTIGE_TIERS, unlocked_prestige_tiers
from views.crystals.components import PRIMARY, PrivateView, banner, permitted, directions, rarity_label

if TYPE_CHECKING:
  from views.crystals.hub import Screen as HubScreen


def scope_label(scope):
  return f"{PRESTIGE_TIERS[scope.prestige]} · {scope.category.replace('_', ' ').title()} → {scope.selection}"


def waiting_notice(notice):
  scope = scope_label(BadgeSet.from_rule(notice))
  panel = BadgeContainer(color=discord.Color.teal())
  panel.add_text("## Auto Attach Crystals · Waiting for more Badges")
  panel.add_separator()
  panel.add_text(
    f"Your **{notice['name']}** rule reached the end of your owned targets in **{scope}**. "
    "The rule stays enabled. New matching Badges can use available Crystals from your inventory."
  )
  panel.add_notices("-# Manage this rule with `/crystals` → **Auto Attach** → **My Rules**.")
  return discord.ui.DesignerView(panel, timeout=None, store=False)


@dataclass(frozen=True)
class Screen:
  name: str = "grid"
  origin: "HubScreen | None" = None
  previous: "Screen | None" = None
  scope: BadgeSet | None = None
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
  editing: dict | None = None
  picks: dict = field(default_factory=dict, compare=False, repr=False)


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
    await show_loading(self, interaction)
    command = "crystals auto_attach_rules" if self.screen.name in ("rules", "open_rule", "stop") else "crystals auto_attach"
    if not await permitted(interaction, command):
      await self.home(interaction, notice=directions(command))
      return False
    return True

  async def home(self, interaction, *, notice=""):
    await self.return_to(interaction, "auto", prestige=self.prestige, notice=notice)

  @loading_page
  async def back(self, interaction):
    screen = self.screen
    if screen.previous:
      await self.show(interaction, screen.previous)
    elif screen.origin:
      from views.crystals.hub import CrystalHubView
      await self.swap(interaction, await CrystalHubView.build(interaction, screen.origin))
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
    key = (self.screen.name, field)
    if not any(o.default for o in options) and key in self.screen.picks:
      for option in options:
        option.default = option.value == self.screen.picks[key]
    select = discord.ui.Select(placeholder=placeholder, options=options)

    async def picked(interaction):
      value = interaction.data["values"][0]
      self.screen.picks[key] = value
      await self.go(interaction, **{field: int(value), **changes})

    select.callback = picked
    self.row().add_item(select)

  def pages(self, page, last, field, *, detail=""):
    if last:
      row = self.row()
      for label, delta in (("Previous", -1), ("Next", 1)):
        target = page + delta
        add_button(row, label, partial(self.go, **{field: target}), disabled=not 0 <= target <= last)
    if detail:
      self.text(f"-# {detail} · `Page {page + 1} of {last + 1}`")
    elif last:
      self.panel.add_page_count(page, last + 1)

  @loading_page
  async def go(self, interaction, **changes):
    if changes.get("name") and changes["name"] != self.screen.name:
      changes["previous"] = self.screen
    await self.show(interaction, replace(self.screen, **changes))

  async def show(self, interaction, screen, note=""):
    view = await build(self.user, screen, note)
    await self.swap(interaction, view)

  def options(self):
    screen = self.screen
    return dict(bulk=screen.action == "bulk", existing=screen.action == "existing" or (screen.action == "bulk" and screen.existing),
                harmonize=screen.harmonize)

  def rules(self, rules):
    self.heading("My Rules")
    if not rules:
      self.text("You have no saved rules. Use `Choose a Set` in Auto Attach to get started.")
      return
    last = (len(rules) - 1) // 25
    page = min(self.screen.page, last)
    options = []
    for r in rules[page * 25:page * 25 + 25]:
      state = "Waiting for more Badges" if r["waiting"] else "Active"
      mode = "Attach + Harmonize" if r["harmonize"] else "Attach only"
      options.append(discord.SelectOption(label=f"{r['name']} · {state}"[:100], value=str(r["id"]),
                                          description=f"{scope_label(BadgeSet.from_rule(r))} · {mode}"[:100]))
    self.text("Choose a rule to view its set, change the Crystal, destination, or Harmonization setting, or stop it.")
    self.select("Choose a Rule…", options, "rule_id", name="open_rule", page=0)
    self.pages(page, last, "page")

  async def grid(self, rows, crystal, matching):
    screen = self.screen
    finished = screen.name == "result"
    title = "Updated Set" if finished else "Current Set"
    if screen.preview:
      title = f"Preview · Fully Harmonized with {crystal['name']}"
    self.heading(title)
    self.text(f"**{scope_label(screen.scope)}**")
    owned = sum(bool(r["in_user_collection"]) for r in rows)
    if crystal and not finished:
      self.crystal_summary(crystal)
    if matching and not finished:
      self.text("**Saved rule** · " + ("Waiting for more Badges" if matching["waiting"] else "Active") +
                " · " + ("Attach + Harmonize" if matching["harmonize"] else "Attach only"))
    await self.badge_grid(rows, crystal, title, owned, finished)
    if finished:
      self.navigation(receipt=True)
      return
    self.selection_controls(crystal, owned, matching)
    if crystal and rows:
      self.set_actions(matching)
    self.rule_controls(matching)
    self.navigation()

  def crystal_summary(self, crystal):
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

  async def badge_grid(self, rows, crystal, title, owned, finished):
    screen = self.screen
    ownership = f"{owned} of {len(rows)} owned"
    if not owned:
      self.text(f"You don't own any Badges in this set yet.\n-# {ownership}")
      return
    per_page = _get_collection_grid_layout().badges_per_page
    last = (owned - 1) // per_page
    page = min(screen.grid_page, last)
    label = screen.scope.selection
    if screen.preview:
      rows = [r if r.get("active_crystalix_id") or r.get("attached") == 0
              else dict(r, crystal_effect=crystal["effect"]) for r in rows]
      label = f"PREVIEW · {label} · {crystal['name']}"
    grid_files = await generate_badge_collection_images(self.user, screen.scope.prestige, rows, "sets",
      label, page_number_only=page + 1, owned_only=True)
    self.files.extend(grid_files)
    self.panel.add_badge_preview(discord.MediaGalleryItem(url=f"attachment://{grid_files[0].filename}", description=title))
    if finished:
      self.panel.add_notices(f"-# {ownership} · `Page {page + 1} of {last + 1}`")
    else:
      self.pages(page, last, "grid_page", detail=ownership)

  def selection_controls(self, crystal, owned, matching):
    screen = self.screen
    controls = self.row()
    if crystal and owned:
      self.button(controls, "Show Current Set" if screen.preview else "Preview Fully Harmonized Set", preview=not screen.preview)
    if not matching:
      self.button(controls, "Change Crystal" if crystal else "Choose Crystal", PRIMARY, name="pick", page=0)
    else:
      if not screen.previous or screen.previous.name != "rules":
        self.button(controls, "Browse Crystals", name="pick", page=0)
      self.button(controls, "Edit Rule", PRIMARY, name="review", action="rule", save=True, editing=matching,
                  harmonize=bool(matching["harmonize"]), existing=False, page=0, preview=False)

  def set_actions(self, matching):
    screen = self.screen
    actions = self.row()
    self.button(actions, "Bulk Attach", name="review", action="bulk", save=False, existing=False, page=0,
                harmonize=bool(matching["harmonize"]) if matching else screen.harmonize)
    self.button(actions, "Harmonize Existing", name="review", action="existing", save=False, existing=False, page=0)
    if not matching:
      self.button(actions, "Auto Attach Incoming", PRIMARY, name="review", action="rule", save=True,
                  existing=False, page=0, preview=False)

  def rule_controls(self, matching):
    screen = self.screen
    show_rules = not screen.previous or screen.previous.name != "rules"
    if matching or show_rules:
      rules = self.row()
      if matching:
        self.button(rules, "Stop Rule", discord.ButtonStyle.danger, name="stop", rule_id=matching["id"])
      if show_rules:
        self.button(rules, "My Rules", name="rules", page=0, rule_id=None)

  def picker(self, catalog):
    screen = self.screen
    self.heading("Choose a Crystal")
    self.text(scope_label(screen.scope))
    if screen.editing:
      self.text("Crystals with another saved rule are excluded.")
    self.text("You can save an incoming rule even with zero available copies.")
    ranks = {c["rank_value"]: c["rarity"] for c in catalog}
    if ranks:
      self.select("Choose a Rarity…", [discord.SelectOption(label=rarity_label(n), value=str(i), default=i == screen.rank)
                  for i, n in sorted(ranks.items())], "rank", page=0)
    items = [c for c in catalog if c["rank_value"] == screen.rank]
    if items:
      last = (len(items) - 1) // 25
      page = min(screen.page, last)
      self.select("Choose a Crystal…", [discord.SelectOption(label=c["name"][:100], value=str(c["id"]),
        description=f"{c['copies']} available") for c in items[page * 25:page * 25 + 25]], "type_id",
        name="review" if screen.editing else "grid", preview=False, page=0, rule_id=None)
      self.pages(page, last, "page")
    self.navigation()

  def review(self, crystal):
    screen = self.screen
    self.heading(f"{'Edit Rule' if screen.editing else 'Review'} · {crystal['name']}")
    self.text(f"**{scope_label(screen.scope)}**")
    summaries = {
      "bulk": self.bulk_summary,
      "existing": self.existing_summary,
      "rule": self.rule_summary,
    }
    summaries[screen.action](crystal)
    if screen.save:
      self.incoming_summary()
    self.affected_badges()
    if screen.action != "existing":
      self.review_options()
    self.confirmation_button()
    self.navigation()

  def bulk_summary(self, crystal):
    screen, plan = self.screen, self.plan
    self.panel.add_notices(f"⚠️ **Attaching a copy is permanent.** This will attach {len(plan.pairs)} "
                           f"{'copy' if len(plan.pairs) == 1 else 'copies'}. ⚠️")
    self.text(f"{plan.available} available · {plan.targets} eligible Badges · "
              f"{plan.reserved} set aside for trades or Rematerialization.")
    if screen.harmonize:
      self.text(f"New attachments will display unless a Crystalix is active. {sum(old is not None for _, _, old in plan.pairs)} will replace a displayed effect.")
    if screen.existing:
      self.existing_summary(crystal)

  def existing_summary(self, crystal):
    plan = self.plan
    self.text(f"**{len(plan.switches)} existing attachments** will become the displayed Crystal. This costs zero copies.")

  def rule_summary(self, crystal):
    screen = self.screen
    self.text("Only future arrivals are affected. Saving uses no copies and leaves current effects in place. "
              "Use `Bulk Attach` or `Harmonize Existing` to update owned Badges now.")
    if screen.editing:
      mode = "Attach + Harmonize" if screen.editing["harmonize"] else "Attach only"
      self.text(f"**Current rule** · {screen.editing['name']} · {scope_label(BadgeSet.from_rule(screen.editing))} · {mode}")
      edit = self.row()
      self.button(edit, "Change Crystal", name="pick", rank=crystal["rank_value"], page=0)
      add_button(edit, "Change Set or Tier", self.change_set)

  def incoming_summary(self):
    screen, plan = self.screen, self.plan
    remaining = plan.targets - len(plan.pairs)
    self.text(f"**{remaining}** owned Badges will still need this Crystal after confirmation." if remaining
              else "This rule will be **Waiting for more Badges** after confirmation.")
    mode = "Attach + Harmonize" if screen.harmonize else "Attach only"
    self.text(f"**Incoming rule · {mode}**\nNew Badges can use available copies from your inventory. "
              "Unvixed components return to inventory. If notifications are on, AGIMUS will DM you when the rule starts waiting for more Badges.")
    if not screen.editing and plan.prior and BadgeSet.from_rule(plan.prior) != screen.scope:
      self.text(f"**Replaces your current destination** · {scope_label(BadgeSet.from_rule(plan.prior))}")

  def affected_badges(self):
    screen, plan = self.screen, self.plan
    ids = {b for _, b, _ in plan.pairs} | {b for b, _, _ in plan.switches}
    names = [r["badge_name"] for r in plan.rows if r["badge_instance_id"] in ids]
    if names:
      last = (len(names) - 1) // 10
      page = min(screen.page, last)
      self.text("**Badges affected now · A–Z**\n" + "\n".join(names[page * 10:page * 10 + 10]))
      self.pages(page, last, "page")

  def review_options(self):
    screen = self.screen
    opts = self.row()
    self.button(opts, f"Harmonize New · {'On' if screen.harmonize else 'Off'}", harmonize=not screen.harmonize, page=0)
    if screen.action == "bulk":
      self.button(opts, f"Harmonize Existing · {'On' if screen.existing else 'Off'}", existing=not screen.existing, page=0)
      self.button(opts, f"Save Incoming Rule · {'On' if screen.save else 'Off'}", save=not screen.save, page=0)

  def confirm_label(self):
    screen, plan = self.screen, self.plan
    if screen.editing:
      return "Save Changes"
    if screen.save and plan.prior and BadgeSet.from_rule(plan.prior) != screen.scope:
      return "Confirm & Replace Rule"
    if screen.action == "rule":
      return "Save Rule"
    if screen.action == "bulk" and plan.pairs:
      return f"Attach {'& Harmonize ' if screen.harmonize else ''}{len(plan.pairs)}"
    if plan.switches:
      return f"Harmonize {len(plan.switches)}"
    return "Save Rule" if screen.save else "No Eligible Badges"

  def confirmation_button(self):
    enabled = bool(self.plan.pairs or self.plan.switches or self.screen.save)
    add_button(self.row(), self.confirm_label(), self.confirm, PRIMARY, disabled=not enabled)
    if not enabled:
      self.panel.add_notices("No Badges can be updated with these settings. Choose another Crystal or change the options.")

  @loading_page
  async def change_set(self, interaction):
    from views.crystals.hub import CrystalHubView, Screen as HubScreen
    screen = self.screen
    picker = HubScreen("sets", screen.scope.prestige, category=screen.scope.category, editing_rule=screen)
    await self.swap(interaction, await CrystalHubView.build(interaction, picker))

  async def confirm(self, interaction):
    screen = self.screen
    if screen.scope.prestige not in await unlocked_prestige_tiers(self.user.id):
      await self.home(interaction, notice="Choose an available prestige tier.")
      return
    try:
      plan = await auto.apply_review(str(self.user.id), screen.scope, screen.type_id, self.plan, save=screen.save, editing=screen.editing, **self.options())
    except TradeConflict as exc:
      await self.show(interaction, replace(screen, page=0), str(exc))
      return
    protected = {r["badge_instance_id"] for r in plan.rows if r.get("active_crystalix_id")}
    activated = len(plan.switches) + sum(screen.harmonize and bid not in protected for _, bid, _ in plan.pairs)
    detail = f"**{self.selected_name}** · Attached **{len(plan.pairs)}** · Harmonized **{activated}**."
    if screen.action == "rule":
      mode = "Attach + Harmonize" if screen.harmonize else "Attach only"
      detail = f"Incoming rule saved · **{self.selected_name}** · {mode}."
    elif screen.save:
      detail += " Incoming rule saved."
    changed = {badge for _, badge, _ in plan.pairs} | {badge for badge, _, _ in plan.switches}
    owned = (row for row in plan.rows if row["in_user_collection"])
    first = next((i for i, row in enumerate(owned) if row["badge_instance_id"] in changed), None)
    page = screen.grid_page if first is None else first // _get_collection_grid_layout().badges_per_page
    await self.show(interaction, replace(screen, name="result", editing=None, preview=False, page=0, grid_page=page), detail)

  async def remove(self, interaction):
    stopped = await auto.stop_rule(str(self.user.id), self.stop_target)
    view = AutoAttachView(self.user, self.screen)
    view.heading("Rule Stopped" if stopped else "Rule Changed")
    view.text(f"**{self.selected_name}** · {scope_label(self.screen.scope)}")
    view.navigation(receipt=True)
    await self.swap(interaction, view)

  async def show_rules(self, rules):
    self.rules(rules)
    self.navigation()

  async def show_stop(self, rules):
    rule = next(rule for rule in rules if rule["id"] == self.screen.rule_id)
    self.heading("Stop Auto Attach?")
    self.text(f"**{rule['name']}** · {scope_label(BadgeSet.from_rule(rule))}\nExisting attachments and displayed effects stay in place.")
    row = self.row()
    add_button(row, "Stop Rule", self.remove, discord.ButtonStyle.danger)
    self.stop_target = rule
    self.selected_name = rule["name"]
    self.navigation()

  async def show_picker(self, rules):
    screen = self.screen
    catalog = await auto.catalog(self.actor)
    if screen.editing:
      taken = {r["crystal_type_id"] for r in rules if r["id"] != screen.editing["id"]}
      catalog = [c for c in catalog if c["id"] not in taken]
    self.picker(catalog)

  async def selected_crystal(self):
    catalog = await auto.catalog(self.actor)
    return next((c for c in catalog if c["id"] == self.screen.type_id), None)

  async def show_review(self, rules):
    crystal = await self.selected_crystal()
    screen = self.screen
    async with AgimusDB(dictionary=True) as db:
      self.plan = await auto.read_plan(db, self.actor, screen.scope, screen.type_id, **self.options())
    self.selected_name = crystal["name"]
    self.review(crystal)

  async def show_grid(self, rules):
    screen = self.screen
    crystal = await self.selected_crystal()
    async with AgimusDB(dictionary=True) as db:
      rows = await auto.set_rows(db, self.actor, screen.scope, screen.type_id)
    matching = next((rule for rule in rules if rule["crystal_type_id"] == screen.type_id
                     and BadgeSet.from_rule(rule) == screen.scope), None)
    await self.grid(rows, crystal, matching)


SCREENS = {
  "rules": AutoAttachView.show_rules,
  "stop": AutoAttachView.show_stop,
  "pick": AutoAttachView.show_picker,
  "review": AutoAttachView.show_review,
  "grid": AutoAttachView.show_grid,
  "result": AutoAttachView.show_grid,
}


async def build(user, screen, note=""):
  owner = str(user.id)
  async with AgimusDB(dictionary=True) as db:
    rules = await auto.rules_for(db, owner)
  rule = next((r for r in rules if r["id"] == screen.rule_id), None)
  if screen.editing:
    current = next((r for r in rules if r["id"] == screen.editing["id"]), None)
    if rule_settings(current) != rule_settings(screen.editing):
      screen, note = Screen(name="rules", origin=screen.origin), "That rule changed. Choose a current rule."
  if screen.name in ("open_rule", "stop") and not rule:
    screen, note = Screen(name="rules", origin=screen.origin), "That rule has changed. Choose a current rule."
  if screen.name == "open_rule":
    screen = Screen(origin=screen.origin, previous=screen.previous, scope=BadgeSet.from_rule(rule), type_id=rule["crystal_type_id"], harmonize=bool(rule["harmonize"]))
  if screen.scope and screen.scope.prestige not in await unlocked_prestige_tiers(user.id):
    screen, note = Screen(name="rules", origin=screen.origin), "That tier is no longer available."
  view = AutoAttachView(user, screen, note)
  await SCREENS[screen.name](view, rules)
  return view
