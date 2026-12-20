"""Read published Design Project documents and resolve their metadata references."""

import json
import re
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

SITE = "https://www.startrekdesignproject.com"
CDN = "https://cdn.sanity.io/images/ieg3gllg/production/"
# The Symbols page uses this public projection for both posts and taxonomy labels.
QUERY = (
  '*[!(_id in path("drafts.**")) && !(_id in path("versions.**")) && '
  '_type in ["post","affiliation","types","designer","franchise","timePeriod","universe","quadrant"]]'
  '{_id,_rev,_type,_createdAt,_updatedAt,title,name,slug,featuredImage,excerpt,body,references,'
  'memoryAlpha,affiliations,quadrant,timePeriod,universes,franchise,types,designers}'
)
CATALOG = SITE + "/api/sanity/query/production?" + urlencode({
  "query": QUERY, "perspective": "published", "returnQuery": "false"
})


def fetch(url: str) -> bytes:
  request = Request(url, headers={"User-Agent": "AGIMUS-Badge-Updater/1.0"})
  for attempt in range(3):
    try:
      with urlopen(request, timeout=30) as response:
        if response.status != 200:
          raise ValueError(f"Unexpected HTTP {response.status} from {url}")
        data = response.read(32 * 1024 * 1024 + 1)
        if len(data) > 32 * 1024 * 1024:
          raise ValueError(f"Response exceeds 32 MiB for {url}")
        return data
    except (URLError, TimeoutError) as exc:
      if attempt == 2 or (isinstance(exc, HTTPError) and exc.code not in (429, 500, 502, 503, 504)):
        raise
      time.sleep(2 ** (attempt + 1))


def clean(value: str) -> str:
  text = unicodedata.normalize("NFC", value).translate(str.maketrans("‘’“”", "''\"\""))
  return " ".join(text.split())


def filename_for(title: str) -> str:
  name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", title.replace(" ", "-")).strip(". ")
  if not name or re.fullmatch(r"(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?", name, re.I):
    raise ValueError(f"Unsupported filename for {title!r}")
  return name + ".png"


@dataclass(frozen=True)
class Badge:
  source_id: str
  created: str
  title: str
  slug: str
  image: str
  quadrant: str | None
  period: str | None
  franchise: str | None
  reference: str | None
  affiliations: tuple[str, ...]
  types: tuple[str, ...]
  universes: tuple[str, ...]

  @property
  def url(self):
    return f"{SITE}/symbols/{quote(self.slug, safe='-_.()!')}"

  @property
  def filename(self):
    return filename_for(self.title)

  def validate(self):
    if not self.title or not self.slug or self.slug in (".", "..") or "/" in self.slug:
      raise ValueError(f"Invalid symbol name or slug for {self.source_id}")
    fields = (self.title, self.filename, self.quadrant, self.period, self.franchise,
              self.reference, *self.affiliations, *self.types, *self.universes)
    for value in fields:
      if value and (len(value) > 128 or "\x00" in value):
        raise ValueError(f"{self.title}: value does not fit the Badge schema: {value!r}")
    if len(self.url) > 256:
      raise ValueError(f"Symbol URL exceeds 256 characters: {self.url}")


def labels(value, documents):
  items = value if isinstance(value, list) else [value]
  result = []
  for item in items:
    if item is None:
      continue
    if isinstance(item, dict):
      if "_ref" in item:
        item = documents[item["_ref"]]
      item = item.get("title") or item.get("name")
    if not isinstance(item, str) or not clean(item):
      raise ValueError(f"Invalid taxonomy value: {item!r}")
    result.append(clean(item))
  return tuple(dict.fromkeys(result))


def image_url(post):
  asset = post["featuredImage"]["asset"]
  if "_ref" in asset:
    match = re.fullmatch(r"image-([a-zA-Z0-9]+-\d+x\d+)-(png|webp|jpe?g)", asset["_ref"])
    if not match:
      raise ValueError(f"Unrecognized featured image for {post['title']}")
    return f"{CDN}{match[1]}.{match[2]}"
  url = asset["url"].replace("/images/tdiy7fer/", "/images/ieg3gllg/")
  if not url.startswith(CDN) or urlsplit(url).hostname != "cdn.sanity.io":
    raise ValueError(f"Unexpected image source for {post['title']}")
  return url


def read_badge(post, documents):
  def single(key):
    values = labels(post.get(key), documents)
    return ", ".join(values) or None

  references = []
  for block in post.get("references") or []:
    text = clean("".join(child.get("text") or "" for child in block.get("children", [])))
    if text and text != "Canon Images":
      references.append(text)
  slug = post["slug"]
  badge = Badge(
    source_id=post.get("_id", ""),
    created=post.get("_createdAt") or "",
    title=clean(post["title"]),
    slug=slug["current"] if isinstance(slug, dict) else slug,
    image=image_url(post),
    quadrant=single("quadrant"),
    period=single("timePeriod"),
    franchise=single("franchise"),
    reference="; ".join(references) or None,
    affiliations=labels(post.get("affiliations"), documents),
    types=labels(post.get("types"), documents),
    universes=labels(post.get("universes"), documents),
  )
  badge.validate()
  return badge


def load_catalog(directory: Path | None = None) -> list[Badge]:
  if directory:
    posts = json.loads((directory / "badges-metadata.json").read_text(encoding="utf-8-sig"))
    documents = {}
  else:
    payload = json.loads(fetch(CATALOG))
    documents = {
      item["_id"]: item for item in payload["result"]
      if not item["_id"].startswith(("drafts.", "versions."))
    }
    posts = [item for item in documents.values() if item["_type"] == "post"]
  if not isinstance(posts, list) or not posts:
    raise ValueError("No published symbol records found. Check the catalog format.")
  posts.sort(key=lambda post: post.get("_createdAt", ""), reverse=True)
  return [read_badge(post, documents) for post in posts]
