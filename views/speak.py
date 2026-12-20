import discord


class SpeakEmbed(discord.ui.Modal):
  def __init__(self, dry_run, channel):
    super().__init__(title="Embed Details")
    self.dry_run = dry_run
    self.channel = channel
    self.add_item(discord.ui.InputText(label="Title", placeholder="Embed Title"))
    self.add_item(
      discord.ui.InputText(
        label="Description",
        value="",
        style=discord.InputTextStyle.long
      )
    )

  async def callback(self, interaction:discord.Interaction):
    title = self.children[0].value
    description = self.children[1].value
    embed = discord.Embed(
      title=title,
      description=description,
      color=discord.Color(0x7C2926)
    )
    if self.channel:
      self.channel.send(embed=embed)
      await interaction.response.send_message(f"Your message has been sent to {self.channel.name}!", ephemeral=True)
    else:
      await interaction.response.send_message(embed=embed, ephemeral=self.dry_run)
