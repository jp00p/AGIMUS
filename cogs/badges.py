from dataclasses import replace
from io import BytesIO
from math import ceil

import discord
from discord.ext import commands

from common.logs import logger
from utils.public_badge_views import AddToWishlist, OpenBadgeHub
from queries.badge_completion import (
  db_completion_by_affiliation,
  db_completion_by_franchise,
  db_completion_by_time_period,
  db_completion_by_type,
)
from queries.badge_info import (
  db_get_all_affiliation_badges,
  db_get_all_franchise_badges,
  db_get_all_time_period_badges,
  db_get_all_type_badges,
  db_get_badge_affiliations_by_badge_name,
  db_get_badge_info_by_name,
  db_get_badge_types_by_badge_name,
  db_get_badges_user_has_from_affiliation,
  db_get_badges_user_has_from_franchise,
  db_get_badges_user_has_from_time_period,
  db_get_badges_user_has_from_type,
  db_get_full_badge_metadata_by_filename,
  db_get_max_badge_count,
  db_get_random_badges_from_user_by_affiliations,
  db_get_random_badges_from_user_by_franchises,
  db_get_random_badges_from_user_by_time_periods,
  db_get_random_badges_from_user_by_types,
  db_get_special_badge_info,
)
from queries.badge_instances import (
  db_get_badge_instance_by_id,
  db_get_badge_instances_count_for_user,
  db_get_badge_instances_prestige_count_by_filename,
  db_get_unowned_user_badge_instances,
  db_get_user_badge_instances,
)
from queries.crystal_instances import db_get_crystal_by_id
from queries.wishlists import db_get_simple_wishlist_badges
from utils.badge_cards import badge_art, report_card
from utils.badge_hub_views import BadgeConfirmationView
from utils.badge_hub_views import (
  ACTION_NAMES, BadgeHubView, BadgeRequest, BadgeResultView, acknowledge_launch, fresh_private_message,
  destination_for,
)
from utils.encode_utils import encode_webp
from utils.image_utils import (
  buffer_image_to_discord_file,
  db_get_user_badge_page_color_preference,
  db_set_user_badge_page_color_preference,
  generate_badge_collection_images,
  generate_badge_set_completion_images,
  generate_singular_badge_slot,
  get_theme_colors,
)
from utils.prestige import (
  PRESTIGE_THEMES,
  PRESTIGE_TIERS,
  unlocked_prestige_tiers,
)
from utils.string_utils import remove_emoji

# -> cogs.badges

class Badges(commands.Cog):
  def __init__(self, bot):
    self.bot = bot
    self.public_controls = None

  @commands.Cog.listener()
  async def on_ready(self):
    if self.public_controls is None:
      self.public_controls = discord.ui.DesignerView(
        discord.ui.ActionRow(AddToWishlist(), OpenBadgeHub()), timeout=None
      )
      self.bot.add_view(self.public_controls)

  def cog_unload(self):
    if self.public_controls is not None:
      self.public_controls.stop()

  #    _____          __                                     .__          __
  #   /  _  \  __ ___/  |_  ____   ____  ____   _____ ______ |  |   _____/  |_  ____
  #  /  /_\  \|  |  \   __\/  _ \_/ ___\/  _ \ /     \\____ \|  | _/ __ \   __\/ __ \
  # /    |    \  |  /|  | (  <_> )  \__(  <_> )  Y Y  \  |_> >  |_\  ___/|  | \  ___/
  # \____|__  /____/ |__|  \____/ \___  >____/|__|_|  /   __/|____/\___  >__|  \___  >
  #         \/                        \/            \/|__|             \/          \/


  # async def scrapper_autocomplete(ctx:discord.AutocompleteContext):
  #   first_badge = ctx.options["first_badge"]
  #   second_badge = ctx.options["second_badge"]
  #   third_badge = ctx.options["third_badge"]

  #   user_badges = await db_get_user_badge_instances(ctx.interaction.user.id, locked=False)

  #   filtered_badges = [first_badge, second_badge, third_badge] + [b['badge_name'] for b in await db_get_special_badge_info()]
  #   filtered_badge_names = [badge['badge_name'] for badge in user_badges if badge['badge_name'] not in filtered_badges]

  #   return [b for b in filtered_badge_names if ctx.value.lower() in b.lower()]

  @discord.slash_command(name="badges", description="Browse, tag, and trade badges from your private Badge Hub.")
  async def hub(self, ctx: discord.ApplicationContext):
    await self.open_hub(ctx.interaction)

  async def open_hub(self, interaction, prestige=None, *, section="hub", in_place=False):
    if not in_place:
      await acknowledge_launch(interaction)
    tiers = await unlocked_prestige_tiers(interaction.user.id)
    tier = prestige if prestige in tiers else tiers[-1]
    view = BadgeHubView(self, interaction.user.id, tiers, BadgeRequest(prestige=tier, section=section))
    await view.render(interaction=interaction)
    if in_place:
      view.private_message = await interaction.edit_original_response(view=view, attachments=[], files=view.files)
    else:
      view.private_message = await fresh_private_message(interaction, view=view, files=view.files)

  async def run_report(self, interaction, request, *, public, preview=None):
    await acknowledge_launch(interaction)
    user = interaction.user
    progress = await fresh_private_message(interaction, embed=discord.Embed(
      title=ACTION_NAMES[request.action] if request.action in ("lookup", "spotlight") else "Processing Badge Grids",
      description="Preparing your badge display…", color=discord.Color.blurple()
    ))
    tiers = await unlocked_prestige_tiers(user.id)
    command = "badges collection" if request.action == "tagged" else f"badges {request.action}"
    destination = await destination_for(interaction, command, posting=public)
    notice = "" if destination else "You need access to a channel where this badge action is available."
    if public and (not destination or destination.id != request.destination_id):
      notice = "`Post to Channel` is restricted in this channel."
    if request.action != "lookup" and request.prestige not in tiers:
      notice = "Choose one of your available prestige tiers."
    if notice:
      controls = BadgeConfirmationView(interaction, request.section, discord.Embed(title="Badge Hub", description=notice), prestige=request.prestige)
      controls.private_message = await progress.edit(embed=None, view=controls)
      return

    builders = {
      "collection": self._collection, "unowned": self._unowned, "sets": self._sets,
      "completion": self._completion, "spotlight": self._spotlight,
    }
    logger.info("%s requested /badges (%s)", user.display_name, request.action)
    try:
      if preview is not None and request.action in ("collection", "unowned", "sets", "completion", "tagged"):
        embed, pages = preview
      else:
        if request.action == "lookup":
          embed, files = await self._lookup(user, request, public, tiers)
        elif request.action == "tagged":
          embed, files = await self.bot.get_cog("BadgeTags").tagged_report(user, request, progress)
        else:
          embed, files = await builders[request.action](user, request, progress)
        pages = []
        try:
          for file in files:
            file.fp.seek(0)
            pages.append((file.filename, file.fp.read()))
        finally:
          for file in files:
            file.close()
            file.fp.close()

      if public and pages:
        await self._post_report(interaction, destination, progress, request, embed, pages)
      else:
        target = await destination_for(interaction, command, posting=True) if pages else None
        request = replace(request, destination_id=target.id if target else None)
        controls = (BadgeResultView(self, user.id, request, pages, embed=embed, destination=target) if pages else
                    BadgeConfirmationView(interaction, request.section, embed, prestige=request.prestige))
        files = controls.current_files() if pages else []
        controls.private_message = await progress.edit(embed=None, attachments=[], files=files, view=controls)
    except Exception:
      # Keep the failure visible to the requester and propagate it to the bot's error handler.
      await progress.edit(embed=discord.Embed(title="Badge display interrupted",
        description="Reopen `/badges` to try again.", color=discord.Color.red()))
      raise

  async def _post_report(self, interaction, destination, progress, request, embed, pages):
    sent = []
    total = ceil(len(pages) / 10)
    for start in range(0, len(pages), 10):
      batch = [discord.File(BytesIO(data), filename=name) for name, data in pages[start:start + 10]]
      card = report_card(embed, [f.filename for f in batch])
      card.add_row(OpenBadgeHub())
      try:
        message = await destination.send(
          view=discord.ui.DesignerView(card, timeout=None, store=False),
          files=batch, allowed_mentions=discord.AllowedMentions.none()
        )
      except discord.HTTPException as error:
        logger.warning("Posting /badges (%s) stopped after %d messages: %s", request.action, len(sent), error)
        break
      sent.append(message)
    if len(sent) == total:
      title = "Posted to Channel"
      description = f"**{ACTION_NAMES[request.action]}** was posted in {destination.mention}."
    elif sent:
      title = "Part of Your Display Was Posted"
      description = f"Discord accepted {len(sent)} of {total} messages in {destination.mention}."
    else:
      title = "Unable to Post"
      description = "Discord could not accept this display in the current channel."
    if sent:
      description += f"\n[View public post]({sent[0].jump_url})"
      if len(sent) > 1:
        description += f" · [Last message]({sent[-1].jump_url})"
    controls = BadgeConfirmationView(interaction, request.section, discord.Embed(
      title=title, description=description, color=discord.Color.green() if len(sent) == total else discord.Color.orange()
    ), prestige=request.prestige)
    controls.private_message = await progress.edit(embed=None, attachments=[], view=controls)



  # _________        .__  .__                 __  .__
  # \_   ___ \  ____ |  | |  |   ____   _____/  |_|__| ____   ____
  # /    \  \/ /  _ \|  | |  | _/ __ \_/ ___\   __\  |/  _ \ /    \
  # \     \___(  <_> )  |_|  |_\  ___/\  \___|  | |  (  <_> )   |  \
  #  \______  /\____/|____/____/\___  >\___  >__| |__|\____/|___|  /
  #         \/                      \/     \/                    \/

  async def _collection(self, user, request, progress):
    tier = request.prestige
    filters = {
      "unlocked": {"locked": False}, "locked": {"locked": True},
      "special": {"special": True}, "crystallized": {"crystallized": True},
    }
    badges = await db_get_user_badge_instances(user.id, prestige=tier, sortby=request.sortby, **filters.get(request.filter, {}))
    if not badges:
      return discord.Embed(title="No Badges To Display!", description="No badges match this collection or filter.",
                           color=discord.Color.orange()), []
    if request.filter in ("unlocked", "locked"):
      total = await db_get_badge_instances_count_for_user(user.id, prestige=tier, special=False)
    elif request.filter:
      total = await db_get_badge_instances_count_for_user(user.id, prestige=tier)
    else:
      total = await db_get_max_badge_count()

    title = f"{remove_emoji(user.display_name)}'s Badge Collection"
    label = request.filter.title() if request.filter else ""
    if request.sortby:
      label = " · ".join(filter(None, [label, request.sortby.replace("_", " ").title()]))
    if label:
      title += f": {label}"
    if request.color and tier == 0:
      await db_set_user_badge_page_color_preference(user.id, "collection", request.color)
    images = await generate_badge_collection_images(user, tier, badges, "collection", label,
                                                    discord_message=progress)
    embed = discord.Embed(title=title, description=f"**Prestige Tier:** {PRESTIGE_TIERS[tier]}\n{user.mention} has {len(badges)} of {total}!",
                          color=discord.Color.blurple())
    return embed, images

  # ____ ___                                     .___
  # |    |   \____   ______  _  ______   ____   __| _/
  # |    |   /    \ /  _ \ \/ \/ /    \_/ __ \ / __ |
  # |    |  /   |  (  <_> )     /   |  \  ___// /_/ |
  # |______/|___|  /\____/ \/\_/|___|  /\___  >____ |
  #             \/                  \/     \/     \/

  async def _unowned(self, user, request, progress):
    tier = request.prestige
    badges = await db_get_unowned_user_badge_instances(user.id, tier)
    if not badges:
      return discord.Embed(title="You've Collected Them All!",
                           description="You already own every collectible badge at this tier.",
                           color=discord.Color.green()), []
    if request.color and tier == 0:
      await db_set_user_badge_page_color_preference(user.id, "collection", request.color)
    images = await generate_badge_collection_images(user, tier, badges, "collection", "Unowned",
                                                    discord_message=progress)
    available = await db_get_max_badge_count() - len(await db_get_special_badge_info())
    embed = discord.Embed(title=f"{user.display_name}'s Unowned Badges",
                          description=f"**Prestige Tier:** {PRESTIGE_TIERS[tier]}\nMissing {len(badges)} of {available}", color=discord.Color.blurple())
    return embed, images

  #   _________       __
  #  /   _____/ _____/  |_  ______
  #  \_____  \_/ __ \   __\/  ___/
  #  /        \  ___/|  |  \___ \
  # /_______  /\___  >__| /____  >
  #         \/     \/          \/

  async def _sets(self, user, request, progress):
    prestige, category, selection = request.prestige, request.category, request.selection
    category_title = category.replace("_", " ").title()
    if category == 'affiliation':
      user_set_badges = await db_get_badges_user_has_from_affiliation(user.id, selection, prestige=prestige)
      all_set_badges = await db_get_all_affiliation_badges(selection)
    elif category == 'franchise':
      user_set_badges = await db_get_badges_user_has_from_franchise(user.id, selection, prestige=prestige)
      all_set_badges = await db_get_all_franchise_badges(selection)
    elif category == 'time_period':
      user_set_badges = await db_get_badges_user_has_from_time_period(user.id, selection, prestige=prestige)
      all_set_badges = await db_get_all_time_period_badges(selection)
    elif category == 'type':
      user_set_badges = await db_get_badges_user_has_from_type(user.id, selection, prestige=prestige)
      all_set_badges = await db_get_all_type_badges(selection)
    else:
      return discord.Embed(title="Choose a set category.", color=discord.Color.orange()), []

    if not all_set_badges:
      return discord.Embed(title=f"Unknown {category_title} Set", description="Choose a set from the list.",
                           color=discord.Color.orange()), []

    user_badge_map = {badge['badge_name']: badge for badge in user_set_badges}

    set_badges = []
    for badge in all_set_badges:
      user_badge = user_badge_map.get(badge['badge_name'])
      record = {
        'badge_info_id': badge['id'],
        'badge_name': badge['badge_name'],
        'badge_filename': badge['badge_filename'],
        'special': badge['special'],
        'in_user_collection': bool(user_badge),
        'locked': user_badge.get('locked', False) if user_badge else False,
        'crystal_id': user_badge.get('active_crystal_id') if user_badge else None,
        'crystal_effect': user_badge.get('crystal_effect') if user_badge else None
      }
      set_badges.append(record)

    if request.color and prestige == 0:
      await db_set_user_badge_page_color_preference(user.id, "sets", request.color)
    images = await generate_badge_collection_images(user, prestige, set_badges, "sets", f"{category_title} - {selection}",
                                                    discord_message=progress)
    owned = sum(b["in_user_collection"] for b in set_badges)
    embed = discord.Embed(title=f"Badge Sets: **{category_title}** - **{selection}**",
                          description=f"**Prestige Tier:** {PRESTIGE_TIERS[prestige]}\n{user.mention} has collected {owned} of {len(set_badges)}!",
                          color=discord.Color.blurple())
    return embed, images

  # _________                       .__          __  .__
  # \_   ___ \  ____   _____ ______ |  |   _____/  |_|__| ____   ____
  # /    \  \/ /  _ \ /     \\____ \|  | _/ __ \   __\  |/  _ \ /    \
  # \     \___(  <_> )  Y Y  \  |_> >  |_\  ___/|  | |  (  <_> )   |  \
  #  \______  /\____/|__|_|  /   __/|____/\___  >__| |__|\____/|___|  /
  #         \/             \/|__|             \/                    \/

  async def _completion(self, user, request, progress):
    category, prestige = request.category, request.prestige
    # Pull data using the queries.
    all_rows = []
    if category == 'affiliation':
      all_rows = await db_completion_by_affiliation(user.id, prestige=prestige)
    elif category == 'franchise':
      all_rows = await db_completion_by_franchise(user.id, prestige=prestige)
    elif category == 'time_period':
      all_rows = await db_completion_by_time_period(user.id, prestige=prestige)
    elif category == 'type':
      all_rows = await db_completion_by_type(user.id, prestige=prestige)
    all_rows = await self._append_featured_completion_badges(user.id, all_rows, category, prestige)

    category_title = category.replace('_', ' ').title()

    if request.color and prestige == 0:
      await db_set_user_badge_page_color_preference(user.id, "sets", request.color)
    images = await generate_badge_set_completion_images(user, prestige, all_rows, category,
                                                        discord_message=progress)
    embed = discord.Embed(title=f"Badge Set Completion: {category_title}",
                          description=f"**Prestige Tier:** {PRESTIGE_TIERS[prestige]}\n{user.mention}'s current {category_title} set completion progress",
                          color=discord.Color.blurple())
    return embed, images

  async def _append_featured_completion_badges(self, user_id, rows, category, prestige):
    if category == "affiliation":
      badges = await db_get_random_badges_from_user_by_affiliations(user_id, prestige=prestige)
    elif category == "franchise":
      badges = await db_get_random_badges_from_user_by_franchises(user_id, prestige=prestige)
    elif category == "time_period":
      badges = await db_get_random_badges_from_user_by_time_periods(user_id, prestige=prestige)
    elif category == "type":
      badges = await db_get_random_badges_from_user_by_types(user_id, prestige=prestige)
    else:
      badges = {}

    for r in rows:
      if r['name'] in badges:
        r['featured_badge'] = badges.get(r['name'])

    return rows


  async def _spotlight(self, user, request, progress):
    user_id, prestige = str(user.id), request.prestige
    badge_instance = await db_get_badge_instance_by_id(int(request.badge)) if str(request.badge).isdecimal() else None
    if (not badge_instance or not badge_instance["active"] or str(badge_instance["owner_discord_id"]) != user_id
        or badge_instance["prestige_level"] != prestige):
      return discord.Embed(title="Badge Not Found", description="Choose a badge you currently own at this tier.",
                           color=discord.Color.orange()), []
    # Metadata
    badge_info = await db_get_full_badge_metadata_by_filename(badge_instance["badge_filename"])
    if not badge_info:
      return discord.Embed(title="Badge Metadata Error", description="We couldn't fetch data for this badge.",
                           color=discord.Color.red()), []
    if prestige > 0:
      prestige_color = PRESTIGE_THEMES[prestige]['primary']
      main_color_tuple = prestige_color
    else:
      pref = await db_get_user_badge_page_color_preference(user_id) or "green"
      colors = get_theme_colors(pref)
      main_color_tuple = colors.highlight

    discord_file = await badge_art(user.id, badge_instance, prestige)

    embed = discord.Embed(
      title=f"{badge_instance['badge_name']}",
      color=discord.Color.from_rgb(*main_color_tuple)
    )
    embed.set_image(url=f"attachment://{discord_file.filename}")

    embed.add_field(name="Owned By", value=f"{user.mention}", inline=False)
    embed.add_field(name="Prestige Tier", value=PRESTIGE_TIERS[prestige], inline=False)
    if badge_instance.get("active_crystalix_id"):
      embed.add_field(name="Crystalix", value=badge_instance["crystal_name"], inline=False)
    elif badge_instance.get('crystal_instance_id'):
      crystal_instance = await db_get_crystal_by_id(badge_instance['crystal_instance_id'])
      embed.add_field(name="Crystal", value=f"{crystal_instance['emoji']} {crystal_instance['crystal_name']} ({crystal_instance['rarity_name']})", inline=False)
      embed.add_field(name="Crystal Description", value=crystal_instance['description'], inline=False)
    if request.full_metadata:
      if badge_info['affiliations']:
        embed.add_field(name="Affiliations", value=", ".join(badge_info['affiliations']), inline=False)
      if badge_info['types']:
        embed.add_field(name="Types", value=", ".join(badge_info['types']), inline=False)
      embed.add_field(name="Time Period", value=badge_info['time_period'] or "Unknown", inline=False)
      embed.add_field(name="Quadrant", value=badge_info['quadrant'] or "Unknown", inline=False)
      embed.add_field(name="Franchise", value=badge_info['franchise'] or "Unknown", inline=False)
      embed.add_field(name="Reference", value=badge_info['reference'] or "Unknown", inline=False)
      embed.add_field(name="URL", value=f"{badge_info['badge_url']}", inline=False)

    return embed, [discord_file]

  # .____                  __
  # |    |    ____   ____ |  | ____ ________
  # |    |   /  _ \ /  _ \|  |/ /  |  \____ \
  # |    |__(  <_> |  <_> )    <|  |  /  |_> >
  # |_______ \____/ \____/|__|_ \____/|   __/
  #         \/                 \/     |__|

  async def preview_art(self, user_id, badge, tier):
    owned = await db_get_user_badge_instances(user_id, prestige=tier)
    instance = next((row for row in owned if row["badge_filename"] == badge["badge_filename"]), badge)
    return await badge_art(user_id, instance, tier)

  async def _lookup(self, user, request, public, tiers):
    name = request.badge
    badge = await db_get_badge_info_by_name(name)
    if not badge:
      return discord.Embed(title="Could Not Find This Badge", description="Choose a badge from the catalog.",
                           color=discord.Color.orange()), []
    prestige_badge_counts = await db_get_badge_instances_prestige_count_by_filename(badge['badge_filename'])

    # Build prestige tier breakdown
    prestige_count_lines = [
      f"* **{PRESTIGE_TIERS[row['prestige_level']]}: {row['count']}**"
      for row in prestige_badge_counts
    ]

    affiliations = [
      a['affiliation_name']
      for a in await db_get_badge_affiliations_by_badge_name(name)
    ]
    types = [
      t['type_name']
      for t in await db_get_badge_types_by_badge_name(name)
    ]

    tier = request.prestige if request.prestige in tiers else tiers[-1]
    description = f"**Prestige Tier:** {PRESTIGE_TIERS[tier]}\n"
    description += f"**Quadrant:** {badge['quadrant']}\n"
    description += f"**Time Period:** {badge['time_period']}\n"
    if affiliations:
      description += f"**Affiliations:** {', '.join(affiliations)}\n"
    if types:
      description += f"**Types:** {', '.join(types)}\n"
    description += f"**Franchise:** {badge['franchise']}\n"
    description += f"**Reference:** {badge['reference']}\n"
    description += "**Total Collected on The USS Hood:**\n"
    if prestige_count_lines:
      description += "\n".join(prestige_count_lines) + "\n"
    else:
      description += "* **None Collected Yet!**\n"
    description += "**URL:** "
    description += f"{badge['badge_url']}"

    embed = discord.Embed(
      title=f"{badge['badge_name']}",
      description=description,
      color=discord.Color.random()  # jp00p made me do it
    )
    discord_image = await self.preview_art(user.id, badge, tier)
    embed.set_image(url=f"attachment://{discord_image.filename}")

    if not public:
      user_discord_id = user.id
      badge_info_id = badge['id']

      # Fetch all active instances the user owns
      user_instances = await db_get_user_badge_instances(user_discord_id, prestige=None)

      # Filter to this badge's instances
      matching_instances = [
        i for i in user_instances
        if i['badge_info_id'] == badge_info_id and i['active']
      ]

      # Track per-tier ownership and lock status
      owned_tiers = {i['prestige_level'] for i in matching_instances}
      locked_tiers = {i['prestige_level'] for i in matching_instances if i['locked']}

      # Get wishlist
      wishlist_badges = await db_get_simple_wishlist_badges(user_discord_id)
      wishlisted = badge_info_id in {w['badge_info_id'] for w in wishlist_badges}

      # Build footer showing per-tier status
      status_lines = []
      for tier in tiers:
        if tier in owned_tiers:
          if tier in locked_tiers:
            symbol = "🔒"
            note = "Locked"
          else:
            symbol = "🔓"
            note = "Unlocked"
        else:
          if wishlisted:
            symbol = "📜"
            note = "Wishlisted"
          else:
            symbol = "❌"
            note = "Not Owned"
        status_lines.append(f"{PRESTIGE_TIERS[tier]}: {symbol} {note}")

      embed.set_footer(text=f"Badge Status for {user.display_name}\n" + "\n".join(status_lines))

    return embed, [discord_image]

  # #   _________ __          __  .__          __  .__
  # #  /   _____//  |______ _/  |_|__| _______/  |_|__| ____   ______
  # #  \_____  \\   __\__  \\   __\  |/  ___/\   __\  |/ ___\ /  ___/
  # #  /        \|  |  / __ \|  | |  |\___ \  |  | |  \  \___ \___ \
  # # /_______  /|__| (____  /__| |__/____  > |__| |__|\___  >____  >
  # #         \/           \/             \/               \/     \/
  # @badge_group.command(
  #   name="statistics",
  #   description="See the server-wide badge statistics"
  # )
  # async def badge_statistics(ctx:discord.ApplicationContext):
  #   """
  #   slash command to get common badge stats
  #   """
  #   emoji_numbers = ["0️⃣", "1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣"]
  #   results = {}
  #   results = await run_badge_stats_queries()
  #   total_badges = "".join(emoji_numbers[int(n)] for n in list(str(results['total_badges'][0]['count'])))
  #   badges_today = "".join(emoji_numbers[int(n)] for n in list(str(results['badges_today'][0]['count'])))
  #   top_collectors = [res for res in results["top_collectors"]]
  #   top_collected = [res for res in results["most_collected"]]
  #   top_wishlisted = [res for res in results["most_wishlisted"]]
  #   top_locked = [res for res in results["most_locked"]]
  #   embed = discord.Embed(color=discord.Color.random(), description="", title="")
  #   embed.add_field(name=f"{get_emoji('combadge')} Total badges collected\non the USS Hood", value=f"{total_badges}\n⠀", inline=True)
  #   embed.add_field(name="⠀", value="⠀", inline=True)
  #   embed.add_field(name=f"{get_emoji('combadge')} Badges collected in\nthe last 24 hours", value=f"{badges_today}\n⠀", inline=True)
  #   embed.add_field(name=f"{get_emoji('combadge')} Top 5 most collected", value=str("\n".join(f"{t['badge_name']} ({t['count']})" for t in top_collected)), inline=True)
  #   embed.add_field(name="⠀", value="⠀", inline=True)
  #   embed.add_field(name=f"{get_emoji('combadge')} Top 5 badge collectors", value=str("\n".join(f"{t['name']} ({t['count']})" for t in top_collectors)), inline=True)
  #   embed.add_field(name=f"{get_emoji('combadge')} Top 5 most wishlisted", value=str("\n".join(f"{t['badge_name']} ({t['count']})" for t in top_wishlisted)), inline=True)
  #   embed.add_field(name="⠀", value="⠀", inline=True)
  #   embed.add_field(name=f"{get_emoji('combadge')} Top 5 most locked", value=str("\n".join(f"{t['badge_name']} ({t['count']})" for t in top_locked)), inline=True)
  #   await ctx.respond(embed=embed, ephemeral=False)

# ________                      .__
# \_____  \  __ __   ___________|__| ____   ______
#  /  / \  \|  |  \_/ __ \_  __ \  |/ __ \ /  ___/
# /   \_/.  \  |  /\  ___/|  | \/  \  ___/ \___ \
# \_____\ \_/____/  \___  >__|  |__|\___  >____  >
#        \__>           \/              \/     \/
# async def run_badge_stats_queries():
#   queries = {
#     "total_badges" : "SELECT COUNT(id) as count FROM badges;",
#     "badges_today" : "SELECT COUNT(id) as count FROM badges WHERE time_created > NOW() - INTERVAL 1 DAY;",
#     "top_collectors" : "SELECT name, COUNT(badges.id) as count FROM users JOIN badges ON users.discord_id = badges.user_discord_id GROUP BY discord_id ORDER BY COUNT(badges.id) DESC LIMIT 5;",
#     "most_wishlisted" : "SELECT b_i.badge_name, COUNT(b_w.id) as count FROM badge_info AS b_i JOIN badge_wishlists AS b_w WHERE b_i.badge_filename = b_w.badge_filename GROUP BY b_w.badge_filename ORDER BY COUNT(b_w.badge_filename) DESC, b_i.badge_name ASC LIMIT 5;",
#     "most_locked" : "SELECT b_i.badge_name, COUNT(b.locked) as count FROM badge_info AS b_i JOIN badges AS b ON b_i.badge_filename = b.badge_filename WHERE b.locked = 1 GROUP BY b.badge_filename ORDER BY COUNT(b.locked) DESC, b_i.badge_name ASC LIMIT 5;",
#   }

#   results = {}
#   async with AgimusDB(dictionary=True) as query:
#     # Run most collected while filtering out special badges
#     special_badge_filenames = [b['badge_filename'] for b in await db_get_special_badge_info()]
#     format_strings = ','.join(['%s'] * len(special_badge_filenames))
#     sql = '''
#       SELECT b_i.badge_name, COUNT(b.id) AS count
#         FROM badges as b
#           LEFT JOIN badge_info AS b_i
#             ON b.badge_filename = b_i.badge_filename
#           WHERE b.badge_filename NOT IN (%s)
#           GROUP BY b.badge_filename
#           ORDER BY count
#           DESC LIMIT 5;
#     '''
#     await query.execute(sql % format_strings, tuple(special_badge_filenames))
#     results["most_collected"] = await query.fetchall()

#     # Run remaining queries
#     for name,sql in queries.items():
#       await query.execute(sql)
#       results[name] = await query.fetchall()

#   return results
