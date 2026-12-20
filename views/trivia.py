import discord


class AnswerButton(discord.ui.Button):
  def __init__(self, cog, answer_index, answer_text):
    self.cog = cog
    self.answer_index = answer_index
    self.answer_text = answer_text
    super().__init__(
      label=f"{answer_index+1}",
      style=discord.ButtonStyle.primary,
      row=0
    )

  async def callback(self, interaction: discord.Interaction):
    await self.cog.answer_button_callback(interaction, self.answer_index)
    await interaction.response.send_message(f"You guessed: **{self.answer_index + 1}** - {self.answer_text}", ephemeral=True)


def answer_buttons(cog, answers):
  view = discord.ui.View()
  for index, answer in enumerate(answers):
    view.add_item(AnswerButton(cog, index, answer))
  return view
