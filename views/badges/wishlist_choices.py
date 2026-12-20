import discord

from queries.badge_info import db_get_all_badge_info, db_get_special_badge_info
from queries.badge_instances import db_get_user_badge_instances
from queries.wishlists import db_get_simple_wishlist_badges
from utils.string_utils import strip_bullshit


#    _____          __                                     .__          __
#   /  _  \  __ ___/  |_  ____   ____  ____   _____ ______ |  |   _____/  |_  ____
#  /  /_\  \|  |  \   __\/  _ \_/ ___\/  _ \ /     \\____ \|  | _/ __ \   __\/ __ \
# /    |    \  |  /|  | (  <_> )  \__(  <_> )  Y Y  \  |_> >  |_\  ___/|  | \  ___/
# \____|__  /____/ |__|  \____/ \___  >____/|__|_|  /   __/|____/\___  >__|  \___  >
#         \/                        \/            \/|__|             \/          \/


async def add_choices(user_id, search):
  wishlist_badge_names = [b['badge_name'] for b in await db_get_simple_wishlist_badges(user_id)]
  special_badge_names = [b['badge_name'] for b in await db_get_special_badge_info()]
  excluded_names = set(special_badge_names + wishlist_badge_names)

  all_badges = await db_get_all_badge_info()
  filtered_badges = [b for b in all_badges if b['badge_name'] not in excluded_names]

  choices = [
    discord.OptionChoice(
      name=b['badge_name'],
      value=str(b['id'])
    )
    for b in filtered_badges if strip_bullshit(search.lower()) in strip_bullshit(b['badge_name'].lower())
  ]
  return choices


async def remove_choices(user_id, search):
  special_badge_names = [b['badge_name'] for b in await db_get_special_badge_info()]
  wishlisted_badges = await db_get_simple_wishlist_badges(user_id)

  filtered_badges = [b for b in wishlisted_badges if b['badge_name'] not in special_badge_names]

  choices = [
    discord.OptionChoice(
      name=b['badge_name'],
      value=str(b['badge_info_id'])
    )
    for b in filtered_badges if strip_bullshit(search.lower()) in strip_bullshit(b['badge_name'].lower())
  ]
  return choices


async def lock_choices(user_id, search):
  instances = await db_get_user_badge_instances(user_id, prestige=None)

  # Use badge_filename to dedupe multiple prestige instances
  seen_filenames = set()
  badge_ids = []
  for inst in instances:
    if inst['badge_filename'] not in seen_filenames:
      seen_filenames.add(inst['badge_filename'])
      badge_ids.append(inst['badge_info_id'])

  all_info = await db_get_all_badge_info()
  info_map = {b['id']: b for b in all_info}

  choices = [
    discord.OptionChoice(
      name=info_map[bid]['badge_name'],
      value=str(bid)
    )
    for bid in badge_ids
    if bid in info_map and strip_bullshit(search.lower()) in strip_bullshit(info_map[bid]['badge_name'].lower())
  ]
  return choices


async def unlock_choices(user_id, search):
  instances = await db_get_user_badge_instances(user_id, locked=True, prestige=None)

  seen_filenames = set()
  badge_ids = []
  for inst in instances:
    if inst['badge_filename'] not in seen_filenames:
      seen_filenames.add(inst['badge_filename'])
      badge_ids.append(inst['badge_info_id'])

  all_info = await db_get_all_badge_info()
  info_map = {b['id']: b for b in all_info}

  choices = [
    discord.OptionChoice(
      name=info_map[bid]['badge_name'],
      value=str(bid)
    )
    for bid in badge_ids
    if bid in info_map and strip_bullshit(search.lower()) in strip_bullshit(info_map[bid]['badge_name'].lower())
  ]
  return choices
