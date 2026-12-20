"""Resolve current guild display names for stored Discord IDs."""

from collections.abc import Iterable

import discord


async def display_names(guild: discord.Guild | None, user_ids: Iterable[int | str]) -> dict[int, str]:
  names = dict.fromkeys((int(value) for value in user_ids), "Unknown member")
  if guild is None:
    return names

  missing = []
  for user_id in names:
    member = guild.get_member(user_id)
    if member is None:
      missing.append(user_id)
    else:
      names[user_id] = member.display_name

  for start in range(0, len(missing), 100):
    batch = missing[start:start + 100]
    members = await guild.query_members(user_ids=batch, limit=len(batch), cache=True)
    for member in members:
      names[member.id] = member.display_name
  return names
