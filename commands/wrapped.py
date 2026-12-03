import asyncio
from contextlib import suppress
from functools import partial

import discord

from common.config_utils import config
from common.discord_bot import bot
from utils.settings_utils import db_get_current_xp_enabled_value
from wrapped import storage
from wrapped.art import TITLES
from wrapped.cards import pages_for
from wrapped.presentation import notice_embed, prepare_card
from wrapped.sources import public_source


class WrappedSession:
  def __init__(self, scan, owner):
    self.scan = scan
    self.owner_id = owner.id
    self.view = None
    self.lock = asyncio.Lock()
    self.unavailable = set()

  async def pages(self, member):
    row = await storage.recap(self.scan["id"], self.owner_id)
    if row is None:
      return {}
    return {k: v for k, v in pages_for(row, member.guild, member).items() if k not in self.unavailable}

  async def show(self, interaction, pages, key):
    keys = list(pages)
    while keys:
      image = await prepare_card(self.scan, interaction.user, key, pages[key])
      if image is not None:
        view = WrappedView(self, keys, key, image, interaction.user)
        await interaction.edit_original_response(
          view=view, file=image.file(), attachments=[], allowed_mentions=discord.AllowedMentions.none()
        )
        if self.view:
          self.view.stop()
        self.view = view
        return
      self.unavailable.add(key)
      index = keys.index(key)
      keys.remove(key)
      if keys:
        key = keys[min(index, len(keys) - 1)]
    await self.close(interaction)

  async def close(self, interaction):
    await interaction.followup.send(
      embed=notice_embed("This recap is no longer available. Run `/wrapped` to open your current recap."),
      ephemeral=True,
    )
    if self.view:
      # Discord retains the Components V2 flag for the lifetime of the original card.
      self.view.stop()
      self.view = None
      with suppress(discord.NotFound):
        await interaction.delete_original_response()


class WrappedView(discord.ui.DesignerView):
  def __init__(self, session, keys, key, image, member):
    super().__init__(timeout=600)
    self.session, self.key, self.stamp = session, key, image.stamp
    container = image.container(session.scan["recap_year"], member)
    index = keys.index(key)
    controls = discord.ui.ActionRow()
    for label, offset in (("Back", -1), ("Next", 1)):
      dest = index + offset
      button = discord.ui.Button(label=label, disabled=not 0 <= dest < len(keys))
      button.callback = partial(self.navigate, keys[dest] if 0 <= dest < len(keys) else key)
      controls.add_item(button)
    share = discord.ui.Button(label="Share This Card", style=discord.ButtonStyle.primary)
    share.callback = self.share
    controls.add_item(share)
    if image.jump_url:
      controls.add_item(discord.ui.Button(label="Revisit Original", url=image.jump_url))
    menu = discord.ui.Select(
      placeholder=f"Card {index + 1} of {len(keys)}",
      options=[
        discord.SelectOption(label=f"{number}/{len(keys)} · {TITLES[k]}", value=k, default=k == key)
        for number, k in enumerate(keys, 1)
      ],
    )

    async def select(interaction):
      await self.navigate(menu.values[0], interaction)

    menu.callback = select
    container.add_separator()
    container.add_item(discord.ui.ActionRow(menu))
    container.add_item(controls)
    self.add_item(container)

  async def interaction_check(self, interaction):
    if interaction.user.id == self.session.owner_id:
      return True
    await interaction.response.send_message(
      embed=notice_embed("Open your own recap with `/wrapped`."), ephemeral=True
    )
    return False

  async def navigate(self, target, interaction):
    await interaction.response.defer()
    async with self.session.lock:
      if self.session.view is not self:
        return
      pages = await self.session.pages(interaction.user)
      if not pages:
        await self.session.close(interaction)
        return
      await self.session.show(interaction, pages, target if target in pages else next(iter(pages)))

  async def share(self, interaction):
    await interaction.response.defer(ephemeral=True, invisible=False)
    async with self.session.lock:
      if self.session.view is not self:
        return await interaction.followup.send(
          embed=notice_embed("Choose Share This Card on the current card."), ephemeral=True
        )
      pages = await self.session.pages(interaction.user)
      if self.key not in pages:
        return await interaction.followup.send(
          embed=notice_embed("This card is no longer available to share."), ephemeral=True
        )
      channel, member = interaction.channel, interaction.user
      if not can_share(channel, member):
        return await interaction.followup.send(
          embed=notice_embed("Open your recap in a crew-visible channel where you and AGIMUS can post."),
          ephemeral=True,
        )
      image = await prepare_card(self.session.scan, member, self.key, pages[self.key])
      if image is None or image.stamp != self.stamp:
        return await interaction.followup.send(
          embed=notice_embed("This card has changed. Reopen it before sharing."), ephemeral=True
        )
      if (
        not can_share(channel, member) or (await self.session.pages(member)).get(self.key) != pages[self.key]
      ):
        return await interaction.followup.send(
          embed=notice_embed("This card is no longer available to share here."), ephemeral=True
        )
      container = image.container(self.session.scan["recap_year"], member)
      if image.jump_url:
        container.add_separator()
        container.add_item(discord.ui.ActionRow(discord.ui.Button(label="Revisit Original", url=image.jump_url)))
      public = discord.ui.DesignerView(container, store=False)
      await channel.send(view=public, file=image.file(), allowed_mentions=discord.AllowedMentions.none())
      await interaction.followup.send(
        embed=notice_embed("Card shared.", color=discord.Color.green()), ephemeral=True
      )


def can_share(channel, member):
  if not public_source(channel):
    return False
  owner, bot_perms = channel.permissions_for(member), channel.permissions_for(member.guild.me)
  send = "send_messages_in_threads" if isinstance(channel, discord.Thread) else "send_messages"
  return (
    owner.view_channel
    and owner.attach_files
    and getattr(owner, send)
    and getattr(bot_perms, send)
    and bot_perms.attach_files
  )


@bot.slash_command(name="wrapped", description="Open your private AGIMUS Wrapped recap.")
async def wrapped(ctx: discord.ApplicationContext):
  await ctx.defer(ephemeral=True)
  if ctx.guild is None or ctx.guild != getattr(bot, "current_guild", None):
    return await ctx.followup.send(embed=notice_embed("Open your recap aboard The Hood."), ephemeral=True)
  if not await db_get_current_xp_enabled_value(ctx.author.id):
    return await ctx.followup.send(
      embed=notice_embed("Wrapped is available to crew with XP enabled in `/settings`."), ephemeral=True
    )
  year = config["commands"]["wrapped"]["year"]
  scan = await storage.latest_scan(ctx.guild.id, year)
  if not scan:
    return await ctx.followup.send(
      embed=notice_embed(
        f"The {year} Wrapped recap hasn’t been published yet.", color=discord.Color.blurple()
      ),
      ephemeral=True,
    )
  session = WrappedSession(scan, ctx.author)
  pages = await session.pages(ctx.author)
  if not pages:
    return await ctx.followup.send(
      embed=notice_embed(f"No recorded activity for your {scan['recap_year']} recap."), ephemeral=True
    )
  await session.show(ctx.interaction, pages, next(iter(pages)))
