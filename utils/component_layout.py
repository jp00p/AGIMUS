import discord


class BadgeContainer(discord.ui.Container):
  """Consistent action rows for component-based bot screens."""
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
    if notes:
      if not isinstance(self.items[-1], discord.ui.Separator):
        self.add_separator()
      self.add_text("\n".join(notes))

  def add_item(self, item):
    if isinstance(item, discord.ui.ActionRow):
      if not self.items or not isinstance(self.items[-1], discord.ui.Separator):
        self.add_separator()
      ordered = sorted(item.items, key=lambda control: ((getattr(control, "label", "") or "").removeprefix("⬅️ ").split(" ", 1)[0] != "Back",
                       getattr(control, "label", None) != "Close",
                       isinstance(control, discord.ui.Button) and control.style == discord.ButtonStyle.primary))
      if ordered != item.items:
        item = discord.ui.ActionRow(*ordered, id=item.id)
    return super().add_item(item)
