"""Public galleries contain only the selected collection and its public display data."""
from collections import OrderedDict
from dataclasses import dataclass

import discord

from common.logs import logger

from views.shared.loading import check_navigation, loading

from rendering.holodeck import cards as art
from services.holodeck.catalog import CARDS, FAMILIES, family
from views.shared.components import BadgeContainer
from services.holodeck.search import character_label
from . import public as pub


GRID_SIZE = 20
GALLERY_SIZE = 10
# Retain only lightweight snapshots for posts that span multiple galleries.
ACTIVE = OrderedDict()


def variant_menu(keys):
  menu = pub.InspectMany(keys)
  menu.placeholder = "Manage Variant • Select a Variant"
  return menu


def grid_label(number, labels):
  prefix = f"Grid {number} • "
  if len(labels) == 1:
    return (prefix + labels[0])[:100]
  first, last = labels[0], labels[-1]
  space = 100 - len(prefix) - 3
  left = min(len(first), max(space // 2, space - len(last)))

  def fit(text, size):
    return text if len(text) <= size else text[:size-1].rstrip() + "…"

  return f"{prefix}{fit(first, left)} - {fit(last, space-left)}"


async def gallery_notice(send, title, text, *, error=False):
  color = discord.Color.red() if error else discord.Color.orange()
  await send(embed=discord.Embed(title=title, description=text, color=color), ephemeral=True)


def shared_image(source, index):
  """Gallery order matches the select options, even when attachment names change."""
  for component in getattr(source, "components", ()):
    children = component.components if isinstance(component, discord.Container) else (component,)
    for gallery in children:
      if not isinstance(gallery, discord.MediaGallery) or index >= len(gallery.items):
        continue
      item = gallery.items[index]
      for url in (item.url, item.media.proxy_url):
        if url and url.startswith("https://"):
          return discord.MediaGalleryItem(url, description=item.description)
      if item.media.attachment_id:
        for attachment in source.attachments:
          if str(attachment.id) == str(item.media.attachment_id):
            return discord.MediaGalleryItem(attachment.url, description=item.description)
  for attachment in source.attachments:
    if attachment.filename.rsplit(".", 1)[0] == f"holos-{index+1}":
      return discord.MediaGalleryItem(attachment.url, description=attachment.description)


def wishlist_menus(panel, keys, characters):
  if characters:
    panel.add_row(pub.InspectMany(keys, characters=True))
    portraits = pub.InspectMany(keys)
    portraits.placeholder = "Holo Details • Select a Displayed Holo"
    panel.add_row(portraits)
  else:
    panel.add_row(variant_menu(keys))


class VariantGrids(discord.ui.Select):
  """Reconstruct a shared grid snapshot from the public post after restarts."""
  def __init__(self, options, source=None, selected=None, *, availability=False, wishlist=False, characters=False):
    self.wishlist = wishlist
    self.characters = characters
    self.availability = availability
    self.picker_id = "agimus:holodeck:availability_grids" if availability else "agimus:holodeck:variant_grids"
    if wishlist:
      self.picker_id = "agimus:holodeck:wish_characters" if characters else "agimus:holodeck:wish_variants"
    self.source = source
    choices = [discord.SelectOption(label=o.label, value=o.value, description=o.description,
                                    default=o.value == selected) for o in options]
    super().__init__(placeholder="Select a Grid", options=choices,
                     custom_id=self.picker_id if source is None else None)

  async def callback(self, interaction):
    initial = self.source is None
    source = interaction.message if initial else self.source
    picker = source.get_component(self.picker_id)
    value = interaction.data["values"][0]
    send = interaction.response.send_message
    index = next((i for i, opt in enumerate(picker.options) if opt.value == value), None) if picker else None
    if index is None:
      await gallery_notice(send, "Grid Selection Changed", "Select a Grid from the latest public post.")
      return
    number = index + 1
    keys = [pub.INDEX.get(int(value[i:i+5], 16)) for i in range(0, len(value), 5)]
    keys = [key for key in keys if key]
    if not keys:
      await gallery_notice(send, "Variants Unavailable", "These Variants are no longer in the catalog.")
      return
    image = shared_image(source, index)
    if image is None and initial:
      # Interaction payloads can omit media that is present on the channel message.
      await interaction.response.defer(ephemeral=True, invisible=False)
      send = interaction.followup.send
      try:
        source = await source.channel.fetch_message(source.id)
      except discord.HTTPException as exc:
        logger.warning("Could not reload shared grid message=%s status=%s", source.id, exc.status)
        await gallery_notice(send, "Couldn’t Load Grid", "Check that the original post is still accessible and try again.", error=True)
        return
      refreshed = source.get_component(self.picker_id)
      if refreshed and [o.value for o in refreshed.options] == [o.value for o in picker.options]:
        image = shared_image(source, index)
    if image is None:
      logger.warning("Missing shared grid message=%s grid=%s attachments=%s", source.id, number, len(source.attachments))
      await gallery_notice(send, "Grid Unavailable", "The image couldn’t be loaded. Ask the owner to share the gallery again.", error=True)
      return
    owner = discord.utils.escape_markdown(picker.options[0].description or "Owner")
    panel = BadgeContainer(color=pub.GOLD)
    mixed = self.wishlist and len({family(k) for k in keys}) > 1
    if self.wishlist:
      scope = "Characters" if self.characters else "Variants" if mixed else character_label(keys[0])
      panel.add_text(f"# Wishlist • {scope}")
    elif self.availability:
      panel.add_text("# Roster • Variants")
    else:
      panel.add_text(f"# Character • {character_label(keys[0])} • Variants")
    subject = "Wishlist" if self.wishlist else "Variants"
    panel.add_text(f"**{owner}’s {subject}**")
    panel.add_separator()
    if self.availability:
      panel.add_text("-# Legend: 🔓 Any Copy • 🔑 Duplicates Only • 🔒 Locked • 🟡 Copies owned")
    elif self.wishlist:
      panel.add_text("-# Legend: ✨ Wishlisted Characters • 🟣 Wishlisted Variants • ⚪ Missing Variants" if self.characters else
                     "-# Legend: ✨ marks Wishlisted Variants.")
    panel.add_gallery(image)
    if self.availability or self.wishlist:
      panel.add_text(f"-# {picker.options[index].label}")
    else:
      panel.add_text(f"-# Grid {number} of {len(picker.options)}")
    if self.wishlist:
      wishlist_menus(panel, keys, self.characters)
    else:
      panel.add_row(variant_menu(keys))
    panel.add_row(VariantGrids(picker.options, source, value, availability=self.availability,
                              wishlist=self.wishlist, characters=self.characters))
    if self.availability or self.characters or mixed:
      panel.add_row(pub.OpenHolodeck())
    else:
      panel.add_row(pub.Inspect(keys[0], characters=True), pub.OpenHolodeck())
    view = discord.ui.DesignerView(panel, timeout=300)
    if initial:
      await send(view=view, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())
    else:
      await interaction.response.edit_message(view=view, allowed_mentions=discord.AllowedMentions.none())


class GridPicker(discord.ui.Select):
  def __init__(self, options, *, characters=False):
    self.characters = characters
    title = "Character Details" if characters else "Holo Details"
    super().__init__(placeholder=f"{title} • Select a Grid", options=options,
                     custom_id="agimus:holodeck:character_grid" if characters else "agimus:holodeck:grid_picker")

  async def callback(self, interaction):
    value = interaction.data["values"][0]
    keys = [pub.INDEX.get(int(value[i:i+5], 16)) for i in range(0, len(value), 5)]
    keys = [k for k in keys if k]
    # Older character galleries shared the variant picker ID and identified their counts in the legend.
    characters = self.characters or any(
      isinstance(item, discord.TextDisplay) and "🔵 counts indicate distinct Variants owned." in item.content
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
      await gallery_notice(interaction.response.send_message, "Grid Unavailable", "This grid is no longer in the catalog.")
      return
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
      await gallery_notice(interaction.response.send_message, "Gallery Expired",
                           "You can still inspect the Holos shown here.")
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


MISSING_LEGEND = "⚪ counts indicate missing Variants."


def missing_counts(roster, keys):
  """Count gaps in partially owned sets across the entire catalog."""
  result = {}
  for key in keys:
    members = FAMILIES[family(key)]
    count = sum(not roster.count(k) for k in members)
    if 0 < count < len(members):
      result[key] = count
  return result


@dataclass
class Gallery:
  title: str
  owner: str
  grids: list
  levels: dict
  page: int = 0
  busy: bool = False
  summary: str | art.GridStrip = ""
  character_key: str | None = None
  owner_name: str = ""
  availability: dict | None = None
  wishlist: bool = False
  missing_variants: dict | None = None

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
      if self.availability is not None:
        flags = {k: [self.availability[k]] for k in keys if k in self.availability}
        args = (*args, flags)
      if characters:
        color = "#c7a4ff" if self.wishlist else art.GOLD
        if self.availability is None:
          args = (*args, None)
        args = (*args, color, (), None, self.missing_variants)
        if self.missing_variants and any(k in self.missing_variants for k in keys):
          legend.append(MISSING_LEGEND)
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
      if self.character_key or self.availability is not None or self.wishlist:
        options[-1].label = grid_label(number, labels)
        options[-1].description = self.owner_name or self.owner
      if self.wishlist:
        legend.append("✨ marks Wishlisted Characters." if characters else "✨ marks Wishlisted Variants.")
        if characters:
          legend.append("🟣 counts indicate the number of Wishlisted Variants.")
        continue
      if primes - missing:
        legend.append("⭐ marks the owner's Prime.")
      if variants is not None and any(variants.values()):
        legend.append("🟡 counts indicate distinct Variants owned.")
      elif any(counts.values()):
        legend.append("🟡 counts indicate copies owned.")
    if self.availability is not None:
      legend.append("🔓 Any Copy • 🔑 Duplicates Only • 🔒 Locked")
      legend.append("Snapshot only. Requests depend on current availability.")
      if any(k not in self.availability for grid in grids for k in grid[0]):
        legend.append("Captain DeSoto cannot be traded.")
    if legend:
      panel.add_notices("-# Legend: " + " ".join(dict.fromkeys(legend)))
    panel.add_gallery(*media)
    controls = [pub.OpenHolodeck()]
    if self.wishlist:
      if len(grids) == 1:
        wishlist_menus(panel, grids[0][0], characters)
      else:
        panel.add_row(VariantGrids(options, wishlist=True, characters=characters))
      if not characters and len({family(k) for grid in self.grids for k in grid[0]}) == 1:
        controls.insert(0, pub.Inspect(grids[0][0][0], characters=True))
      panel.add_row(*controls)
    elif self.character_key:
      details = pub.Inspect(self.character_key, characters=True)
      controls.insert(0, details)
      panel.add_row(variant_menu(grids[0][0]) if len(grids) == 1 else VariantGrids(options))
      panel.add_row(*controls)
    elif self.availability is not None:
      panel.add_row(variant_menu(grids[0][0]) if len(grids) == 1 else VariantGrids(options, availability=True))
      panel.add_row(*controls)
    elif len(grids) == 1:
      pub.details_controls(panel, grids[0][0], *controls, characters=characters)
    else:
      panel.add_row(GridPicker(options, characters=characters))
      panel.add_row(*controls)
    if self.total > 1:
      panel.add_row(Turn(-1, page == 0), Turn(1, page + 1 == self.total))
      panel.add_text(f"`Gallery {page+1} of {self.total} • Grids {start+1}–{start+len(grids)} of {len(self.grids)}`")
    return dict(view=pub.public(panel), files=files, allowed_mentions=discord.AllowedMentions.none())
