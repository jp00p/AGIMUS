import discord
from discord.ext import commands

from queries.badge_info import db_get_all_badge_info, db_get_badge_info_by_id
from queries.badge_instances import db_get_user_badge_instances
from queries.badge_tags import (
  MAX_BADGE_TAGS,
  db_clear_last_carousel_badge_info,
  db_create_user_badge_info_tags_associations,
  db_create_user_badge_tag,
  db_delete_user_badge_info_tags_associations,
  db_delete_user_badge_tag,
  db_get_associated_user_badge_tags_by_info_id,
  db_get_last_carousel_badge_info,
  db_get_user_badge_tags,
  db_get_user_tagged_badge_instances_by_prestige,
  db_rename_user_badge_tag,
  db_upsert_last_carousel_badge_info,
)
from queries.echelon_xp import db_get_echelon_progress
from queries.wishlists import (
  db_add_badge_info_id_to_wishlist,
  db_lock_badge_instances_by_badge_info_id,
)
from utils.badge_cards import report_card
from utils.badge_hub_views import BadgeRequest, BadgeResultView, close_button
from utils.image_utils import generate_badge_collection_images
from utils.prestige import PRESTIGE_TIERS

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


  async def tag_receipt(self, interaction, embed, *, editing=False):
    controls = BadgeResultView(self.bot.get_cog("Badges"), interaction.user.id, BadgeRequest(section="tagging"))
    if editing:
      controls.private_message = await interaction.edit_original_response(embed=embed, view=controls)
    else:
      controls.private_message = await interaction.followup.send(embed=embed, view=controls, ephemeral=True, wait=True)


  async def create_tag(self, interaction, tag):
    user_discord_id = interaction.user.id

    tag = tag.strip()
    if len(tag) == 0:
      await interaction.followup.send(
        embed=discord.Embed(
          title="You Must Enter A Tag!",
          description=f"Tag name cannot be empty!",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    result = await db_create_user_badge_tag(user_discord_id, tag)
    if result == "exists":
      await interaction.followup.send(
        embed=discord.Embed(
          title="This Tag Already Exists",
          description=f"You've already created **{tag}**!" + "\n\n" + "You can associate your badges with this tag via `Tagging` → `Tag a Badge`!",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    if result == "full":
      await interaction.followup.send(
        embed=discord.Embed(
          title="Maximum Tags Allowed Reached",
          description=f"You've reached the maximum number of tags allowed ({self.max_tags})!" + "\n\n" + "You can remove a tag if desired via `Tagging` → `Delete Tag`!",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    await self.tag_receipt(interaction,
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
      await interaction.followup.send(
        embed=discord.Embed(
          title="You Must Enter A Tag!",
          description=f"Tag name cannot be empty!",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    if tag == "You don't have any tags yet!":
      await interaction.followup.send(
        embed=discord.Embed(
          title="No Tags Present",
          description="You'll need to set up some tags first via `Tagging` → `Create Tag`!",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    if not await db_delete_user_badge_tag(user_discord_id, tag):
      await interaction.followup.send(
        embed=discord.Embed(
          title="This Tag Does Not Exist",
          description=f"**{tag}** is not a tag you have created!" + "\n\n" + "You can create a new tag via `Tagging` → `Create Tag`!",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    await self.tag_receipt(interaction,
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
      await interaction.followup.send(
        embed=discord.Embed(
          title="You Must Enter A Tag!",
          description=f"Tag name cannot be empty!",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    if len(new_name) > 47:
      await interaction.followup.send(
        embed=discord.Embed(
          title="Tag Is Too Long!",
          description=f"Tag name cannot exceed 47 characters!",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    if tag == "You don't have any tags yet!":
      await interaction.followup.send(
        embed=discord.Embed(
          title="No Tags Present",
          description="You'll need to set up some tags first via `Tagging` → `Create Tag`!",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    result = await db_rename_user_badge_tag(user_discord_id, tag, new_name)
    if result == "missing":
      await interaction.followup.send(
        embed=discord.Embed(
          title="This Tag Does Not Exist",
          description=f"**{tag}** is not a tag you have created!" + "\n\n" + "You can create a new tag via `Tagging` → `Create Tag`!",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    if result == "exists":
      await interaction.followup.send(
        embed=discord.Embed(
          title="This Tag Name Already Exists",
          description=f"You already have a tag named **{new_name}**!",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    await self.tag_receipt(interaction,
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
      await interaction.followup.send(
        embed=discord.Embed(
          title="Badge Not Found",
          description="That Badge does not exist!",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    user_tags = await db_get_user_badge_tags(user_discord_id)
    if not user_tags:
      await interaction.followup.send(
        embed=discord.Embed(
          title="No Tags Yet",
          description="You haven't created any tags yet! Use `Tagging` → `Create Tag` first.",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    associated_tags = await db_get_associated_user_badge_tags_by_info_id(user_discord_id, badge_info['id'])
    associated_tag_ids = [t['id'] for t in associated_tags]

    # Build tag selector view
    options = [
      discord.SelectOption(
        label=t['tag_name'],
        value=str(t['id']),
        default=t['id'] in associated_tag_ids
      ) for t in user_tags
    ]

    send_receipt = self.tag_receipt

    class TagSelector(discord.ui.Select):
      def __init__(self):
        super().__init__(
          placeholder="Select tags to apply",
          min_values=0,
          max_values=len(options),
          options=options
        )

      async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        selected_tag_ids = [int(v) for v in self.values]

        tag_ids_to_delete = [t['id'] for t in associated_tags if t['id'] not in selected_tag_ids]
        await db_delete_user_badge_info_tags_associations(user_discord_id, tag_ids_to_delete, badge_info['id'])

        if selected_tag_ids:
          await db_create_user_badge_info_tags_associations(user_discord_id, badge_info['id'], selected_tag_ids)
          if auto_lock:
            await db_lock_badge_instances_by_badge_info_id(user_discord_id, badge_info['id'])
            await db_add_badge_info_id_to_wishlist(user_discord_id, badge_info['id'])

        final_tags = await db_get_associated_user_badge_tags_by_info_id(user_discord_id, badge_info['id'])
        tag_names = [t['tag_name'] for t in final_tags]

        description = (
          f"**{badge_info['badge_name']}** is now tagged with:\n- " + "\n- ".join(sorted(tag_names, key=str.lower))
          if tag_names else f"**{badge_info['badge_name']}** now has no tags associated."
        )

        tag_updated_embed = discord.Embed(
          title="Tags Updated",
          description=description,
          color=discord.Color.green()
        )
        tag_updated_embed.set_image(url=f"attachment://{badge_info['badge_filename']}")

        instances = await db_get_user_badge_instances(user_discord_id, prestige=None)
        owned_tiers = {i['prestige_level'] for i in instances if i['badge_info_id'] == badge_info['id'] and i['active']}
        locked_tiers = {i['prestige_level'] for i in instances if i['badge_info_id'] == badge_info['id'] and i['active'] and i['locked']}
        echelon = await db_get_echelon_progress(user_discord_id)
        current_max_tier = echelon['current_prestige_tier']
        for tier in range(current_max_tier + 1):
          if tier in owned_tiers:
            symbol = "🔒" if tier in locked_tiers else "🔓"
            note = " (Locked)" if tier in locked_tiers else " (Unlocked)"
          else:
            symbol = "❌"
            note = ""
          tag_updated_embed.add_field(
            name=PRESTIGE_TIERS[tier],
            value=f"Owned: {symbol}{note}",
            inline=False
          )

        self.view.stop()
        tag_updated_embed.set_image(url=None)
        await send_receipt(interaction, tag_updated_embed)
        await interaction.delete_original_response()

    embed = discord.Embed(
      title=badge_info['badge_name'],
      description="Select the tags you want to associate with this Badge",
      color=discord.Color.blurple()
    )
    instances = await db_get_user_badge_instances(user_discord_id, prestige=None)
    owned_tiers = {i['prestige_level'] for i in instances if i['badge_info_id'] == badge_info['id'] and i['active']}
    locked_tiers = {i['prestige_level'] for i in instances if i['badge_info_id'] == badge_info['id'] and i['active'] and i['locked']}
    echelon = await db_get_echelon_progress(user_discord_id)
    current_max_tier = echelon['current_prestige_tier']
    for tier in range(current_max_tier + 1):
      if tier in owned_tiers:
        symbol = "🔒" if tier in locked_tiers else "🔓"
        note = " (Locked)" if tier in locked_tiers else " (Unlocked)"
      else:
        symbol = "❌"
        note = ""
      embed.add_field(
        name=PRESTIGE_TIERS[tier],
        value=f"Owned: {symbol}{note}",
        inline=False
      )

    badge_file = await self.bot.get_cog("Badges").preview_art(user_discord_id, badge_info, tier if tier is not None and tier <= current_max_tier else current_max_tier)
    card = report_card(embed, [badge_file.filename])
    card.add_row(TagSelector())
    view = discord.ui.DesignerView()
    card.add_row(close_button(view))
    view.add_item(card)
    await interaction.followup.send(file=badge_file, view=view, ephemeral=True)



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
    return discord.Embed(title=f"Tagged {PRESTIGE_TIERS[prestige]} Badges",
      description=f"{user.mention} has tagged {len(instances)} **{tag}** badges!", color=discord.Color.blurple()), images


  async def open_carousel(self, interaction, start, auto_lock, *, badge_id=None):
    user_discord_id = interaction.user.id

    user_tags = await db_get_user_badge_tags(user_discord_id)
    if not user_tags:
      await interaction.followup.send(
        embed=discord.Embed(
          title="No Tags Present",
          description="You haven't set up any tags yet!\n\nUse `Tagging` → `Create Tag` to add some first!",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    all_badge_info = sorted(await db_get_all_badge_info(), key=lambda b: b['badge_filename'].lower())

    if not all_badge_info:
      await interaction.followup.send(
        embed=discord.Embed(
          title="No Badges Available",
          description="There are no Badges available to tag.",
          color=discord.Color.red()
        ),
        ephemeral=True
      )
      return

    resume_info = await db_get_last_carousel_badge_info(user_discord_id) if start == "resume" else None
    if start == "beginning":
      await db_clear_last_carousel_badge_info(user_discord_id)
    selected = next((b for b in all_badge_info if b["id"] == badge_id), resume_info or all_badge_info[0])

    await db_upsert_last_carousel_badge_info(user_discord_id, selected['id'])

    # Set up View Classes
    send_receipt = self.tag_receipt
    preview = self.bot.get_cog("Badges").preview_art

    class CarouselSelector(discord.ui.Select):
      def __init__(self, tags, selected_ids):
        options = [
          discord.SelectOption(
            label=t['tag_name'],
            value=str(t['id']),
            default=t['id'] in selected_ids
          ) for t in tags
        ]
        super().__init__(
          placeholder="Select Tags for this Badge",
          min_values=0,
          max_values=len(options),
          options=options
        )

      async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()
        self.view.tag_ids = [int(v) for v in self.values]

    class CarouselButton(discord.ui.Button):
      def __init__(self, user_discord_id, current_info, info_list, auto_lock):
        self.user_discord_id = interaction.user.id
        self.current_info = current_info
        self.info_list = info_list
        self.auto_lock = auto_lock
        super().__init__(
          label="Tag Badge / Move On",
          style=discord.ButtonStyle.primary
        )

      async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer()

        # Sync tag state to DB
        associated_tags = await db_get_associated_user_badge_tags_by_info_id(self.user_discord_id, self.current_info['id'])
        tag_ids_to_delete = [t['id'] for t in associated_tags if t['id'] not in self.view.tag_ids]
        await db_delete_user_badge_info_tags_associations(self.user_discord_id, tag_ids_to_delete, self.current_info['id'])

        if self.view.tag_ids:
          existing = await db_get_associated_user_badge_tags_by_info_id(user_discord_id, self.current_info['id'])
          existing_ids = {t['id'] for t in existing}
          new_tag_ids = [tid for tid in self.view.tag_ids if tid not in existing_ids]
          await db_create_user_badge_info_tags_associations(self.user_discord_id, self.current_info['id'], new_tag_ids)

        # Build the summary embed
        final_tags = await db_get_associated_user_badge_tags_by_info_id(self.user_discord_id, self.current_info['id'])
        tag_names = [t['tag_name'] for t in final_tags]

        if tag_names:
          description = f"**{self.current_info['badge_name']}** is now tagged with:\n- " + "\n- ".join(
            sorted(tag_names, key=str.lower)
          )
          if self.view.auto_lock:
            await db_lock_badge_instances_by_badge_info_id(user_discord_id, self.current_info['id'])
            await db_add_badge_info_id_to_wishlist(user_discord_id, self.current_info['id'])
        else:
          description = f"**{self.current_info['badge_name']}** has no tags associated!"

        summary_embed = discord.Embed(
          title="Tag Summary",
          description=description,
          color=discord.Color.green()
        )
        instances = await db_get_user_badge_instances(user_discord_id, prestige=None)
        owned_tiers = {i['prestige_level'] for i in instances if i['badge_info_id'] == self.current_info['id'] and i['active']}
        locked_tiers = {i['prestige_level'] for i in instances if i['badge_info_id'] == self.current_info['id'] and i['active'] and i['locked']}

        echelon_progress = await db_get_echelon_progress(user_discord_id)
        current_max_tier = echelon_progress['current_prestige_tier'] if echelon_progress else 0
        for tier in range(current_max_tier + 1):
          if tier in owned_tiers:
            symbol = "🔒" if tier in locked_tiers else "🔓"
            note = " (Locked)" if tier in locked_tiers else " (Unlocked)"
          else:
            symbol = "❌"
            note = ""
          summary_embed.add_field(
            name=PRESTIGE_TIERS[tier],
            value=f"Owned: {symbol}{note}",
            inline=False
          )

        try:
          await interaction.delete_original_response()
        except discord.NotFound:
          pass

        badge_file = await preview(user_discord_id, self.current_info, current_max_tier)
        summary_embed.set_image(url=f"attachment://{badge_file.filename}")
        await interaction.followup.send(
          embed=summary_embed,
          file=badge_file,
          ephemeral=True
        )

        # Move to next badge
        current_index = next(
          (i for i, b in enumerate(self.info_list) if b['id'] == self.current_info['id']),
          None
        )
        if current_index is None or current_index + 1 >= len(self.info_list):
          await send_receipt(interaction,
            embed=discord.Embed(
              title="You're done!",
              description="You've completed tagging every frikkin Badge in the system! Nice.",
              color=discord.Color.blurple()
            )
          )
          await db_clear_last_carousel_badge_info(self.user_discord_id)
          return

        # Prep the next badge in the carousel
        next_info = self.info_list[current_index + 1]
        await db_upsert_last_carousel_badge_info(self.user_discord_id, next_info['id'])

        # Preload the tag state outside the view constructor
        tag_data = await db_get_associated_user_badge_tags_by_info_id(
          self.user_discord_id, next_info['id']
        )

        new_view = CarouselView(
          self.user_discord_id,
          next_info,
          user_tags,
          self.info_list,
          tag_data,
          self.view.auto_lock
        )

        next_embed = discord.Embed(
          title=next_info['badge_name'],
          color=discord.Color.dark_purple()
        )
        instances = await db_get_user_badge_instances(user_discord_id, prestige=None)
        owned_tiers = {i['prestige_level'] for i in instances if i['badge_info_id'] == next_info['id'] and i['active']}
        locked_tiers = {i['prestige_level'] for i in instances if i['badge_info_id'] == next_info['id'] and i['active'] and i['locked']}
        echelon_progress = await db_get_echelon_progress(user_discord_id)
        current_max_tier = echelon_progress['current_prestige_tier'] if echelon_progress else 0
        for tier in range(current_max_tier + 1):
          if tier in owned_tiers:
            symbol = "🔒" if tier in locked_tiers else "🔓"
            note = " (Locked)" if tier in locked_tiers else " (Unlocked)"
          else:
            symbol = "❌"
            note = ""
          next_embed.add_field(
            name=PRESTIGE_TIERS[tier],
            value=f"Owned: {symbol}{note}",
            inline=False
          )

        next_badge_file = await preview(user_discord_id, next_info, current_max_tier)
        new_view.build(next_embed, next_badge_file)
        await interaction.followup.send(
          file=next_badge_file,
          view=new_view,
          ephemeral=True
        )

    cog = self

    class CarouselView(discord.ui.DesignerView):
      def __init__(self, user_discord_id, badge_info, user_tags, all_badge_info, tag_data, auto_lock):
        super().__init__(timeout=180)
        self.tag_ids = [t['id'] for t in tag_data]
        self.auto_lock = auto_lock
        self.selector = CarouselSelector(user_tags, self.tag_ids)
        self.index = next(i for i, row in enumerate(all_badge_info) if row["id"] == badge_info["id"])
        self.catalog = all_badge_info
        self.apply_button = CarouselButton(user_discord_id, badge_info, all_badge_info, auto_lock)

      def build(self, embed, art):
        card = report_card(embed, [art.filename])
        card.add_row(self.selector)
        toggle = discord.ui.Button(label=f"Auto-Lock: {'On' if self.auto_lock else 'Off'}")
        async def change_lock(interaction):
          self.auto_lock = not self.auto_lock
          toggle.label = f"Auto-Lock: {'On' if self.auto_lock else 'Off'}"
          await interaction.response.edit_message(view=self)
        toggle.callback = change_lock
        card.add_row(toggle, self.apply_button)
        for label, offset in (("Previous", -1), ("Next", 1)):
          target = self.index + offset
          control = discord.ui.Button(label=label, disabled=not 0 <= target < len(self.catalog))
          async def move(ix, target=target):
            await ix.response.defer()
            await cog.open_carousel(ix, "browse", self.auto_lock, badge_id=self.catalog[target]["id"])
            await ix.delete_original_response()
            self.stop()
          control.callback = move
          if offset == -1:
            previous = control
          else:
            card.add_row(previous, control)
        close = discord.ui.Button(label="Close")
        back = discord.ui.Button(label="⬅️ Back")
        async def exit_card(ix):
          await ix.response.defer()
          await ix.delete_original_response()
          self.stop()
        async def return_to_tags(ix):
          await cog.bot.get_cog("Badges").open_hub(ix, section="tagging")
          self.stop()
        close.callback = exit_card
        back.callback = return_to_tags
        card.add_row(close, back)
        self.add_item(card)

    # Actually use the View above
    tag_data = await db_get_associated_user_badge_tags_by_info_id(user_discord_id, selected['id'])
    view = CarouselView(user_discord_id, selected, user_tags, all_badge_info, tag_data, auto_lock)
    embed = discord.Embed(
      title=selected['badge_name'],
      description="Tag this Badge below.",
      color=discord.Color.blurple()
    )
    instances = await db_get_user_badge_instances(user_discord_id, prestige=None)
    owned_tiers = {i['prestige_level'] for i in instances if i['badge_info_id'] == selected['id'] and i['active']}
    locked_tiers = {i['prestige_level'] for i in instances if i['badge_info_id'] == selected['id'] and i['active'] and i['locked']}

    echelon_progress = await db_get_echelon_progress(user_discord_id)
    current_max_tier = echelon_progress['current_prestige_tier'] if echelon_progress else 0
    for tier in range(current_max_tier + 1):
      if tier in owned_tiers:
        symbol = "🔒" if tier in locked_tiers else "🔓"
        note = " (Locked)" if tier in locked_tiers else " (Unlocked)"
      else:
        symbol = "❌"
        note = ""
      embed.add_field(
        name=PRESTIGE_TIERS[tier],
        value=f"Owned: {symbol}{note}",
        inline=False
      )

    badge_file = await preview(user_discord_id, selected, current_max_tier)
    view.build(embed, badge_file)
    await interaction.followup.send(file=badge_file, view=view, ephemeral=True)