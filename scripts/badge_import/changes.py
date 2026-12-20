"""Build a reviewable, one-to-one update plan without changing any Badge files."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .catalog import Badge
from .inventory import Inventory, Record, file_key, index_by, key


@dataclass(frozen=True)
class Rename:
  before: Record
  after: Record
  source_id: str


@dataclass
class Plan:
  additions: list[Badge] = field(default_factory=list)
  renames: list[Rename] = field(default_factory=list)
  older: list[Badge] = field(default_factory=list)
  conflicts: list[tuple[Badge, str]] = field(default_factory=list)


class Matcher:
  def __init__(self, badges: list[Badge], known: Inventory):
    self.badges = badges
    self.known = known
    self.by_id = defaultdict(list)
    for filename, source_id in known.sources.items():
      self.by_id[source_id].append(known.records[filename])
    self.ambiguous = {uid for ids in known.archives.values() if len(ids) > 1 for uid in ids}
    self.by_slug = index_by(known.records.values(), "slug")
    self.by_title = index_by(known.records.values(), "title")
    # Include manual database edits when checking for a destination already in use.
    if known.database is not None:
      for row in known.database.values():
        if known.records[row.filename] != row:
          self.by_title[key(row.title)].append(row)
          if row.slug:
            self.by_slug[row.slug].append(row)
    self.live_ids = Counter(b.source_id for b in badges if b.source_id)
    self.live_slugs = Counter(key(b.slug) for b in badges)
    self.live_titles = Counter(key(b.title) for b in badges)
    self.live_files = Counter(file_key(b.filename) for b in badges)

  def plan(self, *, only=None, historical=False):
    result = Plan()
    for badge in self.badges:
      if only and key(badge.slug) not in only:
        continue
      reason = self.classify(badge, result, historical)
      if reason:
        result.conflicts.append((badge, reason))
    if only:
      result.additions.extend(result.older)
      result.older.clear()
    return result

  def classify(self, badge, result, historical):
    uid, slug, title = badge.source_id, key(badge.slug), key(badge.title)
    if uid in self.ambiguous:
      return "multiple archived IDs used the same Badge"
    if self.live_ids[uid] > 1 or self.live_slugs[slug] > 1 or len(self.by_id[uid]) > 1:
      return "ambiguous source ID or slug"

    if self.by_id[uid]:
      if historical:
        return
      return self.check_rename(self.by_id[uid][0], badge, result)

    # A slug is reusable. Never overwrite a different ID or infer a rename from spelling alone.
    existing = self.by_slug.get(slug, [])
    if len(existing) > 1:
      return "multiple local Badges share this URL"
    if existing:
      old = existing[0]
      registered = self.known.sources.get(old.filename)
      if registered and registered != uid:
        return f"URL reused by another source ID ({old.title})"
      if key(old.title) != title:
        return f"possible rename of {old.title} without a confirmed ID"
      return
    if slug in self.known.slugs:
      return "historical URL with no current one-to-one match"
    filename = file_key(badge.filename)
    if self.live_titles[title] > 1 or self.live_files[filename] > 1:
      return "catalog name or filename collision"
    if title in self.known.titles:
      return "name already recorded under another URL"
    if filename in self.known.files:
      return "filename already present or reserved"
    if badge.created and badge.created <= self.known.last_archive:
      result.older.append(badge)
    else:
      result.additions.append(badge)

  def check_rename(self, old, badge, result):
    title = old.title if old.filename in self.known.preserve_names else badge.title
    if key(title) == key(old.title):
      title = old.title
    slug = key(badge.slug)
    url = old.url if old.slug == slug else badge.url
    new = Record(title, old.filename, url)
    if old.title == title and old.url == url:
      if self.known.database is not None and old.filename in self.known.planned:
        actual = self.known.database.get(old.filename)
        if not actual or actual.title != title or actual.slug != slug:
          return "migration already generated, check its application in the database"
      return
    if not old.slug or old.special:
      return "protected or non-Design Project Badge"
    if self.live_titles[key(title)] > 1:
      return "multiple symbols share the proposed title"
    if old.slug != slug and self.live_slugs[old.slug]:
      return f"the previous URL for {old.title} still belongs to a published symbol"
    for group in (self.by_slug[slug], self.by_title[key(title)]):
      if any(row.filename != old.filename for row in group):
        return f"rename of {old.title} would collide with another Badge"

    if self.known.database is not None:
      actual = self.known.database.get(old.filename)
      if not actual or actual.special:
        return f"missing or protected database row for {old.filename}"
      if actual.title == title and actual.slug == slug:
        return
      if actual.title != old.title or actual.slug != old.slug:
        return f"database differs from the expected name or URL for {old.filename}"
      old = actual
    result.renames.append(Rename(old, new, badge.source_id))
