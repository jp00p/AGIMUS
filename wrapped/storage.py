"""Published recap snapshots and lazy, versioned card-image cache."""

import json

from utils.database import AgimusDB
from wrapped.dividends import statements
from wrapped.sources import year_start

# The first overlay used this identifier in snapshots and channel checkpoints.
_LEGACY_TOP_POST = "maneuver"


def target_lock_source(record):
  return record.get("target_lock") or record.get(_LEGACY_TOP_POST)


async def latest_scan(guild_id, year):
  async with AgimusDB(dictionary=True) as db:
    await db.execute(
      """
      SELECT id, recap_year, cutoff FROM wrapped_scans
       WHERE guild_id = %s AND recap_year = %s AND published_at IS NOT NULL
       ORDER BY id DESC LIMIT 1
    """,
      (guild_id, year),
    )
    return await db.fetchone()


async def recap(scan_id, uid):
  async with AgimusDB(dictionary=True) as db:
    await db.execute(
      """
      SELECT r.facts, s.channel_totals, s.recap_year, s.cutoff,
             IF(u.log_messages AND h.id IS NOT NULL, r.translator, NULL) AS words
        FROM wrapped_recaps r JOIN wrapped_scans s ON s.id = r.scan_id
        JOIN users u ON u.discord_id = %s
        LEFT JOIN message_history h ON h.id = r.word_anchor AND h.user_discord_id = u.discord_id
       WHERE r.scan_id = %s AND r.user_id = %s AND u.xp_enabled AND s.published_at IS NOT NULL
    """,
      (str(uid), scan_id, uid),
    )
    row = await db.fetchone()
    if not row:
      return None
    result = {
      key: json.loads(row[key]) if row[key] is not None else None
      for key in ("facts", "channel_totals", "words")
    }
    facts = result["facts"]
    if "dividends" not in facts:
      period = (int(year_start(row["recap_year"]).timestamp()), row["cutoff"])
      facts["dividends"] = (await statements(db, period, uid)).get(str(uid), {})
      if previous := facts.pop(_LEGACY_TOP_POST, None):
        facts.setdefault("target_lock", previous)
      await db.execute(
        """
        UPDATE wrapped_recaps SET facts = %s
         WHERE scan_id = %s AND user_id = %s AND NOT JSON_CONTAINS_PATH(facts, 'one', '$.dividends')
      """,
        (json.dumps(facts), scan_id, uid),
      )
  return result


async def get_image(scan_id, uid, card, fingerprint):
  async with AgimusDB() as db:
    await db.execute(
      """
      SELECT png FROM wrapped_card_images
       WHERE scan_id = %s AND user_id = %s AND card = %s AND fingerprint = %s
    """,
      (scan_id, uid, card, fingerprint),
    )
    row = await db.fetchone()
  return row[0] if row else None


async def store_image(scan_id, uid, card, fingerprint, png):
  # A concurrent refresh/opt-out may have removed the source after rendering.
  # Bind hex text so the driver never needs to escape arbitrary PNG bytes.
  async with AgimusDB() as db:
    await db.execute(
      """
      INSERT INTO wrapped_card_images (scan_id, user_id, card, fingerprint, png)
      SELECT r.scan_id, r.user_id, %s, incoming.stamp, incoming.image_bytes
        FROM wrapped_recaps r JOIN users u ON u.discord_id = %s
        CROSS JOIN (SELECT %s AS stamp, UNHEX(%s) AS image_bytes) AS incoming
       WHERE r.scan_id = %s AND r.user_id = %s AND u.xp_enabled
         AND (%s <> 'translator' OR (u.log_messages AND r.translator IS NOT NULL
           AND EXISTS (SELECT 1 FROM message_history h WHERE h.id = r.word_anchor AND h.user_discord_id = u.discord_id)))
      ON DUPLICATE KEY UPDATE fingerprint = incoming.stamp, png = incoming.image_bytes
    """,
      (card, str(uid), fingerprint, png.hex(), scan_id, uid, card),
    )
