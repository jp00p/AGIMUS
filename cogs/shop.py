import json

import discord
from colorama import Style, Fore
from discord.ext import commands

from cogs.profile import (
  db_get_user_profile_styles_from_inventory,
  db_get_user_profile_stickers_from_inventory,
  db_get_user_profile_photos_from_inventory
)
from common.config_utils import config
from common.db import get_user
from common.logs import logger
from queries.jackpot import set_player_score
from utils.database import AgimusDB
from views.shop import ShopView


# cogs.shop


#   _________.__                  _________                
#  /   _____/|  |__   ____ ______ \_   ___ \  ____   ____  
#  \_____  \ |  |  \ /  _ \\____ \/    \  \/ /  _ \ / ___\ 
#  /        \|   Y  (  <_> )  |_> >     \___(  <_> ) /_/  >
# /_______  /|___|  /\____/|   __/ \______  /\____/\___  / 
#         \/      \/       |__|           \/      /_____/  
class Shop(commands.Cog):
  def __init__(self, bot):
    self.bot = bot

    with open(config["commands"]["shop"]["data"], "r") as f:
      self.shop_data = json.load(f)

  shop = discord.SlashCommandGroup("shop", "Commands for purchasing `/profile` items")

  def _get_items_for_category(self, category: str) -> list[dict]:
    raw = self.shop_data[category]
    out: list[dict] = []
    for row in raw:
      out.append({
        "name": row["name"],
        "preview_url": row.get("preview_url"),
        "price": row.get("price"),
        "id": row.get("id")
      })
    return out

  async def _get_owned_names(self, category: str, user_id: int) -> set[str]:
    if category == "photos":
      rows = await db_get_user_profile_photos_from_inventory(user_id)
      return {r["item_name"] for r in rows}
    if category == "stickers":
      rows = await db_get_user_profile_stickers_from_inventory(user_id)
      return {r["item_name"] for r in rows}
    if category == "styles":
      rows = await db_get_user_profile_styles_from_inventory(user_id)
      return {r["item_name"] for r in rows}
    if category == "roles":
      return set()
    raise ValueError(f"Unknown shop category: {category}")

  async def _role_is_owned(self, user_id: int) -> bool:
    user = await get_user(user_id)
    return bool(user and user.get("high_roller"))

  async def _fire_purchase(
    self,
    *,
    interaction: discord.Interaction,
    category: str,
    item: dict,
    owned_names: set[str]
  ) -> dict:
    player = await get_user(interaction.user.id)
    if not player:
      return {"success": False, "notice": "❌ Player record not found."}

    cost = 0
    if category in ("photos", "stickers"):
      cost = 100 if category == "photos" else 25
    else:
      cost = int(item["price"])

    if player["score"] < cost:
      return {"success": False, "notice": f"❌ You need `{cost:,} points` to buy that item!"}

    name = item["name"]

    if category == "photos":
      if name in owned_names:
        return {"success": False, "notice": None, "reason": "already_owned"}
      await purchase_player_photo(interaction.user, name)
      await set_player_score(interaction.user, -cost)
      return {"success": True, "notice": f"Purchased **{name}**. Use `/profile set photo:` to apply it. 🎉"}

    if category == "stickers":
      if name in owned_names:
        return {"success": False, "notice": None, "reason": "already_owned"}
      await purchase_player_sticker(interaction.user, name)
      await set_player_score(interaction.user, -cost)
      return {"success": True, "notice": f"Purchased **{name}**. Use `/profile set sticker:` to apply it. 🎉"}

    if category == "styles":
      if name in owned_names:
        return {"success": False, "notice": None, "reason": "already_owned"}
      await purchase_player_style(interaction.user, name)
      await set_player_score(interaction.user, -cost)
      return {"success": True, "notice": f"Purchased **{name}**. Use `/profile set style:` to apply it. 🎉"}

    if category == "roles":
      if await self._role_is_owned(interaction.user.id):
        return {"success": False, "notice": None, "reason": "already_owned"}

      await update_player_role(interaction.user, item)
      await set_player_score(interaction.user, -cost)
      return {"success": True, "notice": f"Purchased **{name}**. Use `/profile display` to check it out. 🎉"}

    raise ValueError(f"Unknown shop category: {category}")

  @shop.command(name="photos", description="Shop for Profile photos!")
  async def photos(self, ctx: discord.ApplicationContext):
    await ctx.defer(ephemeral=True)
    view = ShopView(cog=self, category="photos", user=ctx.user)
    await view.start(ctx)

  @shop.command(name="stickers", description="Shop for profile stickers!")
  async def stickers(self, ctx: discord.ApplicationContext):
    await ctx.defer(ephemeral=True)
    view = ShopView(cog=self, category="stickers", user=ctx.user)
    await view.start(ctx)

  @shop.command(name="roles", description="Shop for Profile Roles!")
  async def roles(self, ctx: discord.ApplicationContext):
    await ctx.defer(ephemeral=True)
    view = ShopView(cog=self, category="roles", user=ctx.user)
    await view.start(ctx)

  @shop.command(name="styles", description="Shop for Profile PADD Styles!")
  async def styles(self, ctx: discord.ApplicationContext):
    await ctx.defer(ephemeral=True)
    view = ShopView(cog=self, category="styles", user=ctx.user)
    await view.start(ctx)


# ________ __________    ___ ___         .__                              
# \______ \\______   \  /   |   \   ____ |  | ______   ___________  ______
#  |    |  \|    |  _/ /    ~    \_/ __ \|  | \____ \_/ __ \_  __ \/  ___/
#  |    `   \    |   \ \    Y    /\  ___/|  |_|  |_> >  ___/|  | \/\___ \ 
# /_______  /______  /  \___|_  /  \___  >____/   __/ \___  >__|  /____  >
#         \/       \/         \/       \/     |__|        \/           \/ 
async def purchase_player_photo(user: discord.Member | discord.User, photo_name: str):
  logger.info(
    f"Granting user {Style.BRIGHT}{user.display_name}{Style.RESET_ALL} new Profile PADD Photo: {Fore.CYAN}{photo_name}{Fore.RESET}"
  )
  async with AgimusDB() as db:
    sql = "INSERT INTO profile_inventory (user_discord_id, item_category, item_name) VALUES (%s, %s, %s)"
    vals = (str(user.id), "photo", photo_name)
    await db.execute(sql, vals)


async def purchase_player_sticker(user: discord.Member | discord.User, sticker_name: str):
  logger.info(
    f"Granting user {Style.BRIGHT}{user.display_name}{Style.RESET_ALL} new Profile PADD Sticker: {Fore.CYAN}{sticker_name}{Fore.RESET}"
  )
  async with AgimusDB() as db:
    sql = "INSERT INTO profile_inventory (user_discord_id, item_category, item_name) VALUES (%s, %s, %s)"
    vals = (str(user.id), "sticker", sticker_name)
    await db.execute(sql, vals)


async def purchase_player_style(user: discord.Member | discord.User, style_name: str):
  logger.info(
    f"Granting user {Style.BRIGHT}{user.display_name}{Style.RESET_ALL} new Profile PADD Style: {Fore.CYAN}{style_name}{Fore.RESET}"
  )
  async with AgimusDB() as db:
    sql = "INSERT INTO profile_inventory (user_discord_id, item_category, item_name) VALUES (%s, %s, %s)"
    vals = (str(user.id), "style", style_name)
    await db.execute(sql, vals)


async def update_player_role(user: discord.Member, role: dict):
  logger.info(
    f"Updating user {Style.BRIGHT}{user.id}{Style.RESET_ALL} with new role: {Fore.CYAN}{role['name']}{Fore.RESET}"
  )

  if role["name"] == "High Roller":
    await add_high_roller(str(user.id))

  role_id = int(role["id"])
  guild_role = user.guild.get_role(role_id)
  if guild_role and guild_role not in user.roles:
    await user.add_roles(guild_role)


async def add_high_roller(discord_id: str):
  async with AgimusDB() as db:
    sql = "UPDATE users SET high_roller = 1 WHERE discord_id = %s"
    vals = (str(discord_id),)
    await db.execute(sql, vals)
