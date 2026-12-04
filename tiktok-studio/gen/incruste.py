"""Pose la tête de la tomate au milieu du panier de légumes (plan « il est dans le panier »).
    python3 incruste.py <personnage.png> <panier.png> <sortie.png> [cx cy largeur angle] [derriere]

Avec « derriere », la tête passe derrière le linge clair du panier : seuls la queue et les yeux dépassent
(plan « la cliente repart, il est dedans »). Le linge est repéré par sa couleur, colonne par colonne."""
import sys
import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage

src, bg, out = sys.argv[1], sys.argv[2], sys.argv[3]
cx, cy, width, angle = (float(v) for v in (sys.argv[4:8] if len(sys.argv) > 7 else (0.5, 0.52, 0.5, -10)))
behind = "derriere" in sys.argv[4:]
im = Image.open(src).convert("RGB")
a = np.asarray(im).astype(float)
h, w = a.shape[:2]
yy, xx = np.mgrid[0:h, 0:w]
sx, sy = w / 864, h / 1536
head = ((xx - 425 * sx) / (352 * sx)) ** 2 + ((yy - 668 * sy) / (286 * sy)) ** 2 <= 1
r, g, b = a[..., 0], a[..., 1], a[..., 2]
green = (g > r * 1.12) & (g > b * 1.25) & (g > 90)
box = (xx > 195 * sx) & (xx < 660 * sx) & (yy > 255 * sy) & (yy < 450 * sy)
leaf = ndimage.binary_opening(green & box, iterations=2)
lab, n = ndimage.label(leaf)
if n:      # ne garder que le plus gros amas vert : la queue et ses feuilles
    leaf = lab == (1 + np.argmax(ndimage.sum(leaf, lab, range(1, n + 1))))
mask = ndimage.binary_fill_holes(head | leaf)
alpha = Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(2.2))
cut = im.copy(); cut.putalpha(alpha)
ys, xs = np.where(mask)
cut = cut.crop((xs.min() - 6, ys.min() - 6, xs.max() + 6, ys.max() + 6))
base = Image.open(bg).convert("RGB")
W, H = base.size
k = width * W / cut.width
cut = cut.resize((round(cut.width * k), round(cut.height * k)), Image.LANCZOS).rotate(angle, expand=True, resample=Image.BICUBIC)
px, py = round(cx * W - cut.width / 2), round(cy * H - cut.height / 2)
if behind:
    B = np.asarray(base).astype(float)
    cloth = (B.min(-1) > 150) & (B.max(-1) - B.min(-1) < 75) & (B[..., 0] > 185)
    cloth[: py + cut.height // 3] = False          # le linge est plus bas que le front
    cloth[:, : px - 40] = False
    cloth[:, px + cut.width + 40 :] = False
    cloth = ndimage.binary_opening(cloth, iterations=3)
    lab, n = ndimage.label(cloth)
    cloth = lab == (1 + np.argmax(ndimage.sum(cloth, lab, range(1, n + 1))))      # le linge : le plus gros amas clair
    cols = np.where(cloth.any(0))[0]
    edge = cloth.argmax(0)[cols].astype(float)
    keep = np.ones(len(cols), bool)
    for _ in range(8):                    # bord du linge : une courbe lisse ; ce qui dépasse au-dessus (mur clair) est écarté
        fit = np.polyfit(cols[keep], edge[keep], 2)
        keep = edge - np.polyval(fit, cols) > -5
    top = np.full(W, float(H))
    top[cols.min() : cols.max() + 1] = np.polyval(fit, np.arange(cols.min(), cols.max() + 1))
    front = np.mgrid[0:H, 0:W][0] >= top[None, :]
    res = base.copy()
    res.paste(cut, (px, py), cut)
    veil = Image.fromarray((front * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.2))
    res.paste(base, (0, 0), veil)
    res.save(out)
    print("ok", out, cut.size, "bord du linge y =", int(np.median(top[cols])), "| colonnes écartées :", int((~keep).sum()))
    sys.exit()
shadow = Image.new("RGBA", base.size, (0, 0, 0, 0))
sh = Image.new("RGBA", cut.size, (20, 10, 5, 255)); sh.putalpha(cut.getchannel("A").point(lambda v: int(v * 0.55)))
shadow.paste(sh, (px - 10, py + 22), sh)
shadow = shadow.filter(ImageFilter.GaussianBlur(16))
res = Image.alpha_composite(base.convert("RGBA"), shadow)
res.paste(cut, (px, py), cut)
res.convert("RGB").save(out)
print("ok", out, cut.size)
