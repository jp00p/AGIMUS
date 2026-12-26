import asyncio
import io
import sys
import traceback

import discord

from common.channel_utils import get_channel_ids_list
from common.config_utils import config

# In-memory exception log buffer
exception_log_lines: list[str] = []


def setup_exception_logging(bot):
  """
  Call this once during bot startup to install global exception hooks.
  """
  bot.add_listener(on_view_error)
  bot.add_listener(on_modal_error)
  sys.excepthook = _handle_sync_exception
  loop = asyncio.get_event_loop()
  loop.set_exception_handler(_handle_async_exception)


def _queue_error(error, context):
  trace = "".join(traceback.format_exception(type(error), error, error.__traceback__))
  entry = f"[{context}]\n{trace}" if context else trace
  exception_log_lines.append(entry)
  return entry


async def on_view_error(error, item, interaction):
  # Pycord dispatches callback failures separately from command and event errors.
  view = getattr(interaction, "view", None) or getattr(item, "view", None)
  screen = getattr(view, "s", None)
  kind = getattr(screen, "kind", None) or getattr(getattr(view, "screen", None), "name", None)
  source = f"{type(view).__module__}.{type(view).__name__}" if view is not None else "View"
  control = getattr(item, "label", None) or getattr(item, "placeholder", None) or type(item).__name__
  location = f"{source} screen {kind}" if kind else source
  _queue_error(error, f"{location}, control {control} failed")


async def on_modal_error(error, interaction):
  modal = getattr(interaction, "modal", None)
  _queue_error(error, f"Modal failed: {getattr(modal, 'title', None) or 'Unknown modal'}")


def _handle_sync_exception(exc_type, exc_value, exc_traceback):
  if issubclass(exc_type, KeyboardInterrupt):
    return
  tb_str = ''.join(traceback.format_exception(exc_type, exc_value, exc_traceback))
  exception_log_lines.append(tb_str)

  # Also print to terminal (stderr)
  sys.__stderr__.write(tb_str)
  sys.__stderr__.flush()


def _handle_async_exception(loop, context):
  lines = [context.get("message", "Asyncio error")]
  task = context.get("task") or context.get("future")
  if isinstance(task, asyncio.Task):
    lines.append(f"Task: {task.get_name()}")
    # Capture suspended calls without recording arguments or frame locals.
    current = task.get_coro()
    seen = set()
    while current is not None and id(current) not in seen:
      seen.add(id(current))
      frame = getattr(current, "cr_frame", None) or getattr(current, "gi_frame", None)
      if frame:
        code = frame.f_code
        lines.append(f"  {code.co_filename}:{frame.f_lineno} in {code.co_name}")
      else:
        # Garbage collection may have already cleared the suspended frame.
        code = getattr(current, "cr_code", None) or getattr(current, "gi_code", None)
        if code:
          lines.append(f"  {code.co_filename}:{code.co_firstlineno} in {code.co_name} (definition)")
      current = getattr(current, "cr_await", None) or getattr(current, "gi_yieldfrom", None)
  generator = context.get("asyncgen")
  if generator is not None:
    code = generator.ag_code
    lines.append(f"Async generator: {code.co_filename}:{code.co_firstlineno} in {code.co_name}")
  if context.get("source_traceback"):
    lines.append("Created at:\n" + "".join(traceback.format_list(context["source_traceback"])))
  exception = context.get("exception")
  if exception:
    lines.append("".join(traceback.format_exception(type(exception), exception, exception.__traceback__)))
  tb_str = "\n".join(lines)
  exception_log_lines.append(tb_str)

  # Also print to terminal (stderr)
  sys.__stderr__.write(tb_str + '\n')
  sys.__stderr__.flush()


async def send_exception_log(bot: discord.Bot, channel_id: int):
  """
  Sends the current exception log buffer to the specified Discord channel as a .txt file.
  Clears the buffer after sending.
  """
  if not exception_log_lines:
    return

  channel = bot.get_channel(channel_id)
  if not channel:
    return

  # New failures can arrive while the attachment is uploading.
  count = len(exception_log_lines)
  payload = "\n\n".join(exception_log_lines).encode("utf-8")
  await channel.send(
    content="## AGIMUS Exception Report ⚠️",
    file=discord.File(io.BytesIO(payload), filename="agimus_exceptions.txt")
  )
  del exception_log_lines[:count]


def log_manual_exception(e: Exception, context: str = "Unhandled Exception"):
  """
  Manually capture an exception to the exception_log buffer.

  Args:
    e (Exception): The exception object.
    context (str): Optional context message for logging.
  """
  entry = _queue_error(e, context)

  # Also print to stderr
  sys.__stderr__.write(entry + "\n")
  sys.__stderr__.flush()


def exception_report_task(bot):
  async def send_report():
    if not exception_log_lines:
      return

    enabled = config["tasks"].get("exception_report", {}).get("enabled", False)
    if not enabled:
      return

    try:
      channel_ids = get_channel_ids_list(config["tasks"]["exception_report"]["channels"])
      for channel_id in channel_ids:
        await send_exception_log(bot, channel_id)
    except Exception as e:
      sys.__stderr__.write(f"[Exception Reporter Error] {e}\n")

  return {
    "task": send_report,
    "crontab": config["tasks"]["exception_report"]["crontab"]
  }
