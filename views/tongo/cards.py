import random

import discord

from services.badges.prestige import PRESTIGE_TIERS
from utils.string_utils import escape_discord_formatting as edf
from views.tongo.game import QUARK_THUMBNAIL, ZEK_THUMBNAIL, TongoCard, SpendDividends, PlayTongo


f = open("./data/rules_of_acquisition.txt", "r")
data = f.read()
rules_of_acquisition = [rule.strip() for rule in data.splitlines() if rule.strip()]
f.close()


def badge_line(badge):
  return f"* {badge['badge_name']} [{PRESTIGE_TIERS[badge['prestige_level']]}]"


def badge_list(badges):
  return "\n".join(badge_line(badge) for badge in badges)


def add_roster(card, players):
  names = [f"* <@{p['user_discord_id']}>" for p in players]
  heading = f"Current Players ({len(names)})"
  card.sections.append((heading, "\n".join(names[:20])))
  return [TongoCard(title=heading, description="\n".join(names[i:i + 20])) for i in range(20, len(names), 20)]


def add_continuum_summary(card, badges):
  card.sections.append(("The Great Material Continuum", f"{len(badges)} total badges · See the following pages for details."))
  card.footer = f"Ferengi Rule of Acquisition {random.choice(rules_of_acquisition)}"
  card.icon = QUARK_THUMBNAIL


def continuum_pages(badges):
  # Keep each 20-badge page within the component message text budget, even with long names.
  pages = []
  lines = []
  size = 0
  for badge in badges:
    line = badge_line(badge)
    length = len(line.encode("utf-16-le")) // 2 + 1
    if lines and (len(lines) == 20 or size + length > 3450):
      pages.append(TongoCard(title="The Great Material Continuum", description="\n".join(lines)))
      lines = []
      size = 0
    lines.append(line)
    size += length
  if lines:
    pages.append(TongoCard(title="The Great Material Continuum", description="\n".join(lines)))
  for page in pages:
    page.footer = f"Ferengi Rule of Acquisition {random.choice(rules_of_acquisition)}"
    page.icon = QUARK_THUMBNAIL
  return pages


def build_confront_results_cards(remaining_badges):
  first = TongoCard(
    title="TONGO! Complete!", description="Distributing Badges from The Great Material Continuum!",
    image="https://i.imgur.com/gdpvba5.gif", footer=f"Ferengi Rule of Acquisition {random.choice(rules_of_acquisition)}",
    icon=QUARK_THUMBNAIL
  )
  pages = continuum_pages(remaining_badges)
  if len(pages) == 1 and len(remaining_badges) < 20:
    first.sections.append(("Remaining Badges In The Great Material Continuum", pages[0].description))
    return [first]
  return [first, *pages]


def build_confront_player_card(member: discord.Member, badge_infos: list[dict], wishlist_badge_filenames: list[str], dividends_rewarded: int = 0) -> TongoCard:
  description = ""
  if dividends_rewarded:
    description = f"\n\nOops, sorry {member.mention}... they got back less than they put in!\n\nOn the bright side they've been awarded **{dividends_rewarded} Tongo Dividend{'s' if dividends_rewarded > 1 else ''}** as a consolation prize!\n"

  description += "### Distributed\n"
  description += "\n".join([
    f"* {b['badge_name']} [{PRESTIGE_TIERS[b['prestige_level']]}] {' ✨' if b['badge_filename'] in wishlist_badge_filenames else ''}"
    for b in badge_infos
  ])

  card = TongoCard(
    title=f"{edf(member.display_name)}'s Results:",
    description=description,
    color=discord.Color.dark_purple()
  )
  if wishlist_badge_filenames:
    card.footer = "✨ - Indicates a wishlist badge!"

  return card


def build_confront_dm_card(member: discord.Member, badge_infos: list[dict], wishlist_badge_filenames: list[str], jump_url: str, dividends_rewarded: int = 0) -> TongoCard:
  title = "TONGO! Confront!"
  description= f"Heya {edf(member.display_name)}! Your Tongo game has ended!"

  if dividends_rewarded:
    description+= f"\n\nOops, you received fewer than 3 badges — so you've been awarded **{dividends_rewarded} Dividend{'s' if dividends_rewarded > 1 else ''}** as a consolation prize, and can view the full game results at: {jump_url}"
  else:
    description+= f"\n\nYour winnings are included below, and you can view the full game results at: {jump_url}"

  card = TongoCard(
    title=title,
    description=description,
    color=discord.Color.dark_purple()
  )

  if badge_infos:
    card.sections.append(("Badges Acquired", "\n".join([
        f"* {b['badge_name']} [{PRESTIGE_TIERS[b['prestige_level']]}]{' ✨' if b['badge_filename'] in wishlist_badge_filenames else ''}"
        for b in badge_infos
      ])))
  else:
    card.image = "https://i.imgur.com/qZNBAvE.gif"

  footer_text = "Note you can use `/settings` to enable or disable these messages, or use the toggles below.."
  if wishlist_badge_filenames:
    footer_text += "\n✨ - Indicates a wishlist badge!"
  card.footer = footer_text

  return card


def build_confront_no_rewards_card(member: discord.Member, dividends_rewarded: int) -> TongoCard:
  card = TongoCard(
    title=f"{edf(member.display_name)} Did Not Receive Any Badges...",
    description=f"but they've been awarded **{dividends_rewarded} Tongo Dividends** as a consolation prize!",
    color=discord.Color.dark_purple()
  )
  card.image = "https://i.imgur.com/qZNBAvE.gif"
  return card


def build_liquidation_card(member: discord.Member, reward_badge: dict, removed_badges: list[dict]) -> TongoCard:
  card = TongoCard(
    title="LIQUIDATION!!!",
    description=(
      f"Grand Nagus Zek has stepped in for a Liquidation!\n\n"
      "The number of badges in The Great Material Continuum was **TOO DAMN HIGH!**\n\n"
      "By Decree of the Grand Nagus of the Ferengi Alliance, **THREE** Badges from the Continuum have been **LIQUIDATED!**\n\n"
      f"✨ **{edf(member.display_name)}** is the *Lucky Liquidation Beneficiary*!!! ✨\n\n"
      "A deal is a deal... until a better one comes along!"
    ),
    color=discord.Color.gold()
  )

  card.image = "https://i.imgur.com/U9U0doQ.gif"

  card.sections.append((f"{edf(member.display_name)} Receives A Random Badge They've Been Coveting...", f"* ✨ {reward_badge['badge_name']} [{PRESTIGE_TIERS[reward_badge['prestige_level']]}] ✨"))

  card.sections.append(("Badges Liquidated From The Great Material Continuum", "\n".join([f"* {b['badge_name']} [{PRESTIGE_TIERS[b['prestige_level']]}]" for b in removed_badges])))

  card.footer = f"Ferengi Rule of Acquisition {random.choice(rules_of_acquisition)}"
  card.icon = ZEK_THUMBNAIL

  return card


def build_liquidation_dm_card(member: discord.Member, reward_badge: dict) -> TongoCard:
  card = TongoCard(
    title="LIQUIDATION!",
    description=(
      f"Heya {edf(member.display_name)}, Grand Nagus Zek has decreed a Liquidation of The Great Material Continuum, "
      f"and as the ✨ *Lucky Liquidation Beneficiary* ✨ you have received a randomized badge from your wishlist!\n\n"
      "**Congratulations!**"
    ),
    color=discord.Color.gold(), footer="Greed is Eternal!"
  )

  card.sections.append(("You Received...", f"* ✨ {reward_badge['badge_name']} [{PRESTIGE_TIERS[reward_badge['prestige_level']]}] ✨"))

  return card


def build_liquidation_endowment_card(member: discord.Member, reward_image_url) -> TongoCard:
  card = TongoCard(
    title="Liquidation Endowment",
    description=(
      f"As the ✨ *Lucky Liquidation Beneficiary* ✨ **{edf(member.display_name)}** has been granted a freshly-minted, randomized badge from their wishlist!"
    ),
    color=discord.Color.gold()
  )
  card.badge_preview = True
  card.image = reward_image_url
  return card


def build_liquidation_removal_card(badges: list[dict], removal_image_url) -> TongoCard:
  card = TongoCard(
    title="Badges Liquidated",
    description="The following badges have been removed from The Great Material Continuum...",
    color=discord.Color.gold()
  )
  card.badge_preview = True
  card.image = removal_image_url
  return card


def consortium_investment(instance, prestige_level, filename):
  consortium_card = TongoCard(
    title=f"A *{PRESTIGE_TIERS[prestige_level]} Consortium* Has Been Formed!",
    description=(
      "Behind closed doors and beneath banners of profit, Grand Nagus Zek has arranged a **Consortium Investment Opportunity**.\n\n"
      f"An exceedingly coveted **{instance['badge_name']} [{PRESTIGE_TIERS[prestige_level]}]** has been quietly slipped into the Great Material Continuum.\n\n"
      "Rumors suggest... at least *three players* had their lobes set on this prize. "
      "Naturally, Brunt is outraged."
    ),
    color=discord.Color.gold()
  )
  consortium_card.footer = "Greed is Eternal"
  consortium_card.icon = ZEK_THUMBNAIL
  consortium_card.image = "https://i.imgur.com/hkVUsvQ.gif"
  investment_card = TongoCard(
    title=f"{instance['badge_name']} [{PRESTIGE_TIERS[prestige_level]}]",
    color=discord.Color.gold()
  )
  investment_card.badge_preview = True
  investment_card.image = f"attachment://{filename}"

  investment = investment_card.container()
  investment.add_separator()
  investment.add_row(SpendDividends(), PlayTongo())
  return discord.ui.DesignerView(consortium_card.container(), investment, store=False)
