"""Holodeck navigation recovery and exception reporting. Never record tokens, query text, or selections."""
import asyncio
import re
import traceback
from copy import copy
from io import BytesIO
from time import monotonic
from weakref import ref

import aiohttp
import discord
from async_timeout import timeout

from common.logs import logger as log
from utils.exception_logger import exception_log_lines


CONTROL_PREFIX = "agimus:holodeck:nav:"
VERIFY_AFTER = 4
_tasks = set()


def report_missed_dispatch(interaction):
  # Pycord resolves the view before emitting on_interaction.
  if interaction.type != discord.InteractionType.component or interaction.view is not None:
    return
  if not (interaction.data.get("custom_id") or "").startswith(CONTROL_PREFIX):
    return
  message_id = getattr(interaction.message, "id", "-")
  line = f"HoloNav no active control click={interaction.id} msg={message_id}"
  log.warning("%s", line)
  exception_log_lines.append(line)


def controls(message):
  return {item.custom_id: item.disabled for panel in message.components
          for item in panel.walk_components() if getattr(item, "custom_id", None)}


class Trace:
  def __init__(self, view, interaction, destination):
    self.start = monotonic()
    self.snapshot_ids = frozenset()
    self.steps = []
    self.errors = []
    data = getattr(interaction, "data", None) or {}
    cid = data.get("custom_id")
    item = next((x for x in view.walk_children() if cid and getattr(x, "custom_id", None) == cid), None)
    control = getattr(item, "placeholder", None) or getattr(item, "label", None)
    if control not in ("Select a Character", "Select a Variant", "Back", "Back to Main", "Previous", "Next", "Clear", "The Arch"):
      control = type(item).__name__ if item else "form"
    msg = getattr(interaction, "message", None)
    depth, parent = 0, view.s.back
    while parent:
      depth += 1
      parent = parent.back
    self.tag = (f"HoloNav click={getattr(interaction, 'id', '-')} msg={getattr(msg, 'id', '-')} "
                f"{view.s.kind}->{destination} control={control} depth={depth} page={view.s.page+1}")
    self.mark("start")

  def mark(self, stage):
    entry = f"{monotonic()-self.start:.3f}s {stage}"
    self.steps.append(entry)

  def capture(self, stage, error):
    # Retain formatted frames only. Exception objects can pin the entire session.
    self.mark(f"{stage} {type(error).__name__} code={getattr(error, 'code', '-')}")
    stack = "".join(traceback.format_exception(type(error), error, error.__traceback__))
    self.errors.append(re.sub(r"(/(?:webhooks|interactions)/[0-9]+/)[^/\s?]+", r"\1[redacted]", stack))

  def pending(self):
    self.mark("still pending after 8s")
    log.debug("%s | %s", self.tag, " | ".join(self.steps))

  def report(self, reason, error=None):
    if error is not None:
      self.capture(reason, error)
    else:
      self.mark(reason)
    line = self.tag + " | " + " | ".join(self.steps)
    if self.errors:
      line += "\n" + "\n".join(self.errors)
      log.error("%s", line)
    else:
      log.warning("%s", line)
    exception_log_lines.append(line)

  def finished(self, task):
    _tasks.discard(task)
    if not task.cancelled() and task.exception() is not None:
      self.report("verification crashed", task.exception())

  def verify_later(self, view, interaction):
    if not self.snapshot_ids or not isinstance(interaction, discord.Interaction) or not interaction.channel:
      return
    task = asyncio.create_task(self.verify(ref(view), view.navigation_revision))
    _tasks.add(task)
    task.add_done_callback(self.finished)

  async def verify(self, reference, revision):
    await asyncio.sleep(VERIFY_AFTER)
    view = reference()
    if view is None or view.busy or view.is_finished() or view.navigation_revision != revision:
      return
    # Pycord 2.8.1 caches the acknowledgement, which can be the disabled snapshot.
    # Bypass that cache on an isolated copy without changing the live interaction.
    probe = copy(view.i)
    probe._original_response = None
    try:
      async with timeout(5):
        message = await probe.original_response()
    except (discord.HTTPException, discord.ClientException, aiohttp.ClientError, OSError, asyncio.TimeoutError) as error:
      self.report("readback failed", error)
      return
    if view.busy or view.is_finished() or view.navigation_revision != revision:
      return
    actual = controls(message)
    expected = {item.custom_id: item.disabled for item in view.walk_children() if getattr(item, "custom_id", None)}
    enabled = sum(not disabled for disabled in actual.values())
    if actual != expected or not enabled:
      mismatch = f"Discord mismatch enabled={enabled}/{len(actual)} expected={len(expected)}"
      if (not self.snapshot_ids or actual.keys() != self.snapshot_ids or enabled
          or message.id != view.message.id or not any(not flag for flag in expected.values())):
        self.report(mismatch)
        return
      self.mark(mismatch)
      await self.repair(view, probe, expected, revision)
    else:
      self.mark(f"Discord verified enabled={enabled}/{len(actual)}")

  async def repair(self, view, probe, expected, revision):
    """Replay only the rendered payload, never the callback or its writes."""
    view.busy = True
    files = []
    try:
      self.mark("restoring destination over confirmed loading snapshot")
      for f in view.files:
        files.append(discord.File(BytesIO(f.fp.getvalue()), filename=f.filename))
      async with timeout(5):
        view.message = await view.editor(view=view, attachments=[], files=files,
                                         allowed_mentions=discord.AllowedMentions.none())
    except (discord.HTTPException, discord.ClientException, aiohttp.ClientError, OSError, asyncio.TimeoutError) as error:
      self.report("destination repair failed", error)
      return
    finally:
      for f in files:
        f.close()
      view.busy = False

    await asyncio.sleep(0.75)
    if view.busy or view.is_finished() or view.navigation_revision != revision:
      self.report("repair sent, newer interaction superseded verification")
      return
    probe._original_response = None
    try:
      async with timeout(5):
        message = await probe.original_response()
    except (discord.HTTPException, discord.ClientException, aiohttp.ClientError, OSError, asyncio.TimeoutError) as error:
      self.report("repair readback failed", error)
      return
    if not view.busy and not view.is_finished() and view.navigation_revision == revision:
      self.report("destination repair verified" if controls(message) == expected else "repair mismatch persisted")
    else:
      self.report("repair sent, newer interaction superseded verification")
