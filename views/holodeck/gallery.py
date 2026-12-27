"""Public galleries contain only the selected collection and its public display data."""
from collections import OrderedDict
from dataclasses import dataclass

import discord

from views.shared.loading import check_navigation, loading

from rendering.holodeck import cards as art
from services.holodeck.catalog import CARDS
from views.shared.components import BadgeContainer
from . import public as pub


GRID_SIZE = 20
GALLERY_SIZE = 10
# Retain only lightweight snapshots for posts that span multiple galleries.
ACTIVE = OrderedDict()


class GridPicker(discord.ui.Select):
  def __init__(self, options, *, characters=False):
    self.characters = characters
    title = "Character Details" if characters else "Holo Details"
    super().__init__(placeholder=f"{title} • Choose a grid", options=options,
                     custom_id="agimus:holodeck:character_grid" if characters else "agimus:holodeck:grid_picker")

  async def callback(self, interaction):
    value = interaction.data["values"][0]
    keys = [pub.INDEX.get(int(value[i:i+5], 16)) for i in range(0, len(value), 5)]
    keys = [k for k in keys if k]
    # Older character galleries shared the variant picker ID and identified their counts in the legend.
    characters = self.characters or any(
      isinstance(item, discord.TextDisplay) and "🔵 counts indicate distinct variants owned." in item.content
      for container in interaction.message.components if isinstance(container, discord.Container)
      for item in container.walk_components()
    )
    if len(keys) == 1:
      await interaction.response.defer(ephemeral=True, invisible=False)
      await pub.inspect_holo(interaction, keys[0], characters=characters)
      return
    panel = BadgeContainer(color=pub.GOLD)
    pub.heading(panel, "Character Details" if characters else "Holo Details")
    if not keys:
      panel.add_text("This grid is no longer in the catalog.")
    pub.details_controls(panel, keys, pub.OpenHolodeck(), characters=characters)
    await interaction.response.send_message(view=pub.public(panel), ephemeral=True)


class Turn(discord.ui.Button):
  def __init__(self, step, disabled=False):
    self.step = step
    super().__init__(label="Previous" if step < 0 else "Next", disabled=disabled,
                     custom_id=f"agimus:holodeck:gallery:{step}", style=discord.ButtonStyle.secondary)

  async def callback(self, interaction):
    message = interaction.message
    gallery = ACTIVE.get(message.id)
    if gallery is None:
      await interaction.response.send_message("This gallery has expired. You can still inspect the Holos shown here.",
                                              ephemeral=True)
      return
    target = gallery.page + self.step
    if gallery.busy or not 0 <= target < gallery.total:
      await interaction.response.defer()
      return
    ACTIVE.move_to_end(message.id)
    gallery.busy = True
    try:
      panel = discord.ui.Container.from_component(message.components[0])
      current = discord.ui.DesignerView(panel, timeout=None, store=False)
      async with loading(current, interaction):
        payload = await gallery.render(target)
        check_navigation(current)
        await interaction.edit_original_response(attachments=[], **payload)
        gallery.page = target
    finally:
      gallery.busy = False


@dataclass
class Gallery:
  title: str
  owner: str
  grids: list
  levels: dict
  page: int = 0
  busy: bool = False
  summary: str = ""
  character_key: str | None = None

  @property
  def total(self):
    return (len(self.grids) + GALLERY_SIZE - 1) // GALLERY_SIZE

  async def send(self, channel):
    message = await channel.send(**await self.render(0))
    if self.total > 1:
      ACTIVE[message.id] = self
      if len(ACTIVE) > 64:
        ACTIVE.popitem(last=False)
    return message

  async def render(self, page):
    start = page * GALLERY_SIZE
    grids = self.grids[start:start + GALLERY_SIZE]
    panel = BadgeContainer(color=pub.GOLD)
    pub.heading(panel, self.title)
    panel.add_text(f"**Shared by {self.owner}**")
    panel.add_separator()
    files, media, options = [], [], []
    characters = grids[0][8] is not None
    legend = []
    for number, args in enumerate(grids, start + 1):
      keys, labels, _, _, missing, counts, primes, _, variants = args
      data = await art.enhanced(art.roster, args, self.levels, summary=self.summary)
      extension = "webp" if data.startswith(b"RIFF") else "png"
      filename = f"holos-{number}.{extension}"
      files.append(pub.file(data, filename))
      media.append(discord.MediaGalleryItem(url=f"attachment://{filename}",
                   description=f"Grid {number} • {', '.join(labels)}"[:1024]))
      # Twenty fixed-width catalog references fit a single select option value.
      value = "".join(f"{int(CARDS[k]['archetype_id']):05x}" for k in keys)
      options.append(discord.SelectOption(label=f"Grid {number}", value=value,
                     description=(labels[0] if len(labels) == 1 else f"{labels[0]} – {labels[-1]}")[:100]))
      if primes - missing:
        legend.append("⭐ marks the owner's Prime.")
      if variants is not None and any(variants.values()):
        legend.append("🔵 counts indicate distinct variants owned.")
      elif any(counts.values()):
        legend.append("🟡 counts indicate copies owned.")
    panel.add_gallery(*media)
    if legend:
      panel.add_notices("-# Legend: " + " ".join(dict.fromkeys(legend)))
    controls = [pub.OpenHolodeck()]
    if self.character_key:
      details = pub.Inspect(self.character_key, characters=True)
      details.label = "Open Character Details"
      controls.insert(0, details)
    if len(grids) == 1:
      pub.details_controls(panel, grids[0][0], *controls, characters=characters)
    else:
      panel.add_row(GridPicker(options, characters=characters))
      panel.add_row(*controls)
    if self.total > 1:
      panel.add_row(Turn(-1, page == 0), Turn(1, page + 1 == self.total))
      panel.add_text(f"`Gallery {page+1} of {self.total} • Grids {start+1}–{start+len(grids)} of {len(self.grids)}`")
    return dict(view=pub.public(panel), files=files, allowed_mentions=discord.AllowedMentions.none())
