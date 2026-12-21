import discord


def hub_links(view, owner, *, crystals=False, holodeck=False, home=False, prestige=None, disabled=False):
  """Switch private hub screens in place without keeping old attachments or callbacks."""
  current = "Holodeck" if holodeck else "Crystals" if crystals else "Badge"

  def link(target, back=False):
    destination = "Holodeck" if target == "Holodeck" else f"{target} Hub"
    label = f"Back to {destination}" if back else f"Open {destination}"
    style = discord.ButtonStyle.primary if back else discord.ButtonStyle.secondary
    control = discord.ui.Button(label=label, style=style, disabled=disabled)

    async def switch(interaction):
      if not interaction.response.is_done():
        await interaction.response.defer()
      if disabled or view.is_finished() or str(interaction.user.id) != str(owner):
        return
      if target == "Holodeck":
        await interaction.client.get_cog("Holodeck").open_hub(interaction)
      elif target == "Crystals":
        await interaction.client.get_cog("Crystals").open_hub(interaction, prestige=prestige)
      else:
        await interaction.client.get_cog("Badges").open_hub(interaction, prestige, in_place=True)
      view.stop()

    control.callback = switch
    return control

  if not home:
    return [link(current, back=True)]
  return [link(target) for target in ("Badge", "Crystals", "Holodeck") if target != current]
