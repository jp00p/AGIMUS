import discord


class RoleSelect(discord.ui.Select):
  def __init__(self, cog, message_name, post, role_options):
    self.cog = cog
    self.message_name = message_name

    options = []
    for role_option in role_options:
      description = role_option.get('description')
      if description:
        description = description.replace('**', '')

      options.append(discord.SelectOption(
        label=role_option['role'],
        value=role_option['role'],
        description=description,
        emoji=role_option.get('emoji')
      ))

    super().__init__(
      placeholder=post.get('select_placeholder', 'Select a role to add or remove...'),
      min_values=1,
      max_values=1,
      options=options,
      custom_id=f'agimus:role-select:{message_name}'
    )

  async def callback(self, interaction:discord.Interaction):
    await self.cog.handle_role_selection(interaction, self.message_name, self.values[0])
    # Reset the shared select so the same option can be selected again to toggle it off.
    await interaction.message.edit(view=self.view)


class RoleSelectView(discord.ui.View):
  def __init__(self, cog, message_name, post, role_options):
    super().__init__(timeout=None)
    self.add_item(RoleSelect(cog, message_name, post, role_options))
