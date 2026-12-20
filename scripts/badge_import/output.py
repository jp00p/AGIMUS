"""Stage complete batches and publish new files without overwriting existing work."""

import json
import re
import shutil
import tempfile
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path

from .catalog import Badge, fetch
from .changes import Rename
from .inventory import MARKER

VERSION = re.compile(r"[vV]?(\d+)\.(\d+)\.(\d+)")


def migration_path(root: Path, requested: str | None) -> Path:
  directory = root / "migrations"
  versions = set()
  for path in directory.glob("*.sql"):
    match = VERSION.fullmatch(path.stem)
    if match:
      versions.add(tuple(map(int, match.groups())))
  if requested:
    match = VERSION.fullmatch(requested)
    if not match:
      raise ValueError("Use --version vMAJOR.MINOR.PATCH, for example v4.2.0.")
    version = tuple(map(int, match.groups()))
  else:
    chart = (root / "charts/agimus/Chart.yaml").read_text(encoding="utf-8")
    match = re.search(r"""^version:\s*['"]?""" + VERSION.pattern + r"""['"]?\s*(?:#.*)?$""", chart, re.M)
    if not match:
      raise ValueError("Cannot determine the chart version. Supply --version explicitly.")
    major, minor, _ = max(versions | {tuple(map(int, match.groups()))})
    version = (major, minor + 1, 0)
  major, minor, patch = version
  path = directory / f"v{major}.{minor}.{patch}.sql"
  if version in versions:
    raise FileExistsError(f"Migration version already exists: {path.name}")
  return path


def literal(value):
  if value is None:
    return "NULL"
  # A hex literal also works with NO_BACKSLASH_ESCAPES and embedded control characters.
  if "\\" in value or any(ord(char) < 32 for char in value):
    return f"CONVERT(X'{value.encode('utf-8').hex()}' USING utf8mb4)"
  return "'" + value.replace("'", "''") + "'"


def badge_statements(badge: Badge):
  marker = dict(source_id=badge.source_id, title=badge.title, filename=badge.filename, url=badge.url)
  yield MARKER + json.dumps(marker, ensure_ascii=True)
  name, filename, url = map(literal, (badge.title, badge.filename, badge.url))
  details = ", ".join(map(literal, (badge.quadrant, badge.period, badge.franchise, badge.reference)))
  yield f"""SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = {filename} OR badge_name = {name} OR badge_url = {url}
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT {name}, {filename}, {url}, {details}, 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();"""

  # The relationship tables have no unique index on the pair of values.
  for table, column, values in (
    ("badge_affiliation", "affiliation_name", badge.affiliations),
    ("badge_type", "type_name", badge.types),
    ("badge_universe", "universe_name", badge.universes),
  ):
    for value in values:
      yield f"INSERT INTO {table} (badge_filename, {column})\nSELECT {filename}, {literal(value)} FROM DUAL WHERE @added_badge = 1;"


def rename_statements(change: Rename):
  old, new = change.before, change.after
  marker = dict(source_id=change.source_id, title=new.title, filename=old.filename, url=new.url)
  yield MARKER + json.dumps(marker, ensure_ascii=True)
  # A Badge's filename is also a foreign key and must remain stable.
  # Compare the two legacy Design Project hostnames and optional trailing slash equally.
  yield f"""UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = {literal(new.title)}
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE({literal(new.url)}, '://www.', '://'))
)
SET badge.badge_name = {literal(new.title)}, badge.badge_url = {literal(new.url)}
WHERE badge.badge_filename = {literal(old.filename)}
  AND CAST(badge.badge_name AS BINARY) = CAST({literal(old.title)} AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE({literal(old.url)}, '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;"""


def migration(badges: list[Badge], renames: list[Rename]) -> str:
  statements = ["SET NAMES utf8mb4;\nSTART TRANSACTION;"]
  statements.extend("\n".join(rename_statements(change)) for change in renames)
  statements.extend("\n".join(badge_statements(badge)) for badge in badges)
  statements.append("COMMIT;\n")
  if renames:
    # Only rows which still need review are returned, including on migration replay.
    rows = [
      f"SELECT {literal(r.before.filename)} AS filename, {literal(r.after.title)} AS title, {literal(r.after.url)} AS url"
      for r in renames
    ]
    expected = "\n  UNION ALL ".join(rows)
    statements.append(f"""SELECT expected.filename AS skipped_badge, expected.title AS expected_title
FROM (
  {expected}
) AS expected
LEFT JOIN badge_info AS actual ON actual.badge_filename = expected.filename
WHERE actual.id IS NULL OR CAST(actual.badge_name AS BINARY) <> CAST(expected.title AS BINARY)
  OR actual.badge_url <> expected.url;\n""")
  return "\n\n".join(statements)


def save_png(data: bytes, destination: Path):
  from PIL import Image

  with Image.open(BytesIO(data), formats=("PNG", "WEBP", "JPEG")) as image:
    if image.width * image.height > 25_000_000 or getattr(image, "is_animated", False):
      raise ValueError(f"Expected a static Badge image up to 25 megapixels: {destination.name}")
    image.load()
    if image.format == "PNG":
      destination.write_bytes(data)
    else:
      image.convert("RGBA").save(destination, "PNG")


def publish(root: Path, badges: list[Badge], renames: list[Rename], sql_path: Path):
  image_dir = root / "images/badges"
  with tempfile.TemporaryDirectory(prefix=".badge-import-", dir=root) as staging:
    stage = Path(staging)
    for index, badge in enumerate(badges, start=1):
      print(f"[{index}/{len(badges)}] {badge.filename}", flush=True)
      save_png(fetch(badge.image), stage / badge.filename)
    (stage / sql_path.name).write_text(migration(badges, renames), encoding="utf-8", newline="\n")

    if badges:
      image_dir.mkdir(parents=True, exist_ok=True)
    sql_path.parent.mkdir(parents=True, exist_ok=True)
    targets = [image_dir / badge.filename for badge in badges] + [sql_path]
    # Exclusive writes and rollback also protect against another run finishing during downloads.
    with ExitStack() as rollback:
      for target in targets:
        with (stage / target.name).open("rb") as source, target.open("xb") as destination:
          rollback.callback(target.unlink, missing_ok=True)
          shutil.copyfileobj(source, destination)
      rollback.pop_all()
