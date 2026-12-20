"""Plan incoming and bulk attachments from inventory snapshots without writing to the database."""
from dataclasses import dataclass


@dataclass(frozen=True)
class BadgeSet:
  prestige: int
  category: str
  selection: str

  @classmethod
  def from_rule(cls, rule):
    return cls(rule["prestige_level"], rule["category"], rule["selection"])


def rule_settings(rule):
  if rule:
    return rule["id"], rule["crystal_type_id"], BadgeSet.from_rule(rule), bool(rule["harmonize"])


@dataclass
class Plan:
  rows: list
  pairs: list
  switches: list
  available: int
  reserved: int
  targets: int
  prior: dict | None

  def signature(self):
    protected = {r["badge_instance_id"] for r in self.rows if r.get("active_crystalix_id")}
    return self.pairs, self.switches, protected, self.targets, rule_settings(self.prior)


def make_plan(rows, copies, prior, *, bulk, existing, harmonize):
  loose = [c["id"] for c in copies if not c["reserved"]]
  targets = [b for b in rows if b["in_user_collection"] and b["attached"] is None]
  pairs = [(c, b["badge_instance_id"], b["crystal_id"] if harmonize else None)
           for c, b in zip(loose, targets)] if bulk else []
  switches = [(b["badge_instance_id"], b["attached"], b["crystal_id"]) for b in rows
              if existing and not b.get("active_crystalix_id") and b["attached"] and b["crystal_id"] != b["attached"]]
  return Plan(rows, pairs, switches, len(loose), len(copies) - len(loose), len(targets), prior)


def event_pairs(rows, copies, arrivals, gained):
  loose = [c["id"] for c in copies if not c["reserved"]]
  targets = [r["badge_instance_id"] for r in rows if r["in_user_collection"] and r["attached"] is None]
  # Incoming copies fill any eligible badge. Existing copies fill newly acquired badges.
  pairs = list(zip((c for c in loose if c in arrivals), targets))
  used = {c for c, _ in pairs}
  pairs.extend(zip((c for c in loose if c not in used), (b for b in targets[len(pairs):] if b in gained)))
  return pairs, len(targets)
