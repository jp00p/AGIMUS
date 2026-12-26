from views.shared.notification_dms import send_notification
import discord

from common.channel_utils import get_channel_id, get_channel_ids_list
from common.config_utils import config
from common.discord_bot import bot
from common.logs import logger


async def handle_reply_restricted(message:discord.Message):
  blocked_channels = get_channel_ids_list(config["handlers"]["reply_restricted"]["blocked_channels"])
  if message.channel.id not in blocked_channels:
    return

  if message.reference or message.mentions:
    await message.delete()

    server_logs_channel = bot.get_channel(get_channel_id(config["server_logs_channel"]))
    await server_logs_channel.send(embed=discord.Embed(
      title=f"{message.author.display_name} Posted A Restricted Reply",
      description=f"{message.author.mention} posted a reply to someone in {message.channel.mention}.\n\n"
                  "It was automatically removed.",
      color=discord.Color.red()
    ))

    try:
      notify_embed = discord.Embed(
        title=f"Whoops, Replies Restricted!",
        description=f"Sorry, your message has been removed. We don't allow replies/feedback in {message.channel.mention}, it's just intended as space to simply post messages without feedback.\n\nPlease see the channel description! Thanks.",
        color=discord.Color.red()
      )
      notify_embed.set_footer(text="This is an automated message, if you have questions please ask a moderator!")
      await send_notification(message.author, "replies", embed=notify_embed)
    except discord.Forbidden as e:
      logger.info(f"Unable to send Replies Restricted message to {message.author.display_name}, they have their DMs closed.")
      pass
