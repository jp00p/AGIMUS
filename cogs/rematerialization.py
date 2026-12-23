"""Complete exchanges initiated in the private Crystals Hub."""
import discord
from discord.ext import commands

from common.logs import logger
from queries import rematerialization
from rendering.rematerialization import get_rematerialization_animation
from views.crystals import rematerialization_results as results
from views.crystals.components import rarity_label


class Rematerialization(commands.Cog):
  def __init__(self, bot):
    self.bot = bot

  async def exchange(self, interaction, channel, session, *, buffers=False):
    await interaction.edit_original_response(view=results.progress(), attachments=[])
    reward, canceled = await rematerialization.complete(str(interaction.user.id), session, buffers=buffers)
    if canceled:
      self.bot.dispatch("crystal_trades_unavailable", canceled)

    if buffers:
      label = rematerialization.buffer_label(reward)
      receipt = f"You received **{label}**."
      view, files = results.buffer_announcement(interaction.user, session["items"], label), []
    else:
      crystal = reward
      # The exchange has committed. A failed animation must not hide the reward.
      try:
        animation = await get_rematerialization_animation(
          session_id=session["id"], items=session["items"], created_crystal=crystal
        )
      except Exception:
        logger.exception("Could not render the Rematerializer animation")
        animation = None

      receipt = f"You received **{crystal['emoji']} {crystal['crystal_name']} · {rarity_label(crystal['rarity_name'])}**."
      view, files = results.announcement(interaction.user, session["items"], crystal, animation)
    try:
      message = await channel.send(view=view, files=files, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
      logger.exception("Could not publish the Rematerializer result")
      return f"{receipt}\n\nAGIMUS couldn't post the announcement. Your exchange is complete."
    finally:
      for file in files:
        file.close()
    return f"{receipt}\n\n[View the rematerialization results]({message.jump_url})"
