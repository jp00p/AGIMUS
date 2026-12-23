from io import BytesIO

import discord

from handlers.echelon_xp import post_badge_grant_embed
from queries.badge_info import db_get_all_badge_info, db_get_badge_info_by_id
from queries.badge_instances import db_get_badge_instance_by_badge_info_id, db_get_badge_instance_by_id
from queries.echelon_xp import db_get_echelon_progress
from queries.tongo import db_remove_from_continuum
from services.badges.instances import create_new_badge_instance, transfer_badge_instance
from utils.exception_logger import log_manual_exception
from services.badges.prestige import PRESTIGE_TIERS
from utils.string_utils import strip_bullshit
from queries import admin_ops as queries


async def autocomplete_prestige_for_user(ctx: discord.AutocompleteContext):
  target_user_id = ctx.options.get('user')
  if not target_user_id:
    return [discord.OptionChoice(name='Standard', value=0)]

  progress = await db_get_echelon_progress(int(target_user_id))
  max_prestige = progress['current_prestige_tier'] if progress else 0
  return [discord.OptionChoice(name=PRESTIGE_TIERS[i], value=str(i)) for i in range(max_prestige + 1)]


async def autocomplete_all_badges(ctx: discord.AutocompleteContext):
  badge_records = await db_get_all_badge_info()
  choices = [
    discord.OptionChoice(
      name=b['badge_name'],
      value=str(b['id'])
    )
    for b in badge_records if strip_bullshit(ctx.value.lower()) in strip_bullshit(b['badge_name'].lower())
  ]
  return choices


async def grant_random_badges(respond, user, prestige, public, reason, number):
  prestige = int(prestige)
  grants, available = await queries.grant_random_badges(str(user.id), prestige, number)
  if not grants:
    embed = discord.Embed(
      title="Not Enough Eligible Badges",
      description=f"{user.mention} has **{available}** eligible badges at **{PRESTIGE_TIERS[prestige]}**. Requested **{number}**. No badges were granted.",
      color=discord.Color.red()
    )
    return await respond(embed=embed)

  lines = [f"{name} [{instance_id}]" for name, instance_id, _ in grants]
  noun = "Badge" if number == 1 else "Badges"
  summary = f"Granted **{number} {noun.lower()}** to {user.mention} at **{PRESTIGE_TIERS[prestige]}**."
  details = "\n".join(lines)
  embed = discord.Embed(title=f"Random {noun} Granted", description=summary, color=discord.Color.green())
  if len((summary + "\n\n" + details).encode("utf-16-le")) <= 8192:
    embed.description += "\n\n" + details
    await respond(embed=embed)
  else:
    receipt = discord.File(BytesIO(details.encode("utf-8")), filename="granted_badges.txt")
    await respond(embed=embed, file=receipt)

  if public:
    for _, instance_id, wanted in grants:
      badge = await db_get_badge_instance_by_id(instance_id)
      badge["was_on_wishlist"] = wanted
      await post_badge_grant_embed(user, badge, reason=reason)


async def grant_specific_badge(respond, user, prestige, badge, public, reason):
  prestige = int(prestige)
  badge_info = await db_get_badge_info_by_id(badge)

  if not badge_info:
    embed = discord.Embed(
      title='Badge Not Found',
      description='No badge found for that selection.',
      color=discord.Color.red()
    )
    return await respond(embed=embed)

  existing = await db_get_badge_instance_by_badge_info_id(user.id, badge_info['id'], prestige)
  if existing:
    embed = discord.Embed(
      title='Already Owned',
      description=f"{user.mention} already owns **{badge_info['badge_name']}** at **{PRESTIGE_TIERS[prestige]}**.",
      color=discord.Color.orange()
    )
    return await respond(embed=embed)

  new_badge = await create_new_badge_instance(user.id, badge_info['id'], prestige, event_type='admin')
  if public:
    await post_badge_grant_embed(user, new_badge, reason=reason)

  embed = discord.Embed(
    title='Badge Granted',
    description=f"Granted **{badge_info['badge_name']}** to {user.mention} at **{PRESTIGE_TIERS[prestige]}** [{new_badge['badge_instance_id']}].",
    color=discord.Color.green()
  )
  await respond(embed=embed)


async def admin_transfer_badge_instance(respond, badge_instance_id, to_user):
  instance = await db_get_badge_instance_by_id(badge_instance_id)
  if not instance:
    return await respond(embed=discord.Embed(
      title='Badge Not Found',
      description=f'Badge instance ID `{badge_instance_id}` does not exist.',
      color=discord.Color.red()
    ))

  existing = await db_get_badge_instance_by_badge_info_id(
    to_user.id,
    instance['badge_info_id'],
    instance['prestige_level']
  )
  if existing:
    return await respond(embed=discord.Embed(
      title='Transfer Blocked',
      description=f"{to_user.mention} already owns **{instance['badge_name']}** at the {PRESTIGE_TIERS[instance['prestige_level']]} Prestige Tier.",
      color=discord.Color.red()
    ))

  try:
    await transfer_badge_instance(badge_instance_id, to_user.id, event_type='admin')
    await db_remove_from_continuum(badge_instance_id)

    embed = discord.Embed(
      title='Badge Transferred',
      description=(
        f"Badge `{instance['badge_name']} {PRESTIGE_TIERS[instance['prestige_level']]}` (ID `{badge_instance_id}`) has been transferred to {to_user.mention}.\n"
        'Status set to `active`. Removed from Continuum if present.'
      ),
      color=discord.Color.green()
    )
    await respond(embed=embed)

  except Exception as e:
    await log_manual_exception(e, 'Error transfering badge via admin command')
    return await respond(embed=discord.Embed(
      title='Error',
      description='An unexpected error occurred while transferring the badge.',
      color=discord.Color.orange()
    ))


async def grant_founders_bucket(respond, guild, dry_run):
  if not guild:
    embed = discord.Embed(
      title='Guild Required',
      description='This command can only be run from a server.',
      color=discord.Color.red()
    )
    return await respond(embed=embed)

  founders_bucket_role_id = 1505225552599187476
  founders_bucket_filename = 'Founders_Bucket.png'
  founders_bucket_standard_prestige = 0

  role = guild.get_role(founders_bucket_role_id)
  if not role:
    embed = discord.Embed(
      title='Role Not Found',
      description=f"Could not find role ID `{founders_bucket_role_id}` in this server.",
      color=discord.Color.red()
    )
    return await respond(embed=embed)

  badge_info = await queries.founder_badge(founders_bucket_filename)

  if not badge_info:
    embed = discord.Embed(
      title='Badge Not Found',
      description=f"No badge_info row found for `{founders_bucket_filename}`.",
      color=discord.Color.red()
    )
    return await respond(embed=embed)

  members = []
  async for member in guild.fetch_members(limit=None):
    if member.bot:
      continue

    if member.get_role(founders_bucket_role_id):
      members.append(member)

  if not members:
    embed = discord.Embed(
      title='No Members Found',
      description=f"No non-bot members were found with {role.mention}.",
      color=discord.Color.orange()
    )
    return await respond(embed=embed)

  member_ids = [str(member.id) for member in members]
  member_lookup = {str(member.id): member for member in members}
  progress_rows = await queries.founder_progress(member_ids, badge_info['id'], founders_bucket_standard_prestige)

  skipped_rows = [
    row
    for row in progress_rows
    if row['standard_instance_id']
  ]

  target_rows = [
    row
    for row in progress_rows
    if not row['standard_instance_id']
  ]

  missing_progress_ids = set(member_ids) - {row['user_discord_id'] for row in progress_rows}

  grant_rows = []
  for row in target_rows:
    for prestige in range(row['current_prestige_tier'] + 1):
      grant_rows.append((row['user_discord_id'], prestige))

  if not dry_run and grant_rows:
    await queries.grant_founder_rows(grant_rows, badge_info['id'])

  total_badges = len(grant_rows)

  embed = discord.Embed(
    title="Founders' Bucket Grant Preview" if dry_run else "Founders' Bucket Granted",
    description=(
      f"Role: {role.mention}\n"
      f"Badge: **{badge_info['badge_name']}**\n"
      f"Standard ownership is used as the re-run skip check."
    ),
    color=discord.Color.orange() if dry_run else discord.Color.green()
  )

  embed.add_field(name='Role Members Found', value=str(len(members)), inline=True)
  embed.add_field(name='Users Skipped', value=str(len(skipped_rows)), inline=True)
  embed.add_field(name='Badges To Grant' if dry_run else 'Badges Granted', value=str(total_badges), inline=True)

  if missing_progress_ids:
    embed.add_field(
      name='Skipped - No Echelon Progress',
      value=str(len(missing_progress_ids)),
      inline=True
    )

  if target_rows:
    lines = []
    for row in target_rows[:15]:
      member = member_lookup[row['user_discord_id']]
      prestige_names = ', '.join(
        PRESTIGE_TIERS[i]
        for i in range(row['current_prestige_tier'] + 1)
      )
      lines.append(f"{member.mention}: {prestige_names}")

    if len(target_rows) > 15:
      lines.append(f"...and {len(target_rows) - 15} more users")

    embed.add_field(
      name='Would Receive' if dry_run else 'Received',
      value='\n'.join(lines),
      inline=False
    )

  if skipped_rows:
    lines = []
    for row in skipped_rows[:25]:
      member = member_lookup[row['user_discord_id']]
      lines.append(member.mention)

    if len(skipped_rows) > 25:
      lines.append(f"...and {len(skipped_rows) - 25} more")

    embed.add_field(
      name='Skipped - Already Owns Standard',
      value='\n'.join(lines),
      inline=False
    )

  if dry_run:
    embed.set_footer(text='Run again with dry_run: False to grant the badge.')

  await respond(embed=embed)
