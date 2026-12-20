import discord

from views.shared.components import BadgeContainer


class ResultsView(discord.ui.DesignerView):
  """
  A designer view to make the results all pretty.
  """
  def __init__(self, episode_count: int, min_runs: int, max_runs: int, show: str|None = None):
    super().__init__(timeout=0, store=False)
    self.all_trek = show is None
    self.episode_count = episode_count
    self.add_item(discord.ui.TextDisplay(f"# The best and worst of {'all Star Trek' if self.all_trek else show}!\n"
                                     f"There are {episode_count} episodes, and they have been through the arena between "
                                     f"{min_runs} and {max_runs} times"))

  def add_winners(self, winners: list[dict]):
    best_container = BadgeContainer(color=discord.Colour.random())
    # best_container.add_text("## The Best")
    for index, ep in enumerate(winners):
      text = (f"{index + 1}. {ep['show_name'] if self.all_trek else ''} S{ep['season']}E{ep['episode_number']}: "
            f"[**{ep['episode_name']}**](https://memory-alpha.fandom.com/wiki/{ep['memoryalpha']})\n"
            f" {ep['description']}")
      if ep['image']:
        thumbnail = discord.ui.Thumbnail(ep['image'])
        best_container.add_section(discord.ui.TextDisplay(text), accessory=thumbnail)
      else:
        best_container.add_text(text)
    self.add_item(best_container)

  def add_losers(self, losers: list[dict]):
    worst_container = BadgeContainer(color=discord.Colour.random())
    # worst_container.add_text("### The Worst")
    for index, ep in reversed(list(enumerate(losers))):
      worst_container.add_text(
        f"{self.episode_count - index}. {ep['show_name'] if self.all_trek else ''} S{ep['season']}E{ep['episode_number']}: "
        f"[**{ep['episode_name']}**](https://memory-alpha.fandom.com/wiki/{ep['memoryalpha']})"
      )
    self.add_item(worst_container)
