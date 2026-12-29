import asyncio
import logging
import time


_backup_lock = asyncio.Lock()


async def run_make_backup():
  """Sign the exact object returned by this upload, even across a date change."""
  async with _backup_lock:
    backup_name = await _capture_last_line(["make", "db-backup", "--no-print-directory"])
    if not backup_name.startswith("s3://"):
      raise RuntimeError("Missing S3 object URI after backup.")
    url = await _capture_last_line(
      ["s3cmd", "--config", ".s3cfg", "signurl", backup_name, str(int(time.time()) + 900)]
    )
    if not url.startswith(("https://", "http://")):
      raise RuntimeError("Missing download URL after backup.")
    return {"backup_name": backup_name, "url": url}


async def run_make_backup_from_command():
  """Run the same backup workflow for the administrator command."""
  return await run_make_backup()


async def _capture_last_line(cmd: list[str]) -> str:
  proc = await asyncio.create_subprocess_exec(
    *cmd,
    stdout=asyncio.subprocess.PIPE,
    stderr=asyncio.subprocess.PIPE
  )
  stdout, stderr = await proc.communicate()
  if proc.returncode != 0:
    raise RuntimeError(f"Command failed: {' '.join(cmd)}\n{stderr.decode('utf-8', errors='replace')}")
  if b"non-InnoDB tables" in stderr:
    logging.getLogger(__name__).warning("Database backup used table locks for non-InnoDB tables. Writes may be delayed.")
  lines = stdout.decode("utf-8", errors="replace").splitlines()
  return (lines[-1] if lines else "").strip()
