"""Acknowledge navigation with a disabled copy of the current controls."""
from contextlib import asynccontextmanager
from functools import wraps

import discord


async def show_loading(view, interaction):
  """Update only the controls, preserving attachments and the existing busy guard."""
  enabled = [item for item in view.walk_children() if getattr(item, "disabled", True) is False]
  for item in enabled:
    item.disabled = True
  try:
    await interaction.response.edit_message(view=view, allowed_mentions=discord.AllowedMentions.none())
  finally:
    # Restore the local model only. Discord keeps the disabled layout until the next edit.
    for item in enabled:
      item.disabled = False


@asynccontextmanager
async def loading(view, interaction):
  complete = False
  ready = False
  try:
    await show_loading(view, interaction)
    ready = True
    yield
    complete = True
  finally:
    if not complete and not view.is_finished():
      # The acknowledgement can reach Discord before the client finishes processing it.
      editor = interaction.edit_original_response if ready or interaction.response.is_done() else getattr(view, "editor", None)
      if editor:
        await editor(view=view, allowed_mentions=discord.AllowedMentions.none())


def loading_page(callback):
  """Wrap navigation callbacks that replace the entire view."""
  @wraps(callback)
  async def navigate(view, interaction, *args, **kwargs):
    async with loading(view, interaction):
      return await callback(view, interaction, *args, **kwargs)
  return navigate
