"""Render a resolved deployment. This module never rolls outcomes or mutates inventory."""
import re
from dataclasses import dataclass

ROLES = ("Commander", "Specialist", "Support")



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
      if rescue is not None and result.get("rescue_effect"):
        incident += f" {crew[rescue]} survived thanks to {result['rescue_effect']}."
      elif rescue is not None:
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
      source = result.get("rescue_effect", "Transporter Lock")
      status = f"Saved by {source}" if i == rescue else "Returned"
      detail = " • Injured" if i in injured else ""
      expires = result.get("recovery", {}).get(a["crew"][i])
      hours = result.get("hours", {}).get(a["crew"][i])
      if hours:
        detail = (detail or " • Resting") + f" for {hours} hours"
      elif expires:
        detail = (detail or " • Resting") + f" until <t:{expires}:f>"
      symbol = "🩼" if i in injured else "✅"
      rows.append(f"{symbol} {who} • {status}{detail}")
  if result["last_copies"]:
    rows.append("\n-# Enhancement progress and Lifetime Archive records are preserved.")
  return MissionReport(story_text("\n\n".join(parts), a["names"]), "\n".join(rows),
                       tuple(i for i in range(3) if i not in lost))
