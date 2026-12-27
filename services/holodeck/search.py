"""Word-based Holodeck search and relevance ordering."""
import re
import unicodedata
from functools import lru_cache

from .catalog import CARDS, RARITIES


def character_label(key):
  group = CARDS[key]["character"]
  return "Peanut Hamper" if group == "Hamper" else group


def words(text):
  folded = unicodedata.normalize("NFKD", text.casefold())
  plain = "".join(c for c in folded if not unicodedata.combining(c) and c not in "'’‘ʼ")
  return tuple(re.findall(r"[^\W_]+", plain))


RANKS = frozenset(rank.casefold() for rank in RARITIES)


@lru_cache(maxsize=4096)
def _fields(key):
  card = CARDS[key]
  return (words(character_label(key)), words(card["name"]), words(card["traits"]),
          card["series"].casefold(), card["rarity"].casefold())


@lru_cache(maxsize=128)
def _terms(query):
  return words(query)


def relevance(key, query, search_by="all"):
  """Lower scores rank first. None means at least one term did not match."""
  if not query:
    return (0, 0)
  character, variant, traits, series, rarity = _fields(key)
  if search_by in ("series", "rarity"):
    value = series if search_by == "series" else rarity
    return (0, 0) if query.strip().casefold() == value else None

  terms = _terms(query)
  if not terms:
    return None
  names = character + variant if search_by in ("all", "name") else ()
  metadata = traits + (series,) if search_by == "all" else traits if search_by == "traits" else ()
  scores = []
  for term in terms:
    if search_by == "all" and term in RANKS:
      if term != rarity:
        return None
      scores.append(4)
    elif term in names:
      scores.append(2)
    elif len(term) >= 3 and any(word.startswith(term) for word in names):
      scores.append(3)
    elif term in metadata or (len(term) >= 3 and any(word.startswith(term) for word in metadata)):
      scores.append(4)
    else:
      return None

  if names and terms == character:
    return (0, 0)
  if names and terms == variant:
    return (1, 0)
  return (max(scores), sum(scores))


def matches(key, query, search_by="all"):
  return relevance(key, query, search_by) is not None
