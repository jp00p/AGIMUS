import discord


BADGE_ACCENT = 0xFFA35F


def badge_metadata(name: str, tier: str | None = None, *, url: str | None = None) -> str:
  """Start a badge's metadata with its name, preserving optional catalog links."""
  title = discord.utils.escape_markdown(name)
  if url:
    title = f"[{title}]({url})"
  text = f"## {title}"
  if tier is not None:
    text += f"\n**Prestige Tier:** {tier}"
  return text


class BadgeContainer(discord.ui.Container):
  """Consistent action rows for component-based bot screens."""
  def add_badge_preview(self, *items, heading="", caption=""):
    if not self.items or not isinstance(self.items[-1], discord.ui.Separator):
      self.add_separator()
    if heading:
      self.add_text(heading)
      self.add_separator()
    self.add_gallery(*items)
    if caption:
      self.add_text(caption)
    self.add_separator()

  def add_page_count(self, page: int, total: int):
    """Display a zero-based page index below its navigation row."""
    self.add_text(f"`Page {page + 1} of {total}`")

  def add_notices(self, *notes):
    lines = list(dict.fromkeys(note for note in notes if note))
    if lines:
      if self.items and not isinstance(self.items[-1], discord.ui.Separator):
        self.add_separator()
      self.add_text("\n".join(lines))

  def add_hub_links(self, view, owner, *, crystals=False, home=False, prestige=None, disabled=False):
    """Switch private hub screens in place without keeping old attachments or callbacks."""
    current, other = ("Crystals", "Badge") if crystals else ("Badge", "Crystals")

    def link(target, back=False):
      label = f"Back to {target} Hub" if back else f"Open {target} Hub"
      style = discord.ButtonStyle.primary if back else discord.ButtonStyle.secondary
      control = discord.ui.Button(label=label, style=style, disabled=disabled)

      async def switch(interaction):
        if not interaction.response.is_done():
          await interaction.response.defer()
        if disabled or view.is_finished() or str(interaction.user.id) != str(owner):
          return
        if target == "Crystals":
          await interaction.client.get_cog("Crystals").open_hub(interaction, prestige=prestige)
        else:
          await interaction.client.get_cog("Badges").open_hub(interaction, prestige, in_place=True)
        view.stop()

      control.callback = switch
      return control

    controls = [link(other)]
    if not home:
      controls.append(link(current, back=True))
    self.add_row(*controls)

  def add_disabled_help(self, reasons=None):
    explanations = {
      "Start a Trade": "Review your current trade with `Outgoing Trade` first.",
      "Post to Channel": "is restricted in this channel.",
      "Create Draft": "Choose at least one badge to offer.",
      "Add to Trade": "Choose a badge to add to your offer or request.",
      **(reasons or {}),
    }
    notes = []
    for row in self.items:
      if isinstance(row, discord.ui.ActionRow):
        for control in row.items:
          if isinstance(control, discord.ui.Button) and control.disabled and control.label in explanations:
            scope = " in this channel" if control.label == "Badge Trading" else ""
            reason = explanations[control.label]
            if control.label != "Post to Channel":
              reason = f"is disabled{scope}. {reason}"
            notes.append(f"-# `{control.label}` {reason}")
    self.add_notices("\n\n".join(notes))

  def add_row_with_separator_below(self, *controls):
    super().add_item(discord.ui.ActionRow(*controls))
    self.add_separator()

  def add_item(self, item):
    if isinstance(item, discord.ui.Separator) and self.items and isinstance(self.items[-1], discord.ui.Separator):
      return self
    if isinstance(item, discord.ui.ActionRow):
      if not self.items or not isinstance(self.items[-1], discord.ui.Separator):
        self.add_separator()
      def order(control):
        label = (getattr(control, "label", "") or "").removeprefix("⬅️ ")
        back = label.startswith("Back") and label not in ("Back to Badge Hub", "Back to Crystals Hub")
        primary = isinstance(control, discord.ui.Button) and control.style == discord.ButtonStyle.primary
        return not back, label != "Close", primary

      ordered = sorted(item.items, key=order)
      if ordered != item.items:
        item = discord.ui.ActionRow(*ordered, id=item.id)
    return super().add_item(item)
