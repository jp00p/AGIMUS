"""Private, paginated media catalogs."""
import discord


class MediaList(discord.ui.View):
  def __init__(self, title, pages):
    super().__init__(timeout=300)
    self.title = title
    self.pages = pages
    self.index = 0

  def page(self):
    self.previous.disabled = self.index == 0
    self.forward.disabled = self.index == len(self.pages) - 1
    embed = discord.Embed(title=self.title, description=self.pages[self.index], color=discord.Color.blue())
    embed.set_footer(text=f"Page {self.index + 1} of {len(self.pages)}")
    return embed

  @discord.ui.button(label="Previous", style=discord.ButtonStyle.secondary)
  async def previous(self, button, interaction):
    self.index = max(0, self.index - 1)
    await interaction.response.edit_message(embed=self.page(), view=self)

  @discord.ui.button(label="Next", style=discord.ButtonStyle.primary)
  async def forward(self, button, interaction):
    self.index = min(len(self.pages) - 1, self.index + 1)
    await interaction.response.edit_message(embed=self.page(), view=self)


async def show_media_list(ctx, title, names):
  pages = []
  lines = []
  for name in sorted(names, key=str.casefold):
    if lines and (len(lines) == 25 or len("\n".join([*lines, name])) > 4000):
      pages.append("\n".join(lines))
      lines = []
    lines.append(name)
  pages.append("\n".join(lines) or "No entries available.")
  view = MediaList(f"List of {title}", pages)
  await ctx.respond(embed=view.page(), view=view if len(pages) > 1 else None, ephemeral=True)
