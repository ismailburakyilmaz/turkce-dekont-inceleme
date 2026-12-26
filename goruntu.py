"""
goruntu.py: YZM365 görüntü modülü (OCR + ELA). Dondurulmuş PDF kurallarına DOKUNMAZ, onları yalnız çağırır.

  python goruntu.py jpeg   -> E0 gerçek ekran görüntülerinden JPEG kopya (E1) üretir (mesajlaşma sıkıştırması benzetimi)
  python goruntu.py        -> geliştirme grupları (bolum = egitim)
  python goruntu.py --test -> test grupları da gösterilir

Adlandırma: Gxxx_banka_E0_gercek.png | Gxxx_banka_E1_gercek-jpeg.jpg | Gxxx_banka_En_alan_yontem_tutarlilik.jpg
1) OCR: Tesseract (tur). Doğruluk, aynı dekontun S0 PDF'indeki metinle ölçülür (alan alan).
2) Kurallar: K1, K2, K3, K6 OCR metninde çalışır. Okunamayan alan UYGULANAMAZ sayılır (PDF'teki gibi KALDI değil:
   görüntüde okunamama OCR hatasıdır, sahtelik izi değildir).
3) ELA: JPEG kalite 90 ile yeniden kaydedip fark alınır. Tutar/tarih gibi değer kutularının farkı, aynı
   görüntüdeki öteki yazı kutularıyla karşılaştırılır. ZAYIF gösterge: skora girmez, ayrı raporlanır.
Çıktı değerleri göstermez.
"""
import csv
import io
import re
import shutil
import statistics as st
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops

from degisiklik_kontrol import alanlar
from kurallar import GECTI, KALDI, UYGULANAMAZ, k1_yazi_rakam, k2_tutar_ic, k3_iban_mod97
from metin_cikar import metin_oku
from tarih_kurallari import k6_tarih

KOK = Path("dekont_projesi")
GORUNTU, CALISMA, CIKTI = KOK / "goruntu", KOK / "calisma", KOK / "cikti"
OLCEK, ELA_KALITE, JPEG_KALITE = 2, 90, 75
AD = re.compile(r"^(G\d{3})_([a-z]+)_(E\d+)_(.+)$")


def tesseract() -> str:
    adaylar = [shutil.which("tesseract"), r"C:\Program Files\Tesseract-OCR\tesseract.exe",
               str(Path.home() / r"AppData\Local\Programs\Tesseract-OCR\tesseract.exe")]
    for a in adaylar:
        if a and Path(a).exists():
            return a
    sys.exit("Tesseract bulunamadı. Kurulu mu?")


def ac(yol: Path) -> Image.Image:
    im = Image.open(yol)
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        zemin = Image.new("RGBA", im.size, "white")
        im = Image.alpha_composite(zemin, im)
    return im.convert("RGB")


def ocr(im: Image.Image):
    """-> (satır satır metin, kelime kutuları [(kelime, x0, y0, x1, y1, güven)] özgün ölçekte)."""
    buyuk = im.convert("L").resize((im.width * OLCEK, im.height * OLCEK), Image.LANCZOS)
    tampon = io.BytesIO()
    buyuk.save(tampon, "PNG")
    s = subprocess.run([tesseract(), "stdin", "stdout", "-l", "tur", "--psm", "6", "--dpi", "300",
                        "-c", "preserve_interword_spaces=1", "tsv"], input=tampon.getvalue(), capture_output=True)
    if s.returncode:
        sys.exit("Tesseract hatası: " + s.stderr.decode("utf-8", "replace")[:300])
    satirlar, kutular = {}, []
    for r in s.stdout.decode("utf-8", "replace").splitlines()[1:]:
        p = r.split("\t")
        if len(p) < 12 or not p[11].strip() or float(p[10]) < 0:
            continue
        x, y, w, h = (int(v) / OLCEK for v in p[6:10])
        satirlar.setdefault((int(p[2]), int(p[3]), int(p[4])), []).append(p[11])
        kutular.append((p[11], x, y, x + w, y + h, float(p[10])))
    return "\n".join(" ".join(v) for v in satirlar.values()), kutular


def ela(im: Image.Image) -> np.ndarray:
    t = io.BytesIO()
    im.save(t, "JPEG", quality=ELA_KALITE)
    return np.asarray(ImageChops.difference(im, Image.open(io.BytesIO(t.getvalue())).convert("RGB"))).max(axis=2)


DEGER = re.compile(r"\d[\d.,/:*-]*\d")


def ela_supheli(im, kutular):
    """Rakam içeren kutuların ELA düzeyi öteki rakam kutularından sapıyor mu? -> (en büyük z, kutu sayısı)"""
    e, d = ela(im), []
    for k, x0, y0, x1, y1, g in kutular:
        if DEGER.search(k) and g >= 40 and (x1 - x0) > 6 and (y1 - y0) > 5:
            d.append(float(e[int(y0):int(y1) + 1, int(x0):int(x1) + 1].mean()))
    if len(d) < 6:
        return None, len(d)
    med = st.median(d)
    mad = st.median(abs(v - med) for v in d) * 1.4826 or 0.1
    return max(abs(v - med) / mad for v in d), len(d)


def sade(v):
    return re.sub(r"\s", "", v).lower() if v else None


def manifest_bolum() -> dict:
    with open(CIKTI / "manifest.csv", encoding="utf-8-sig") as f:
        return {r["grup_id"]: r.get("bolum", "") for r in csv.DictReader(f, delimiter=";") if r.get("grup_id")}


def jpeg_uret():
    n = 0
    for p in sorted(GORUNTU.glob("G*_E0_gercek.*")):
        hedef = GORUNTU / f"{'_'.join(p.stem.split('_')[:2])}_E1_gercek-jpeg.jpg"
        if hedef.exists():
            print(f"var, atlandı: {hedef.name}")
            continue
        ac(p).save(hedef, "JPEG", quality=JPEG_KALITE)
        n += 1
    print(f"{n} JPEG üretildi (kalite {JPEG_KALITE}). Sahteler bu E1 dosyalarının kopyasından yapılacak.")


def main():
    bolum, satirlar, alan_say = manifest_bolum(), [], {}
    for p in sorted(x for x in GORUNTU.iterdir() if x.suffix.lower() in (".png", ".jpg", ".jpeg")):
        m = AD.match(p.stem)
        if not m:
            print(f"ad kurala uymuyor, atlandı: {p.name}")
            continue
        g, banka, _, kalan = m.groups()
        b = bolum.get(g)
        if b not in ("egitim", "test"):
            sys.exit(f"{g}: manifest'te bölümü yok")
        if b == "test" and "--test" not in sys.argv:
            continue
        im = ac(p)
        metin, kutular = ocr(im)
        gercek = kalan.startswith("gercek")
        kural = {"K1": k1_yazi_rakam(metin), "K2": k2_tutar_ic(metin), "K3": k3_iban_mod97(metin)}
        try:
            kural["K6"] = k6_tarih(metin, banka)
        except ValueError:
            kural["K6"] = (UYGULANAMAZ, "tarih yanlış okundu")
        z, n = ela_supheli(im, kutular)
        dogru = yanlis = yok = 0
        if gercek:
            hedef, okunan = alanlar(metin_oku(CALISMA / f"{g}_{banka}_S0_kopya.pdf")), alanlar(metin)
            for k, v in hedef.items():
                if v is None:
                    continue
                d = "yok" if okunan.get(k) is None else "dogru" if sade(okunan[k]) == sade(v) else "yanlis"
                alan_say.setdefault((banka, p.suffix.lower()[1:], k), {"dogru": 0, "yanlis": 0, "yok": 0})[d] += 1
                dogru, yanlis, yok = dogru + (d == "dogru"), yanlis + (d == "yanlis"), yok + (d == "yok")
        kisa = {GECTI: "geçti", KALDI: "KALDI", UYGULANAMAZ: "-"}
        satirlar.append({"dosya_adi": p.name, "bolum": b, "etiket": "gercek" if gercek else "sahte",
                         "boyut": f"{im.width}x{im.height}", **{k: kisa[v[0]] for k, v in kural.items()},
                         "ela_z": "" if z is None else f"{z:.1f}", "alan_dogru": dogru if gercek else "",
                         "alan_yanlis": yanlis if gercek else "", "alan_yok": yok if gercek else ""})
    if not satirlar:
        sys.exit("Görüntü yok.")
    print(f"{'dosya':<48}{'boyut':>11}  K1    K2    K3    K6    ELA z  OCR alan (doğru/yanlış/yok)")
    for s in satirlar:
        o = f"{s['alan_dogru']}/{s['alan_yanlis']}/{s['alan_yok']}" if s["etiket"] == "gercek" else ""
        print(f"{s['dosya_adi']:<48}{s['boyut']:>11}  " + "".join(f"{s[k]:<6}" for k in ("K1", "K2", "K3", "K6"))
              + f"{s['ela_z']:>5}  {o}")
    print("\nOCR doğruluğu (gerçek görüntüler, S0 PDF metnine göre):")
    for (banka, uz, k), d in sorted(alan_say.items()):
        print(f"  {banka:<8}{uz:<5}{k:<14} doğru {d['dogru']}  yanlış {d['yanlis']}  okunamadı {d['yok']}")
    for e in ("gercek", "sahte"):
        gr = [s for s in satirlar if s["etiket"] == e]
        if gr:
            print(f"{e}: {len(gr)} görüntü, en az bir içerik kuralında KALDI: "
                  f"{sum(any(s[k] == 'KALDI' for k in ('K1', 'K2', 'K3', 'K6')) for s in gr)}")
    ad = CIKTI / ("goruntu_sonuc_test.csv" if "--test" in sys.argv else "goruntu_sonuc.csv")
    with open(ad, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, satirlar[0].keys(), delimiter=";")
        w.writeheader()
        w.writerows(satirlar)
    print(f"\n-> {ad}")


if __name__ == "__main__":
    jpeg_uret() if "jpeg" in sys.argv[1:] else main()
