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


def story_text(text, crew):
  values = dict(zip("ABC", map(_bold, crew)))
  return re.sub(r"@([ABC])\b", lambda match: values[match[1]], text)


def story_report(a, result, remaining, reward=None):
  """Render the saved path once, with the incident before the appropriate closing beat."""
  import random
  from services.holodeck.checkpoints import GRADES

  m = a["mission"]
  path = m["paths"][a["checkpoint"]["choice"]]
  index = GRADES.index(result["outcome"])
  crew = list(map(_bold, a["names"]))
  lost, injured, rescue = result["lost"], result["injured"], result["rescued"]
  if index == 4:
    parts = [path["lethalDisaster"]]
  else:
    ending = path["ends"][index]
    close = ""
    if m["split_close"]:
      ending, _, close = ending.partition("\n\n")
    if lost and path.get("lossEpilogues"):
      close = path["lossEpilogues"][index] or close
    elif injured and path.get("injuryEpilogues"):
      close = path["injuryEpilogues"][index] or close
    if "@others" in close:
      close = close.replace("@others", _join(random.sample(path["resetPool"], path["resetCount"])))
    parts = [ending]
    if lost or injured or rescue is not None:
      incident = (path["incidents"][index] if path.get("incidents") else None) or path["incident"]
      if lost:
        incident += " " + path["death"].replace("@D", _join([crew[i] for i in lost]))
      if injured:
        hurt = path["hurt"].replace("@I was ", "@I were ") if len(injured) > 1 else path["hurt"]
        incident += " " + hurt.replace("@I", _join([crew[i] for i in injured]))
      if rescue is not None:
        incident += (f" Transporter Lock beamed {crew[rescue]} straight to Sixbay." if rescue in injured
                     else f" Transporter Lock pulled {crew[rescue]} clear.")
      parts.insert(0 if m.get("incident_before_result") else 1, incident)
    if reward:
      parts.append(m["recruit"].replace("@R", _bold(reward)))
    if close:
      parts.insert(len(parts) - int(bool(reward) and not m["close_last"]), close)

  rows = ["### Away Team Status"]
  for i, who in enumerate(crew):
    if i in lost:
      detail = f"{remaining[i]} remaining" if remaining[i] else "❗ Last copy lost"
      rows.append(f"💀 {who} • Killed in Action • {detail}")
    else:
      status = "Saved by Transporter Lock" if i == rescue else "Returned"
      detail = " • Injured" if i in injured else ""
      expires = result.get("recovery", {}).get(a["crew"][i])
      if expires:
        detail = (detail or " • Resting") + f" until <t:{expires}:f>"
      symbol = "🩼" if i in injured else "✅"
      rows.append(f"{symbol} {who} • {status}{detail}")
  if result["last_copies"]:
    rows.append("\n-# Enhancement progress and Lifetime Archive records are preserved.")
  return MissionReport(story_text("\n\n".join(parts), a["names"]), "\n".join(rows),
                       tuple(i for i in range(3) if i not in lost))
