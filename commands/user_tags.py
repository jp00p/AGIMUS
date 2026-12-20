import re

import discord
from colorama import Style
from discord import option
from discord.ext import commands

from common.db import get_user
from common.discord_bot import bot
from common.logs import logger
from utils.check_channel_access import access_check
from utils.string_utils import strip_bullshit
from queries.user_tags import db_add_user_tag, db_delete_user_tag, db_get_user_tags
from services.members import display_names
from views.user_tags import ClearConfirmView

#    _____          __                                     .__          __
#   /  _  \  __ ___/  |_  ____   ____  ____   _____ ______ |  |   _____/  |_  ____
#  /  /_\  \|  |  \   __\/  _ \_/ ___\/  _ \ /     \\____ \|  | _/ __ \   __\/ __ \
# /    |    \  |  /|  | (  <_> )  \__(  <_> )  Y Y  \  |_> >  |_\  ___/|  | \  ___/
# \____|__  /____/ |__|  \____/ \___  >____/|__|_|  /   __/|____/\___  >__|  \___  >
#         \/                        \/            \/|__|             \/          \/
async def autocomplete_user_tags(ctx: discord.AutocompleteContext):
  user_discord_id = ctx.interaction.user.id
  user_tags = await db_get_user_tags(user_discord_id)

  if not user_tags:
    return ['No Tags Present']

  return [t['tag'] for t in user_tags if strip_bullshit(ctx.value.lower()) in strip_bullshit(t['tag'].lower())]


# _________                                           .___
# \_   ___ \  ____   _____   _____ _____    ____    __| _/______
# /    \  \/ /  _ \ /     \ /     \\__  \  /    \  / __ |/  ___/
# \     \___(  <_> )  Y Y  \  Y Y  \/ __ \|   |  \/ /_/ |\___ \
#  \______  /\____/|__|_|  /__|_|  (____  /___|  /\____ /____  >
#         \/             \/      \/     \/     \/      \/    \/
user_tags = bot.create_group("user_tags", "Commands for managing user tags")

@user_tags.command(
  name="tag",
  description="Add a tag to a user (info about them)"
)
@option(
  "user",
  discord.User,
  description="The user you wish to tag",
  required=True
)
@option(
  "tag",
  str,
  description="Tag Text",
  required=True,
  max_length=64
)
@commands.check(access_check)
async def tag_user(ctx:discord.ApplicationContext, user:discord.User, tag:str):
  if ctx.guild:
    user = ctx.guild.get_member(user.id) or user
  user_obj = await get_user(user.id)

  if user_obj.get("tagging_enabled") != 1:
    await ctx.respond(
      embed=discord.Embed(
        title=f"{user.display_name} Does Not Have Tagging Enabled!",
        description="No tagging possible.",
        color=discord.Color.red()
      ),
      ephemeral=True
    )
    return

  # Escape the Markdown characters
  tag = re.sub(r"[*_~`\\]", r"\\\g<0>", tag)

  user_tags = await db_get_user_tags(user.id)

  tags = [t['tag'] for t in user_tags]
  if tag in tags:
    await ctx.respond(
      embed=discord.Embed(
        title="This User Tag Already Exists!",
        color=discord.Color.red()
      ),
      ephemeral=True
    )
    return

  if len(user_tags) >= 50:
    await ctx.respond(
      embed=discord.Embed(
        title=f"{user.display_name} Already Has Maximum Number of Tags!",
        description="They're at the limit of 50 tags! You may want to let them know, and see if they want to manage "
                    "and delete some!",
        color=discord.Color.red()
      ),
      ephemeral=True
    )
    return

  if ctx.author.id == user.id:
    msg = None
    description = f"{ctx.author.mention} tagged themselves with:\n\n > {tag}"
  else:
    msg = f"{user.mention}, tag! You're it!"
    description = f"{ctx.author.mention} tagged {user.mention} with:\n\n > {tag}"

  logger.info(f"{Style.BRIGHT}{ctx.author.display_name}{Style.RESET_ALL} just tagged {Style.BRIGHT}{user.display_name}{Style.RESET_ALL} with {Style.BRIGHT}{tag}{Style.RESET_ALL}")

  await db_add_user_tag(user.id, ctx.author.id, tag)
  await ctx.respond(msg,
    embed=discord.Embed(
      title="User Tag Added!",
      description=description,
      color=discord.Color.blurple()
    )
  )

@user_tags.command(
  name="untag",
  description="Remove one of your tags."
)
@option(
  "tag",
  str,
  description="Tag Text",
  required=True,
  autocomplete=autocomplete_user_tags,
  max_length=128
)
async def untag_user(ctx:discord.ApplicationContext, tag:str):
  user_discord_id = ctx.author.id
  user_tags = await db_get_user_tags(user_discord_id)

  if not user_tags:
    await ctx.respond(
      embed=discord.Embed(
        title="No Tags Present!",
        description="You don't have any tags present to untag!",
        color=discord.Color.red()
      ),
      ephemeral=True
    )
    return

  if tag not in [t['tag'] for t in user_tags]:
    await ctx.respond(
      embed=discord.Embed(
        title="Tag Not Present!",
        description=f"You're not currently tagged with `{tag}`!",
        color=discord.Color.red()
      ),
      ephemeral=True
    )
    return

  await db_delete_user_tag(user_discord_id, tag)
  await ctx.respond(
    embed=discord.Embed(
      title="Untag Successful!",
      description=f"You have removed the following tag:\n\n> {tag}",
      color=discord.Color.blurple()
    ),
    ephemeral=True
  )

@user_tags.command(
  name="clear_tags",
  description="Remove ALL of your tags."
)
async def clear_tags(ctx:discord.ApplicationContext):
  user_discord_id = ctx.author.id
  user_tags = await db_get_user_tags(user_discord_id)

  if not user_tags:
    await ctx.respond(
      embed=discord.Embed(
        title="No Tags Present!",
        description="You don't have any tags present to clear!",
        color=discord.Color.red()
      ),
      ephemeral=True
    )
    return

  await ctx.respond(
    embed=discord.Embed(
      title="Are you sure your want to **REMOVE ALL OF YOUR USER TAGS!?!**",
      description=f"You currently have {len(user_tags)} which would be cleared! Just double checking...",
      color=discord.Color.red()
    ),
    view=ClearConfirmView(user_discord_id),
    ephemeral=True
  )


@user_tags.command(
  name="display",
  description="Display all tags applied to a user"
)
@option(
  "user",
  discord.User,
  description="The user for which you wish display tags",
  required=True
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
  name="attribute",
  description="Include who created the tags?",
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
async def display_tags(ctx:discord.ApplicationContext, user:discord.User, public:str, attribute:str):
  public = (public == "yes")
  attribute = (attribute == "yes")
  if ctx.guild:
    user = ctx.guild.get_member(user.id) or user
  user_obj = await get_user(user.id)

  if user_obj.get("tagging_enabled") != 1:
    await ctx.respond(
      embed=discord.Embed(
        title=f"{user.display_name} Does Not Have Tagging Enabled!",
        description="No tagging possible.",
        color=discord.Color.red()
      ),
      ephemeral=True
    )
    return

  user_tags = await db_get_user_tags(user.id)

  if not user_tags:
    await ctx.respond(
      embed=discord.Embed(
        title="User Has No Tags Yet!",
        description="You can use `/user_tags tag` to add one!",
        color=discord.Color.red()
      ),
      ephemeral=True
    )
    return

  await ctx.defer(ephemeral=not public)
  display_embed = discord.Embed(
    title=f"{user.display_name}'s Tags",
    description=f"{user.mention} is tagged with the following...",
    color=discord.Color.blurple()
  )
  if attribute:
    tags_by_tagger = {}
    for t in user_tags:
      tags_by_tagger.setdefault(int(t["tagger_user_id"]), []).append(t)

    names = await display_names(ctx.guild, tags_by_tagger.keys() - {user.id})
    for tagger_user_id, tags in tags_by_tagger.items():
      attribution = "_(self-described)_"
      if tagger_user_id != user.id:
        name = discord.utils.escape_markdown(names[tagger_user_id])
        attribution = f"by _{discord.utils.escape_mentions(name)}_"
      display_embed.add_field(
        name=attribution,
        value="\n".join(f"* **{t['tag']}**" for t in tags),
        inline=False
      )
  else:
    display_embed.add_field(
      name=f"Total Tags: {len(user_tags)}",
      value="\n".join(f"* **{t['tag']}**" for t in user_tags),
      inline=False
    )

  await ctx.followup.send(embed=display_embed, ephemeral=not public)
