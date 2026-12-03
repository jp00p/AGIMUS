"""Build the annual Tongo statement from dated receipts and legacy account records."""

import re
from collections import defaultdict

from queries.tongo_payouts import DIVIDEND_REWARDS

# The old replicator announcement identified its recipient in the final paragraph.
_OVERRIDE_PRICE = re.compile(
  r"\*\* has redeemed \*\*([0-9]+)\*\* Dividends and the use of a \*\*Ferengi Crystal Replicator Override!\*\*$"
)
_MEMBER_MENTION = re.compile(r"<@!?(\d+)>")


def earlier_override(message):
  if message.webhook_id or len(message.embeds) != 1:
    return None
  embed = message.embeds[0]
  if embed.title != "Dividends Redeemed!" or not embed.description:
    return None
  first, _, remainder = embed.description.partition("\n\n")
  price = _OVERRIDE_PRICE.search(first)
  recipients = set(_MEMBER_MENTION.findall(remainder.rpartition("\n\n")[2]))
  if not price or len(recipients) != 1:
    return None
  return recipients.pop(), int(price[1])


def empty_statement():
  return {"purchases": {}, "unitemized": None, "earlier_wishlists": 0, "earlier_overrides": 0}


async def statements(db, period, user_id=None):
  """Limit every dated source to the published cutoff, including on-demand upgrades."""
  start, end = period
  uid = str(user_id) if user_id is not None else None
  result = defaultdict(empty_statement)
  await db.execute(
    """
    SELECT user_discord_id AS uid, reward_type, COUNT(*) AS quantity, SUM(cost) AS spent
      FROM tongo_dividend_redemptions
     WHERE redeemed_at >= FROM_UNIXTIME(%s) AND redeemed_at < FROM_UNIXTIME(%s)
       AND (%s IS NULL OR user_discord_id = %s)
     GROUP BY user_discord_id, reward_type
  """,
    (start, end, uid, uid),
  )
  for row in await db.fetchall():
    result[row["uid"]]["purchases"][row["reward_type"]] = [row["quantity"], int(row["spent"])]

  # Lifetime balances can establish unitemized annual spend only when all
  # possible unitemized debits fall inside the reporting window.
  await db.execute(
    """
    SELECT d.user_discord_id AS uid, d.lifetime_earned - d.current_balance AS lifetime_spent,
           (d.created_at >= FROM_UNIXTIME(%s) AND d.updated_at < FROM_UNIXTIME(%s)) AS in_period,
           (SELECT COALESCE(SUM(r.cost), 0) FROM tongo_dividend_redemptions r
             WHERE r.user_discord_id = d.user_discord_id) AS lifetime_itemized
      FROM tongo_dividends d
     WHERE d.created_at < FROM_UNIXTIME(%s) AND d.updated_at >= FROM_UNIXTIME(%s)
       AND (%s IS NULL OR d.user_discord_id = %s)
  """,
    (start, end, end, start, uid, uid),
  )
  for row in await db.fetchall():
    difference = int(row["lifetime_spent"] - row["lifetime_itemized"])
    if difference == 0 or (row["in_period"] and difference > 0):
      result[row["uid"]]["unitemized"] = difference

  # Earlier wishlist grants identify the recipient and instance, but do not
  # record the amount charged. A modern grant already has an itemized receipt.
  await db.execute(
    """
    SELECT h.to_user_id AS uid, COUNT(DISTINCT h.badge_instance_id) AS quantity
      FROM badge_instance_history h
     WHERE h.event_type = 'dividend_reward' AND h.to_user_id IS NOT NULL
       AND h.occurred_at >= FROM_UNIXTIME(%s) AND h.occurred_at < FROM_UNIXTIME(%s)
       AND (%s IS NULL OR h.to_user_id = %s)
       AND NOT EXISTS (
         SELECT 1 FROM tongo_dividend_redemptions r WHERE r.badge_instance_id = h.badge_instance_id
       )
     GROUP BY h.to_user_id
  """,
    (start, end, uid, uid),
  )
  for row in await db.fetchall():
    result[row["uid"]]["earlier_wishlists"] = row["quantity"]
  return result


def add_earlier_overrides(statement, quantity, cost):
  unitemized = statement["unitemized"]
  if unitemized is not None:
    if cost > unitemized:
      # The old bot announced the grant before debiting the balance. When the
      # balance cannot support that charge, only the granted reward is known.
      statement["earlier_overrides"] += quantity
      return
    statement["unitemized"] -= cost
  purchase = statement["purchases"].setdefault("replication", [0, 0])
  purchase[0] += quantity
  purchase[1] += cost


def has_spending(statement):
  return bool(
    statement
    and (
      statement["purchases"]
      or statement["unitemized"]
      or statement["earlier_wishlists"]
      or statement["earlier_overrides"]
    )
  )


def spend_details(statement):
  """Produce the same monetary totals, item labels and coverage notes for PNG and alt text."""
  statement = statement or empty_statement()
  rows = [
    (reward["label"], *statement["purchases"].get(key, (0, 0))) for key, reward in DIVIDEND_REWARDS.items()
  ]
  unitemized = statement["unitemized"]
  total = sum(spent for _, _, spent in rows) + (unitemized or 0)
  label = "Recorded Dividends Spent" if unitemized is None else "Dividends Spent"
  notes = []
  if unitemized:
    notes.append(f"{unitemized:,} dividend{'s' if unitemized != 1 else ''} without an itemized receipt.")
  elif unitemized is None:
    notes.append("Earlier purchases may be missing receipts.")
  grants = []
  for key, singular in (
    ("earlier_wishlists", "wishlist grant"),
    ("earlier_overrides", "replicator override"),
  ):
    qty = statement[key]
    if qty:
      grants.append(f"{qty:,} earlier {singular}{'s' if qty != 1 else ''}")
  if grants:
    notes.append("No price on file for " + " and ".join(grants) + ".")
  return label, total, rows, notes
