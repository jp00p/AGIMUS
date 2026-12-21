"""Build the annual Tongo statement from dated receipts and legacy account records."""

import re
from collections import defaultdict

from queries.tongo_payouts import DIVIDEND_REWARDS
from utils.string_utils import escape_discord_formatting

_MENTION = re.compile(r"<@!?(\d+)>")
_OVERRIDE = re.compile(
  r"\*\*(.+)\*\* has redeemed \*\*([0-9]+)\*\* Dividends and the use of a \*\*Ferengi Crystal Replicator Override!\*\*"
)
_NAMED = re.compile(
  r"\*\*(.+)\*\* has redeemed \*\*([0-9]+)\*\* Dividends and received a \*\*((?:Crystal )?Pattern Buffer|Guaranteed Wishlist Badge)!\*\*"
)


def add_amount(amounts, key, quantity, cost):
  line = amounts.setdefault(key, [0, 0])
  line[0] += quantity
  line[1] += cost


def record_owner(owners, name, uid):
  # A shared or reused display name stays ambiguous regardless of scan order.
  if owners.setdefault(name, uid) != uid:
    owners[name] = None


def collect_receipt(message, receipts):
  if message.webhook_id or len(message.embeds) != 1:
    return
  embed = message.embeds[0]
  if embed.title != "Dividends Redeemed!" or not embed.description:
    return
  parts = embed.description.split("\n\n")
  override = _OVERRIDE.fullmatch(parts[0])
  if override and len(parts) > 1:
    recipients = set(_MENTION.findall(parts[-1]))
    if len(recipients) == 1:
      uid = recipients.pop()
      record_owner(receipts["owners"], override[1], uid)
      add_amount(receipts["overrides"], uid, 1, int(override[2]))
  elif len(parts) >= 2 and (named := _NAMED.fullmatch(parts[1])):
    reward = "buffer" if named[3].endswith("Pattern Buffer") else "wishlist"
    amounts = receipts["named"].setdefault(named[1], {})
    add_amount(amounts, reward, 1, int(named[2]))


async def apply_receipts(db, guild, checkpoints, spending):
  by_user = defaultdict(dict)
  named = defaultdict(dict)
  owners = {}
  for receipts in checkpoints:
    for uid, (quantity, cost) in receipts["overrides"].items():
      add_amount(by_user[uid], "replication", quantity, cost)
    for name, uid in receipts["owners"].items():
      record_owner(owners, name, uid)
    for name, amounts in receipts["named"].items():
      for reward, (quantity, cost) in amounts.items():
        add_amount(named[name], reward, quantity, cost)

  if named:
    # Registration and nickname changes record the Discord ID alongside the display
    # name. Mention-bearing override announcements also establish historical names.
    await db.execute("""
      SELECT discord_id AS uid, name FROM users WHERE name IS NOT NULL
      UNION ALL SELECT user_discord_id, old_alias FROM user_aliases
      UNION ALL SELECT user_discord_id, new_alias FROM user_aliases
    """)
    for row in await db.fetchall():
      name = escape_discord_formatting(row["name"])
      if name in named:
        record_owner(owners, name, str(row["uid"]))
    # A current nickname alone cannot establish who used it before the ledger.
    for member in guild.members:
      name = escape_discord_formatting(member.display_name)
      if name in owners:
        record_owner(owners, name, str(member.id))
    for name, amounts in named.items():
      uid = owners.get(name)
      if uid:
        for reward, (quantity, cost) in amounts.items():
          add_amount(by_user[uid], reward, quantity, cost)
        spending[uid]["matched_by_name"] = True

  for uid, amounts in by_user.items():
    apply_earlier_purchases(spending[uid], amounts)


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


def apply_earlier_purchases(statement, amounts):
  # Older announcements preceded the debit. A known balance that cannot cover
  # the receipts establishes quantities only, without favoring one reward type.
  cost = sum(spent for _, spent in amounts.values())
  balance = statement["unitemized"]
  priced = balance is None or balance >= cost
  if priced and balance is not None:
    statement["unitemized"] -= cost
  for reward, (quantity, spent) in amounts.items():
    if reward == "wishlist":
      # The badge grant and its Discord announcement describe the same reward.
      statement["earlier_wishlists"] = max(0, statement["earlier_wishlists"] - quantity)
    if priced:
      add_amount(statement["purchases"], reward, quantity, spent)
    else:
      key = {"buffer": "earlier_buffers", "wishlist": "earlier_wishlists", "replication": "earlier_overrides"}[reward]
      statement[key] = statement.get(key, 0) + quantity


def has_spending(statement):
  return bool(
    statement
    and (
      statement["purchases"]
      or statement["unitemized"]
      or statement.get("earlier_buffers")
      or statement["earlier_wishlists"]
      or statement["earlier_overrides"]
    )
  )


def spend_details(statement):
  """Produce the same monetary totals, item labels and coverage notes for PNG and alt text."""
  statement = statement or empty_statement()
  unitemized = statement["unitemized"]
  incomplete = unitemized is None or unitemized > 0
  unpriced = {
    "buffer": statement.get("earlier_buffers", 0),
    "wishlist": statement["earlier_wishlists"],
    "replication": statement["earlier_overrides"],
  }
  total = sum(spent for _, spent in statement["purchases"].values()) + (unitemized or 0)
  label = "Recorded Dividends Spent" if unitemized is None else "Dividends Spent"
  rows = []
  for key, reward in DIVIDEND_REWARDS.items():
    quantity, spent = statement["purchases"].get(key, (0, 0))
    granted = quantity + unpriced[key]
    qty_text = f"{granted:,}" if granted or not incomplete else "—"
    if unpriced[key] and quantity:
      spend_text = f"{spent:,}+"
    elif unpriced[key] or (not quantity and incomplete):
      spend_text = "-"
    else:
      spend_text = f"{spent:,}"
    rows.append((reward["label"], qty_text, spend_text))

  notes = []
  if unitemized:
    notes.append(f"{unitemized:,} dividend{'s' if unitemized != 1 else ''} without an itemized receipt.")
  elif statement.get("matched_by_name"):
    notes.append("Earlier receipts matched by display name.")
  elif incomplete:
    notes.append("Earlier purchases may be missing receipts.")
  legend = []
  if any("—" in row[1:] for row in rows):
    legend.append("— means unknown.")
  if any(amount.endswith("+") for _, _, amount in rows):
    legend.append("+ marks a partial amount.")
  if unitemized and statement.get("matched_by_name"):
    legend.append("Older receipts matched by name.")
  if legend:
    notes.append(" ".join(legend))
  return label, total, rows, notes
