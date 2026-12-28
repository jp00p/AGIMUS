"""Bound ordinary navigation and recover the previous controls on interruption."""
import asyncio
import logging
from contextlib import asynccontextmanager
from contextvars import ContextVar
from functools import wraps
from time import monotonic
from weakref import ref

import aiohttp
import discord
from async_timeout import timeout

NAVIGATION_SECONDS = 15
RECOVERY_SECONDS = 5
log = logging.getLogger(__name__)
_navigation = ContextVar("hub_navigation", default=None)


def navigation_stage(stage):
  current = _navigation.get()
  view = current[0]() if current else None
  if view is not None and view._active_navigation is current[1]:
    view._navigation_stage = stage
    trace = getattr(view, "_holo_trace", None)
    if trace:
      trace.mark(stage)


def check_navigation(view):
  """Reject late renders, including workers that swallowed cancellation."""
  current = _navigation.get()
  if current and current[0]() is view:
    _, deadline = current
    if deadline.expired or view.is_finished() or view._active_navigation is not deadline:
      raise asyncio.CancelledError("Navigation expired before display")
    navigation_stage("Discord edit")


async def show_loading(view, interaction):
  """Update only the controls, preserving attachments and the existing busy guard."""
  enabled = [item for item in view.walk_children() if getattr(item, "disabled", True) is False]
  for item in enabled:
    item.disabled = True
  try:
    await interaction.response.edit_message(view=view, allowed_mentions=discord.AllowedMentions.none())
  finally:
    for item in enabled:
      item.disabled = False


async def send_snapshot(view, interaction, snapshot):
  navigation_stage("loading edit")
  edit = interaction.edit_original_response if interaction.response.is_done() else interaction.response.edit_message
  await edit(view=snapshot, allowed_mentions=discord.AllowedMentions.none())
  trace = getattr(view, "_holo_trace", None)
  if trace:
    trace.snapshot_ids = frozenset(item.custom_id for item in snapshot.walk_children()
                                   if getattr(item, "custom_id", None))


def screen_name(view):
  screen = getattr(view, "s", None) or getattr(view, "screen", None) or getattr(view, "request", None)
  return (getattr(screen, "kind", None) or getattr(screen, "name", None)
          or getattr(screen, "action", None) or type(view).__name__)


@asynccontextmanager
async def loading(view, interaction, destination="page", *, timed=True, acknowledged=False,
                  snapshot=None, recover=None, delay_snapshot=False):
  """Cancel in the callback task so a timeout never leaves a background editor."""
  if view.is_finished() or getattr(view, "_active_navigation", None) is not None:
    if not interaction.response.is_done():
      await interaction.response.defer()
    raise asyncio.CancelledError("Superseded navigation")
  start = monotonic()
  source = screen_name(view)
  deadline = timeout(NAVIGATION_SECONDS if timed else None)
  view._active_navigation = deadline
  # Pycord tasks and HTTP timers inherit this context long after a page is retired.
  token = _navigation.set((ref(view), deadline))
  navigation_stage("acknowledgement")
  ready = acknowledged
  complete = False
  try:
    async with deadline:
      if not ready and not delay_snapshot:
        if snapshot is not None:
          # Acknowledge with disabled controls before starting any mutation.
          async with timeout(RECOVERY_SECONDS):
            await send_snapshot(view, interaction, snapshot)
        else:
          await show_loading(view, interaction)
        ready = True
      navigation_stage("build")
      yield
      if deadline.expired:
        raise asyncio.CancelledError
      complete = True
  except asyncio.TimeoutError as error:
    if not deadline.expired or not (ready or interaction.response.is_done()):
      raise
    trace = getattr(view, "_holo_trace", None)
    if trace:
      trace.capture("navigation deadline", error)
  finally:
    ready = ready or interaction.response.is_done()
    _navigation.reset(token)
    elapsed = monotonic() - start
    trace = getattr(view, "_holo_trace", None)
    if not complete or elapsed >= 5:
      status = "timed out" if deadline.expired else "completed" if complete else "interrupted"
      if trace:
        trace.mark(f"{status} at {view._navigation_stage} acknowledged={ready}")
      emit = log.debug if complete else log.warning
      emit("Hub navigation %s -> %s %s after %.2fs (step=%s, acknowledged=%s)",
           source, destination, status, elapsed, view._navigation_stage, ready)
    if view._active_navigation is deadline:
      try:
        if not complete and not view.is_finished():
          if recover is not None:
            await recover(interaction, ready or interaction.response.is_done())
          else:
            editor = interaction.edit_original_response if ready or interaction.response.is_done() else getattr(view, "editor", None)
            if editor:
              async with timeout(RECOVERY_SECONDS):
                await editor(view=view, allowed_mentions=discord.AllowedMentions.none())
      except (asyncio.TimeoutError, discord.HTTPException, aiohttp.ClientError, OSError) as error:
        if trace:
          trace.capture("recovery failed", error)
        log.exception("Could not restore %s after navigation to %s", source, destination)
      finally:
        if trace and not complete:
          trace.mark("navigation incomplete")
        view._active_navigation = None
        if not complete and hasattr(view, "busy"):
          view.busy = False


def loading_page(callback):
  """Wrap read-only navigation callbacks that replace the entire view."""
  @wraps(callback)
  async def navigate(view, interaction, *args, **kwargs):
    request = kwargs.get("request")
    target = getattr(request, "action", None) or kwargs.get("name") or callback.__qualname__
    async with loading(view, interaction, target, acknowledged=interaction.response.is_done()):
      return await callback(view, interaction, *args, **kwargs)
  return navigate
