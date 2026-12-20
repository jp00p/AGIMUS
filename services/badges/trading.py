import json

from queries.badge_instances import db_get_user_badge_instances
from queries.wishlists import db_get_wishlist_matches
from queries.trade import db_get_trade_offered_badge_instances, db_get_trade_requested_badge_instances

#   ___ ___         .__
#  /   |   \   ____ |  | ______   ___________  ______
# /    ~    \_/ __ \|  | \____ \_/ __ \_  __ \/  ___/
# \    Y    /\  ___/|  |_|  |_> >  ___/|  | \/\___ \
#  \___|_  /  \___  >____/   __/ \___  >__|  /____  >
#        \/       \/     |__|        \/           \/
async def does_trade_contain_badges(active_trade) -> bool:
  """
  Returns True if the trade has at least one badge in either the offered or requested list.
  """
  offered_instances = await db_get_trade_offered_badge_instances(active_trade)
  requested_instances = await db_get_trade_requested_badge_instances(active_trade)

  return bool(offered_instances or requested_instances)

async def get_offered_and_requested_badge_names(active_trade):
  offered_badges = await db_get_trade_offered_badge_instances(active_trade)
  offered_badge_names = "None"
  if offered_badges:
    offered_badge_names = "\n".join([f"* {b['badge_name']}" for b in offered_badges])

  requested_badges = await db_get_trade_requested_badge_instances(active_trade)
  requested_badge_names = "None"
  if requested_badges:
    requested_badge_names = "\n".join([f"* {b['badge_name']}" for b in requested_badges])

  return offered_badge_names, requested_badge_names


async def trade_badge_choices(actor_id, partner_id, tier, side, *, matches=False, draft=None):
  """Return selectable instances in the same order as the owners' badge collections."""
  owner, recipient = (actor_id, partner_id) if side == "offer" else (partner_id, actor_id)
  inventory = await db_get_user_badge_instances(owner, prestige=tier)
  other = await db_get_user_badge_instances(recipient, prestige=tier)
  owned_names = {row["badge_filename"] for row in other}
  existing = set()
  if draft:
    query = db_get_trade_offered_badge_instances if side == "offer" else db_get_trade_requested_badge_instances
    existing = {row["badge_instance_id"] for row in await query(draft)}
  wanted = None
  if matches:
    rows = await db_get_wishlist_matches(str(actor_id), tier)
    match = next((row for row in rows if str(row["match_discord_id"]) == str(partner_id)), {})
    field = "badge_ids_they_want_that_you_have" if side == "offer" else "badge_ids_you_want_that_they_have"
    wanted = set(json.loads(match.get(field) or "[]"))
  return [(row["badge_name"], row["badge_instance_id"]) for row in inventory
          if not row["special"] and row["badge_filename"] not in owned_names
          and row["badge_instance_id"] not in existing and (wanted is None or row["badge_info_id"] in wanted)]
