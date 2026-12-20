import discord


#  __      __.__       .__    .__  .__          __    _________
# /  \    /  \__| _____|  |__ |  | |__| _______/  |_  \_   ___ \  ____   ____
# \   \/\/   /  |/  ___/  |  \|  | |  |/  ___/\   __\ /    \  \/ /  _ \ / ___\
#  \        /|  |\___ \|   Y  \  |_|  |\___ \  |  |   \     \___(  <_> ) /_/  >
#   \__/\  / |__/____  >___|  /____/__/____  > |__|    \______  /\____/\___  /
#        \/          \/     \/             \/                 \/      /_____/
class WishlistPages(discord.ui.DesignerView):
  def __init__(self, owner, pages, badges, tier):
    super().__init__(timeout=600)
    self.owner = owner
    self.pages = pages
    self.badges = badges
    self.tier = tier
    self.index = 0
    self.render()

  def render(self):
    from views.badges.cards import report_card
    from views.badges.hub import button, close_button
    from functools import partial
    self.clear_items()
    card = report_card(self.pages[self.index], [])
    if len(self.pages) > 1:
      card.add_row(button("Previous", partial(self.turn, -1)), button("Next", partial(self.turn, 1)))
      card.add_page_count(self.index, len(self.pages))
    card.add_hub_links(self, self.owner, prestige=self.tier)
    card.add_row(button("⬅️ Back", self.back), close_button(self))
    self.add_item(card)

  async def back(self, interaction):
    await self.badges.open_hub(interaction, self.tier, section="wishlist")
    self.stop()

  async def turn(self, delta, interaction):
    self.index = (self.index + delta) % len(self.pages)
    self.render()
    await interaction.response.edit_message(view=self)
