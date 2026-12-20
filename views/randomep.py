import json
import random

import discord

from utils.show_utils import get_show_embed
from queries.randomep import db_set_user_randomep_shows


all_shows = ["tos", "tas", "tng", "ds9", "voy", "enterprise", "disco", "picard", "lowerdecks", "prodigy", "snw", "sfa",
             "friends", "firefly", "simpsons", "sunny", "bsg"]

all_show_labels = {
  "tos": 'Star Trek: The Original Series',
  "tas": 'Star Trek: The Animated Series',
  "tng": "Star Trek: The Next Generation",
  "ds9": "Star Trek: Deep Space Nine",
  "voy": "Star Trek: Voyager",
  "enterprise": "Star Trek: Enterprise",
  "disco": "Star Trek: Discovery",
  "picard": "Star Trek: Picard",
  "lowerdecks": "Star Trek: Lower Decks",
  "snw": "Star Trek: Strange New Worlds",
  "prodigy": "Star Trek Prodigy",
  "sfa": "Star Trek: Starfleet Academy",
  "friends": "Friends",
  "firefly": "Firefly",
  "simpsons": "The Simpsons",
  "sunny": "It's Always Sunny In Philadelphia",
  "bsg": "Battlestar Galactica",
}


# Util
def generate_random_ep_embed(shows):
  selected_show = random.choice(shows)
  f = open("./data/episodes/" + selected_show + ".json")
  show_data = json.load(f)
  f.close()
  episode = random.randrange(len(show_data["episodes"]))
  show_embed = get_show_embed(show_data, episode, selected_show)
  return show_embed

# ____   ____.__
# \   \ /   /|__| ______  _  ________
#  \   Y   / |  |/ __ \ \/ \/ /  ___/
#   \     /  |  \  ___/\     /\___ \
#    \___/   |__|\___  >\/\_//____  >
#                    \/           \/
class ShowSelector(discord.ui.Select):
  def __init__(self, user_randomep_shows):
    options = [
      discord.SelectOption(
        label=all_show_labels[s],
        value=s,
        default=s in user_randomep_shows
      )
      for s in all_show_labels.keys()
    ]

    super().__init__(
      placeholder="Select/Deselect Shows",
      min_values=1,
      max_values=len(all_shows),
      options=options,
      row=1
    )

  async def callback(self, interaction:discord.Interaction):
    await interaction.response.defer()
    self.view.selected_shows = self.values

class PublicSelector(discord.ui.Select):
  def __init__(self):
    options = [
      discord.SelectOption(
        label="Public",
        value="public",
        default=True
      ),
      discord.SelectOption(
        label="Private",
        value="private"
      )
    ]

    super().__init__(
      placeholder="Select Public or Private",
      min_values=1,
      max_values=1,
      options=options,
      row=2
    )

  async def callback(self, interaction:discord.Interaction):
    await interaction.response.defer()
    self.view.private = self.values[0]

class RollButton(discord.ui.Button):
  def __init__(self, user_discord_id):
    self.user_discord_id = user_discord_id
    super().__init__(
      label="      Roll      ",
      style=discord.ButtonStyle.primary,
      row=3
    )

  async def callback(self, interaction:discord.Interaction):
    if len(self.view.selected_shows):
      await interaction.response.defer(ephemeral=True)
      await db_set_user_randomep_shows(self.user_discord_id, self.view.selected_shows)
      embed = generate_random_ep_embed(self.view.selected_shows)
      await interaction.followup.send(
        embed=embed,
        ephemeral=self.view.private == "private"
      )
    else:
      await interaction.response.send_message(
        embed=discord.Embed(
          title="You must select at least one show.",
          color=discord.Color.red()
        ),
        ephemeral=True
      )

class RandomEpSelectView(discord.ui.View):
  def __init__(self, cog, user_discord_id, user_randomep_shows):
    super().__init__()
    self.cog = cog
    self.private = "public"
    self.selected_shows = user_randomep_shows

    self.add_item(ShowSelector(user_randomep_shows))
    self.add_item(PublicSelector())
    self.add_item(RollButton(user_discord_id))
