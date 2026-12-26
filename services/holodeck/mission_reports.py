"""Render a resolved deployment. This module never rolls outcomes or mutates inventory."""
import re
from dataclasses import dataclass

ROLES = ("Commander", "Specialist", "Support")
TOKENS = re.compile(r"@([ABCRXDL])\b")


@dataclass(frozen=True)
class MissionReport:
  narrative: str
  status: str
  returning_slots: tuple[int, ...]


def _bold(name):
  if not isinstance(name, str) or not name.strip() or "\n" in name or "\r" in name:
    raise ValueError("A single-line catalog name is required.")
  value = re.sub(r"([\\*_~`|])", r"\\\1", name.strip())
  return f"**{value}**"


def _join(names):
  if len(names) < 3:
    return " and ".join(names)
  return f"{', '.join(names[:-1])}, and {names[-1]}"


def render_report(mission, outcome, crew, *, lost=(), rescued=None, remaining, reward=None):
  """Use ordered catalog names and final per-slot counts after settlement.

  lost contains zero-based slot indices after protection. rescued is the slot
  actually saved by a Transporter Lock, not the mere purchase of protection.
  remaining includes any same-variant reward credited during settlement.
  """
  if len(crew) != 3 or len(remaining) != 3:
    raise ValueError("Three crew slots and final counts are required.")
  if any(type(n) is not int or n < 0 for n in remaining):
    raise ValueError("Invalid remaining quantity.")
  lost = frozenset(lost)
  affected = lost if rescued is None else lost | {rescued}
  if rescued in lost or any(type(i) is not int or i not in range(3) for i in affected):
    raise ValueError("Invalid or overlapping casualty and rescue slots.")
  if outcome == "exceptional" and affected:
    raise ValueError("Exceptional success guarantees a full return.")
  if reward is not None and outcome not in ("success", "exceptional"):
    raise ValueError("Only successful missions grant Holos.")
  names = [_bold(name) for name in crew]
  values = dict(zip("ABC", names))
  lines = list(mission["reports"][outcome])
  if affected:
    scene = mission["incidents"][outcome]
    values["X"] = _join([names[i] for i in sorted(affected)])
    lines[-1:] = [scene["action"], scene["threat"]]
    if rescued is not None:
      values["L"] = names[rescued]
      lines.append(scene["rescue"])
    if lost:
      values["D"] = _join([names[i] for i in sorted(lost)])
      lines.append(scene["death"])
    lines.append(scene["after"])
  if reward is not None:
    values["R"] = _bold(reward)
    lines.append(mission["reward"])
  narrative = TOKENS.sub(lambda token: values[token[1]], "\n\n".join(lines))
  rows, losses = [], []
  for i, name in enumerate(names):
    if i in lost:
      warning = "" if remaining[i] else " • ❗ Was Last Copy"
      rows.append(f"💀 {name} • Killed in Action{warning}")
      detail = f"{remaining[i]:,} remaining" if remaining[i] else "Last copy lost"
      losses.append(f"{name} • 1 copy permanently removed • {detail}")
    elif i == rescued:
      rows.append(f"✅ {name} • Saved by Transporter Lock")
    else:
      rows.append(f"✅ {name} • Returned")
  status = "### Away Team Status\n* " + "\n* ".join(rows)
  if losses:
    status += "\n\n" + "\n".join(losses)
  if any(i in lost and not remaining[i] for i in range(3)):
    status += "\n\n-# Enhancement progress and Lifetime Archive records are preserved."
  return MissionReport(narrative, status, tuple(i for i in range(3) if i not in lost))
