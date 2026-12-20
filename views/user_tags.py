import discord

from queries.user_tags import db_clear_all_user_tags


# __________        __    __
# \______   \__ ___/  |__/  |_  ____   ____   ______
#  |    |  _/  |  \   __\   __\/  _ \ /    \ /  ___/
#  |    |   \  |  /|  |  |  | (  <_> )   |  \\___ \
#  |______  /____/ |__|  |__|  \____/|___|  /____  >
#         \/                              \/     \/
class ClearConfirmButton(discord.ui.Button):
  def __init__(self, user_id):
    self.user_id = user_id
    super().__init__(
      label="Confirm",
      style=discord.ButtonStyle.primary
    )

  async def callback(self, interaction: discord.Interaction):
    await db_clear_all_user_tags(self.user_id)
    await interaction.response.edit_message(
      embed=discord.Embed(
        title="User Tags Cleared Successfully!",
        description="You have removed ALL of your user tags. Daymum.\n\nYou may want to now encourage more tagging, or disable tagging entirely with `/settings`!",
        color=discord.Color.green()
      ),
      view=None
    )

class ClearCancelButton(discord.ui.Button):
  def __init__(self):
    super().__init__(
      label="Cancel",
      style=discord.ButtonStyle.secondary,
    )

  async def callback(self, interaction:discord.Interaction):
    await interaction.response.edit_message(
      embed=discord.Embed(
        title="Clear Cancelled!",
        description="No action taken.",
        color=discord.Color.red()
      ),
      view=None,
      attachments=[]
    )

class ClearConfirmView(discord.ui.View):
  def __init__(self, user_id):
    super().__init__()
    self.add_item(ClearCancelButton())
    self.add_item(ClearConfirmButton(user_id))
