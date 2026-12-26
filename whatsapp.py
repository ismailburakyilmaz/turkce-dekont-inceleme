"""
whatsapp.py: YZM365. Gerçek WhatsApp denemesinin dosya işleri (kurallara dokunmaz).
  python whatsapp.py hazirla  -> gönderilecekleri deneme/whatsapp/1_gonder_* klasörlerine kopyalar
  python whatsapp.py adlandir -> 2_gelen_* klasörlerindeki görüntüleri dekontuyla eşleştirir ve
                                 dekont_projesi/goruntu içine E3 (gerçek) / E4 (sahte) .jpeg adıyla kopyalar;
                                 PDF'lerin SHA-256 özetini gönderilenle karşılaştırır
"""
import hashlib
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.optimize import linear_sum_assignment

KOK, W = Path("dekont_projesi"), Path("deneme") / "whatsapp"
C, G = KOK / "calisma", KOK / "goruntu"
PDFLER = ["G001_garanti_S0_kopya.pdf", "G014_garanti_S3_tutar_acrobat_tutarli.pdf",
          "G020_ziraat_S0_kopya.pdf", "G028_ziraat_S6_tarih_acrobat_tutarli.pdf"]
RESIM = (".jpg", ".jpeg", ".png", ".webp")


def ozet(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def resimler(k):
    return sorted(p for p in k.rglob("*") if p.suffix.lower() in RESIM)


def hazirla():
    gruplar = {"gercek": sorted(G.glob("G*_E0_gercek.*")), "sahte": sorted(G.glob("G*_E2_*.*")), "pdf": [C / p for p in PDFLER]}
    for ad, dosyalar in gruplar.items():
        eksik = [p.name for p in dosyalar if not p.exists()]
        if eksik:
            sys.exit(f"YOK: {', '.join(eksik)}")
        hedef = W / f"1_gonder_{ad}"
        hedef.mkdir(parents=True, exist_ok=True)
        (W / f"2_gelen_{ad}").mkdir(parents=True, exist_ok=True)
        for p in dosyalar:
            shutil.copyfile(p, hedef / p.name)
        print(f"{len(dosyalar):>2} dosya -> {hedef}")
    eski, yedek = KOK / "cikti" / "goruntu_sonuc_test.csv", KOK / "cikti" / "goruntu_sonuc_test_whatsapp_oncesi.csv"
    if eski.exists() and not yedek.exists():
        shutil.copyfile(eski, yedek)
        print(f"önceki sonuç yedeklendi -> {yedek}")


def dizi(p, boy):
    return np.asarray(Image.open(p).convert("L").resize(boy, Image.LANCZOS), dtype=np.float32)


def adlandir():
    for ad, e in (("gercek", "E3"), ("sahte", "E4")):
        kaynak, gelen = resimler(W / f"1_gonder_{ad}"), resimler(W / f"2_gelen_{ad}")
        print(f"\n{ad}: gönderilen {len(kaynak)}, gelen {len(gelen)}")
        if not gelen:
            continue
        if len(gelen) != len(kaynak):
            print("  SAYI TUTMUYOR, bu grup adlandırılmadı. Fazla ya da eksik dosya var.")
            continue
        boy = (720, 1600)
        k, g = [dizi(p, boy) for p in kaynak], [dizi(p, boy) for p in gelen]
        m = np.array([[np.abs(x - y).mean() for y in k] for x in g])
        sat, sut = linear_sum_assignment(m)
        if any(m[i].argmin() != j for i, j in zip(sat, sut)):
            print("  BELİRSİZ EŞLEŞME, adlandırılmadı. Bu çıktıyı gönder.")
            continue
        for i, j in zip(sat, sut):
            parca = kaynak[j].stem.split("_")
            yeni = ("_".join(parca[:2] + [e, "gercek-whatsapp"]) if ad == "gercek"
                    else "_".join(parca[:2] + [e, parca[3], parca[4] + "-whatsapp"] + parca[5:])) + ".jpeg"
            im = Image.open(gelen[i])
            ayni = " !! gönderilenle birebir aynı (sıkıştırılmamış)" if ozet(gelen[i]) == ozet(kaynak[j]) else ""
            if im.format == "JPEG":
                shutil.copyfile(gelen[i], G / yeni)
            else:
                im.convert("RGB").save(G / yeni, "JPEG", quality=95)
            ikinci = sorted(m[i])[1] if len(kaynak) > 1 else float("inf")
            print(f"  {yeni:<56} {im.width}x{im.height} {gelen[i].stat().st_size // 1024:>4} KB"
                  f" (gönderilen {kaynak[j].stat().st_size // 1024} KB) fark {m[i, j]:.2f}, ikinci aday {ikinci:.2f}{ayni}")
    gelen = {ozet(p): p.name for p in (W / "2_gelen_pdf").rglob("*.pdf")}
    print(f"\nPDF: gelen {len(list((W / '2_gelen_pdf').rglob('*.pdf')))}")
    for p in sorted((W / "1_gonder_pdf").glob("*.pdf")):
        print(f"  {p.name:<48} {'SHA-256 AYNI' if ozet(p) in gelen else 'aynı özetli dosya YOK'}")


if __name__ == "__main__":
    {"hazirla": hazirla, "adlandir": adlandir}.get((sys.argv + [""])[1], lambda: print(__doc__))()
