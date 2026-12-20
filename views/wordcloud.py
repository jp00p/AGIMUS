import discord

from views.shared.components import BadgeContainer


#  __      __                .___     .__                   ._______   ____.__
# /  \    /  \___________  __| _/____ |  |   ____  __ __  __| _/\   \ /   /|__| ______  _  __
# \   \/\/   /  _ \_  __ \/ __ |/ ___\|  |  /  _ \|  |  \/ __ |  \   Y   / |  |/ __ \ \/ \/ /
#  \        (  <_> )  | \/ /_/ \  \___|  |_(  <_> )  |  / /_/ |   \     /  |  \  ___/\     /
#   \__/\  / \____/|__|  \____ |\___  >____/\____/|____/\____ |    \___/   |__|\___  >\/\_/
#        \/                   \/    \/                       \/                    \/
class WordcloudView(discord.ui.DesignerView):
  def __init__(
    self,
    *,
    user: discord.User,
    num_messages: int,
    unique_words: int,
    top_words: list[str],
    image_attachment_name: str,
  ):
    super().__init__(timeout=60)

    container = BadgeContainer()

    container.add_text(f"## {user.mention}'s Wordcloud!")
    container.add_separator()

    container.add_gallery(
      discord.MediaGalleryItem(f"attachment://{image_attachment_name}")
    )

    container.add_separator()

    if top_words:
      top_words_display = " - ".join([f"`{w.title()}`" for w in top_words])
    else:
      top_words_display = "N/A"

    footer_lines = [
      f"-# Top words: {top_words_display}",
      f"-# Unique words: {unique_words}",
      f"-# Based on the last {num_messages} messages.",
    ]
    container.add_text("\n".join(footer_lines))

    self.add_item(container)
