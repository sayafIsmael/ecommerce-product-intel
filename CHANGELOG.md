# Changelog

## 2026-12-31: everything published, CI removed
- Published the 368 draft products at the owner's request; 795 of 795 published, stock 10.
- Removed the GitHub Actions workflow; the quality gate runs locally.

## 2026-12-31: missing and wrong pictures across the live store
- Added pictures to 54 products, replaced 7 wrong-variant ones, removed 1.
- Replaced 15 small pictures with larger copies and tidied 2 defective ones.
- Fixed brands, names and descriptions on a few older products.
- Rules now require a correct picture on every listed product and a whole-catalogue check.

## 2026-12-31: picture fix, fifth import, catalogue rules
- Added `docs/CATALOG_RULES.md` and `scripts/check_images.py` with tests.
- Replaced supplier-photo crops on 305 products; removed them from 56 with no correct web picture.
- Imported 13 new codes (PI-1472 to PI-1484), switched on PI-1327, renamed PI-0088 (TRESemmé).

## 2026-12-31: cleanup of the imported batch
- Switched on eight new sizes; corrected five prices and one size (PI-1446, 100ml) from local listings.
- Fixed pictures on PI-0138, 1046, 1239; retired duplicate PI-1270; backed up the photos.

## 2026-12-31: sizes added to live products, batch closed
- Eight live products got their other sizes as disabled variants.
- The batch photos moved from `incoming/` to `workspace/originals-archive/2026-12-31/`.

## 2026-12-31: sizes merged into variants
- Draft listings of the same product in other sizes are now one product with size options.
- Archived the emptied drafts and the duplicate PI-1139.

## 2026-12-31: import audit and fourth import
- 16 wrongly held rows imported as drafts with stock 10 (388 of 471 rows in the store).
- Fixed two bad main pictures (PI-1046, PI-1239) and a missing brand in one name (PI-1154).

## 2026-12-31: third import
- 38 leftover products priced and imported as drafts with stock 10. 99 rows stay out; see HANDOFF.

## 2026-12-31: second import
- 114 more products imported as drafts with stock 10, priced from shop listings, sister variants or
  converted foreign prices. 137 rows stay out; see HANDOFF.

## 2026-12-31: labelled estimates in the reviewed file
- `price_url: estimate`, or `basis: closest` / `comparable`, exports a price marked as an estimate
  (LOW confidence in the annotated file), never as a shop price.

## 2026-12-30: strict run complete
- All supplier photos on this Mac reviewed into a draft CSV with a held-back file; nothing imported.
- The reviewed file accepts `price_url: owner` for a price the owner gave.
- Second price search from shops' public sitemaps resolved more held rows.

## 2026-12-30: strict export
- `enrich export --reviewed`: only checked prices and photos make a row ready; held file says why.
- The reviewed file can set `name` / `size`, to list a multi-pack as single units.
- Reviewed images may be uploaded photo file names; they go to `image_files`.

## 0.2.7
- `enrich export` compares with a fresh store export (`--store-export`, required unless
  `--no-store-check`), with earlier suppliers and inside the batch (`core/conflicts.py`). Matches are
  held back with the reason; `--release <handle>` exports one a person judged to be different.
- Migration 007: a new database numbers products from PI-1001, after the codes already in the store.
- `config/store_categories.yaml` maps proposed categories to the store's tree. Corrections need the
  original text (`only_if`), not only a product id.
- Formatted three Sara Mart scripts so the quality gate passes again.

## 0.2.6
- Photo review: the export was compared with the original shelf photos. Two readings were wrong
  ("Vatisy" is printed "Vatiny"; the "Ultra White ... Gluta x3" soap is the Fiorae brand). Fixes live
  in `config/corrections.yaml` (applied at export, with the photo evidence) and are flagged in the
  report as `name_corrected_after_photo_review`. Fiorae and GlucoBright now have shop prices and photos.
- Result: 401 rows / 401 of 423 products have photo links; 22 products have none.

## 0.2.5
- Owner asked for photos on every product, accepting another pack size. `enrich run --similar-images`
  (default) also reads pages that matched brand and product but not the pack size or variant, plus
  hand-picked web-search pages; their photos fill `image_urls` only after the exact-page photos and
  never supply a price. Report column `image_basis`: exact_product_page / other_pack_same_product /
  closest_product_page / none. Annotated `x_has_image` shows the same. Only https photo links are kept.
- Result: 395 of 423 products have photo links (was 209 rows); 28 products have none.

## 0.2.4
- Every row now carries generated listing fields: proposed `categories` (Beauty & Personal Care tree),
  `description`, `seo_title`, `seo_description` and a stable `sku` (`PI-0000`), built only from facts
  already on the row (`core/listing.py`). Fields with no source stay blank on purpose.
- New `enriched_products_annotated.csv`: same rows grouped into trust sections (A shop price,
  B price estimated, C estimated price and/or unsure identity) with blank rows between sections and
  products, plus `x_` columns for LLMs and people (action, confidence, price basis, source, note).
  Not for import. `README_FOR_PEOPLE_AND_LLMS.md` explains the layout and decision rules.
- `enriched_products.csv` stays the strict import file: 477 rows, 40 template columns, no blank rows.

## 0.2.3
- Owner released the low-confidence and partly legible products with estimated prices
  (`enrich export --release-doubtful`, default on). Reading notes such as "(variant not legible)" are
  stripped from names; the report notes `released_low_confidence_reading`. Products with no usable
  listing are priced from comparable products (`price_kind=estimated_from_comparable_products`).
- Result: all 477 rows import-ready, 209 with images. Price kinds: 275 shop price, 177 estimates
  (closest listing or comparable products), 17 photo price, 8 foreign-price estimate.

## 0.2.2
- Owner asked for estimated prices on every leftover item. Where a product has no exact pack-size
  match, `enrich price --note "ESTIMATE ..."` records the closest shop listing; the export flags it
  `price_kind=estimated_from_similar_listing` and `price_is_an_estimate`. A real page price always wins.
- Result: 367 import-ready rows (269 shop price, 73 closest-listing estimate, 17 photo price,
  8 foreign-price estimate); 110 held back (58 low-confidence photo readings, 52 with no usable listing).

## 0.2.1 (Phase 02 addendum)
- Owner confirmed photo rights and asked for estimated Bangladeshi prices. `price` order: BDT page price
  (verified, then suggested, then manual search price) -> foreign page price x `config/fx_rates.yaml`
  rate x 1.15 import uplift (Bangladesh 15% VAT) rounded to 5 BDT, flagged `estimated_from_foreign_price`
  -> supplier photo price as last resort, flagged `supplier_photo`. Report column `price_kind`.
- `urls discover` proposes pages from shop sitemaps (85k pages indexed); `enrich price` records a
  price found by search (migration 006). Suggested pages are now used by default.
- Result: 294 import-ready rows of 477 (202 with images). 183 held back: about 60 unreadable or
  low-confidence photos, and about 123 readable products with no pack size or no exact shop listing.
- About 55 prices were recorded by hand from named shop listings (`enrich price`), only where brand,
  product, variant and pack size matched exactly.

## 0.2.0 (Phase 02, built; quality gate open)
- Owner template `type1` (40 columns, name and price required) described as `config/templates/type1.template.yaml`;
  approved mapping `config/mappings/type1.mapping.yaml`. Commands: `template inspect|register`,
  `enrich run|images|export`. Migrations 004 (page_facts, enrichment_fetches) and 005 (image_checks).
- Price, photo links, GTIN read from verified product pages only (JSON-LD, meta tags); Bangladeshi (BDT)
  page price fills `price`; supplier photo price goes to `cost_price` (`--photo-price-as` to change);
  other currencies never copied. Photo links must answer as images; Arogga's logo overlay is removed.
- Export writes `enriched_products.csv` (import-ready), `enriched_products_held_back.csv`,
  `enrichment_report.csv`, optional sample. Rows are validated against the template first.
- Result (2026-12-12): 58 ready from verified pages, 100 with suggested pages, 419 rows lack a Bangladeshi price.

## 0.1.0 (Phase 01, in progress)
- Ingest with exact and near-duplicate detection; RapidOCR and zxing-cpp stages; agent packets
  and all-or-nothing `submit`; regions, products, variants, prices; review queue.
- URL verification: robots.txt, rate limit, redirect and private-host checks, identity-based
  page matching; blocked sites go to review. `reconcile`, `backup`/`restore`, `export`.
- Migrations 002 (discovery) and 003 (near-duplicate distance may be 0).
- Base draft came from an earlier OpenCode session and was reviewed, repaired and tested.
- Pilot: 24 images processed; gold labels and the quality gate are pending the owner.
- Full run: all 303 images discovered (423 products, 477 variants, 23 BDT prices, 227 unreadable
  regions). Gold-label measurement still pending.

## 0.0.1 (Phase 00)
- Repository, quality gate, task registry and CI definition.
- Versioned contracts: jobs, agent packets, review items, templates, mappings, configuration.
- SQLite migration 001 and a durable job engine with leases, run lock, retry and invalidation.
- CLI: `init`, `doctor`, `status`, `run`, `resume`, `retry`; later commands are stubs.
- `scripts/migrate_sources.py`: reversible, verified copy of original images.

### Phase 00 audit
- Fixed: job identity ignored the payload; dry run failed on a new dataset; packet paths could
  escape; rollback could delete copies shared between datasets; unsafe dataset names; templates
  accepted unknown encodings and blankable required columns; archive and HEIC files not ignored.
- Added: `--phase`, `--budget` (exits 2 until Phase 01), `retry --dry-run`, run progress,
  per-job packet assets, template quoting, dependency checks, stricter task registry checks.
- URL research: export gains `suggested_url` (search-found, not page-verified); size check accepts a label that prints two units ("75 g (2.6 OZ)"); 10 verified and 68 suggested links added for rows with a size. Second pass (including unsized rows with clear identity): later passes over named brands: 77 verified, 333 suggested, 67 blank (brand check now ignores accents, apostrophes, plurals, descriptor words and bracketed aliases) in total.
