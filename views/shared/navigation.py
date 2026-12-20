import discord


def hub_links(view, owner, *, crystals=False, home=False, prestige=None, disabled=False):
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
  return controls
