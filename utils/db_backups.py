import asyncio


_backup_lock = asyncio.Lock()


async def run_make_backup():
  """Keep each dump and its latest-backup lookups together within this bot process."""
  async with _backup_lock:
    await _run_make_capture_last_line(["make", "db-backup", "--no-print-directory"])
    backup_name = await _run_make_capture_last_line(
      ["make", "db-get-latest-backup", "--no-print-directory"]
    )
    url = await _run_make_capture_last_line(
      ["make", "db-get-latest-backup-download-url", "--no-print-directory"]
    )
    if not backup_name or not url:
      raise RuntimeError("Backup name or download URL missing after upload.")
    return {"backup_name": backup_name, "url": url}


async def run_make_backup_from_command():
  """Run the same backup workflow for the administrator command."""
  return await run_make_backup()


async def _run_make_capture_last_line(cmd: list[str]) -> str:
  proc = await asyncio.create_subprocess_exec(
    *cmd,
    stdout=asyncio.subprocess.PIPE,
    stderr=asyncio.subprocess.PIPE
  )
  stdout, stderr = await proc.communicate()
  if proc.returncode != 0:
    raise RuntimeError(f"Command failed: {' '.join(cmd)}\n{stderr.decode('utf-8', errors='replace')}")
  lines = stdout.decode("utf-8", errors="replace").splitlines()
  return (lines[-1] if lines else "").strip()
