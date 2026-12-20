import discord


class HintButton(discord.ui.Button):
  def __init__(self, cog):
    self.cog = cog
    super().__init__(
      label="             Hint             ",
      style=discord.ButtonStyle.primary,
      row=0
    )

  async def callback(self, interaction: discord.Interaction):
    episode_description = self.cog.quiz_episode["description"]
    embed = discord.Embed(
      title="Episode Summary",
      description=episode_description,
      color=discord.Color.blurple()
    )
    embed.set_footer(text="Note that now that you've used a hint, if you get it correct the reward is reduced!")
    await interaction.response.send_message(embed=embed, ephemeral=True)
    self.cog.register_hint(interaction)


def hint_view(cog):
  view = discord.ui.View()
  view.add_item(HintButton(cog))
  return view
