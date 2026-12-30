# mypy: ignore-errors
"""Hand-picked, more designed category images (Baby Care, Personal Care)."""

import random
import sys

from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, "scripts")
import build_category_images as B

D = B.D
PICKS = {
    "baby-care": dict(
        tint=(255, 214, 225),
        ring=(255, 236, 190),
        dot=[(255, 200, 120), (170, 220, 255), (255, 170, 190), (190, 235, 205)],
        items=[
            "sebamed-baby-cream-extra-soft",
            "johnson-s-baby-shampoo",
            "aveeno-baby-lotion",
            "boots-baby-oil",
            "kodomo-baby-powder",
        ],
    ),
    "personal-care": dict(
        tint=(196, 232, 240),
        ring=(225, 244, 248),
        dot=[(120, 200, 220), (255, 255, 255), (150, 190, 230), (200, 235, 245)],
        items=[
            "listerine-cool-mint-mouthwash",
            "colgate-herbal-healthy-gums-toothpaste",
            "gillette-series-sensitive-soothing-shave-gel-with-aloe-vera",
            "gillette-venus-tropical-razor",
            "by-my-beard-oil",
        ],
    ),
}


def load(h):
    p = f"{B.SRC}/{h[:80]}.png"
    for relaxed in (False, True):
        im, q = B.cutout(p, relaxed)
        if im is not None:
            return im
    raise SystemExit("no clean cutout for " + h)


def scene(items, cfg, size):
    W, H = size
    base = Image.new("RGB", size, (255, 255, 255))
    cx, cy = W // 2, int(H * 0.50)
    R = int(min(W, H) * 0.44)
    d = ImageDraw.Draw(base)
    d.ellipse((cx - R - 36, cy - R - 36, cx + R + 36, cy + R + 36), fill=cfg["ring"])
    d.ellipse((cx - R, cy - R, cx + R, cy + R), fill=cfg["tint"])
    rnd = random.Random(7)
    for i in range(22):
        a = rnd.random() * 6.283
        rr = R * (1.02 + rnd.random() * 0.22)
        import math

        x, y = cx + math.cos(a) * rr * 1.18, cy + math.sin(a) * rr * 0.95
        r = rnd.choice([6, 9, 13, 18])
        if 20 < x < W - 20 and 20 < y < H - 20:
            d.ellipse((x - r, y - r, x + r, y + r), fill=cfg["dot"][i % 4])
    base = base.filter(ImageFilter.GaussianBlur(0.6)).convert("RGBA")
    # lay out products on a gentle arc, centre tallest, then composite
    n = len(items)
    items = sorted(items, key=lambda t: -t.size[1] / t.size[0])
    left, right = [], []
    for i, it in enumerate(items[1:]):
        (left if i % 2 == 0 else right).append(it)
    seq = left[::-1] + [items[0]] + right
    mid = (n - 1) / 2
    dims = []
    for i, it in enumerate(seq):
        dd = abs(i - mid)
        hh = H * (0.58 - 0.07 * dd)
        ww = it.size[0] * hh / it.size[1]
        if ww > W * 0.24:
            hh *= W * 0.24 / ww
            ww = W * 0.24
        dims.append((dd, it, ww, hh))
    gap = W * 0.015
    total = sum(x[2] for x in dims) + gap * (n - 1)
    k = min(1.0, W * 0.78 / total)
    x0 = (W - (total * k)) / 2
    pos = []
    for dd, it, ww, hh in dims:
        pos.append((dd, it, x0, ww * k, hh * k))
        x0 += (ww + gap) * k
    for dd, it, xx, ww, hh in sorted(pos, key=lambda p: -p[0]):
        ww, hh = int(ww), int(hh)
        yb = H * 0.74 + dd * H * 0.018
        pr = it.resize((ww, hh), Image.LANCZOS)
        sh, _ = B.shadow(int(ww * 0.95), max(int(hh * 0.06), 8))
        base.alpha_composite(sh, (int(xx + ww / 2 - sh.size[0] / 2), int(yb - sh.size[1] / 2)))
        base.alpha_composite(pr, (int(xx), int(yb - hh)))
    return base.convert("RGB")


for name, cfg in PICKS.items():
    items = [load(h) for h in cfg["items"]]
    B.compose(items, cfg["tint"], (1200, 1200)).save(f"{D}/{name}.jpg", quality=93)
    B.compose(items, cfg["tint"], (1600, 600)).save(f"{D}/{name}_banner.jpg", quality=93)
    print("built", name)
