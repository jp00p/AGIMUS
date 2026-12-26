import json

import discord
from colorama import Fore
from discord import option
from discord.ext import commands

from common.config_utils import config
from common.discord_bot import bot
from views.shared.media_list import show_media_list
from common.logs import logger
from utils.check_channel_access import access_check
from utils.media_utils import get_media_file, get_media_metadata
from utils.string_utils import strip_bullshit

command_config = config["commands"]["drop post"]

# Load JSON Data
f = open(command_config["data"])
drop_data = json.load(f)
f.close()

async def drop_autocomplete(ctx: discord.AutocompleteContext):
  results = []
  for drop_key in drop_data.keys():
    drop_info = drop_data[drop_key]
    drop_description = drop_info["description"]

    if strip_bullshit(ctx.value.lower()) in strip_bullshit(drop_key.lower()) or strip_bullshit(ctx.value.lower()) in strip_bullshit(drop_description.lower()):
      results.append(drop_key)

  return results

# Create drop Slash Command Group
drop = bot.create_group("drop", "Drop Commands!")


@drop.command(
  name="list",
  description="Retrieve the List of Drops"
)
async def drop_list(ctx: discord.ApplicationContext):
  """
  Entrypoint for `/drops list`` command
  List the available drops by key and send to user as ephemeral
  """
  logger.info(
    f"{Fore.RED}Firing `/drop list` command, requested by {ctx.author.name}!{Fore.RESET}")

  await show_media_list(ctx, "Drops", drop_data)


@drop.command(
  name="post",
  description="Send a drop to the channel or to just yourself via the <private> option",
)
@option(
  name="public",
  description="Show to public?",
  required=True,
  choices=[
    discord.OptionChoice(
      name="No",
      value="no"
    ),
    discord.OptionChoice(
      name="Yes",
      value="yes"
    )
  ]
)
@option(
  name="query",
  description="Which drop? NOTE: Uses autocomplete, start typing and it should show relevant results!",
  required=True,
  autocomplete=drop_autocomplete
)
@commands.check(access_check)
async def drop_post(ctx: discord.ApplicationContext, public: str, query: str):
  """
  Entrypoint for `/drops post` command
  Parses a query, determines if it's allowed in the channel,
  and if allowed retrieve from metadata to do matching and
  then send the .mp4 file
  """
  logger.info(
    f"{Fore.RED}Firing `/drop post` command, requested by {ctx.author.name}!{Fore.RESET}")
  # Private drops are not on the timer
  public = bool(public == "yes")

  q = query.lower().strip()
  drop_metadata = get_media_metadata(drop_data, q)

  if drop_metadata:
    try:
      filename = get_media_file(drop_metadata)
      await ctx.respond(file=discord.File(filename), ephemeral=not public)
    except Exception as err:
      logger.info(f"{Fore.RED}ERROR LOADING DROP: {err}{Fore.RESET}")
      await ctx.respond(embed=discord.Embed(
          title="Error Retrieving Clip!",
          description="Whoops, something went wrong...",
          color=discord.Color.red()
        ), ephemeral=True
      )
  else:
    await ctx.respond(embed=discord.Embed(
        title="Drop Not Found!",
        description="To get a list of drops run: `/drops list`",
        color=discord.Color.red()
      ), ephemeral=True
  )