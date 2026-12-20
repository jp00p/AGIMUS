"""Review public Design Project symbols and generate a local AGIMUS Badge migration."""

import argparse
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
  sys.path.insert(0, str(ROOT))

from scripts.badge_import.catalog import load_catalog
from scripts.badge_import.changes import Matcher
from scripts.badge_import.inventory import inventory, key, slug_for
from scripts.badge_import.output import migration_path, publish


def options():
  parser = argparse.ArgumentParser(description=__doc__)
  parser.add_argument("--dry-run", action="store_true", help="Report only. No prompt, image downloads or output files.")
  parser.add_argument("--database", action="store_true", help="Also check badge_info using the repository DB_ settings.")
  parser.add_argument("--version", help="Migration version, defaulting to the next unused minor release.")
  parser.add_argument("--only", nargs="+", metavar="SLUG", help="Restrict the import to the listed symbol slugs or URLs.")
  parser.add_argument("--dir", type=Path, help="Use a legacy badges-metadata.json directory instead of the website.")
  mode = parser.add_mutually_exclusive_group()
  mode.add_argument("--renames-only", action="store_true", help="Only update names and Design Project URLs.")
  mode.add_argument("--additions-only", action="store_true", help="Only import new Badges.")
  return parser.parse_args()


def report(heading, badges):
  print(f"\n{heading} ({len(badges)})")
  for badge in badges:
    details = [badge.franchise, badge.reference, badge.period, badge.quadrant]
    print(f"  {badge.title} | " + " | ".join(item or "unspecified" for item in details))
    print(f"    {badge.url} -> {badge.filename}")


def report_renames(changes):
  print(f"\nProposed name and link updates ({len(changes)})")
  for change in changes:
    old, new = change.before, change.after
    if old.title == new.title:
      print(f"  {old.title} (link only)")
    else:
      print(f"  {old.title} -> {new.title}")
    if old.url != new.url:
      print(f"    {old.url} -> {new.url}")
    print(f"    Keep {old.filename}")


def main():
  args = options()
  print("Checking AGIMUS inventory and the Design Project catalog...", flush=True)
  known = inventory(ROOT, args.database)
  badges = load_catalog(args.dir)
  latest = max(b.created for b in badges)
  if latest:
    print(f"Newest published entry in this response: {latest[:10]}")
  slugs = {key(slug_for(item) or unquote(item)) for item in args.only or []}
  missing = slugs - {key(b.slug) for b in badges}
  if missing:
    raise ValueError("Unknown symbol slug(s): " + ", ".join(sorted(missing)))

  matcher = Matcher(badges, known)
  plan = matcher.plan(only=slugs, historical=bool(args.dir))
  selected = [] if args.renames_only else plan.additions
  changes = [] if args.additions_only else plan.renames
  print(f"{len(badges)} symbols in the catalog. Existing Badge IDs and artwork stay in place.")
  if args.dir:
    print("Historical JSON cannot rename existing Badges.")
  if not args.additions_only:
    report_renames(changes)
  if not args.renames_only:
    report("Proposed additions", selected)
  if plan.older:
    report("Unmatched older symbols (check for renames before using --only SLUG)", plan.older)
  if plan.conflicts:
    print(f"\nSkipped conflicts ({len(plan.conflicts)})")
    for badge, reason in plan.conflicts:
      print(f"  {badge.title} | {reason} | {badge.url}")
  if not selected and not changes:
    print("\nNo changes selected. No files written.")
    return

  path = migration_path(ROOT, args.version)
  print(f"\nPlan: {len(selected)} new PNGs, {len(changes)} in-place updates and {path.relative_to(ROOT)}")
  if args.dry_run:
    print("Report only. No files written.")
    return
  if input("Generate the proposed changes? [y/N] ").strip().lower() not in ("y", "yes"):
    print("Canceled. No files written.")
    return

  publish(ROOT, selected, changes, path)
  print(f"Created {len(selected)} new Badge images and {path.relative_to(ROOT)}.")
  print("Review the files before applying the migration. No SQL was applied or files staged.")


if __name__ == "__main__":
  try:
    main()
  except (EOFError, KeyboardInterrupt):
    sys.exit("\nCanceled.")
  except (OSError, ValueError, KeyError, ImportError) as error:
    sys.exit(f"Badge update stopped: {error}")
