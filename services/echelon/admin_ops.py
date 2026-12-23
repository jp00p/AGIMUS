import discord

from queries import pattern_buffers
from queries.server_settings import db_set_bonus_xp, db_toggle_bonus_xp
from queries import admin_ops as queries
from queries.echelon_xp import xp_transaction


async def set_xp(owner, enabled):
  async with xp_transaction() as cursor:
    changed = await queries.set_xp(cursor, owner, enabled)
  state = "enabled" if enabled else "disabled"
  if not changed:
    return f"XP is already {state}."
  return f"XP {state}. Existing XP and level preserved."


async def set_level_up_mentions(owner, enabled):
  async with xp_transaction() as cursor:
    changed = await queries.set_mentions(cursor, owner, enabled)
  state = "enabled" if enabled else "disabled"
  return f"Level Up Mentions {state}." if changed else f"Level Up Mentions already {state}."


async def set_bonus_xp(respond, enabled, bonus):
  await db_toggle_bonus_xp(enabled)
  bonus_set = 2 if bonus is None else bonus
  await db_set_bonus_xp(bonus_set)

  embed = discord.Embed(
    title='Bonus XP Has Been Set/Reset',
    description='Custom Bonus Updated',
    color=discord.Color.blurple()
  )
  embed.add_field(name='Enabled', value=f"{'On' if enabled else 'Off'}")
  embed.add_field(name='Bonus Amount', value=f"{bonus_set}")

  await respond(embed=embed)


async def grant_crystal_buffer_patterns(respond, user, amount):
  user_discord_id = str(user.id)
  await pattern_buffers.credit(user_discord_id, amount)

  new_total = await pattern_buffers.balance(user_discord_id)

  embed = discord.Embed(
    title='Pattern Buffer(s) Granted',
    description=(
      f'Granted {amount} Pattern Buffer(s) to {user.mention}.\n\n'
      f'They now have **{new_total}** total.'
    ),
    color=discord.Color.blue()
  )
  await respond(embed=embed)
