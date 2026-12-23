"""Resolve automatic guild announcements independently of the invoking channel."""
from common.channel_utils import get_channel_id


def announcement_channel(interaction, name):
  guild = interaction.guild
  channel_id = get_channel_id(name)
  if not guild or not channel_id:
    return None
  channel = guild.get_channel(channel_id)
  if not channel or not hasattr(channel, "send"):
    return None
  member = channel.permissions_for(interaction.user)
  bot = channel.permissions_for(guild.me)
  if (member.view_channel and member.read_message_history and member.send_messages
      and bot.view_channel and bot.send_messages and bot.embed_links and bot.attach_files):
    return channel
  return None
