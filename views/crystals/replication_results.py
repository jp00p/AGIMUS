"""Public results for single and bulk replication."""
import random
from collections import Counter
from io import BytesIO
from pathlib import Path

import discord

from common.emoji_utils import get_emoji
from views.shared.components import BadgeContainer
from views.crystals.components import OpenCrystalHub


REPLICATOR_HINT = "-# Open `/crystals` → **Replicator** to replicate your own!"


BULK_RARITY_SUCCESS_MESSAGES = {
  'common': [
    "Well, that's certainly a uh, pile of Crystals, {user}.",
    "Quantity over quality! That's the spirit, {user}!",
    "Behold! An abundance of adequacy!",
    "Keep stackin' 'em, {user}! Maybe just some fuel for the Rematerializer."
  ],
  'uncommon': [
    "Heyyy! A little extra shimmer in that batch, {user}!",
    "Not too shabby! Some of those are downright purty!",
    "Uncommonly shiny, not TOO bad {user}..",
    "A little more sparkle for your buck, {user}!"
  ],
  'rare': [
    "Shiny! Some rare crystalline goodness in that batch, {user}!",
    "Sparkly! Ordered that Crystal medium-rare it seems!",
    "Well well well! Little background radiation in that pile, eh {user}?",
    "Glittery! Not half bad, not half bad!"
  ],
  'legendary': [
    "Well goddayum!! There's LEGENDARY goodness in that pile, {user}!",
    "Fiyah!! Somebody check the replicator's temperature!",
    "My GOODNESS!! Legendarily good haul!",
    "Hell YEAH! We've got LEGENDARY materialization!!!"
  ],
  'mythic': [
    "HOLY **FUCKING** SHIT!!!!! There's a **MYTHIC** in that pile, {user}!?!?",
    "PELDOR JOI!!!!! **MYTHIC** MATERIALIZATION DETECTED!!!",
    "RED ALERT!!! RED ALERT!!! {user} just pulled a **MYTHIC**!!!",
    "WHAT IN THE NAME OF THE PROPHETS?!?! A **MYTHIC**?! IN A BULK PULL?!"
  ],
  'unobtainium': [
    "∴ [CRITICAL ARRAY ANOMALY] ∷ receipt:{user} ∴",
    "↯↯↯ [PATTERN BUFFER OVERFLOW] ↯↯↯ ",
    "∷⧗∷ [PROBABILITY MATRIX CORRUPTED] ∷⧗∷ replication threshold breach ∷⧗∷"
  ]
}

BULK_MULTI_RARITY_SUCCESS_MESSAGES = {
  'legendary': [
    "**{count} Legendaries**?!?! Who authorized this, {user}?!?",
    "Get the Chief Engineer!!! The replicator's doin that THING again! {count} LEGENDARIES!?!"
  ],
  'mythic': [
    "**{count} MYTHICS**?!?! {user}, STEP AWAY FROM THE REPLICATOR!!!",
    "Computer, run a level-one diagnostic! {user} just materialized **{count} MYTHICS**???"
  ],
  'unobtainium': [
    "↯↯↯ [FATAL PROBABILITY ERROR] ↯↯↯ **{count} UNOBTAINIUM** ∷ receipt:{user} ↯↯↯",
    "∴ [REALITY BREACH] ∷ {count} impossible signatures detected ∷ {user} ∴"
  ],
  'mixed': [
    "**{count} LEGENDARY+**?!? Wow whoa wee wah!!!",
    "Computer, check for corrupt data sectors! {user} just pulled **{count}** Legendary+ Crystals?!?"
  ]
}


def bulk_replication_results(crystals: list[dict], user_mention: str, animation: BytesIO | None):
  """Build the public results, grouping types without losing individual rarity counts."""
  ordered = sorted(crystals, key=lambda c: (-c['rarity_rank'], c['crystal_name'].casefold(), c['crystal_type_id']))
  rarity_counts = Counter(c['rarity_name'].lower() for c in ordered)
  type_counts = Counter(c['crystal_type_id'] for c in ordered)
  ranks = {c['rarity_name'].lower(): c for c in reversed(ordered)}
  grouped = {c['crystal_type_id']: c for c in ordered}
  highest = ordered[0]['rarity_name'].lower()
  high_count = sum(rarity_counts[r] for r in ('legendary', 'mythic', 'unobtainium'))
  count = rarity_counts[highest]
  messages = BULK_RARITY_SUCCESS_MESSAGES[highest]
  if highest in BULK_MULTI_RARITY_SUCCESS_MESSAGES and count > 1:
    messages = BULK_MULTI_RARITY_SUCCESS_MESSAGES[highest]
  elif high_count > 1 and highest != 'unobtainium':
    messages = BULK_MULTI_RARITY_SUCCESS_MESSAGES['mixed']
    count = high_count
  template = random.choice(messages)
  success = template.format(user=user_mention, count=count)
  if "**" not in template:
    success = f"**{success}**"
  success = f"> {success}"

  header = '# BULK CRYSTAL REPLICATION COMPLETE'
  transaction_text = (
    f'{user_mention} has redeemed **{len(crystals)} Crystal Pattern Buffers** and '
    f'materialized **{len(crystals)} new Crystals!**'
  )
  summary = '## REPLICATION SUMMARY\n' + '\n'.join(
    f"{ranks[rarity]['emoji']} **{ranks[rarity]['rarity_name']}** — **{qty}**"
    for rarity, qty in rarity_counts.items()
  )
  summary += f"\n\n{success}"
  placed = sum(bool(c.get("auto_attach")) for c in ordered)
  footer = REPLICATOR_HINT
  if placed:
    transaction_text += f"\n\n-# Auto Attach placed {placed} of these Crystals on your Badges."
  # Nine thumbnail sections leave no room for a separate footer and divider.
  if len(grouped) == 9:
    transaction_text += f"\n\n{REPLICATOR_HINT}"
    footer = ""
  headings = [f"### {c['emoji']} {c['crystal_name']} (*x{type_counts[tid]}*)" for tid, c in grouped.items()]
  descriptions = [(c['description'] or '').strip() for c in grouped.values()]
  # Preserve all headings and counts if future descriptions exceed the message text budget.
  fixed_length = sum(len(text.encode('utf-16-le')) // 2 for text in [header, transaction_text, summary, '## REPLICATED', footer, *headings])
  budget = max(0, 4000 - fixed_length - len(headings) - 1)
  texts = []
  for heading, description in zip(headings, descriptions):
    if len(description.encode('utf-16-le')) // 2 > budget:
      description = description.encode('utf-16-le')[:max(0, budget - 1) * 2].decode('utf-16-le', errors='ignore') + ('…' if budget else '')
    budget -= len(description.encode('utf-16-le')) // 2
    texts.append(f'{heading}\n{description}' if description else heading)

  view = discord.ui.DesignerView(timeout=None, store=False)
  container = BadgeContainer(color=discord.Color.green().value)
  files = []
  container.add_item(discord.ui.TextDisplay(header))
  container.add_separator()
  container.add_text(transaction_text)
  if animation is not None:
    filename = 'bulk_replication.webp'
    files.append(discord.File(animation, filename=filename))
    container.add_gallery(discord.MediaGalleryItem(url=f'attachment://{filename}', description='Bulk Replication Sequence'))
  container.add_separator()
  container.add_text(summary)
  container.add_separator()
  container.add_text("## REPLICATED")
  container.add_separator()

  # The replication limit reserves one attachment for the animation.
  for (tid, crystal), text in zip(grouped.items(), texts):
    icon = crystal['icon']
    if icon:
      icon_path = Path('./images/templates/crystals/icons') / icon
    else:
      icon_path = None
    if icon_path is not None and icon_path.is_file():
      filename = f'crystal_type_{tid}.png'
      files.append(discord.File(icon_path, filename=filename))
      thumb = discord.ui.Thumbnail(url=f'attachment://{filename}', description=crystal['crystal_name'])
      container.add_item(discord.ui.Section(discord.ui.TextDisplay(text), accessory=thumb))
    else:
      container.add_item(discord.ui.TextDisplay(text))
  if footer:
    container.add_notices(footer)
  container.add_row(OpenCrystalHub())
  view.add_item(container)
  return view, files


def single_messages():
  return {
    'common': [
      "Another day, another Crystal for {user}.",
      "One more for {user}.",
      "That's a decent one {user}.",
      "A decent *Crystal* for {user}, but an incredible *member* of The Hood!",
      "A fresh steaming Crystal for {user}!",
      "I'd rate that a 3.6... Not great, not terrible {user}.",
      "Routine extraction complete. Crystal secured, {user}.",
      "That's a Crystal alright, {user}.",
      "Wouldn't write home about it, but it *is* shiny, {user}.",
      "Keep stackin' 'em, {user}!",
      "{user}, it's not much, but it is *yours*.",
      "A humble addition to your manifest, {user}.",
      "Could be worse {user}!",
      "Catalogued and stored. Good hustle, {user}."
    ],
    'uncommon': [
      "Heyyy! Lookin pretty good {user}.",
      "Oo, not bad {user}!",
      "Sweet {user}! Purty.",
      "Not too shabby, {user}!",
      "That's a little something special, {user}!",
      "Ooooh, now *that's* got some shimmer {user}!",
      "Subtle. Sleek. Stylish. Just like {user}.",
      "This one's got a vibe. Good grab, {user}.",
      "Not gonna lie, that one's hella cute. Well done, {user}.",
      "{user}, you pulled a classy one!",
      "Respectable find, {user}!",
      "Almost Rare, definitely Rad. Nice {user}!",
      "Decent, decent, {user}."
    ],
    'rare': [
      "SHINY! Congrats {user}! Hold onto that one!",
      "SPARKLY! {user}'s in rare Form!",
      "GLITTERY! Spectacular too, very nice {user}!",
      "FLASHY! And it's a beaut, {user}.",
      "GLIMMERY! You see that sparkle? That's *taste*, {user}.",
      "GLEAMY! You've got the touch, {user}!",
      "GLOWY! Rare, refined, and ready to radiate {user}!",
      "FLASHY! That one's sharp. Lookin' good, {user}."
    ],
    'legendary': [
      "Whoa!!! Legen-dairy! Is this some kind of milk-based Crystal {user}!?",
      "Well GOTDAYUM!!! That's some shiny shiny shiny {user}!",
      "FIYAH!!! Crystalline Goodness for {user}!",
      "LORD HAVE MERCY!!! That's a LEGENDARY for {user}!!!",
      "BEJESUS!!! This one's burnin' with glory {user}!",
      "Hooo MAMA! The replicator paused for a sec, it knew this was a big one, {user}!",
      "Heyyyyo! Everyone stand back! {user}'s got a hot one!!!",
      "WHA WHA WHA!?! Legendary stuff, {user}."
    ],
    'mythic': [
      "HOLY **FUCKING** SHIT!!!!! {user} got a ***MYTHIC*** Crystal!?! INCREDIBLE! " + f"{get_emoji('drunk_shimoda_smile_happy')}",
      "SWEET JESUS!!!!! Are you kiddin me {user}, *MYTHIC*!? " + f"{get_emoji('zephram_sweet_jesus_wow_whoa')}",
      "OH DEAR LORD!!!!!! One freshly minted **MYTHIC** Crystal for {user}!? " + f"{get_emoji('barclay_omg_wow_shock')}",
      "PELDOR JOI!!! {user} got a MYTHIC!?!?! " + f"{get_emoji('kira_smile_lol_happy')}",
      "OMFG!!!!! A **MYTHIC** just materialized and it's in {user}'s inventory. " + f"{get_emoji('kira_omg_headexplode')}",
      "CHRIKEY ON A CRACKER!!! The latest **MYTHIC** on the server is here, {user}'s got a sick Crystal! " + f"{get_emoji('jadzia_happy_smile')}"
    ],
    'unobtainium': [
      "∴ [anomaly detected] ∷→∷ {user} receives pattern buffer overflow ∴",
      "∷⧗∷ [symmetry broken] ∷⧗∷ receipt:{user} ∷⧗∷",
      "↯↯↯ [core leak] ↯↯↯ placement target: {user} ↯↯↯"
    ]
  }


def single_replication_result(crystal, user_mention, discord_file, filename):
  success_message = random.choice(single_messages()[crystal['rarity_name'].lower()]).format(user=user_mention)

  panel = BadgeContainer(color=discord.Color.teal().value)
  panel.add_text("# CRYSTAL MATERIALIZATION COMPLETE")
  panel.add_separator()
  panel.add_text("A fresh Crystal Pattern Buffer shunts into the replicator, the familiar hum fills the air, and the result is...\n\n"
                 f"> **{crystal['crystal_name']}**!\n\n{success_message}")
  panel.add_text(f"**Rank**\n> {crystal['emoji']} {crystal['rarity_name']}\n"
                 f"**Description**\n> {crystal['description']}")
  if discord_file is not None:
    panel.add_gallery(discord.MediaGalleryItem(
      url=f"attachment://{filename}", description="Crystal Materialization"))
  placement = "-# Auto Attach placed this Crystal on a Badge." if crystal.get("auto_attach") else ""
  panel.add_notices("\n\n".join(filter(None, (placement, REPLICATOR_HINT))))
  panel.add_row(OpenCrystalHub())
  return dict(view=discord.ui.DesignerView(panel, timeout=None, store=False),
              files=[discord_file] if discord_file else [], allowed_mentions=discord.AllowedMentions.none())


def replication_progress(messages):
  lcars_slider_gifs = [
    "https://i.imgur.com/jQBRK9N.gif",
    "https://i.imgur.com/sVaOYLs.gif",
    "https://i.imgur.com/IaC8ovb.gif"
  ]
  progress = BadgeContainer(color=discord.Color.teal().value)
  progress.add_text(f"# Crystal Replication in Progress!\n{random.choice(messages)}…")
  progress.add_separator()
  progress.add_gallery(discord.MediaGalleryItem(url=random.choice(lcars_slider_gifs)))
  return discord.ui.DesignerView(progress, timeout=None, store=False)
