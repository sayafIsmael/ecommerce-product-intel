# Phase 02: template-driven enrichment

Input: Phase 01 results (identities, photo prices, verified product pages) and the owner template
`workspace/templates/type1` (`products-blank-en.csv`, `products-dictionary-en.csv`).
Output: `enriched_products.csv` in exactly the template's 40 columns, plus two companion files.
Stops at the quality gate below. No image recognition and no URL research is repeated.

## Flow
```
uv run pipeline template inspect --blank workspace/templates/type1/products-blank-en.csv \
    --dictionary workspace/templates/type1/products-dictionary-en.csv --id type1
uv run pipeline template register --template config/templates/type1.template.yaml \
    --mapping config/mappings/type1.mapping.yaml
uv run pipeline enrich run [--include-suggested] --limit 200     # read price/photos; resumable
uv run pipeline enrich images --limit 500                         # keep photo links that answer
uv run pipeline enrich export --store-export <store.csv> --force --sample 25   # writes the files
```
`enrich export` validates every row (`check_rows`) and writes nothing if any problem is found.
A template change needs only `template inspect`, an edited mapping and `enrich export`.

## Files
| File (workspace/exports) | Content |
|---|---|
| `enriched_products.csv` | Rows safe to import: `operation=create`, name and a Bangladeshi price present |
| `enriched_products_held_back.csv` | Same columns, `operation=skip`; not importable yet |
| `enrichment_report.csv` | Every variant: reasons held back, price source, prices seen on pages, photo price, photo count, source page, original photo paths |
| `enriched_sample.csv` | Evenly spread sample for the owner's spot-check (`--sample N`) |

## Mapping decisions (taken on the owner's behalf; change in `config/mappings/type1.mapping.yaml`)
| Column | Rule | Missing |
|---|---|---|
| `schema_version`, `status`, `unit`, `images_mode`, `variant_status` | `1`, `draft`, `piece`, `append`, `active` | n/a |
| `operation` | `create` when ready, else `skip` | n/a |
| `handle` | slug of brand + name; `-<product id>` added on a clash | block row |
| `name` | brand + product (+ size for a single-variant product), each part only if absent, max 200 | block row |
| `brand` | photo reading | review |
| `price` | BDT page price; else foreign page price x FX x 1.15 (estimate, flagged); else photo price (flagged). See `price_kind` in the report. Unknown currencies are never guessed | block row |
| `cost_price` | supplier photo price (BDT) unless `--photo-price-as retail\|ignore` | blank |
| `image_urls`, `variant_image` | photo links (https only, at most 10, only links that answered as an image): exact verified page first, then a same-product page of another pack size, then a hand-picked closest page. See `image_basis` in the report. Other-pack and closest pages never supply a price | review |
| `barcode` | GTIN from the label scan, else the page's GTIN | blank |
| `option1_name/value` | only when a product has several ready variants: Size, else Shade, else Variant; values unique | blank |
| `description`, `categories`, `seo_title`, `seo_description`, `sku` | generated from brand, name, size, variant only (`core/listing.py`); categories are proposed names; sku is `PI-<variant id>` | blank |
| `collections`, `facet:Material`, stock, `country_of_origin`, `vendor`, ... | blank: no source exists | blank |

Rows with several variants repeat `handle` and `name`; photos appear once, on the first row.

## Strict mode (`--reviewed <file>`)
For an export that must not guess. The file (keep it under `workspace/state/reviewed/`) lists each
variant id with `only_if` (text of the original reading), `confidence` (0-100) and either `hold`
(a reason) or `price` + `price_url` (https). Optional: `images` (https links, or file names
of photos uploaded to the store with the CSV), `image_page`, `category`,
`description`, `note`, `seen`, `sticker`, `cost_price`, `cost: false`, `release`, and `name` / `size`
(to list a pack as single units). A variant that is not
listed is held. No photo, foreign or estimated price is ever used. Under 90 confidence goes to the
annotated file's "check first" section. `release` skips the name-match conflict for that product, so
set it only after comparing with the store export. Also pass `--no-estimate-foreign`.

## Conflicts with the store and between suppliers
`enrich export` needs `--store-export`: a product export downloaded from the store just before.
`--no-store-check` skips it. Matches are held back (`operation=skip`) and explained in the report as
`already_in_<store|supplier|this_batch>:<kind>:<code>`; nothing is dropped.

| Kind | Meaning | What to do |
|---|---|---|
| `same_barcode` | The same product | Update the listed product; the store refuses a second one |
| `same_handle`, `same_name`, `similar_name` | Probably the same | Compare; if it differs, `--release <handle>` |

- Codes: a new database starts at `PI-1001` (`settings.sku_offset`, migration 007), because the store
  uses `PI-0001` to `PI-0477`. A database that already holds products keeps its codes.
- Suppliers: earlier datasets in the same database win; later ones are held.
- Categories: `config/store_categories.yaml` maps proposed paths to the store's own.
- Corrections apply only when `only_if` is in the original reading, since ids restart.
- `vendor` stays blank. In the store it means a Marketplace seller, and an unknown name is an error.

## Held back, never guessed
`low_confidence_identity` (photo reading below 0.6 and no verified page), `name_marked_doubtful`,
`no_bangladeshi_price`. A verified page confirms a low-confidence reading, so those rows are kept.

## Provenance
Page values are rows in `page_facts` (candidate, field, value, source, URL, extractor version,
time); photo prices stay in `price_observations`; website prices never enter that table. The report
names the page behind every price and photo.

## Decisions the owner still has to confirm (gate T02-05)
1. **Photo price**: cost (default) or retail? `--photo-price-as retail` makes it the selling price.
2. **Suggested pages** (`url_trust=review`): the product matched but the variant tagline was not on
   the page. `--include-suggested` lets them supply prices and photos. Default is now on (owner asked for full coverage).
3. **Categories**: the store's category names are unknown, so `categories` holds proposed names (Beauty & Personal Care tree); rename them in the store or in `core/listing.py`.
4. **Third-party photos and prices**: photo links point at other shops' images. The owner confirmed they may use them. Arogga's logo overlay is removed from its photo address; other shops' photos are used as served.
5. **Stock** is blank on purpose: the photos give no quantity.

6. **Estimated prices**: FX rates in `config/fx_rates.yaml` (as of 2026-12-10) and the 1.15 uplift are estimates, not quotes. Confirm or change.

## Photo review and corrections
`config/corrections.yaml` holds name fixes found by comparing the export with the original photos
(keyed by product id, applied at export time, with the evidence). Each fixed row carries
`name_corrected_after_photo_review` in the report. Add an entry there instead of editing the database.
