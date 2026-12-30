# mypy: ignore-errors
"""Compose white-background category images from real product photos.

Reads category_mapping.csv + downloaded photos in category_images/_src. Writes
category_images/<slug>.jpg (1200x1200) and <slug>_banner.jpg (1600x600), plus index.html.
"""

import csv
import os
import re
from collections import defaultdict

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

D = "workspace/exports/category_images"
SRC = f"{D}/_src"
S = 1200
TINT = {
    "beauty-personal-care": (255, 226, 236),
    "hair-care": (255, 233, 214),
    "shampoo": (219, 238, 255),
    "conditioner-treatment": (235, 226, 255),
    "hair-oil-serum": (255, 240, 205),
    "hair-colour": (255, 222, 230),
    "skin-care": (255, 228, 222),
    "face-care": (255, 232, 228),
    "face-cleanser": (214, 244, 238),
    "body-lotion-cream": (255, 236, 220),
    "bath-body": (216, 240, 246),
    "soap": (222, 244, 226),
    "body-wash-shower-gel": (212, 238, 250),
    "deodorant-body-spray": (226, 232, 255),
    "talcum-powder": (250, 232, 244),
    "fragrance": (238, 226, 255),
    "baby-care": (255, 240, 214),
    "oral-care": (214, 244, 244),
    "shaving-grooming": (226, 234, 242),
}


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower().replace("&", "")).strip("-")


def cutout(path, relaxed=False):
    """(RGBA cropped subject, quality 0..1). Removes a near-white background by flood fill."""
    im = Image.open(path).convert("RGBA")
    w, h = im.size
    if min(w, h) < (120 if relaxed else 180):
        return None, 0
    a = np.array(im)
    rgb = a[..., :3].astype(int)
    alpha = a[..., 3]
    white = (rgb.min(-1) > (228 if relaxed else 238)) | (alpha < 12)
    border = np.concatenate([white[0], white[-1], white[:, 0], white[:, -1]]).mean()
    if border < (0.6 if relaxed else 0.9):
        return None, 0
    # flood fill from borders over white pixels
    bg = np.zeros_like(white)
    from collections import deque

    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if white[y, x] and not bg[y, x]:
                bg[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if white[y, x] and not bg[y, x]:
                bg[y, x] = True
                q.append((y, x))
    while q:
        y, x = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = y + dy, x + dx
            if 0 <= ny < h and 0 <= nx < w and white[ny, nx] and not bg[ny, nx]:
                bg[ny, nx] = True
                q.append((ny, nx))
    m = (
        Image.fromarray(((~bg) * 255).astype("uint8"))
        .filter(ImageFilter.MinFilter(3))
        .filter(ImageFilter.GaussianBlur(1.0))
    )
    out = im.copy()
    out.putalpha(m)
    bb = m.point(lambda v: 255 if v > 128 else 0).getbbox()
    if not bb:
        return None, 0
    out = out.crop(bb)
    fill = (np.array(m.crop(bb)) > 128).mean()
    cw, ch = out.size
    ar = ch / cw
    if fill < (0.3 if relaxed else 0.45) or ar < (0.3 if relaxed else 0.7) or ar > 4.5:
        return None, 0
    q_ = min(1.0, min(cw, ch) / 500) * 0.5 + fill * 0.3 + (0.2 if 1.1 < ar < 3.2 else 0)
    return out, q_


def shadow(w, h):
    pad = h
    sh = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse((pad, pad, pad + w, pad + h), fill=(40, 30, 50, 85))
    return sh.filter(ImageFilter.GaussianBlur(h * 0.35)), pad


def studio(size, tint):
    """Clean studio backdrop: soft wall gradient, a floor plane and a faint horizon line."""
    W, H = size
    hor = int(H * 0.77)
    wall_top = (255, 255, 255)
    wall_bot = tuple(int(255 - (255 - c) * 0.55) for c in tint)
    floor_top = tuple(int(255 - (255 - c) * 0.75) for c in tint)
    floor_bot = tuple(int(255 - (255 - c) * 0.35) for c in tint)
    arr = np.zeros((H, W, 3), dtype=np.float32)
    for y in range(H):
        if y < hor:
            t = (y / hor) ** 1.6
            c = [wall_top[i] + (wall_bot[i] - wall_top[i]) * t for i in range(3)]
        else:
            t = (y - hor) / max(H - hor, 1)
            c = [floor_top[i] + (floor_bot[i] - floor_top[i]) * t for i in range(3)]
        arr[y, :, :] = c
    img = Image.fromarray(arr.astype("uint8"))
    # soft vignette to keep focus in the centre
    v = Image.new("L", size, 0)
    ImageDraw.Draw(v).ellipse((-W * 0.25, -H * 0.2, W * 1.25, H * 1.25), fill=255)
    v = v.filter(ImageFilter.GaussianBlur(min(W, H) * 0.2))
    img = Image.composite(img, Image.new("RGB", size, tuple(int(c * 0.965) for c in floor_bot)), v)
    ImageDraw.Draw(img).line(
        (0, hor, W, hor), fill=tuple(int(c * 0.93) for c in floor_top), width=2
    )
    return img.convert("RGBA"), hor


def reflect(pr, strength=0.22):
    fl = pr.transpose(Image.FLIP_TOP_BOTTOM)
    h = int(fl.size[1] * 0.28)
    fl = fl.crop((0, 0, fl.size[0], h))
    a = np.array(fl)
    fade = np.linspace(strength, 0, h)[:, None]
    a[..., 3] = (a[..., 3] * fade).astype("uint8")
    return Image.fromarray(a).filter(ImageFilter.GaussianBlur(1.2))


def compose(items, tint, size=(S, S), name=""):
    W, H = size
    canvas, hor = studio(size, tint)
    n = len(items)
    items = sorted(items, key=lambda t: -t.size[1] / t.size[0])  # tall first
    left, right = [], []
    for i, it in enumerate(items[1:]):
        (left if i % 2 == 0 else right).append(it)
    seq = left[::-1] + [items[0]] + right
    mid = (n - 1) / 2
    dims = []
    for i, it in enumerate(seq):
        d = abs(i - mid)
        hh = H * (0.66 - 0.09 * d)
        ww = it.size[0] * hh / it.size[1]
        cap = W * 0.30
        if ww > cap:
            hh *= cap / ww
            ww = cap
        dims.append([d, it, ww, hh])
    overlap = 0.06
    total = sum(d[2] for d in dims) - overlap * W * (n - 1) / max(n, 1)
    k = min(1.0, (W * 0.88) / total)
    for d in dims:
        d[2] *= k
        d[3] *= k
    total = sum(d[2] for d in dims) - overlap * W * (n - 1) / max(n, 1) * k
    x = (W - total) / 2
    pos = []
    for d, it, ww, hh in dims:
        pos.append((d, it, x, ww, hh))
        x += ww - overlap * W * k / 1.0 * 0.5
    base = H * 0.84 if W == H else H * 0.86
    for d, it, x0, ww, hh in sorted(pos, key=lambda p: -p[0]):
        ww, hh = int(ww), int(hh)
        y_base = base - d * H * 0.02
        pr = it.resize((max(ww, 1), max(hh, 1)), Image.LANCZOS)
        sh, pad = shadow(int(ww * 0.95), max(int(hh * 0.06), 8))
        canvas.alpha_composite(
            sh, (int(x0 + ww / 2 - sh.size[0] / 2), int(y_base - sh.size[1] / 2))
        )
        rf = reflect(pr)
        canvas.alpha_composite(rf, (int(x0), int(y_base)))
        canvas.alpha_composite(pr, (int(x0), int(y_base - hh)))
    return canvas.convert("RGB")


def main():
    rows = list(csv.DictReader(open(f"{D}/category_mapping.csv", encoding="utf-8-sig")))
    cats = defaultdict(list)
    for r in rows:
        paths = [r["new_category"].split(" > ")]
        if r["also_in"]:
            paths.append(r["also_in"].split(" > "))
        for p in paths:
            for i in range(1, len(p) + 1):
                cats[" > ".join(p[:i])].append(r)
    cache, report = {}, []
    for cat, items in sorted(cats.items()):
        sl = slug(cat.split(" > ")[-1])
        cand = []
        for r in items:
            p = f"{SRC}/{r['handle'][:80]}.png"
            if not os.path.exists(p) or re.search(r"\blip\b", r["name"].lower()):
                continue
            if p not in cache:
                cache[p] = cutout(p)
            im, q = cache[p]
            if im is not None:
                cand.append((q, r, im))
        cand.sort(key=lambda t: -t[0])
        # diversify: max 1 per brand first (2 for tiny categories), then by sub-category
        picked, brands, subs = [], defaultdict(int), defaultdict(int)
        cap_sub = 2 if cat.count(">") <= 1 else 5
        for _q, r, im in cand:
            if (
                brands[r["brand"]] >= (1 if len(cand) > 12 else 2)
                or subs[r["new_category"]] >= cap_sub
            ):
                continue
            picked.append((r, im))
            brands[r["brand"]] += 1
            subs[r["new_category"]] += 1
            if len(picked) == 5:
                break
        if len(picked) < 3:
            cand = []
            for r in items:
                p = f"{SRC}/{r['handle'][:80]}.png"
                if os.path.exists(p):
                    im, q = cutout(p, True)
                    if im is not None:
                        cand.append((q, r, im))
            cand.sort(key=lambda t: -t[0])
            picked = [(r, im) for q, r, im in cand[:5]]
        if len(picked) < 3:
            report.append((cat, len(items), 0, "SKIPPED: fewer than 3 clean photos"))
            continue
        t = TINT.get(sl, (240, 240, 245))
        compose([im for _, im in picked], t).save(f"{D}/{sl}.jpg", quality=92)
        compose([im for _, im in picked], t, (1600, 600)).save(f"{D}/{sl}_banner.jpg", quality=92)
        report.append((cat, len(items), len(picked), "; ".join(r["name"][:34] for r, _ in picked)))
    with open(f"{D}/category_summary.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["category", "products", "images_used", "featured_products"])
        w.writerows(report)
    for r in report:
        print(r)


if __name__ == "__main__":
    main()
