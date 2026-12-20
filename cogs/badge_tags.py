from views.badges.hub import send_badge_confirmation
import discord
from discord.ext import commands

from queries.badge_info import db_get_all_badge_info, db_get_badge_info_by_id
from queries.badge_tags import (
  MAX_BADGE_TAGS,
  db_clear_last_carousel_badge_info,
  db_create_user_badge_tag,
  db_delete_user_badge_tag,
  db_get_associated_user_badge_tags_by_info_id,
  db_get_last_carousel_badge_info,
  db_get_user_badge_tags,
  db_get_user_tagged_badge_instances_by_prestige,
  db_rename_user_badge_tag,
  db_upsert_last_carousel_badge_info,
)
from rendering.badges.collection import generate_badge_collection_images
from services.badges.prestige import unlocked_prestige_tiers, PRESTIGE_TIERS
from views.badges.tag_selector import show_tag_selector
from views.badges.carousel import CarouselView

# -> cogs.badge_tags

#    _____          __                                     .__          __
#   /  _  \  __ ___/  |_  ____   ____  ____   _____ ______ |  |   _____/  |_  ____
#  /  /_\  \|  |  \   __\/  _ \_/ ___\/  _ \ /     \\____ \|  | _/ __ \   __\/ __ \
# /    |    \  |  /|  | (  <_> )  \__(  <_> )  Y Y  \  |_> >  |_\  ___/|  | \  ___/
# \____|__  /____/ |__|  \____/ \___  >____/|__|_|  /   __/|____/\___  >__|  \___  >
#         \/                        \/            \/|__|             \/          \/


# __________             .___           ___________                    _________
# \______   \_____     __| _/ ____   ___\__    ___/____     ____  _____\_   ___ \  ____   ____
#  |    |  _/\__  \   / __ | / ___\_/ __ \|    |  \__  \   / ___\/  ___/    \  \/ /  _ \ / ___\
#  |    |   \ / __ \_/ /_/ |/ /_/  >  ___/|    |   / __ \_/ /_/  >___ \\     \___(  <_> ) /_/  >
#  |______  /(____  /\____ |\___  / \___  >____|  (____  /\___  /____  >\______  /\____/\___  /
#         \/      \/      \/_____/      \/             \//_____/     \/        \/      /_____/
class BadgeTags(commands.Cog):
  def __init__(self, bot):
    self.bot = bot
    self.max_tags = MAX_BADGE_TAGS # We can only have 25 items in a Discord select component


  async def create_tag(self, interaction, tag):
    user_discord_id = interaction.user.id

    tag = tag.strip()
    if len(tag) == 0:
      await send_badge_confirmation(interaction, "tagging", discord.Embed(
          title="You Must Enter A Tag!",
          description=f"Tag name cannot be empty!",
          color=discord.Color.red()
        ))
      return

    result = await db_create_user_badge_tag(user_discord_id, tag)
    if result == "exists":
      await send_badge_confirmation(interaction, "tagging", discord.Embed(
          title="This Tag Already Exists",
          description=f"You've already created **{tag}**!" + "\n\n" + "You can associate your badges with this tag via `Tagging` → `Tag a Badge`!",
          color=discord.Color.red()
        ))
      return

    if result == "full":
      await send_badge_confirmation(interaction, "tagging", discord.Embed(
          title="Maximum Tags Allowed Reached",
          description=f"You've reached the maximum number of tags allowed ({self.max_tags})!" + "\n\n" + "You can remove a tag if desired via `Tagging` → `Delete Tag`!",
          color=discord.Color.red()
        ))
      return

    await send_badge_confirmation(interaction, "tagging",
      embed=discord.Embed(
        title="Tag Created Successfully!",
        description=f"You've created a new tag: **{tag}**!" + "\n\n" f"You can tag your badges with this tag now via `Tagging` → `Tag a Badge`",
        color=discord.Color.green()
      )
    )
    return


  async def delete_tag(self, interaction, tag):

    user_discord_id = interaction.user.id

    # Checks
    tag = tag.strip()
    if len(tag) == 0:
      await send_badge_confirmation(interaction, "tagging", discord.Embed(
          title="You Must Enter A Tag!",
          description=f"Tag name cannot be empty!",
          color=discord.Color.red()
        ))
      return

    if tag == "You don't have any tags yet!":
      await send_badge_confirmation(interaction, "tagging", discord.Embed(
          title="No Tags Present",
          description="You'll need to set up some tags first via `Tagging` → `Create Tag`!",
          color=discord.Color.red()
        ))
      return

    if not await db_delete_user_badge_tag(user_discord_id, tag):
      await send_badge_confirmation(interaction, "tagging", discord.Embed(
          title="This Tag Does Not Exist",
          description=f"**{tag}** is not a tag you have created!" + "\n\n" + "You can create a new tag via `Tagging` → `Create Tag`!",
          color=discord.Color.red()
        ))
      return

    await send_badge_confirmation(interaction, "tagging",
      embed=discord.Embed(
        title="Tag Deleted Successfully!",
        description=f"You've deleted the tag: **{tag}**!" + "\n\n" + f"Note that any badges that were previously tagged **{tag}** have been untagged as well.",
        color=discord.Color.green()
      )
    )
    return


  async def rename_tag(self, interaction, tag, new_name):

    user_discord_id = interaction.user.id

    # Checks
    tag = tag.strip()
    new_name = new_name.strip()
    if len(tag) == 0 or len(new_name) == 0:
      await send_badge_confirmation(interaction, "tagging", discord.Embed(
          title="You Must Enter A Tag!",
          description=f"Tag name cannot be empty!",
          color=discord.Color.red()
        ))
      return

    if len(new_name) > 47:
      await send_badge_confirmation(interaction, "tagging", discord.Embed(
          title="Tag Is Too Long!",
          description=f"Tag name cannot exceed 47 characters!",
          color=discord.Color.red()
        ))
      return

    if tag == "You don't have any tags yet!":
      await send_badge_confirmation(interaction, "tagging", discord.Embed(
          title="No Tags Present",
          description="You'll need to set up some tags first via `Tagging` → `Create Tag`!",
          color=discord.Color.red()
        ))
      return

    result = await db_rename_user_badge_tag(user_discord_id, tag, new_name)
    if result == "missing":
      await send_badge_confirmation(interaction, "tagging", discord.Embed(
          title="This Tag Does Not Exist",
          description=f"**{tag}** is not a tag you have created!" + "\n\n" + "You can create a new tag via `Tagging` → `Create Tag`!",
          color=discord.Color.red()
        ))
      return

    if result == "exists":
      await send_badge_confirmation(interaction, "tagging", discord.Embed(
          title="This Tag Name Already Exists",
          description=f"You already have a tag named **{new_name}**!",
          color=discord.Color.red()
        ))
      return

    await send_badge_confirmation(interaction, "tagging",
      embed=discord.Embed(
        title="Tag Renamed Successfully!",
        description=f"You've renamed the tag **{tag}** as **{new_name}**!",
        color=discord.Color.green()
      )
    )
    return


  async def tag_badge(self, interaction, badge, auto_lock, tier=None):
    user_discord_id = interaction.user.id

    badge_info = await db_get_badge_info_by_id(badge)
    if not badge_info:
      await send_badge_confirmation(interaction, "tagging", discord.Embed(
          title="Badge Not Found",
          description="That Badge does not exist!",
          color=discord.Color.red()
        ))
      return

    user_tags = await db_get_user_badge_tags(user_discord_id)
    if not user_tags:
      await send_badge_confirmation(interaction, "tagging", discord.Embed(
          title="No Tags Yet",
          description="You haven't created any tags yet! Use `Tagging` → `Create Tag` first.",
          color=discord.Color.red()
        ))
      return

    associated_tags = await db_get_associated_user_badge_tags_by_info_id(user_discord_id, badge_info['id'])
    preview = self.bot.get_cog("Badges").preview_art
    await show_tag_selector(interaction, badge_info, associated_tags, user_tags, tier, auto_lock, preview)


  async def tagged_report(self, user, request, progress):
    tag, prestige = request.selection, request.prestige
    tags = await db_get_user_badge_tags(user.id)
    if tag not in {row["tag_name"] for row in tags}:
      return discord.Embed(title="Tag Not Found", description="Choose one of your existing tags.", color=discord.Color.orange()), []
    instances = await db_get_user_tagged_badge_instances_by_prestige(user.id, tag, prestige)
    if not instances:
      return discord.Embed(title="No Tagged Badges Found",
        description=f"You have no **{tag}** badges at {PRESTIGE_TIERS[prestige]} prestige.", color=discord.Color.orange()), []
    # Use the same collection artwork as the badge reports.
    images = await generate_badge_collection_images(user, prestige, instances, "collection", f"Tagged - {tag}", discord_message=progress)
    return discord.Embed(title="Tagged Badges",
      description=f"**Prestige Tier:** {PRESTIGE_TIERS[prestige]}\n{user.mention} has tagged {len(instances)} **{tag}** badges!", color=discord.Color.blurple()), images


  async def open_carousel(self, interaction, start, auto_lock, *, badge_id=None):
    user_discord_id = interaction.user.id

    user_tags = await db_get_user_badge_tags(user_discord_id)
    if not user_tags:
      await send_badge_confirmation(interaction, "tagging", discord.Embed(
          title="No Tags Present",
          description="You haven't set up any tags yet!\n\nUse `Tagging` → `Create Tag` to add some first!",
          color=discord.Color.red()
        ))
      return

    all_badge_info = sorted(await db_get_all_badge_info(), key=lambda b: b['badge_filename'].lower())

    if not all_badge_info:
      await send_badge_confirmation(interaction, "tagging", discord.Embed(
          title="No Badges Available",
          description="There are no Badges available to tag.",
          color=discord.Color.red()
        ))
      return

    resume_info = await db_get_last_carousel_badge_info(user_discord_id) if start == "resume" else None
    if start == "beginning":
      await db_clear_last_carousel_badge_info(user_discord_id)
    selected = next((b for b in all_badge_info if b["id"] == badge_id), resume_info or all_badge_info[0])

    await db_upsert_last_carousel_badge_info(user_discord_id, selected['id'])

    preview = self.bot.get_cog("Badges").preview_art

    tag_data = await db_get_associated_user_badge_tags_by_info_id(user_discord_id, selected['id'])
    # Build the carousel from the saved tag selection.
    view = CarouselView(self, user_discord_id, selected, user_tags, all_badge_info, tag_data, auto_lock)
    embed = discord.Embed(
      title=selected['badge_name'],
      description="Tag this Badge below.",
      color=discord.Color.blurple()
    )
    current_max_tier = (await unlocked_prestige_tiers(user_discord_id))[-1]
    badge_file = await preview(user_discord_id, selected, current_max_tier)
    await view.build(embed, badge_file, current_max_tier)
    await interaction.followup.send(file=badge_file, view=view, ephemeral=True)
