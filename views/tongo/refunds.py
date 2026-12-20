"""Administrator controls for refunding outstanding Tongo wagers."""
import discord

from queries.tongo import db_refund_tongo_players
from views.tongo.game import TongoCard


class ManageTongoGamesView(discord.ui.DesignerView):
  def __init__(self, game_id, candidates, guild):
    super().__init__(timeout=120)
    self.game_id = game_id
    self.candidates = candidates
    self.guild = guild
    self.page = 0
    self.selected_ids = set()
    self.player_select = discord.ui.Select(placeholder="Select players to remove and refund", min_values=0)
    self.player_select.callback = self.select_players
    self.previous = discord.ui.Button(label="Previous")
    self.previous.callback = self.previous_page
    self.following = discord.ui.Button(label="Next")
    self.following.callback = self.next_page
    self.confirm = discord.ui.Button(label="Confirm Removal", style=discord.ButtonStyle.danger)
    self.confirm.callback = self.confirm_removal
    container = TongoCard(
      title=f"Manage Tongo Game Players #{game_id}",
      description="Remove selected players and return their remaining wagers from this game.",
      color=discord.Color.teal()
    ).container()
    container.add_separator()
    container.add_row(self.player_select)
    if len(candidates) > 25:
      container.add_row(self.previous, self.following, self.confirm)
    else:
      container.add_row(self.confirm)
    self.add_item(container)
    self.show_page()

  def show_page(self):
    start = self.page * 25
    self.page_ids = self.candidates[start:start + 25]
    options = []
    for uid in self.page_ids:
      member = self.guild.get_member(int(uid))
      label = member.display_name if member else f"User {uid}"
      options.append(discord.SelectOption(label=label, value=uid, description=uid, default=uid in self.selected_ids))
    self.player_select.options = options
    self.player_select.max_values = len(options)
    self.previous.disabled = start == 0
    self.following.disabled = start + 25 >= len(self.candidates)
    self.confirm.label = f"Confirm Removal ({len(self.selected_ids)})"

  async def select_players(self, interaction):
    self.selected_ids.difference_update(self.page_ids)
    self.selected_ids.update(self.player_select.values)
    self.show_page()
    await interaction.response.edit_message(view=self)

  async def previous_page(self, interaction):
    self.page = max(0, self.page - 1)
    self.show_page()
    await interaction.response.edit_message(view=self)

  async def next_page(self, interaction):
    self.page = min((len(self.candidates) - 1) // 25, self.page + 1)
    self.show_page()
    await interaction.response.edit_message(view=self)

  async def confirm_removal(self, interaction):
    if not self.selected_ids:
      return await interaction.response.send_message(view=TongoCard(title="Select At Least One Player.").view(), ephemeral=True)

    await interaction.response.defer()
    refund = await db_refund_tongo_players(self.game_id, list(self.selected_ids))
    if refund.status == "closed":
      description = "This game is already settling or closed to refunds."
    elif refund.status == "conflict":
      description = (
        f"Badge instance #{refund.conflict_instance} has an ownership conflict. "
        "The selected players and all their wagers were left intact."
      )
    elif refund.counts:
      description = "\n".join(f"<@{uid}> — {count} badge(s) returned" for uid, count in refund.counts.items())
      if len(description) > 3900:
        description = f"Processed {len(refund.counts)} players and returned {sum(refund.counts.values())} badges."
    else:
      description = "These players have already been removed and have no outstanding wagers."

    await interaction.edit_original_response(
      view=TongoCard(title=f"Tongo Game #{self.game_id} Refunds", description=description, color=discord.Color.orange()).view()
    )
    self.stop()
