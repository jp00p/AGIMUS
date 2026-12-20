"""Compare published symbols with AGIMUS records, pending migrations and local PNGs."""

import json
import os
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .catalog import clean

# Only the Badge statements used by the historical AGIMUS migrations are relevant.
QUOTED = r"""'(?:''|\\.|[^'\\])*'|"(?:""|\\.|[^"\\])*" """.strip()
INSERT = re.compile(
  rf'INSERT\s+(?:IGNORE\s+)?INTO\s+[`]?badge_info[`]?\s*\(([^)]*)\)\s*'
  rf'VALUES\s*\(\s*({QUOTED})\s*,\s*({QUOTED})\s*,\s*({QUOTED})', re.I
)
UPDATE = re.compile(
  rf"^UPDATE\s+badge_info\s+SET\s+([^;]+?)\s+WHERE\s+(badge_filename|badge_name|badge_url)\s*=\s*({QUOTED})\s*;",
  re.I | re.M,
)
FIELD = re.compile(rf"(badge_filename|badge_name|badge_url)\s*=\s*({QUOTED})", re.I)
DELETE_FILE = re.compile(rf"^DELETE FROM badge_info WHERE badge_filename = ({QUOTED});", re.I | re.M)
MARKER = "-- AGIMUS symbol "


def unquote_sql(value):
  quote = value[0]
  return value[1:-1].replace(quote * 2, quote).replace("\\" + quote, quote)


def key(value):
  return unicodedata.normalize("NFKC", clean(value)).casefold()


def file_key(filename):
  return re.sub(r"[-_ ]+", "-", key(Path(filename).stem))


def slug_for(url):
  parsed = urlsplit(url)
  if parsed.hostname not in ("www.startrekdesignproject.com", "startrekdesignproject.com"):
    return None
  return key(unquote(parsed.path.rstrip("/").split("/")[-1]))


@dataclass(frozen=True)
class Record:
  title: str
  filename: str
  url: str
  special: bool = False

  @property
  def slug(self):
    return slug_for(self.url)


def version_order(path):
  digits = re.fullmatch(r"[vV]?(\d+)\.(\d+)\.(\d+)", path.stem)
  return tuple(map(int, digits.groups())) if digits else (-1, -1, -1)


def index_by(records, attribute):
  groups = defaultdict(list)
  for row in records:
    value = getattr(row, attribute)
    if value:
      groups[key(value)].append(row)
  return groups


@dataclass
class Inventory:
  last_archive: str = ""
  slugs: set[str] = field(default_factory=set)
  titles: set[str] = field(default_factory=set)
  files: set[str] = field(default_factory=set)
  records: dict[str, Record] = field(default_factory=dict)
  sources: dict[str, str] = field(default_factory=dict)
  database: dict[str, Record] | None = None
  planned: set[str] = field(default_factory=set)
  archives: dict[str, set[str]] = field(default_factory=dict)
  preserve_names: set[str] = field(default_factory=set)

  def remember(self, row):
    self.titles.add(key(row.title))
    self.files.add(file_key(row.filename))
    if row.slug:
      self.slugs.add(row.slug)

  def record(self, title, filename, url, source_id=""):
    row = Record(title, filename, url)
    self.remember(row)
    self.records[filename] = row
    if source_id:
      self.link(filename, source_id)

  def link(self, filename, source_id):
    if filename in self.sources and self.sources[filename] != source_id:
      raise ValueError(f"Contradictory Design Project IDs for {filename}")
    self.sources[filename] = source_id

  def historical_update(self, assignments, column, target):
    values = {field.lower(): unquote_sql(value) for field, value in FIELD.findall(assignments)}
    if not values:
      return
    attr = {"badge_filename": "filename", "badge_name": "title", "badge_url": "url"}[column.lower()]
    for row in list(self.records.values()):
      if attr == "url":
        matches = row.slug and row.slug == slug_for(target)
      else:
        matches = getattr(row, attr) == target.rstrip()
      if not matches:
        continue
      self.records.pop(row.filename)
      self.record(values.get("badge_name", row.title), values.get("badge_filename", row.filename),
                  values.get("badge_url", row.url))

  def index_migration(self, path):
    sql = path.read_text(encoding="utf-8-sig")
    if "badge_info" not in sql.lower():
      return
    for line in sql.splitlines():
      if line.startswith(MARKER):
        entry = json.loads(line.removeprefix(MARKER))
        filename = entry["filename"]
        self.planned.add(filename)
        self.record(**entry)
    sql = re.sub(r"^\s*--[^\n]*", "", sql, flags=re.M)
    for columns, *values in INSERT.findall(sql):
      names = [c.strip(" `\r\n\t").lower() for c in columns.split(",")]
      row = dict(zip(names, map(unquote_sql, values)))
      if all(field in row for field in ("badge_name", "badge_filename", "badge_url")):
        self.record(row["badge_name"], row["badge_filename"], row["badge_url"])
    for raw in DELETE_FILE.findall(sql):
      self.records.pop(unquote_sql(raw), None)
    for assignments, column, raw in UPDATE.findall(sql):
      self.historical_update(assignments, column, unquote_sql(raw))

  def index_database(self, root):
    from dotenv import load_dotenv
    import pymysql

    load_dotenv(root / ".env")
    with pymysql.connect(
      host=os.getenv("DB_HOST", "localhost"), port=int(os.getenv("DB_PORT", "3306")),
      database=os.environ["DB_NAME"], user=os.environ["DB_USER"], password=os.getenv("DB_PASS", ""),
      charset="utf8mb4", connect_timeout=8, read_timeout=20,
    ) as db, db.cursor() as cursor:
      cursor.execute("SELECT badge_name, badge_filename, badge_url, special FROM badge_info")
      self.database = {}
      for title, filename, url, special in cursor:
        row = Record(title, filename, url, bool(special))
        self.database[filename] = row
        self.remember(row)
        self.records.setdefault(filename, row)
      print(f"Checked {cursor.rowcount} database rows.")

  def index_archive(self, path, by_slug, by_title):
    rows = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list):
      return
    for item in rows:
      slug, title = key(item["slug"]), key(item["title"])
      if slug not in self.slugs and title not in self.titles:
        continue
      self.last_archive = max(self.last_archive, item.get("_createdAt") or "")
      matches = by_slug.get(slug) or by_title.get(title, [])
      if len(matches) == 1 and item.get("_id"):
        row = matches[0]
        if row.slug == slug and key(row.title) == title:
          self.archives.setdefault(row.filename, set()).add(item["_id"])


def inventory(root: Path, database: bool) -> Inventory:
  known = Inventory()
  data = root / "data"
  path = data / "badges.json"
  files = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
  filenames = {}
  for filename, item in files.items():
    filename_slug = slug_for(item.get("badge_url") or "")
    known.files.add(file_key(filename))
    if filename_slug:
      known.slugs.add(filename_slug)
      filenames[filename_slug] = filename
  path = data / "badges-metadata.json"
  if path.exists():
    for title, item in json.loads(path.read_text(encoding="utf-8-sig")).items():
      url = item.get("badge_url") or ""
      filename = filenames.get(slug_for(url)) or title.replace(" ", "_").replace(":", "-").replace("/", "-") + ".png"
      known.record(title, filename, url)
      if item.get("filename"):
        known.files.add(file_key(item["filename"]))
  for path in sorted((root / "migrations").glob("*.sql"), key=version_order):
    known.index_migration(path)
  if database:
    known.index_database(root)
  by_title = index_by(known.records.values(), "title")
  by_slug = index_by(known.records.values(), "slug")
  for path in sorted((root / "badge_updates").glob("*/badges-metadata.json")):
    known.index_archive(path, by_slug, by_title)
  registry = data / "badge-symbols.json"
  if registry.exists():
    baseline = json.loads(registry.read_text(encoding="utf-8-sig"))
    known.preserve_names.update(baseline["preserve_names"])
    for filename, source_id in baseline["symbols"].items():
      if filename in known.records:
        known.link(filename, source_id)
  for filename, ids in known.archives.items():
    if len(ids) == 1 and filename not in known.sources:
      known.link(filename, next(iter(ids)))
  for path in (root / "images/badges").glob("*"):
    if path.suffix.lower() == ".png":
      known.files.add(file_key(path.name))
  if not (known.slugs or known.files or known.titles):
    raise ValueError("Empty AGIMUS inventory. Check the repository or use --database.")
  return known
