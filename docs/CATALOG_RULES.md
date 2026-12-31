# Catalogue rules

Standing rules from the store owner. Every batch that extracts product data or changes the store
follows them. A batch is finished only when the checklist at the end passes.

## Pictures
- A product picture is a clean product shot from a real website (brand or shop): plain white
  background, whole pack visible, at least 450 px on the long side, no watermark, no banner,
  price, collage or hand.
- **Never upload a supplier or shelf photo, or a crop of one.** Those are evidence only.
- The picture must match brand, product, variant, scent and size. Open every one and compare it
  with the supplier photo before upload; a title match is not enough.
- No correct clean picture: the product gets no picture and is listed as needing one.
- Check before and after upload:
  `uv run python scripts/check_images.py <store export or import CSV>` (flags non-white borders),
  then look at the pictures on a contact sheet.

## Price
- Every listed product has a price in BDT.
- 1. A current Bangladeshi listing for the exact product and size. Record its URL.
- 2. Otherwise a foreign retail listing, converted at the day's rate (for example
  `https://open.er-api.com/v6/latest/BDT`), plus 15% landed cost, rounded to the nearest 5.
  Record URL, foreign amount, rate and date, and mark it `ESTIMATE`.
- Prefer the same size. A price taken from a sister variant or other size is an estimate too.
- A sticker on the supplier's goods is cost price, never the selling price.

## Identity, sizes and variants
- Match brand, name and size exactly. Read barcodes and weights from the photo when they show.
- A size that cannot be read is marked assumed and reported.
- The same product in another size or scent is a variant of one product, not a new product.
  Different label or formula: separate product.
- Already in the store at that size: do not import again.
- Samples, unreadable brands and catalogue pictures are not products.
- Never invent facts, URLs or prices.

## Store defaults
- New products: `draft`, stock 10, vendor blank, codes `PI-1001` upward, never reused.
- Sizes added to a published product start `disabled` until their price is verified.
- Publishing and paid services need the owner's approval.

## Store mechanics (BajuTech)
- Bulk changes go through the CSV import page: preview, confirm zero problems, apply, then confirm
  the applied count. A preview that was not applied looks much the same.
- `image_files` and `variant_image` take uploaded file names, not URLs.
- Adding options to a single product replaces its default variant record. Clear SKUs first.
- Single-variant products: send `image_files` only; `variant_image` makes the save fail.
- CSV cannot clear `variant_image`. The product page removes gallery pictures.
- Replacing pictures drops gallery pictures not sent again; re-upload the ones to keep.
- A one-variant product whose hidden variant picture cannot be saved: recreate it as a draft.

## Source photos
- Never edit or delete originals. After import, move them to
  `workspace/originals-archive/<date>/` with a SHA-256 list, keep a second copy elsewhere, and
  leave `incoming/` empty.

## Done checklist
1. Fresh store export: every intended SKU exactly once, none retired still present.
2. Every product has name, description, brand, category, SEO title, price and stock of 10 or more.
3. Every picture passes the picture rules.
4. Estimates, assumed sizes and missing pictures are listed in `docs/HANDOFF.md` and to the owner.
