"""
karsilastir.py: YZM365. Gerçek kopya ile sahtesini yan yana koyar, YALNIZ değişen değerleri sarıyla gösterir.
PDF'te kelimeler ve yerleri karşılaştırılır (Acrobat'ın satırları hafifçe kaydırması fark sayılmaz);
görüntüde piksel farkı bulunup değerin tamamına genişletilir. Sayfanın kalanı soluk ve bulanıktır.
  python karsilastir.py                     -> aşağıdaki ORNEKLER
  python karsilastir.py gercek.pdf sahte.pdf cikti.png
Çıktı: dekont_projesi/cikti/sekiller/. Paylaşmadan önce AÇIP BAK: değişen satırların bir kısmı açık görünür.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
from scipy import ndimage

KOK = Path("dekont_projesi")
C, G, S = KOK / "calisma", KOK / "goruntu", KOK / "cikti" / "sekiller"
ORNEKLER = [
    (C / "G014_garanti_S0_kopya.pdf", C / "G014_garanti_S3_tutar_acrobat_tutarli.pdf", S / "karsilastirma_tutar_acrobat.png"),
    (C / "G028_ziraat_S0_kopya.pdf", C / "G028_ziraat_S6_tarih_acrobat_tutarli.pdf", S / "karsilastirma_tarih_acrobat.png"),
    (G / "G001_garanti_E1_gercek-jpeg.jpg", G / "G001_garanti_E2_tutar_paint_tutarsiz.jpg", S / "karsilastirma_tutar_paint.png"),
]
KIRMIZI, YAZI, GRI, SARI, OLCEK = (196, 30, 30), (30, 41, 59), (148, 163, 184), (255, 226, 60), 2.5


def font(b, kalin=False):
    for f in (("arialbd.ttf" if kalin else "arial.ttf"),
              f"/usr/share/fonts/truetype/liberation/LiberationSans-{'Bold' if kalin else 'Regular'}.ttf"):
        try:
            return ImageFont.truetype(f, b)
        except OSError:
            pass
    return ImageFont.load_default(b)


def pdf_ac(yol):
    """-> (sayfa resmi, [(kelime, x0, y0, x1, y1)]). Kelimeler harflerin sayfadaki yerinden kurulur."""
    import pypdfium2
    belge = pypdfium2.PdfDocument(str(yol))
    sayfa_ = belge[0]
    im = sayfa_.render(scale=OLCEK).to_pil().convert("RGB")
    mt, h, harf = sayfa_.get_textpage(), sayfa_.get_height(), []
    for i in range(mt.count_chars()):
        c = mt.get_text_range(i, 1)
        l, b, r, t = mt.get_charbox(i, loose=True)
        if c.strip() and r > l and t > b:
            harf.append((c, l * OLCEK, (h - t) * OLCEK, r * OLCEK, (h - b) * OLCEK))
    belge.close()
    satirlar = []
    for q in sorted(harf, key=lambda q: (q[2] + q[4]) / 2):
        m = (q[2] + q[4]) / 2
        if satirlar and abs(satirlar[-1][0] - m) < (q[4] - q[2]) * .35:
            satirlar[-1][1].append(q)
        else:
            satirlar.append([m, [q]])
    kelime = []
    for _, s in satirlar:
        s.sort(key=lambda q: q[1])
        for q in s:
            k = kelime[-1] if kelime and q is not s[0] else None
            if k and q[1] - k[3] < (q[4] - q[2]) * .13:
                kelime[-1] = (k[0] + q[0], k[1], min(k[2], q[2]), max(k[3], q[3]), max(k[4], q[4]))
            else:
                kelime.append(q)
    return im, kelime


def eslesmeyen(a, b, gen):
    """a'da olup b'de aynı yerde (küçük kaymaya izin var) aynı metinle bulunmayan kelimeler."""
    return [k for k in a if not any(k[0] == m[0] and abs(k[1] - m[1]) < gen * .06 and abs(k[2] - m[2]) < gen * .02 for m in b)]


def bolgeler(kelimeler):
    """Aynı satırdaki komşu değişmiş kelimeleri birleştirir -> [(x0, y0, x1, y1)]"""
    r = []
    for _, x0, y0, x1, y1 in sorted(kelimeler, key=lambda k: (round(k[2] / 8), k[1])):
        if r and abs(r[-1][1] - y0) < (y1 - y0) * .6 and x0 - r[-1][2] < (y1 - y0) * 1.5:
            q = r[-1]
            r[-1] = (min(q[0], x0), min(q[1], y0), max(q[2], x1), max(q[3], y1))
        else:
            r.append((x0, y0, x1, y1))
    return r


def pdf_farki(g, s):
    a, ka = pdf_ac(g)
    b, kb = pdf_ac(s)
    ra, rb = bolgeler(eslesmeyen(ka, kb, a.width)), bolgeler(eslesmeyen(kb, ka, a.width))
    cift = []
    for q in ra:      # aynı satırdaki karşılığı
        aday = [m for m in rb if abs((m[1] + m[3]) - (q[1] + q[3])) / 2 < a.width * .02]
        if aday:
            m = min(aday, key=lambda m: abs(m[0] - q[0]))
            rb.remove(m)
            cift.append((q, m))
    if len(ra) != len(cift) or rb:
        print(f"  not: {len(ra) - len(cift)} yer yalnız gerçekte, {len(rb)} yer yalnız sahtede; gösterilmedi")
    return a, b, cift


def kelimeye_genislet(im, k):
    """Piksel kutusunu, aynı satırda bitişik duran yazının tamamına genişletir."""
    x0, y0, x1, y1 = k
    koyu = (np.asarray(im.convert("L"))[y0:y1] < 150).any(axis=0)
    bos = max(4, int((y1 - y0) * .75))
    while x0 > bos and koyu[x0 - bos:x0].any():
        x0 -= bos - int(np.nonzero(koyu[x0 - bos:x0])[0][0])
    while x1 < im.width - bos and koyu[x1:x1 + bos].any():
        x1 += int(np.nonzero(koyu[x1:x1 + bos])[0][-1]) + 1
    return x0, y0, x1, y1


def goruntu_farki(g, s):
    a, b = (Image.open(y).convert("RGB") for y in (g, s))
    if a.size != b.size:
        b = b.resize(a.size, Image.LANCZOS)
    x, y = (np.asarray(i.convert("L"), dtype=np.int16) for i in (a, b))
    fark = np.abs(x - y) > 60
    etiket, _ = ndimage.label(ndimage.binary_dilation(fark, np.ones((7, 21), bool)))
    kutu = []
    for i, d in enumerate(ndimage.find_objects(etiket), 1):
        ys, xs = np.nonzero(fark[d] & (etiket[d] == i))
        if len(ys):
            kutu.append((len(ys), (d[1].start + int(xs.min()), d[0].start + int(ys.min()),
                                   d[1].start + int(xs.max()) + 1, d[0].start + int(ys.max()) + 1)))
    esik = max([8] + [n * .2 for n, _ in kutu])
    r = []
    for q in sorted((q for n, q in kutu if n >= esik), key=lambda q: q[1]):
        u = [kelimeye_genislet(i, q) for i in (a, b)]
        k = (min(u[0][0], u[1][0]), q[1] - 2, max(u[0][2], u[1][2]), q[3] + 2)
        if not any(abs(m[1] - k[1]) < 12 and m[0] < k[2] and k[0] < m[2] for m, _ in r):
            r.append((k, k))
    return a, b, r


def boya(im, k, p):
    """Değişen değeri sarı fosforlu kalem gibi boyar (yazı okunur kalır)."""
    q = (max(0, round(k[0] - p)), max(0, round(k[1] - p)), min(im.width, round(k[2] + p)), min(im.height, round(k[3] + p)))
    im.paste(ImageChops.multiply(im.crop(q), Image.new("RGB", (q[2] - q[0], q[3] - q[1]), SARI)), q[:2])
    return q


def panel(im, kutular, ust, alt, gen):
    soluk = Image.blend(im.filter(ImageFilter.GaussianBlur(im.width / 120)), Image.new("RGB", im.size, "white"), .45)
    p, acik = im.width / 250, im.copy()
    for k in kutular:
        q = boya(acik, k, p)
        soluk.paste(acik.crop(q), q[:2])
    o = gen / im.width
    c = soluk.crop((0, ust, im.width, alt)).resize((gen, round((alt - ust) * o)), Image.LANCZOS)
    d = ImageDraw.Draw(c)
    konan = []
    for n, k in enumerate(kutular, 1):
        y, x = ((k[1] + k[3]) / 2 - ust) * o, max(14, k[0] * o - 20)
        while any(abs(y - v) < 24 and abs(x - u) < 24 for u, v in konan):
            x -= 26      # alt alta satırlarda numaralar üst üste binmesin
        konan.append((x, y))
        d.ellipse((x - 11, y - 11, x + 11, y + 11), fill=KIRMIZI)
        d.text((x, y), str(n), fill="white", font=font(15, True), anchor="mm")
    return c


def buyut(im, k, gen, yuk, pay):
    """Değişen değerin satırı, solundaki etiketle birlikte."""
    h = k[3] - k[1]
    z = (max(0, k[0] - im.width * .27), max(0, k[1] - h * pay), min(im.width, k[2] + im.width * .035), min(im.height, k[3] + h * pay))
    c = im.copy()
    boya(c, k, h * .05)
    c = c.crop(tuple(round(v) for v in z))
    o = min(gen / c.width, yuk / c.height)
    c = c.resize((round(c.width * o), round(c.height * o)), Image.LANCZOS)
    t = Image.new("RGB", (gen, yuk), "white")
    t.paste(c, (gen - c.width, (yuk - c.height) // 2))
    return t


def uret(g, s, cikti):
    for y in (g, s):
        if not y.exists():
            return print(f"YOK: {y}")
    a, b, cift = (pdf_farki if g.suffix.lower() == ".pdf" else goruntu_farki)(g, s)
    if not cift:
        return print(f"Fark bulunamadı: {s.name}")
    if len(cift) > 5:
        return print(f"UYGUN DEĞİL: {s.name}: {len(cift)} yer farklı")
    ust = max(0, round(min(q[1] for c in cift for q in c) - a.height * .09))
    alt = min(a.height, round(max(q[3] for c in cift for q in c) + a.height * .09))
    pg, bg, bh = 640, 610, 62
    p1, p2 = panel(a, [c[0] for c in cift], ust, alt, pg), panel(b, [c[1] for c in cift], ust, alt, pg)
    W, y0 = 2 * pg + 80, 52
    t = Image.new("RGB", (W, y0 + p1.height + 62 + len(cift) * (bh + 14) + 8), "white")
    d = ImageDraw.Draw(t)
    x2 = pg + 60
    for x, ad, p, r in ((20, "Gerçek dekont (kopya)", p1, YAZI), (x2, "Sahte", p2, KIRMIZI)):
        d.text((x, 12), ad, fill=r, font=font(27, True))
        t.paste(p, (x, y0))
        d.rectangle((x - 1, y0 - 1, x + pg, y0 + p.height), outline=GRI)
    y = y0 + p1.height + 18
    d.text((20, y), "Değişen yerler, büyütülmüş", fill=YAZI, font=font(21, True))
    y += 40
    for n, (k1, k2) in enumerate(cift, 1):
        m = y + bh // 2
        d.ellipse((20, m - 14, 48, m + 14), fill=KIRMIZI)
        d.text((34, m), str(n), fill="white", font=font(19, True), anchor="mm")
        for x, im, k in ((58, a, k1), (x2 + 30, b, k2)):
            t.paste(buyut(im, k, bg - 10, bh, .06 if g.suffix.lower() == '.pdf' else .25), (x, y))
            d.rectangle((x - 1, y - 1, x + bg - 10, y + bh), outline=GRI)
        d.line((668, m, 704, m), fill=KIRMIZI, width=5)
        d.polygon([(722, m), (702, m - 11), (702, m + 11)], fill=KIRMIZI)
        y += bh + 14
    cikti.parent.mkdir(parents=True, exist_ok=True)
    t.save(cikti)
    print(f"{len(cift)} değişiklik -> {cikti}")


if __name__ == "__main__":
    if len(sys.argv) == 4:
        uret(*map(Path, sys.argv[1:]))
    else:
        for o in ORNEKLER:
            uret(*o)
