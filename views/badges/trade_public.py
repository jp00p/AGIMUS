import io

import discord

from views.shared.components import BadgeContainer, badge_metadata
from views.badges.public import OpenBadgeHub
from queries.crystal_instances import db_get_attuned_crystals
from queries.trade import db_get_trade_offered_badge_instances, db_get_trade_requested_badge_instances
from rendering.badges.slots import generate_badge_preview
from services.badges.prestige import PRESTIGE_TIERS
from views.badges.trade_review import _trade_color_ok, _pick_active_crystal


def _build_file_from_bytes(file_bytes: bytes | None, filename: str) -> discord.File | None:
  if not file_bytes or not filename:
    return None
  fp = io.BytesIO(file_bytes)
  try:
    fp.seek(0)
  except Exception:
    pass
  return discord.File(fp=fp, filename=filename)


async def _try_build_badge_preview_bytes(
  *,
  owner_id: str,
  badge: dict,
  badge_instance_id: int,
  crystal: dict | None
) -> tuple[bytes | None, str | None]:
  if not owner_id or not badge_instance_id or not badge:
    return None, None

  try:
    file, _url = await generate_badge_preview(
      owner_id,
      badge,
      crystal=crystal,
      theme=None,
      disable_overlays=True
    )
    if not file:
      return None, None

    filename = getattr(file, "filename", None)
    fp = getattr(file, "fp", None)
    if not filename or not fp:
      return None, None

    try:
      fp.seek(0)
    except Exception:
      pass

    data = fp.read()
    if not data:
      return None, None

    ext = "png"
    try:
      if "." in filename:
        ext = filename.rsplit(".", 1)[-1].lower() or "png"
    except Exception:
      ext = "png"

    safe_name = f"badge_preview.{ext}"
    return data, safe_name
  except Exception:
    return None, None


async def _build_badge_meta_for_public(
  instances: list[dict],
  *,
  owner_id: str
) -> list[dict]:
  out: list[dict] = []

  for b in (instances or []):
    badge_instance_id = int(b.get("badge_instance_id") or 0)
    badge_name = b.get("badge_name") or "Unknown Badge"

    crystals = []
    try:
      crystals = await db_get_attuned_crystals(badge_instance_id, include_mixed=True)
    except Exception:
      crystals = []

    crystal_count = len(crystals or [])
    slotted = _pick_active_crystal(crystals, active_crystal_id=b.get("active_crystal_id"))

    preview_bytes, preview_filename = await _try_build_badge_preview_bytes(
      owner_id=owner_id,
      badge=b,
      badge_instance_id=badge_instance_id,
      crystal=slotted
    )

    out.append({
      "badge_instance_id": badge_instance_id,
      "badge_name": badge_name,
      "crystal_count": crystal_count,
      "thumb_bytes": preview_bytes,
      "thumb_filename": f"badge_{len(out) + 1}_{preview_filename}" if preview_filename else None
    })

  return out


async def public_summary(guild, max_badges, active_trade: dict, *, mode: str) -> tuple[discord.ui.DesignerView, list[discord.File]]:
  """
  Builds a simple public DesignerView summary (Offered/Requested) using Sections + thumbnails.
  mode: "offered" or "requested"
  """
  requestee = await guild.fetch_member(active_trade["requestee_id"])
  requestor = await guild.fetch_member(active_trade["requestor_id"])
  prestige_tier = PRESTIGE_TIERS[active_trade["prestige_level"]]

  if mode == "offered":
    title = "Offered"
    subtitle = f"{prestige_tier} badges offered by **{requestor.display_name}** to **{requestee.display_name}**"
    instances = await db_get_trade_offered_badge_instances(active_trade)
    owner_id = str(active_trade.get("requestor_id") or "")
  else:
    title = "Requested"
    subtitle = f"{prestige_tier} badges requested from **{requestee.display_name}** by **{requestor.display_name}**"
    instances = await db_get_trade_requested_badge_instances(active_trade)
    owner_id = str(active_trade.get("requestee_id") or "")

  badges = await _build_badge_meta_for_public(instances, owner_id=owner_id)

  view = discord.ui.DesignerView(timeout=None, store=False)

  container = BadgeContainer(color=_trade_color_ok().value)
  container.add_item(discord.ui.TextDisplay(f"# {title}"))
  container.add_item(discord.ui.TextDisplay(subtitle))
  container.add_item(discord.ui.Separator())

  files: list[discord.File] = []
  rendered_any = False

  for b in (badges or [])[:max_badges]:
    badge_name = b.get("badge_name") or "Unknown Badge"
    crystal_count = int(b.get("crystal_count") or 0)

    thumb_bytes = b.get("thumb_bytes")
    thumb_name = b.get("thumb_filename")
    has_thumb = bool(thumb_bytes and thumb_name)

    if has_thumb:
      dfile = _build_file_from_bytes(thumb_bytes, thumb_name)
      if dfile:
        files.append(dfile)

    if not has_thumb:
      container.add_item(discord.ui.TextDisplay(badge_metadata(badge_name)))
      if crystal_count:
        container.add_item(discord.ui.TextDisplay(f"Attuned Crystals: {crystal_count}"))
      rendered_any = True
      continue

    section = discord.ui.Section(
      discord.ui.TextDisplay(badge_metadata(badge_name))
    )

    if crystal_count > 0:
      section.add_item(discord.ui.TextDisplay(
        f"Attuned Crystals: {crystal_count}"
      ))

    if has_thumb:
      section.set_thumbnail(
        url=f"attachment://{thumb_name}",
        description="Badge"
      )

    container.add_item(section)
    rendered_any = True

  if not rendered_any:
    container.add_item(discord.ui.TextDisplay("`(none)`"))

  container.add_row(OpenBadgeHub())
  view.add_item(container)
  return view, files
