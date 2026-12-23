"""Command names and filtering shared by the Crystals Hub screens."""
from utils.string_utils import strip_bullshit


SECTIONS = {
  "manifest": ("Manifest", "Browse your Crystal inventory by rarity and name."),
  "collection": ("Crystal Lab", "Attach a Crystal to a Badge or harmonize one you've already attached."),
  "crystalix": ("Crystalixes", "Vix Crystals on a Badge or manage your Crystalixes."),
  "replicate": ("Replicator", "Redeem Pattern Buffers for up to nine random Crystals at a time."),
  "rematerialize": ("Rematerializer", "Exchange 10 Crystals of one rarity for Pattern Buffers or a higher-rarity Crystal."),
  "auto": ("Auto Attach", "Work with a Badge set or manage rules for incoming Crystals."),
  "trading": ("Crystal Trading", "Swap Crystals with a crewmate or review incoming offers."),
}
SECTION_ROWS = (
  ("manifest", "collection", "crystalix"),
  ("replicate", "rematerialize"),
  ("auto", "trading"),
)
REMATERIALIZE = "crystals rematerialize"
OUTGOING = "crystals trade outgoing"
INCOMING = "crystals trade incoming"
REPLICATE = "crystals replicate"
CRYSTALIX = "crystals attach"
ACCESS = {
  "attach": "crystals attach", "target": "crystals attach", "harmonize": "crystals activate",
  "effects": "crystals activate", "sets": "crystals auto_attach", "rules": "crystals auto_attach_rules",
}
PAGE_SIZE = 25
MANIFEST_SIZE = 7


def normalized(value):
  return strip_bullshit(value.casefold())
