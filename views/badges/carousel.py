"""Browse the badge catalog and apply tags one badge at a time."""
import discord

from views.shared.loading import loading

from views.badges.hub import send_badge_confirmation
from queries.badge_tags import (
  db_clear_last_carousel_badge_info,
  db_create_user_badge_info_tags_associations,
  db_delete_user_badge_info_tags_associations,
  db_get_associated_user_badge_tags_by_info_id,
  db_upsert_last_carousel_badge_info,
)
from queries.wishlists import db_add_badge_info_id_to_wishlist, db_lock_badge_instances_by_badge_info_id
from views.badges.actions import BadgeActions
from views.badges.cards import report_card
from services.badges.prestige import unlocked_prestige_tiers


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
    self.user_discord_id = user_discord_id
    self.current_info = current_info
    self.info_list = info_list
    self.auto_lock = auto_lock
    super().__init__(
      label="Tag Badge / Move On",
      style=discord.ButtonStyle.primary
    )

  async def callback(self, interaction: discord.Interaction):
    await interaction.response.defer()

    user_discord_id = self.user_discord_id
    if interaction.user.id != user_discord_id:
      return
    preview = self.view.cog.bot.get_cog("Badges").preview_art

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
      if self.view.auto_lock and not self.current_info["special"]:
        await db_lock_badge_instances_by_badge_info_id(user_discord_id, self.current_info['id'])
        await db_add_badge_info_id_to_wishlist(user_discord_id, self.current_info['id'])
    else:
      description = f"**{self.current_info['badge_name']}** has no tags associated!"

    summary_embed = discord.Embed(
      title="Tag Summary",
      description=description,
      color=discord.Color.green()
    )
    current_max_tier = (await unlocked_prestige_tiers(user_discord_id))[-1]
    try:
      await interaction.delete_original_response()
    except discord.NotFound:
      pass

    badge_file = await preview(user_discord_id, self.current_info, current_max_tier)
    summary_embed.set_image(url=f"attachment://{badge_file.filename}")
    await send_badge_confirmation(interaction, "tagging", summary_embed, file=badge_file,
                                  prestige=current_max_tier, info_id=self.current_info["id"])

    # Move to next badge
    current_index = next(
      (i for i, b in enumerate(self.info_list) if b['id'] == self.current_info['id']),
      None
    )
    if current_index is None or current_index + 1 >= len(self.info_list):
      await send_badge_confirmation(interaction, "tagging",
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
      self.view.cog,
      self.user_discord_id,
      next_info,
      self.view.user_tags,
      self.info_list,
      tag_data,
      self.view.auto_lock
    )

    next_embed = discord.Embed(
      title=next_info['badge_name'],
      color=discord.Color.dark_purple()
    )
    next_badge_file = await preview(user_discord_id, next_info, current_max_tier)
    await new_view.build(next_embed, next_badge_file, current_max_tier)
    await interaction.followup.send(
      file=next_badge_file,
      view=new_view,
      ephemeral=True
    )

class CarouselView(discord.ui.DesignerView):
  def __init__(self, cog, user_discord_id, badge_info, user_tags, all_badge_info, tag_data, auto_lock):
    super().__init__(timeout=180)
    self.cog = cog
    self.user_discord_id = user_discord_id
    self.moving = False
    self.user_tags = user_tags
    self.tag_ids = [t['id'] for t in tag_data]
    self.auto_lock = auto_lock
    self.selector = CarouselSelector(user_tags, self.tag_ids)
    self.index = next(i for i, row in enumerate(all_badge_info) if row["id"] == badge_info["id"])
    self.catalog = all_badge_info
    self.apply_button = CarouselButton(user_discord_id, badge_info, all_badge_info, auto_lock)

  async def build(self, embed, art, tier):
    user_discord_id = self.user_discord_id
    cog = self.cog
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
        if self.moving or self.is_finished() or ix.user.id != self.user_discord_id:
          await ix.response.defer()
          return
        self.moving = True
        try:
          async with loading(self, ix):
            await cog.open_carousel(ix, "browse", self.auto_lock, badge_id=self.catalog[target]["id"])
            await ix.delete_original_response()
            self.stop()
        finally:
          self.moving = False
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
    actions = await BadgeActions(user_discord_id, self.catalog[self.index]["id"], tier).load()
    actions.add_to(self, card)
    card.add_hub_links(self, user_discord_id, prestige=tier)
    card.add_row(close, back)
    self.add_item(card)
