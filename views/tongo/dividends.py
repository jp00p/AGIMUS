import random
from functools import partial

import discord

from common.channel_utils import get_channel_id
from common.emoji_utils import get_emoji
from queries.badge_instances import db_get_badge_instance_by_id
from queries.crystal_instances import db_get_crystal_by_id
from queries.tongo_payouts import DIVIDEND_REWARDS, MINIMUM_AVARICE_QUOTIENT, db_redeem_tongo_dividends
from rendering.badges.slots import generate_badge_preview
from rendering.crystals.replicator import generate_crystal_replicator_confirmation_frames
from services.badges.prestige import PRESTIGE_TIERS
from utils.string_utils import escape_discord_formatting as edf
from views.tongo.game import ZEK_THUMBNAIL, TongoCard
from views.tongo.cards import rules_of_acquisition


class TongoDividendsView(discord.ui.DesignerView):
  def __init__(self, cog, balance, card, owner):
    self.owner = owner
    self.claimed = False
    self.cog = cog
    container = card.container()
    container.add_separator()
    buttons = []
    for reward_id, reward in DIVIDEND_REWARDS.items():
      button = discord.ui.Button(label=reward["label"], style=discord.ButtonStyle.primary, disabled=balance < reward["cost"])
      button.callback = partial(self.handle_redeem, reward_id=reward_id)
      buttons.append(button)
    container.add_row(*buttons[:2])
    container.add_row(*buttons[2:])
    super().__init__(container, timeout=120)

  async def handle_redeem(self, interaction: discord.Interaction, reward_id: str):
    if interaction.user.id != self.owner or self.claimed:
      await interaction.response.defer()
      return
    self.claimed = True
    await interaction.response.defer()

    user_id = interaction.user.id
    reward = DIVIDEND_REWARDS[reward_id]
    role_ids = frozenset(role.id for role in interaction.user.roles) if isinstance(interaction.user, discord.Member) else frozenset()
    purchase = await db_redeem_tongo_dividends(user_id, interaction.message.id, reward_id, role_ids=role_ids)
    if purchase.status == "already_redeemed":
      label = DIVIDEND_REWARDS[purchase.reward_type]["label"]
      await interaction.followup.send(view=TongoCard(title="Already Redeemed", icon=ZEK_THUMBNAIL, description=f"This menu already redeemed **{label}**.").view(), ephemeral=True)
      return
    if purchase.status != "redeemed":
      if purchase.status == "insufficient":
        title = "Insufficient Dividend Balance!"
        description = f"You have **{purchase.balance}** Dividends. This reward costs **{reward['cost']}**."
      elif purchase.status == "no_wants":
        title = "No Wishlist (Or Wishlist Already Fulfilled)!"
        description = "Add badges with **Wishlist → Add Badge** before redeeming this reward."
      else:
        title = "You're Not Greedy ENOUGH!"
        description = f"Zek requires at least **{MINIMUM_AVARICE_QUOTIENT}** eligible wishlist badges."
      await interaction.edit_original_response(
        view=TongoCard(title=title, description=description, icon=ZEK_THUMBNAIL, color=discord.Color.red(), footer="No Dividends were deducted.").view()
      )
      return

    # Confirm the committed purchase before rendering the public reward announcement.
    self.stop()
    confirmation_card = TongoCard(
      title="Transaction Complete",
      description=f"A **{reward['label']}** has been granted and your Dividends balance has been deducted by **{reward['cost']}**.",
      color=discord.Color.gold()
    )
    confirmation_card.footer = "Greed is Eternal!"
    confirmation_card.icon = ZEK_THUMBNAIL
    confirmation_card.image = random.choice(["https://i.imgur.com/s10kcx3.gif", "https://i.imgur.com/FTPiLy0.gif"])
    await interaction.edit_original_response(view=confirmation_card.view())
    if reward_id == "orchid":
      announcement_card = TongoCard(title="Tuvix Orchid Redeemed!",
        description=f"**{edf(interaction.user.display_name)}** redeemed **{reward['cost']} Dividends** for a Tuvix Orchid!",
        icon=ZEK_THUMBNAIL, image="attachment://tuvix_orchid.png")
      channel = await self.cog.bot.fetch_channel(get_channel_id("zeks-table"))
      announcement = await channel.send(view=announcement_card.view(play=True, crystal_hub=True),
        file=discord.File("images/crystal_hub/tuvix_orchid.png"), allowed_mentions=discord.AllowedMentions.none())
    elif reward_id == "buffer":
      announcement = await self._announce_crystal_buffer(user_id)
    elif reward_id == "wishlist":
      announcement = await self._announce_wishlist(user_id, purchase.instance_id)
    else:
      announcement = await self._announce_replication(user_id, purchase.instance_id)
    confirmation_card.sections.append(("Public Announcement", f"[View redemption]({announcement.jump_url}) in {announcement.channel.mention}"))
    await interaction.edit_original_response(view=confirmation_card.view())

  async def _announce_crystal_buffer(self, user_id):
    member = await self.cog.bot.current_guild.fetch_member(user_id)

    card = TongoCard(
      title="Dividends Redeemed!",
      description=(
        f"An advantageous transaction has been arranged with Grand Nagus Zek!\n\n"
        f"**{edf(member.display_name)}** has redeemed **{DIVIDEND_REWARDS['buffer']['cost']}** Dividends and received a **{DIVIDEND_REWARDS['buffer']['label']}!**\n\n"
        "-# They can now use `/crystals` → **Replicator** to materialize a freshly minted Crystal!"
      ),
      color=discord.Color.gold()
    )
    card.image = "https://i.imgur.com/V5jk2LJ.gif"
    card.footer = f"Ferengi Rule of Acquisition {random.choice(rules_of_acquisition)}"
    card.icon = ZEK_THUMBNAIL

    zeks_table = await self.cog.bot.fetch_channel(get_channel_id("zeks-table"))
    return await zeks_table.send(allowed_mentions=discord.AllowedMentions.none(), view=card.view(play=True, crystal_hub=True))

  async def _announce_wishlist(self, user_id, instance_id):
    reward_instance = await db_get_badge_instance_by_id(instance_id)
    prestige = reward_instance["prestige_level"]
    discord_file, attachment_url = await generate_badge_preview(user_id, reward_instance)

    member = await self.cog.bot.current_guild.fetch_member(user_id)
    card = TongoCard(
      title="Dividends Redeemed!",
      description=(
        f"A profitable transaction has been arranged with Grand Nagus Zek!\n\n"
        f"**{edf(member.display_name)}** has redeemed **{DIVIDEND_REWARDS['wishlist']['cost']}** Dividends and received a **{DIVIDEND_REWARDS['wishlist']['label']}!**"
      ),
      color=discord.Color.gold()
    )
    card.badge_preview = True
    card.image = attachment_url
    card.sections.append(("Zek's Favor Grants...", f"* ✨ {reward_instance['badge_name']} [{PRESTIGE_TIERS[prestige]}] ✨"))
    card.footer = f"Ferengi Rule of Acquisition {random.choice(rules_of_acquisition)}"
    card.icon = ZEK_THUMBNAIL

    zeks_table = await self.cog.bot.fetch_channel(get_channel_id("zeks-table"))
    return await zeks_table.send(
      allowed_mentions=discord.AllowedMentions.none(),
      view=card.view(play=True),
      file=discord_file
    )

  async def _announce_replication(self, user_id, instance_id):
    member = await self.cog.bot.current_guild.fetch_member(user_id)
    crystal = await db_get_crystal_by_id(instance_id)
    discord_file, replicator_confirmation_filename = await generate_crystal_replicator_confirmation_frames(crystal, replicator_type='ferengi')

    FERENGI_RARITY_SUCCESS_MESSAGES = {
      'rare': [
        "The Great Material Continuum smiles upon you, {user}!",
        "A *profitable* acquisition, {user}!",
        "According to Rule of Acquisition No. 9: Opportunity plus instinct equals profit - and you, {user}, just proved it!"
      ],
      'legendary': [
        "Now *that's* a high-value return {user}!",
        "Market volatility in your favor! A ***Legendary*** score, {user}!",
        "Rule No. 45: 'Expand or die.' You've just expanded your holdings *dramatically*, {user}!"
      ],
      'mythic': [
        "*My lobes are tingling!* A ***MYTHIC*** Crystal for {user}!? Unthinkable... " + f"{get_emoji('quark_ooh_excited')}",
        "**MYTHIC!?!** Even Brunt, FCA, is impressed by (and suspicious of...) {user}'s new acquisition! " + f"{get_emoji('quark_cool')}",
        "Mythic? **MYTHIC!?** By the ears of Zek, {user}, you've just tipped the economic axis of the quadrant! " + f"{get_emoji('quark_profit_zoom')}"
      ],
      'unobtainium': [
        "{user} who did you *bribe* or *blackmail* to grant access to *THIS* one?",
        "::FIRMWARE CORRUPTION:: Overrides look overclocked, {user} must have installed an illegal rootkit...",
        "The FCA will be conducting a *thorough* audit after this result, better take the money and run {user}!"
      ]
    }

    success_message = random.choice(FERENGI_RARITY_SUCCESS_MESSAGES[crystal['rarity_name'].lower()]).format(user=member.mention)
    channel_card = TongoCard(
      title='Dividends Redeemed!',
      description=f"**{edf(member.display_name)}** has redeemed **{DIVIDEND_REWARDS['replication']['cost']}** Dividends and the use of a **{DIVIDEND_REWARDS['replication']['label']}!**\n\n"
                  f"Grand Nagus Zek pulls a Honeystick out from within his robes, wanders over to the Replicator behind the bar, the familiar hum fills the air, and the result is...\n\n> **{crystal['crystal_name']}**!"
                  f"\n\n{success_message}",
      color=discord.Color.gold()
    )
    channel_card.sections.append(("Rank", f"> {crystal['emoji']} {crystal['rarity_name']}"))
    channel_card.sections.append(("Description", f"> {crystal['description']}"))
    channel_card.image = f"attachment://{replicator_confirmation_filename}"
    channel_card.footer = f"Ferengi Rule of Acquisition {random.choice(rules_of_acquisition)}"
    channel_card.icon = ZEK_THUMBNAIL

    zeks_table = await self.cog.bot.fetch_channel(get_channel_id("zeks-table"))
    return await zeks_table.send(
      allowed_mentions=discord.AllowedMentions.none(),
      view=channel_card.view(play=True, crystal_hub=True),
      files=[discord_file]
    )
