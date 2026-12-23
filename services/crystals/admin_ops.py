import discord

from queries.crystal_instances import db_get_crystal_rank_by_rarity_rank, db_select_random_crystal_type_by_rarity_rank
from queries.orchids import db_grant_tuvix_orchids
from rendering.crystals.crystal_effects import delete_crystal_effects_cache
from services.crystals.instances import create_new_crystal_instance


async def grant_random_crystals(respond, user, rarity_rank, amount):
  user_discord_id = str(user.id)

  counts_by_type: dict[str, int] = {}
  created_ids: list[int] = []

  for _ in range(amount):
    crystal_type = await db_select_random_crystal_type_by_rarity_rank(rarity_rank)
    if not crystal_type:
      embed = discord.Embed(
        title='No Crystal Types Found',
        description=f"No Crystal types exist for rarity rank `{rarity_rank}`.",
        color=discord.Color.red()
      )
      return await respond(embed=embed)

    created = await create_new_crystal_instance(
      user_discord_id,
      crystal_type['id'],
      event_type='admin'
    )

    created_ids.append(created['crystal_instance_id'])
    key = created.get('crystal_name') or f"Type {crystal_type['id']}"
    counts_by_type[key] = counts_by_type.get(key, 0) + 1

  rarity = await db_get_crystal_rank_by_rarity_rank(rarity_rank)
  rarity_name = rarity['name'] if rarity else f"Rank {rarity_rank}"
  rarity_emoji = rarity.get('emoji') if rarity else None

  embed = discord.Embed(
    title='Crystals Granted',
    description=f'Granted **{amount}** {rarity_name} Crystal(s) to {user.mention}.',
    color=discord.Color.green()
  )

  if rarity_emoji:
    embed.add_field(name='Rarity', value=f"{rarity_emoji} {rarity_name}", inline=True)
  else:
    embed.add_field(name='Rarity', value=rarity_name, inline=True)

  embed.add_field(name='Created', value=str(len(created_ids)), inline=True)

  top = sorted(counts_by_type.items(), key=lambda kv: (-kv[1], kv[0].lower()))
  lines = []
  for name, cnt in top[:15]:
    lines.append(f"{cnt}x {name}")
  if len(top) > 15:
    lines.append(f"...and {len(top) - 15} more types")

  if lines:
    embed.add_field(name='Breakdown', value='\n'.join(lines), inline=False)

  await respond(embed=embed)


async def grant_tuvix_orchids(respond, interaction_id, user, amount):
  total, error = await db_grant_tuvix_orchids(str(user.id), amount, interaction_id)
  if error:
    await respond(error)
    return

  reward = "Tuvix Orchid" if amount == 1 else "Tuvix Orchids"
  username = discord.utils.escape_markdown(discord.utils.escape_mentions(user.name))
  embed = discord.Embed(
    title=f"{reward} Granted",
    description=f"Granted **{amount} {reward}** to **{username}**.\n\nNew balance: **{total}**",
    color=discord.Color.teal()
  )
  await respond(embed=embed, allowed_mentions=discord.AllowedMentions.none())


async def clear_crystal_images_cache(respond):
  delete_crystal_effects_cache()
  embed = discord.Embed(
    title='Crystal Image Caches Cleared',
    description='All cached Crystal effect images, and replicator animations, have been deleted.',
    color=discord.Color.orange()
  )
  await respond(embed=embed)
