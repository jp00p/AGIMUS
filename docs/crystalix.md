# Crystalix

In `/crystals`, open **Crystalix**, select a badge in an unlocked Prestige tier, then choose **Mix Crystals** or inspect one already on the badge. The builder prefers eligible copies attached to the selected badge and shows the source for each ingredient. Saved Crystalixes travel with their badge. Unmixing returns the component copies to the current owner's inventory.

## Apply the overlay

1. Extract the overlay over the current AGIMUS checkout after the Level and Manifest layout overlay.
2. Back up the database. Pause the bot and apply `migrations/v4.1.0.sql` to the existing MySQL database after `v3.29.0.sql`. Fresh installations use the included `data/schema.sql`.
3. Publish a catalogue as described below. The Crystalix screen shows a waiting message while the catalogue is empty. Orchid purchases and level-up rolls begin after publication. Previous levels do not receive retroactive rolls.
4. Restart AGIMUS and open `/crystals`. No files need to be deleted when applying this overlay.

For a Docker Compose checkout with the usual AGIMUS `.env`, run from the repository root with the database service running.

```sh
docker compose stop app
docker compose run --rm --no-deps app bash -c 'set -a; source ./.env; set +a; exec mysql --host="$DB_HOST" --user="$DB_USER" --password="$DB_PASS" "$DB_NAME" < migrations/v4.1.0.sql'
docker compose up -d app
```

## Development pilot

Use a development database. The included pilot covers 28 combinations of seven crystal types, including Mythic and Unobtanium examples. The script reads the bot's database settings from `.env` or the environment. Run it in the bot's Python environment from the repository root.

```sh
python scripts/crystalix_catalog.py scripts/crystalix_pilot.csv --pilot
python scripts/crystalix_catalog.py scripts/crystalix_pilot.csv --pilot --apply
```

## Production catalogue

Export from the target database so the worksheet reflects its installed crystal types and previously published names.

```sh
python scripts/crystalix_catalog.py --export crystalix_names_to_curate.csv
```

Fill the `name` column with approved names. The export includes the canonical key and the ingredient names for each missing combination. Keep these identifiers intact. The importer checks legal combinations, catalogue completeness, length, and normalized uniqueness. It preserves existing names and rolls back unless `--apply` is supplied.

```sh
python scripts/crystalix_catalog.py crystalix_names_to_curate.csv
python scripts/crystalix_catalog.py crystalix_names_to_curate.csv --apply
```

When adding new crystal types later, export and name their missing combinations before publishing those types for Crystalix.

## Rendering

AGIMUS caches composite frames under `.cache/crystal_effects/crystalix/`. Rendering takes place before Mix confirmation. Existing badge rendering adds Prestige framing to the shared frames. If a preview cannot upload, the Mix cannot proceed. Saved Crystalixes can still be unmixed.
