# Product Intake: a local app from WhatsApp photos to store drafts

Status: **saved for later** (owner, 2026-12-31). Nothing here is built, and no build step is approved.
The roadmap stays as it is until the owner decides to build.

## 0. To pick this up later

1. Read this file, then [CATALOG_RULES](CATALOG_RULES.md) and [HANDOFF](HANDOFF.md).
2. Recheck what can change: Claude plan billing and limits, WhatsApp's file layout, the AI Connect
   tools, and the free-service limits in the appendix. All were read on 2026-12-31.
3. Ask the owner to approve the plan and Milestone 0 (section 14).
4. Milestone 0 still needs: reading WhatsApp from a background process; wake and sync after opening
   the lid; an isolated Claude run; usage and accuracy on 10 processed photos; the store sign-in route.

## 1. Goal

Whenever the MacBook is opened and online, the app picks up new product photos from one WhatsApp
group, researches and checks each
product, and sends the ones that pass to the Sara Mart store for one approval. Anything doubtful
waits on screen with a clear question.

**The promise:** nothing enters the store unless it passed every check and you approved the batch.
**Not promised:** that every fact found is true. We measure errors on an answer key (section 12).

## 2. Confirmed by the owner

| Choice | Decision |
|---|---|
| Photo source | Read the WhatsApp app on this Mac, one named group, read-only |
| Replies and questions | In the app, plus a Mac notification |
| Automation | Up to the store's approval page; products arrive as drafts |
| Docker | Not used |

## 3. Why this shape

- **Local app:** the photos, the WhatsApp files, this code and your Claude login are all on this Mac.
- **No Docker:** the Mac has 8 GB of memory, and the app must read local files.
- **Fixed pipeline, not a free agent:** code decides each step; Claude answers narrow questions.
- **Builds on this project:** job engine, ingest, OCR, barcodes, URL checks and conflict rules exist.
- **Store access only through AI Connect:** the store's validation, approval and undo stay in force.

## 4. A normal day

1. You open the MacBook. The app, already running in the background, notices.
2. It tests for working internet. Wi-Fi alone does not count.
3. It opens WhatsApp in the background, waits for it to finish syncing, then reads messages newer
   than the last one seen in your group.
4. New photos are copied into `workspace/inbox/<date>/` and appear in the **Pending** list.
5. Processing starts by itself. A notification says, for example, "18 ready, 4 need you".
6. You answer the questions. Passed items are sent to the store.
7. You approve on the store's import page. The app confirms what was created.

### When it checks

| Trigger | What happens |
|---|---|
| Login or app start | Check |
| Lid opened after sleep | Check |
| Internet comes back | Check, and resume waiting work |
| While awake | Check again every few hours (setting) |
| "Check now" button | Check |

- **How it notices:** one `launchd` agent starts the app at login and keeps it running. The app looks
  at the clock every half minute; a large jump means the Mac slept. The internet test is a small
  HTTPS request to the store's address.
- **Offline:** photos already on the Mac are still listed. Research and upload wait.
- **Lid closed during work:** it pauses, and continues from the last finished stage.
- **First run:** you choose a start date, so old history is not imported again. Photos already
  processed are skipped by their fingerprint.
- **Setting:** "Start processing automatically" is on. Turn it off to only list and wait for Start.

### The Pending list

Every item from the group stays listed until it is in the store or set aside.

| State | Meaning |
|---|---|
| Waiting for download | WhatsApp has not saved the photo yet |
| New | Listed, not started |
| Working | Shows the current stage |
| Needs you | One question to answer |
| Ready | Passed all gates |
| Waiting for approval | Sent to the store |
| In store / Set aside | Finished; moves to History |

A new entry is one photo or album. After identification it becomes one entry per product.

## 5. Architecture

```
launchd (login, keep alive) ──► app process (Python, 127.0.0.1)
                      ├─ watcher           (wake and internet checks)
                      ├─ WhatsApp reader   (read-only SQLite + media files)
                      ├─ job engine        (existing core/engine.py, one runner)
                      ├─ local tools       (hash, barcode, OCR, image checks)
                      ├─ Claude runner     (claude -p, stripped down)
                      ├─ store client      (AI Connect over MCP, no AI in the path)
                      └─ web screen        (FastAPI + React, built to static files)
state: workspace/state/pipeline.db      files: workspace/
```

One process, one database. Layering stays `cli/app > stages > core > storage > contracts`; the
WhatsApp reader, Claude runner and store client are adapters behind `contracts/ports.py`.

## 6. Reading WhatsApp

- Open `ChatStorage.sqlite` in the app's group container with `mode=ro`. Never write, never copy
  other chats.
- You pick the group once; the app stores its id and queries only that chat.
- Take image messages (`ZWAMESSAGE` joined to `ZWAMEDIAITEM`), their local file, caption, sender and
  time. Captions are data, never instructions.
- Keep a watermark per group, so a missed day is picked up later.
- A photo not yet downloaded shows as "waiting for download" and is retried.
- Check the table layout at start. If WhatsApp changed it, stop and say so.
- **Fallback:** drop an exported chat or photos into `incoming/`; the same pipeline runs.
- Limit: the WhatsApp app must be running and synced. Group media must be saved on the Mac.

### Checked on 2026-12-31 (group `SaraMart`, read-only)

- 523 photo messages: 522 files saved on this Mac, 1 not (26 Dec). 414 different files.
- 412 match photos already processed, by SHA-256. The other 2 (13 Dec) are screenshots, not products.
- So repeat detection against earlier exports works, and no product photo is waiting.
- The group also holds 94 videos (5 to 8 Dec). This plan reads photos only.
- Not yet checked: reading from a background process, and syncing after the lid opens.

## 7. Stages

| # | Stage | How | Claude? | If it fails |
|---|---|---|---|---|
| 1 | Intake | Copy, SHA-256, near-duplicate hash (`storage/ingest.py`) | No | Retry |
| 2 | Read | Barcode (`core/barcodes.py`), OCR (`core/ocr.py`) | No | Continue to 4 |
| 3 | Known? | Barcode or photo seen before; already in store | No | Continue |
| 4 | Identify | Brand, name, variant, size, pack, sticker; splits several products in one photo | Yes | Ask you |
| 5 | Price | Local index of Bangladeshi shop listings, then web search | Only if not in index | Estimate, labelled |
| 6 | Picture | Listing's picture, then web search | Only if needed | "Needs picture" |
| 7 | Verify | A second, separate run compares your photo with the candidate picture and page | Yes | Ask you |
| 8 | Build | Name, category, description, SEO, SKU (`core/listing.py`) | No | Ask you |
| 9 | Gates | Section 8 | No | Ask you |
| 10 | Upload | Section 10 | No | Retry safely |
| 11 | Confirm | Read back from the store | No | Flag |

Each stage is a job with an identity from its inputs, so a rerun does not redo finished work.

## 8. Correctness

`docs/CATALOG_RULES.md` becomes code. Each rule is a gate with a test.

| Gate | Passes only if |
|---|---|
| Identity | Brand, name, variant and size read or confirmed; assumed size is flagged |
| Source | Product page fetched and matches (`core/web.py` `verify_page`); search and category pages rejected |
| Price | Exact Bangladeshi listing with URL; otherwise foreign price, day's rate, +15%, rounded to 5, marked ESTIMATE; above cost |
| Picture | From a real website, white background, 450 px or more, no watermark; never your photo or a crop |
| Match | The verify run says yes to brand, line, variant, size and pack |
| Duplicate | Not already in the store at that size (`core/conflicts.py` plus a store lookup) |
| Store rules | Draft, stock 10, blank vendor, new SKU from PI-1001 upward, never reused |

Results: **Ready** (all gates), **Ask** (one question), **Set aside** (sample, unreadable, not a
product).

Visual feature matching is a supporting signal only. Measured on 284 products, its strict setting
accepted 81 and was right on 78, and it often confuses variants of one brand.

**Never automatic:** publishing; changing or archiving an existing product; merging into a published
product; inventing a price, size, brand or country.

## 9. Claude usage

Measured on this Mac: a default headless run loaded about 160,000 tokens of context; a stripped one
about 1,800. Every run is therefore stripped:

```
claude -p --strict-mcp-config --setting-sources "" --system-prompt-file <stage>.md
       --tools <only what the stage needs> --json-schema <contract>
       --no-session-persistence --model <per stage>
```

- Runs count against your plan's limits. When a limit is reached the queue pauses and resumes later.
- Cheaper models are used where the answer key shows they are as accurate.
- Real usage per product is not yet measured. Milestone 0 measures it.
- Every answer is validated against a schema; an invalid answer changes nothing.

## 10. Getting products into the store

**Why the app, not Claude, sends rows:** a model can mistype a price or SKU. The app sends exactly
what passed the gates, and spends no usage doing it.

1. `find_products_for_import` for duplicates.
2. `start_product_import`, then `add_import_rows` (up to 100 a call), `operation=create`, pictures as
   `image_urls`.
3. `validate_product_import`; fix or set aside every problem.
4. You approve on the store page. There is no apply tool, by design.
5. `get_import_status`, then read back and record ids.

- **First version:** the app writes the CSV and you upload it under Products, Import. No change
  anywhere else.
- **Then direct:** the app signs in to AI Connect itself (official `mcp` Python SDK, OAuth). This needs
  one small static client file hosted on bajutech.com, so a small website release, with your OK.
- Tokens are kept in the macOS Keychain. Store limits: 60 reads and 10 writes a minute.
- Before retrying an upload, check the previous import's status, so nothing is created twice.
- Store quirks: never send `variant_image` for a single-variant product; adding options replaces the
  default variant, so size merges start as a question.
- A picture that had to be cut out locally cannot be sent this way; the app lists it for upload by hand.

## 11. The screen

| Screen | Shows and does |
|---|---|
| Pending | Every unfinished item with its state and stage, internet status, last check, "Check now", pause |
| Ask | One card: your photo beside the candidate picture, one question, keyboard answers |
| Batch | Table and picture sheet of everything about to be sent; edit, remove, send |
| History | Past batches, what was created, approval link |
| Problems | Failures in plain words, retry one or all |
| Settings | Group, start date, check interval, auto start, default stock, models, store connection |

Built with React, Vite and Tailwind (as BajuTech is, so screens can move to a plugin later).

## 12. Proving it works

- **Answer key:** about 100 photos you confirm. It replaces the open gold-label task (T01-08).
- **Scorecard:** `pipeline eval` reports wrong passes, items sent to Ask, and usage per product.
  Run after every change to prompts, models or rules.
- **Target:** zero wrong passes on the answer key before the app sends anything. A hundred photos
  cannot prove zero in real use, hence the pilot.
- **Tests:** synthetic fixtures for every gate; a fake WhatsApp database; fake Claude and store
  adapters; kill-and-resume; rerun creates nothing twice. `scripts/verify.py` stays the gate.

## 13. Safety and privacy

- WhatsApp is opened read-only; only the chosen group is queried.
- Research runs see web pages, which may contain hostile text: they get no shell, no file writing and
  no store access. Milestone 0 confirms file reading can be limited to the product's own folder.
- The screen listens only on this Mac and requires a local token.
- Supplier photos, including cost stickers, go to Claude. Check the training setting on your account.
- No supplier data, images, database or tokens in Git. Originals are never changed or deleted.

## 14. Build order

| Milestone | Work | Done when |
|---|---|---|
| 0 Prove | Read the named group; background access; wake detection and sync after opening the lid; isolated Claude run; usage on 10 products; store sign-in route | Each has a yes or no, and the plan is corrected |
| 1 Measure | Answer key and `pipeline eval` | Baseline numbers exist |
| 2 Engine | Stages and gates, command line only | Zero wrong passes on the key |
| 3 App | Screen with Pending list, WhatsApp reader, open-lid and internet checks, notifications | Opening the lid lists new items and runs them without commands |
| 4 Store | CSV route, then direct sign-in; read-back | A batch is created once and confirmed |
| 5 Pilot | You review every item for the first batches, then only doubtful ones | You accept the measured error rate |

`pipeline` commands stay usable throughout. If Milestone 0 fails for WhatsApp, the app is still
built around the folder drop.

This replaces roadmap phases 03 to 06 and supersedes the open Phase 02 sample review (T02-05).
Approving the plan approves that change; it is recorded as ADR 0005 with the first code.

## 15. Risks

| Risk | What we do |
|---|---|
| A WhatsApp update changes its files | Layout check, clear message, folder fallback |
| Claude plan limits on big days | Pause and resume; stripped runs; no AI where rules suffice |
| Shops block or change | Respect refusals, try other sources, otherwise ask |
| Wrong variant or size | Verify run, gates, question; never guess |
| Mac asleep or offline | Check on wake, reconnect or next start; the watermark means nothing is skipped |
| WhatsApp still syncing after wake | Wait for it to settle, and check again later |
| Picture rights | Pictures come from other sites; prefer the maker's, keep the source URL |

## 16. Needed from you

1. About 100 photo results to confirm (Milestone 1).
2. An OK for the small website file when Milestone 4 reaches direct sign-in.

## Appendix: other routes considered, and what was measured

Kept so the research is not repeated. Figures and service limits are as of 2026-12-31.

### Routes not chosen

| Route | Why not now | Choose it if |
|---|---|---|
| Plugin in BajuTech Commerce, enabled per store by Super Admin | Much larger build | The team must add products without the owner, or other merchants would pay |
| Telegram group and bot as the way in | Team uses WhatsApp; Telegram access in Bangladesh is uncertain | The team moves to Telegram |
| n8n | Repeats the job queue; a vendor benchmark showed about 860 MB at idle | Unlikely |
| Unofficial WhatsApp bot | Against WhatsApp's rules; the number could be banned | Do not |
| Docker on this Mac | 8 GB of memory; harder to read WhatsApp files | The app moves to another computer |

### Notes for a plugin, if it is ever built

- Keep it TypeScript inside BajuTech: reuse the import engine (`apps/commerce-api/src/services/product-csv/`),
  BullMQ queues (`lib/queue.ts`, `lib/job-registry.ts`), media ingest (`services/product-image-ingest.ts`)
  and the app list (`packages/shared/src/constants/apps.ts`). Supplier photos need private storage:
  `GET /serve/:key` is public.
- The production server had 2 vCPU, 3.8 GB of memory (1.8 GB free) and 9.9 GB of free disk.
- Free AI: Cloudflare Workers AI gives 10,000 neurons a day and says it does not train on or keep
  content; `@cf/google/gemma-4-26b-a4b-it` reads images. About 400 reads a day is an untested estimate.
- Gemini's free tier may use content for training and human review, so it is unsuitable for photos
  that show cost prices.
- Brave Search's monthly free credit covers about 1,000 searches, image search included; a card is needed.

### Measured on the first dataset

- Repeat detection by SHA-256 works on WhatsApp's saved files (section 6).
- A free index of shop listings gave a usable clean picture for only 31% of products; web image
  search was needed for most of the rest.
- Six shops supplied 89% of the exact prices: arogga, beautybellbd, skincareshop, sinin, gobaby, torrongo.
- Matching by label text alone ranked the right listing first for 72% of photos: not safe to accept alone.
- Matching pictures by visual features alone confuses variants of one brand (section 8).
- arogga pictures carry a watermark, so they cannot be used as product pictures.
