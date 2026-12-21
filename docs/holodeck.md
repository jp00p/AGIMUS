# Holodeck

This overlay targets AGIMUS v4.2.0 and Pycord 2.8.1. It includes the catalog, schemas, migration, Hub and rendering code. It reads the original artwork locally without renaming the files. No live DataCore calls or Timelines star ratings are required.

## Program loading

The Program loading overlay follows the Divisions overlay. It requires no further SQL after the hockey cleanup. Replace the three entries in `PROGRAM_GIFS` in `views/holodeck/hub.py` to customize The Arch independently of Crystals. Keep at least one direct GIF URL. The two-second minimum in `PROGRAM_DISPLAY_SECONDS` includes the time spent generating results. The message stays private, has no controls, and displays one animation per run. A rejected debit returns to The Arch. For an unconfirmed channel post, check Recent Acquisitions before spending again.

## Updating an existing Holodeck installation

Before deploying the retirement update, stop the bot, back up the database, and run `migrations/holodeck_retire_hockey.sql` once on an existing Holodeck database. This removes both hockey variants from inventory and archive counts and cancels pending offers containing them. Historical receipts remain intact. The next roster load clears retired pins, updates Wishlist references, and selects the earliest remaining copy as Prime if needed. A fresh install skips this cleanup.

Apply the catalog and Program overlay to the project root and restart AGIMUS. If the Holodeck migration has already been applied, the retirement cleanup is the only SQL needed. Inventory, Prime choices, trades, and history retain their original keys. Current displays use the updated rarity of each variant. Past receipts retain the recorded values.

## First install

1. Back up the database and unpack the overlay into the AGIMUS root. The overlay replaces whole files. Review local edits before merging.
2. Put the supplied `stt_portraits.zip` in `data/holodeck/` or the repository root. To use individual PNGs, expand that same archive under `data/holodeck/` so that `stt_portraits/headshots/` and `stt_portraits/full_body/` are inside it. Loose files take precedence. Keep the large ZIP out of Git and ensure the deployment includes one of these artwork sources.
3. Make sure the server has `#holodeck-4`, `#bahrats-bazaar` and `#gelrak-v`. The bot discovers the channel names at startup. If a name differs, map the expected key under `channels` in your local configuration. Enable viewing, sending, attaching files and embedding links in the relevant channels, including the XP notification channel.
4. Apply `migrations/v4.3.0.sql` once against the existing v4.2.0 database. A fresh install uses the included schema. The migration renames the wallet in place and retains balances. Keep old bot workers from processing events during the cutover. The Make target needs the app container running. If it is stopped, use the MySQL client against the correct database directly.

```powershell
$env:MIGRATION_FILE = "./migrations/v4.3.0.sql"
make db-migrate
```

5. Start or restart AGIMUS with the updated files. Confirm slash command sync and open `/holodeck` in the test server. A missing art archive will prevent image rendering. Verify a full-body card before enabling event processing on the main server.

## Smoke checks

- Open the private Hub in a regular channel, then in each dedicated channel. The Arch spends only in `#holodeck-4` and Trading works in the Bazaar. Public collection posts use the badge collection blocklist. Public launchers should survive a restart.
- Test a new member and a member already above Level 1. The next qualifying level grants Captain Robert DeSoto and three additional Pattern Buffers once, even if the member already ran a Program. A welcome crossing several levels grants only DeSoto at the final level. The public welcome follows the badge and Holo card. Later levels grant one roll per level crossed. Existing ordinary Buffer rolls above Level 1 continue independently. The grant does not reset with Prestige or when XP is lowered. Debug XP corrections do not give Holos.
- Check that spending at The Arch reduces the balance in the Replicator and vice versa. Review the total before pressing Run Program. Check a 12-Buffer batch with both 11 and 12 Buffers available. A single run uses the selected Program for all one to four draws.
- Compare two variants, set Prime, and pin one to the Dustbuster Club. Assign a Bridge officer to follow Prime and change Prime again. The Club stays pinned. The nine Bridge positions allow one officer per character. The six Club positions allow distinct variants of the same character.
- Test a two-for-one trade, a gift, a last-copy warning, and a locked variant. An offer can include the sender's last unlocked copy. Recipients expose duplicates by default and can make a specific last copy requestable. Captain DeSoto is a protected welcome Holo. A gift requires acceptance. Up to five variants can be traded on either side. Drafts with four or more total entries use text details. Reviews and announcements use compact details on sides with more than two variants. A stale offer can be cancelled or declined and recreated.
- If a Discord post fails after a successful database commit, check Roster → Recent Acquisitions and the wallet before spending again. Recent displays unique variants from the last 60 acquisitions. Trades can be reviewed from Trading even if the notice failed.

## Catalog and balance

The editable `data/holodeck/catalog.csv` contains 2,035 variants grouped into 864 characters. The `symbol` identifies an inventory item and its source artwork. Keep existing symbols, character names used as group keys, and numeric archetype IDs stable after launch. Migrate saved preferences and history if keys change. A new catalog row needs both PNGs. Name the files with the symbol followed by `_headshot.png` and `_full.png` respectively.

The variant assignments in the CSV are authoritative. Assign Programs according to the depicted role or episode. A trait alone can be misleading. Captain Angel belongs to Command and Red Alert, while Bridge Beverly Crusher is in Tricorders Out. The old `promenade` key now identifies `Meanwhile...`. No residual category is required. The first and second Program fields are equivalent for generation.

Common covers ordinary appearances, Uncommon covers familiar alternatives, Rare highlights episode variants and Legendary is for standout costumes, transformations, and set pieces. Mythics are individually curated. Don't enforce quotas by Program. Keep at least one Holo per ordinary tier in every Program. The current catalog includes flavor text for every variant. Cards with blank flavor display a gold star. Lower Decks uses `LDX`. Prestige has no effect on the catalog.

The Arch generates 1–4 Holos per run. To Boldly Go costs 1 Pattern Buffer per Holo. Fully Functional and Through the Looking Glass cost 3 each. All other focused Programs cost 2 each. Prices are fixed independently of catalog edits. The balance check, debit, and receipt cover the whole batch. Prior receipts record the original Buffer expenditure. Echelon grants remain free.

| Program | Variants | Buffers per Holo |
| --- | ---: | ---: |
| To Boldly Go | 2,034 | 1 |
| The Captain's Table | 301 | 2 |
| Warp Corps | 216 | 2 |
| Tricorders Out | 248 | 2 |
| Red Alert | 388 | 2 |
| After Hours | 458 | 2 |
| Meanwhile... | 279 | 2 |
| Fully Functional | 128 | 3 |
| Through the Looking Glass | 173 | 3 |
| Strange Energies | 309 | 2 |

Primary and secondary Programs overlap. To Boldly Go contains each rollable variant once. Program selection narrows the pool but keeps the same rarity odds. An individual variant can be easier to target in smaller pools.

| Rarity | Variants | Chance per draw |
| --- | ---: | ---: |
| Common | 695 | 46% |
| Uncommon | 572 | 28% |
| Rare | 441 | 16% |
| Legendary | 225 | 8% |
| Mythic | 101 | 2% |

After choosing a rarity, each never-acquired variant in that pool has weight 3. Each previously acquired variant has weight 1. If one out of 100 remains unseen the chance of filling that gap is 3/102 given that pool and tier. Once acquired, its weight drops to 1 even after trading it away. Each draw in a batch updates the archive before the next draw. A new character's first owned variant becomes Prime. Additional copies have independent inventory records.

## Extension points

- `holo_events` stores dated acquisitions, Program receipts, welcome credits, outgoing transfers and team changes. For Wrapped, count received events for acquisitions and program events for spending. Do not double-count the nested results. Each side of a completed trade has a trade_complete event. No new Wrapped card ships here.
- Hidden accomplishments are inactive. An approved entry in `queries/holodeck.py` maps a stable key to a predicate and metadata with a title. The first matching event saves one record per owner and milestone. The notice worker posts the mention in `#holodeck-4` and marks the record announced. No conditions, cosmetic grants or reward distribution are enabled.
- Future Crystal attachments can reference the stable Holo instance ID. A trade changes the owner of the instance and preserves that ID. Crystal attachment and transfer rules remain undecided.
- To roll the application back, quiesce writes and rename `pattern_buffer_credits` back to `crystal_pattern_buffers` before starting v4.2.0. Retain the Holo tables. Renaming the wallet alone does not reverse grants, trades or spending.

## Visual options

The trading banner uses the personnel cards icon (`TRADE_ICON = "A"`). Full-body art uses opaque edge detection for contact shadows and ignores faint exported shadows when setting the baseline. Explicitly hovering variants are listed in `rendering/holodeck/scale.py`. Check new poses in the single, group and Bridge renders before release.

For multi-Holo results and the Dustbuster Club, edit `HEIGHTS` in `rendering/holodeck/scale.py` by character name or `VARIANTS` by symbol. These are visual estimates in relative units. Unlisted standing figures use 176. The group shares a floor and scale, with a width limit for costumes and props. AGIMUS has variant-specific group heights and a separate close-up size. Badgey and very wide compositions fit their individual frames. Single cards and the Bridge captain keep portrait framing.

The five ordinary ranks use the Crystal emoji and the bundled Twemoji PNGs. The welcome-only Special rank uses ✨.
