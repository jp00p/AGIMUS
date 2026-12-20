"""Apply a set of tags to one catalog badge."""
import discord

from views.badges.hub import send_badge_confirmation
from queries.badge_tags import (
  db_create_user_badge_info_tags_associations,
  db_delete_user_badge_info_tags_associations,
  db_get_associated_user_badge_tags_by_info_id,
)
from queries.wishlists import db_add_badge_info_id_to_wishlist, db_lock_badge_instances_by_badge_info_id
from views.badges.actions import BadgeActions
from views.badges.cards import report_card
from views.badges.hub import close_button
from services.badges.prestige import unlocked_prestige_tiers


class TagSelector(discord.ui.Select):
  def __init__(self, owner, options, associated_tags, badge_info, tier, auto_lock):
    super().__init__(
      placeholder="Select tags to apply",
      min_values=0,
      max_values=len(options),
      options=options
    )

    self.owner = owner
    self.associated_tags = associated_tags
    self.badge_info = badge_info
    self.tier = tier
    self.auto_lock = auto_lock

  async def callback(self, interaction: discord.Interaction):
    associated_tags = self.associated_tags
    badge_info = self.badge_info
    user_discord_id = self.owner
    await interaction.response.defer()
    if interaction.user.id != self.owner:
      return
    selected_tag_ids = [int(v) for v in self.values]

    tag_ids_to_delete = [t['id'] for t in associated_tags if t['id'] not in selected_tag_ids]
    await db_delete_user_badge_info_tags_associations(user_discord_id, tag_ids_to_delete, badge_info['id'])

    if selected_tag_ids:
      await db_create_user_badge_info_tags_associations(user_discord_id, badge_info['id'], selected_tag_ids)
      if self.auto_lock and not badge_info["special"]:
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

    self.view.stop()
    await send_badge_confirmation(interaction, "tagging", tag_updated_embed, prestige=self.tier, info_id=badge_info["id"])
    await interaction.delete_original_response()


async def show_tag_selector(interaction, badge_info, associated_tags, user_tags, tier, auto_lock, preview):
  user_discord_id = interaction.user.id
  associated_tag_ids = [t['id'] for t in associated_tags]

  # Build tag selector view
  options = [
    discord.SelectOption(
      label=t['tag_name'],
      value=str(t['id']),
      default=t['id'] in associated_tag_ids
    ) for t in user_tags
  ]

  embed = discord.Embed(
    title=badge_info['badge_name'],
    description="Select the tags you want to associate with this Badge",
    color=discord.Color.blurple()
  )
  tiers = await unlocked_prestige_tiers(user_discord_id)
  tier = tier if tier in tiers else tiers[-1]
  badge_file = await preview(user_discord_id, badge_info, tier)
  card = report_card(embed, [badge_file.filename])
  card.add_row(TagSelector(user_discord_id, options, associated_tags, badge_info, tier, auto_lock))
  view = discord.ui.DesignerView()
  actions = await BadgeActions(user_discord_id, badge_info["id"], tier).load()
  actions.add_to(view, card)
  card.add_hub_links(view, user_discord_id, prestige=tier)
  card.add_row(close_button(view))
  view.add_item(card)
  await interaction.followup.send(file=badge_file, view=view, ephemeral=True)
