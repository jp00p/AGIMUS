"""Message-backed controls remain usable after a bot restart."""
from io import BytesIO

import discord

from common.channel_utils import get_channel_id
from queries import holodeck as db
from queries.trade_transactions import TradeConflict
from rendering.holodeck import cards as art
from services.holodeck.catalog import CARDS, CAPTAIN, PROGRAMS, family, name, rarity_label
from services.holodeck.search import character_label
from views.shared.components import BadgeContainer

GOLD = 0xFFCB59
INDEX = {int(row["archetype_id"]): key for key, row in CARDS.items()}


def location(channel):
  channel_id = get_channel_id(channel)
  return f"<#{channel_id}>" if channel_id else f"#{channel}"


def file(data, filename="holodeck.png"):
  return discord.File(BytesIO(data), filename=filename)


def heading(panel, title):
  panel.add_text(f"# {title}")
  panel.add_separator()


def gallery(panel, description, filename="holodeck.png"):
  panel.add_gallery(discord.MediaGalleryItem(url=f"attachment://{filename}", description=description[:1024]))


def public(panel):
  return discord.ui.DesignerView(panel, timeout=None, store=False)


class OpenHolodeck(discord.ui.Button):
  def __init__(self):
    super().__init__(label="Open Holodeck", style=discord.ButtonStyle.primary, custom_id="agimus:holodeck:open")

  async def callback(self, interaction):
    await interaction.response.defer(ephemeral=True, invisible=False)
    await interaction.client.get_cog("Holodeck").open_hub(interaction)


class Inspect(discord.ui.Button):
  def __init__(self, key=None, *, characters=False):
    self.characters = characters
    # A single-variant gallery can display both buttons for the same archetype.
    base = 3000000 if characters else 1000000
    super().__init__(label="Manage Character" if characters else "Holo Details",
                     custom_id="agimus:holodeck:character" if characters else "agimus:holodeck:view",
                     id=base + int(CARDS[key]["archetype_id"]) if key else None)

  async def callback(self, interaction):
    await interaction.response.defer(ephemeral=True, invisible=False)
    component = interaction.message.get_component(self.custom_id)
    number = component.id if component else None
    # Older character buttons used the same ID range as variant buttons.
    base = 3000000 if self.characters and number and number >= 3000000 else 1000000
    await inspect_holo(interaction, INDEX.get((number or 0) - base), characters=self.characters)


class InspectResult(Inspect):
  """Keep existing button-based Arch announcements usable after the dropdown returns."""
  def __init__(self, slot, key=None):
    super().__init__(key)
    self.custom_id = f"agimus:holodeck:result:{slot}"
    if key:
      self.label = name(key)


class InspectMany(discord.ui.Select):
  def __init__(self, keys=(), *, characters=False):
    self.characters = characters
    label = character_label if characters else name
    super().__init__(placeholder="Character Details • Select a Character" if characters else "Holo Details • Select a Holo",
                     custom_id="agimus:holodeck:inspect_character" if characters else "agimus:holodeck:inspect",
                     options=[discord.SelectOption(label=label(k), value=k) for k in dict.fromkeys(keys)])

  async def callback(self, interaction):
    await interaction.response.defer(ephemeral=True, invisible=False)
    await inspect_holo(interaction, interaction.data["values"][0], characters=self.characters)


def details_controls(panel, keys, *controls, characters=False):
  keys = list(dict.fromkeys(keys))
  if len(keys) > 1:
    panel.add_row(InspectMany(keys, characters=characters))
  elif keys:
    controls = (Inspect(keys[0], characters=characters), *controls)
  panel.add_row(*controls)


def notice_card(title, message, *buttons):
  panel = BadgeContainer(color=GOLD)
  heading(panel, title)
  panel.add_text(message)
  panel.add_row(*buttons, OpenHolodeck())
  return public(panel)


async def inspect_holo(interaction, key, *, wishlist=False, characters=False):
  try:
    if characters and key in CARDS:
      from .hub import Hub, Screen
      screen = Screen().child("grid", mode="catalog", group=family(key))
      view = await Hub(interaction, screen).build()
      await view.display(interaction)
    else:
      await open_details(interaction, key, wishlist)
  except Exception:
    # A successful write can precede a rendering or attachment error.
    message = ("Check your Wishlist before adding this Holo again." if wishlist
               else "Open the Holodeck to browse your Roster or the Database.")
    title = "Character Details Unavailable" if characters else "Holo Details Unavailable"
    await interaction.edit_original_response(view=notice_card(title, message), attachments=[])
    raise


async def open_details(interaction, key, wishlist):
  from .hub import Hub, Screen
  if key not in CARDS:
    await interaction.edit_original_response(view=notice_card("Holo Unavailable", "Open the Database to browse the current catalog."))
    return
  notice = ""
  if wishlist:
    try:
      await db.edit(interaction.user.id, "wish", target=key, example=key, remove=False)
    except TradeConflict as error:
      notice = str(error)
    else:
      notice = f"Added **{name(key)}** to your Wishlist."
  view = await Hub(interaction, Screen().child("detail", key=key), notice).build()
  await view.display(interaction)


# Each displayed result carries its own stable catalog reference. Reserve a
# distinct numeric range per position so duplicate pulls still have unique IDs.
RESULT_BASE = 2000000
RESULT_STRIDE = 100000


def level_keys(message):
  keys = []
  for container in message.components:
    if not isinstance(container, discord.Container):
      continue
    for item in container.walk_components():
      if isinstance(item, discord.TextDisplay) and RESULT_BASE <= (item.id or 0) < RESULT_BASE + 5 * RESULT_STRIDE:
        key = INDEX.get((item.id - RESULT_BASE) % RESULT_STRIDE)
        if key and key != CAPTAIN and key not in keys:
          keys.append(key)
  return keys


async def choose_result(interaction, *, wishlist):
  await interaction.response.defer(ephemeral=True, invisible=False)
  keys = level_keys(interaction.message)
  if not keys:
    await interaction.edit_original_response(view=notice_card("Holo Unavailable", "No eligible Holos remain on this announcement."))
    return
  if len(keys) == 1:
    await inspect_holo(interaction, keys[0], wishlist=wishlist)
    return

  panel = BadgeContainer(color=GOLD)
  heading(panel, "Add Holo to Wishlist" if wishlist else "Holo Details")
  panel.add_text("Choose one Holo to add to your Wishlist." if wishlist else "Select a Holo to inspect.")
  picker = discord.ui.Select(placeholder="Select a Holo", options=[
    discord.SelectOption(label=name(k), value=k, description=rarity_label(CARDS[k]["rarity"])) for k in keys
  ])
  panel.add_row(picker)
  view = discord.ui.DesignerView(panel, timeout=300)

  async def choose(event):
    await event.response.defer()
    key = event.data["values"][0]
    if event.user.id == interaction.user.id and key in keys and not view.is_finished():
      view.stop()
      await inspect_holo(event, key, wishlist=wishlist)

  picker.callback = choose
  await interaction.edit_original_response(view=view)


class AddHoloToWishlist(discord.ui.Button):
  def __init__(self, *, disabled=False):
    super().__init__(label="Add Holo to Wishlist", emoji="👥", disabled=disabled,
                     custom_id="agimus:holodeck:wishlist", style=discord.ButtonStyle.secondary)

  async def callback(self, interaction):
    await choose_result(interaction, wishlist=True)


class ManageHolo(discord.ui.Button):
  def __init__(self):
    super().__init__(label="Holo Details", custom_id="agimus:holodeck:manage")

  async def callback(self, interaction):
    await choose_result(interaction, wishlist=False)


class ReviewOffer(discord.ui.Button):
  """Open the original offer in a fresh private review, including after a restart."""
  def __init__(self, trade_id=None):
    super().__init__(label="Review Offer", style=discord.ButtonStyle.primary,
                     custom_id="agimus:holodeck:review_offer", id=trade_id)

  async def callback(self, interaction):
    from .hub import Hub, Screen

    await interaction.response.defer(ephemeral=True, invisible=False)
    control = interaction.message.get_component(self.custom_id)
    try:
      db.require(interaction.guild_id is None and control and control.id, "Open Holo Trading to check your offers.")
      view = await Hub(interaction, Screen("pending", key=str(control.id), mode="incoming_dm")).build()
    except TradeConflict as error:
      panel = BadgeContainer(color=GOLD)
      heading(panel, "Offer Unavailable")
      panel.add_text(str(error))
      await interaction.edit_original_response(view=public(panel))
      return
    await view.display(interaction)


class OpenCheckpoint(discord.ui.Button):
  def __init__(self):
    super().__init__(label="Mission Checkpoint", style=discord.ButtonStyle.primary,
                     custom_id="agimus:holodeck:checkpoint")

  async def callback(self, interaction):
    from .hub import Hub, Screen
    await interaction.response.defer(ephemeral=True, invisible=False)
    view = await Hub(interaction, Screen(kind="checkpoint_dm")).build()
    await view.display(interaction)


def browse_label(characters):
  return "🔘 Viewing Characters" if characters else "🔘 Viewing Variants"


def story_label(concise):
  return "🔘 Displaying • Concise" if concise else "🔘 Displaying • Full"


def report_label(action):
  # Persistent report IDs encode the destination. Display the mode currently on screen.
  return story_label(action == "Full") if action in ("Full", "Concise") else action


class ReportControl(discord.ui.Button):
  """Recover a DM report from its announcement link, including after restarts."""
  def __init__(self, label):
    self.action = label
    super().__init__(label=report_label(label), style=discord.ButtonStyle.secondary,
                     custom_id=f"agimus:holodeck:report:{label.lower()}")

  async def callback(self, interaction):
    from queries import away_missions
    from views.shared.notification_dms import add_controls, dm_buttons, preferences
    from .missions import report_message

    await interaction.response.defer()
    link = next((button.url for panel in interaction.message.components if isinstance(panel, discord.Container)
                 for group in discord.ui.Container.from_component(panel).items if isinstance(group, discord.ui.ActionRow)
                 for button in group.items if getattr(button, "label", None) == "Report Announcement"), None)
    row = await away_missions.public_report(link.rsplit("/", 1)[-1]) if link else None
    if not row or int(row["owner_id"]) != interaction.user.id:
      await interaction.followup.send("This mission report is unavailable.", ephemeral=True)
      return
    payload = await report_message(row, announcement=link, concise=self.action == "Concise",
                                   page=int(self.action == "Next"))
    active, flags = await preferences(interaction.user.id)
    add_controls(payload["view"].children[0], dm_buttons("mission_dms", active, flags["mission_dms"]))
    await interaction.edit_original_response(attachments=[], **payload)


class ViewReport(discord.ui.Button):
  def __init__(self):
    super().__init__(label="Full Report", style=discord.ButtonStyle.secondary, custom_id="agimus:holodeck:report")

  async def callback(self, interaction):
    from queries import away_missions
    from .missions import report_message
    await interaction.response.defer(ephemeral=True, invisible=False)
    row = await away_missions.public_report(interaction.message.id)
    if row:
      await interaction.followup.send(ephemeral=True, **await report_message(row, full=True))
      return
    panel = BadgeContainer(color=GOLD)
    heading(panel, "Mission Report")
    panel.add_text("This mission report is unavailable.")
    await interaction.followup.send(view=public(panel), ephemeral=True, allowed_mentions=discord.AllowedMentions.none())


def persistent_controls():
  from .gallery import GridPicker, Turn, VariantGrids
  grid = GridPicker([discord.SelectOption(label="Grid", value="00000")])
  return discord.ui.DesignerView(discord.ui.ActionRow(*(ReportControl(label) for label in ("Full", "Concise", "Next", "Previous"))),
                                 discord.ui.ActionRow(OpenHolodeck(), Inspect(), AddHoloToWishlist(), ManageHolo(), ViewReport()),
                                 discord.ui.ActionRow(*(InspectResult(slot) for slot in range(4))),
                                 discord.ui.ActionRow(InspectMany([CAPTAIN])), discord.ui.ActionRow(grid),
                                 discord.ui.ActionRow(InspectMany([CAPTAIN], characters=True)),
                                 discord.ui.ActionRow(GridPicker([discord.SelectOption(label="Grid", value="00000")], characters=True)),
                                 discord.ui.ActionRow(VariantGrids([discord.SelectOption(label="Grid", value="00000")])),
                                 discord.ui.ActionRow(VariantGrids([discord.SelectOption(label="Grid", value="00000")],
                                                                   availability=True)),
                                 *(discord.ui.ActionRow(VariantGrids([discord.SelectOption(label="Grid", value="00000")],
                                                                      wishlist=True, characters=characters))
                                   for characters in (True, False)),
                                 discord.ui.ActionRow(Turn(-1), Turn(1), Inspect(characters=True), OpenCheckpoint(), ReviewOffer()), timeout=None)


def summary(item):
  extra = " • Prime" if item["prime"] else ""
  if item["matched"]:
    extra += " • ✨ On Your Wishlist"
  return f'## {name(item["symbol"])}\n`{rarity_label(item["rarity"])}` • {item["label"]}{extra}'


async def materialized(panel, files, member, program, items):
  count = len(items)
  noun = "Holo" if count == 1 else "Holos"
  heading(panel, f"{noun} Materialized!")
  number = tuple(PROGRAMS).index(program) + 1
  title = PROGRAMS[program][0]
  panel.add_text(f"<@{member.id}> executed Program #{number} `{title}` and generated {count} new {noun}!")
  panel.add_separator()
  gallery(panel, ", ".join(name(item["symbol"]) for item in items), files[0].filename)
  for index, item in enumerate(items):
    filename = f"holo-{index}.png"
    files.append(file(await art.render(art.thumbnail, item["symbol"]), filename))
    panel.add_separator()
    panel.add_section(discord.ui.TextDisplay(summary(item)),
                      accessory=discord.ui.Thumbnail(url=f"attachment://{filename}"))


async def level_section(panel, items, files, controls, member):
  if not items:
    return
  owner = await art.owner_plate(member)
  roster = await db.read(member.id)
  shown = items[:5]
  image = (await art.enhanced(art.single, (shown[0]["symbol"], owner), roster.enhancements)
           if len(shown) == 1 else await art.render(art.results, shown, owner))
  filename = "level-holos.webp" if image.startswith(b"RIFF") else "level-holos.png"
  files.append(file(image, filename))
  panel.add_separator()
  panel.add_text("# Holo Details")
  for index, item in enumerate(items[:5]):
    number = RESULT_BASE + index * RESULT_STRIDE + int(CARDS[item["symbol"]]["archetype_id"])
    text = summary(item)
    if "trade_setting" in item:
      setting = {"locked": "Locked", "spares": "Duplicates Only", "open": "Any Copy"}[item["trade_setting"]]
      if item["auto_locked"]:
        setting = "Auto-locked from Wishlist"
      text += f"\n\n-# Tradability: {setting} • {item['requestable']} requestable"
    if index == 4 and len(items) > 5:
      text += f"\nPlus {len(items) - 5} more in your Roster."
    if index == 0:
      gallery(panel, ", ".join(name(entry["symbol"]) for entry in shown), filename)
    panel.add_text(text, id=number)
  eligible = any(item["symbol"] != CAPTAIN for item in items[:5])
  controls.append(AddHoloToWishlist(disabled=not eligible))


async def introduce(channel, member, crystals):
  panel = BadgeContainer(color=GOLD)
  heading(panel, "Welcome to the Holodeck!")
  panel.add_text("## A Message from Captain Robert DeSoto")
  panel.add_separator()
  panel.add_text("*“Come on in and have a seat, I've taken the liberty of authorizing your access to the Holodeck. "
                 "Try to leave it in better condition than you found it (especially if you found it after Commander Riker's last visit).”*")
  gallery(panel, "Captain Robert DeSoto")
  panel.add_text(f"**{member.mention}**, your first Holo has been added to your collection!")
  deck, bazaar, lab = map(location, ("holodeck-4", "bahrats-bazaar", "gelrak-v"))
  panel.add_notices(
    "### Collect Holos\nEvery time you reach a new Echelon Level, you'll receive a randomly generated Holo featuring a Character from across the Star Trek universe.",
    f"### Run a Program\nOpen **The Arch** through `/holodeck` to generate Holos. Results appear in {deck}.",
    "### Assemble Your Crew\nChoose your favorite Character Variants, build your very own Bridge Crew, and assemble a six-member Dustbuster Club.",
    f"### Trade with Crewmates\nOpen **Trading** in the Holodeck. Offers and completed trades appear in {bazaar}."
  )
  panel.add_notices("## 🎁 You've received 3 Pattern Buffers!",
                    f"Spend them at **The Arch** or the **Replicator**. Replication results appear in {lab}.",
                    "\n*“Now, if you'll excuse me, I've got some very \"important\" cargo to deliver.”*")
  panel.add_row(OpenHolodeck(), crystals)
  await channel.send(view=public(panel), file=file(await art.render(art.authorization, CAPTAIN, member.display_name)),
                     allowed_mentions=discord.AllowedMentions.none())
