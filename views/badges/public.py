"""Persistent controls for public badge announcements."""
import discord

from .cards import report_card


class OpenBadgeHub(discord.ui.Button):
  def __init__(self):
    super().__init__(label="Open Badge Hub", style=discord.ButtonStyle.primary,
                     custom_id="agimus:badges:open_hub")

  async def callback(self, interaction):
    # Edit the deferred private reply, leaving the public announcement intact.
    await interaction.response.defer(ephemeral=True, invisible=False)
    await interaction.client.get_cog("Badges").open_hub(interaction, in_place=True)


class AddToWishlist(discord.ui.Button):
  def __init__(self, badge_info_id=None):
    # The numeric component ID travels with the message across bot restarts.
    super().__init__(label="Add To Wishlist", emoji="✅", style=discord.ButtonStyle.secondary,
                     custom_id="agimus:badges:wishlist_add", id=badge_info_id)

  async def callback(self, interaction):
    await interaction.response.defer(ephemeral=True, invisible=False)
    badge_id = interaction.message.get_component(self.custom_id).id
    ctx = await interaction.client.get_application_context(interaction)
    await interaction.client.get_cog("Wishlist").run_add(ctx, str(badge_id))


def badge_launcher():
  """Button row for public messages that retain their embeds."""
  return discord.ui.View(OpenBadgeHub(), timeout=None, store=False)


def persistent_controls():
  from views.echelon.level_up import ManageNotifications, RewardPage, ToggleLevelPings
  return discord.ui.DesignerView(discord.ui.ActionRow(AddToWishlist(), OpenBadgeHub()),
                                 discord.ui.ActionRow(ToggleLevelPings(), ManageNotifications()),
                                 discord.ui.ActionRow(RewardPage("buffer"), RewardPage("orchid")), timeout=None)


def grid_caption(request):
  """Describe only the filters applied by the current public report."""
  parts = []
  if request.action == "collection":
    if request.filter:
      parts.append(f"Filter: {request.filter.title()}")
    if request.sortby:
      order = request.sortby.replace("_", " ").title()
      parts.append(f"Sort By: {order}")
  elif request.action == "unowned":
    parts.append("Filter: Missing Badges")
  elif request.action in ("sets", "completion") and request.category:
    category = request.category.replace("_", " ").title()
    parts.append(f"Category: {category}")
    if request.action == "sets" and request.selection:
      parts.append(f"Set: {request.selection}")
  elif request.action == "tagged" and request.selection:
    parts.append(f"Tag: {request.selection}")
  if not parts:
    return ""
  line = " • ".join(" ".join(part.split()) for part in parts)
  return "-# " + discord.utils.escape_mentions(discord.utils.escape_markdown(line))


def public_report(embed, filenames, request):
  card = report_card(embed, filenames, caption=grid_caption(request))
  card.add_row(OpenBadgeHub())
  return discord.ui.DesignerView(card, timeout=None, store=False)
