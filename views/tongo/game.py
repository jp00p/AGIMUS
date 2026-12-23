import asyncio
import random
from dataclasses import dataclass, field, replace
from functools import partial
from io import BytesIO

from views.shared.components import BadgeContainer
from views.crystals.components import OpenCrystalHub
import discord

from services.badges.prestige import PRESTIGE_TIERS


QUARK_THUMBNAIL = "https://i.imgur.com/GTN4gQG.jpg"
ZEK_THUMBNAIL = "https://i.imgur.com/scVHPNm.png"
ZEK_QUOTES = (
  # Rules of Acquisition
  "All you have to do is earn it.",
  "Well, suit yourself. More for me.",
  # The Nagus
  "Never allow family to stand in the way of opportunity.",
)
QUARK_TABLE_QUOTES = (
  # Rules of Acquisition
  "The risk is to you, Lieutenant.",
  "Confront? Evade? Acquire? Retreat?",
  "Free advice is seldom cheap.",
  # Change of Heart
  "Tongo is more than just number crunching.",
  "You realise we're not playing for drinks.",
  "This is a high stakes game.",
)

TONGO_SPEAKERS = {
  QUARK_THUMBNAIL: ("Quark", QUARK_TABLE_QUOTES),
  ZEK_THUMBNAIL: ("Grand Nagus Zek", ZEK_QUOTES),
}


class SpendDividends(discord.ui.Button):
  def __init__(self):
    super().__init__(label="Spend Dividends", style=discord.ButtonStyle.secondary, custom_id="agimus:tongo:dividends")

  async def callback(self, interaction):
    await interaction.client.get_cog("Tongo").open_dividends(interaction)


class PlayTongo(discord.ui.Button):
  def __init__(self):
    super().__init__(label="Play Tongo", style=discord.ButtonStyle.primary, custom_id="agimus:tongo:play")

  async def callback(self, interaction):
    await interaction.client.get_cog("Tongo").open_wager_picker(interaction)


@dataclass
class TongoCard:
  title: str = ""
  description: str = ""
  color: discord.Color = field(default_factory=discord.Color.dark_purple)
  image: str = ""
  footer: str = ""
  icon: str = ""
  sections: list[tuple[str, str]] = field(default_factory=list)

  header_quote: str = ""
  badge_preview: bool = False

  def container(self):
    container = BadgeContainer(color=self.color)
    if self.title:
      heading = f"## {self.title.strip()}"
      if self.icon:
        header = [discord.ui.TextDisplay(heading)]
        if self.icon in TONGO_SPEAKERS:
          speaker, quotes = TONGO_SPEAKERS[self.icon]
          if not self.header_quote:
            self.header_quote = random.choice(quotes)
          header.append(discord.ui.TextDisplay(f"> *“{self.header_quote}”* - {speaker}"))
        container.add_section(*header, accessory=discord.ui.Thumbnail(self.icon))
      else:
        container.add_text(heading)
      if self.description or self.sections or self.image or self.footer:
        container.add_separator()
    if self.description:
      container.add_text(self.description.strip())
    if self.sections:
      if self.description:
        container.add_separator()
      blocks = []
      for name, value in self.sections:
        if blocks and name.endswith("The Great Material Continuum"):
          container.add_text("\n".join(blocks))
          container.add_separator()
          blocks.clear()
        blocks.append(f"### {name.strip()}\n{value.strip()}".rstrip())
      container.add_text("\n".join(blocks))
    if self.image:
      gallery = container.add_badge_preview if self.badge_preview else container.add_gallery
      gallery(discord.MediaGalleryItem(url=self.image))
    if self.footer:
      if not self.badge_preview and (self.description or self.sections or self.image) and self.footer.startswith(("Ferengi Rule of Acquisition", "Rule of Acquisition")):
        container.add_separator()
      container.add_text(f"-# {self.footer}")
    return container

  def section_pages(self):
    """Split long reports between entries and repeat the section heading on overflow."""
    if len(self.container().copy_text().encode("utf-16-le")) <= 8000:
      return [self]
    pages = []
    current = replace(self, sections=[])
    # Reserve space for section formatting and repeated page headers.
    budget = 3900 - len(current.container().copy_text().encode("utf-16-le")) // 2
    used = 0
    for name, value in self.sections:
      heading_size = len(name.encode("utf-16-le")) // 2 + 8
      lines = []
      for line in value.splitlines():
        size = len(line.encode("utf-16-le")) // 2 + 1
        if used + size + (0 if lines else heading_size) > budget:
          if lines:
            current.sections.append((name, "\n".join(lines)))
          pages.append(current)
          current = replace(self, sections=[])
          used = 0
          lines = []
        if not lines:
          used += heading_size
        lines.append(line)
        used += size
      if lines:
        current.sections.append((name, "\n".join(lines)))
    return [*pages, current]

  def view(self, *, play=False, crystal_hub=False, buffer_hubs=False):
    container = self.container()
    if buffer_hubs:
      from views.holodeck.public import OpenHolodeck

      crystals = OpenCrystalHub()
      holodeck = OpenHolodeck()
      crystals.style = holodeck.style = discord.ButtonStyle.secondary
      container.add_row(crystals, holodeck)
    if play or crystal_hub:
      actions = [SpendDividends(), PlayTongo()] if play else []
      if crystal_hub:
        actions.append(OpenCrystalHub())
      container.add_row(*actions)
    # A single persistent handler serves Play buttons on all static messages.
    return discord.ui.DesignerView(container, store=False)


class WagerPicker(discord.ui.DesignerView):
  def __init__(self, cog, actor_id, tiers, game_id):
    self.cog = cog
    self.actor_id = actor_id
    self.game_id = game_id
    self.tiers = tiers
    table = "Join The Open Table" if game_id is not None else "Start A Game Or Join The Next Open Table"
    card = TongoCard(
      title=table,
      description="Choosing a Prestige tier immediately wagers **3 random eligible badges** from that tier and earns **1 Tongo Dividend**."
    ).container()
    card.add_separator()
    self.select = discord.ui.Select(
      placeholder="Choose a Prestige tier to wager",
      options=[discord.SelectOption(label=PRESTIGE_TIERS[tier], value=str(tier),
                                    description=f"{count} eligible badges") for tier, count in tiers.items()]
    )
    self.select.callback = self.submit
    card.add_row(self.select)
    super().__init__(card, timeout=120)

  async def submit(self, interaction):
    if interaction.user.id != self.actor_id or self.is_finished():
      await interaction.response.send_message(view=TongoCard(title="Open A Fresh Play Tongo Menu.").view(), ephemeral=True)
      return
    tier = int(interaction.data["values"][0])
    if tier not in self.tiers:
      await interaction.response.send_message(view=TongoCard(title="Choose A Tier From This Menu.").view(), ephemeral=True)
      return
    self.stop()
    await interaction.response.defer()
    await self.cog.submit_wager(interaction, tier, game_id=self.game_id)

  async def on_timeout(self):
    if self.message:
      await self.message.edit(view=TongoCard(title="Wager Menu Expired", description="Use **Play Tongo** to see your current tiers.").view())


class TongoPaginator(discord.ui.DesignerView):
  def __init__(self, cards, images=(), *, author_id=None, public=True):
    super().__init__(timeout=300 if public else 180)
    self.cards = [page for card in cards for page in card.section_pages()] if not public else list(cards)
    self.image_data = {}
    for image in images:
      url = f"attachment://{image.filename}"
      self.image_data[url] = (image.filename, image.fp.read())
      image.close()
      self.cards.append(TongoCard(title="The Great Material Continuum", image=url, color=discord.Color.dark_gold(), badge_preview=True))
    self.public = public
    self.previous = discord.ui.Button(label="Previous")
    self.previous.callback = partial(self.turn, -1)
    self.following = discord.ui.Button(label="Next")
    self.following.callback = partial(self.turn, 1)
    self.author_id = author_id
    self.page = 0
    self.lock = asyncio.Lock()
    self.render()

  def render(self):
    self.clear_items()
    container = self.cards[self.page].container()
    if len(self.cards) > 1:
      self.previous.disabled = self.public and self.page == 0
      self.following.disabled = self.public and self.page == len(self.cards) - 1
      container.add_separator()
      container.add_row(self.previous, self.following)
      container.add_page_count(self.page, len(self.cards))
    if self.public:
      container.add_row(SpendDividends(), PlayTongo())
    self.add_item(container)

  async def turn(self, step, interaction):
    if self.author_id is not None and interaction.user.id != self.author_id:
      await interaction.response.send_message(view=TongoCard(
        title="Continuum Pages", description="Use `/tongo index` to browse your own copy."
      ).view(), ephemeral=True)
      return
    await interaction.response.defer()
    async with self.lock:
      if self.is_finished():
        return
      if self.public:
        self.page = max(0, min(self.page + step, len(self.cards) - 1))
      else:
        self.page = (self.page + step) % len(self.cards)
      self.render()
      data = self.image_data.get(self.cards[self.page].image)
      files = [discord.File(BytesIO(data[1]), filename=data[0])] if data else []
      await interaction.edit_original_response(view=self, attachments=[], files=files, allowed_mentions=discord.AllowedMentions.none())

  async def on_timeout(self):
    # Restore the first page and retain persistent public controls.
    async with self.lock:
      if self.message:
        card = self.cards[0 if self.public else self.page]
        await self.message.edit(view=card.view(play=self.public), attachments=[], allowed_mentions=discord.AllowedMentions.none())


def persistent_controls():
  return discord.ui.DesignerView(discord.ui.ActionRow(SpendDividends(), PlayTongo()), timeout=None)
