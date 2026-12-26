"""
goruntu_adlandir.py: YZM365. Adı henüz verilmemiş ekran görüntülerini OCR ile okuyup hangi S0 PDF'ine
ait olduğunu bulur (rakam dizilerinin örtüşmesi; tarih, saat, sıra no, tutar dekonta özgüdür).
  python goruntu_adlandir.py           -> yalnız gösterir, hiçbir şeyi değiştirmez
  python goruntu_adlandir.py --uygula  -> adları verir: Gxxx_banka_E0_gercek.<uzantı>
Değer göstermez.
"""
import re
import sys

from goruntu import AD, CALISMA, GORUNTU, ac, ocr
from metin_cikar import metin_oku

HEDEFLER = ["G001_garanti", "G002_garanti", "G003_garanti", "G004_garanti", "G006_garanti",
            "G020_ziraat", "G021_ziraat", "G022_ziraat", "G023_ziraat", "G026_ziraat"]


def parca(metin):
    return set(re.findall(r"\d{2,}", metin))


pdf = {}
for h in HEDEFLER:
    yol = CALISMA / f"{h}_S0_kopya.pdf"
    if not yol.exists():
        sys.exit(f"yok: {yol}")
    pdf[h] = parca(metin_oku(yol))
# Yalnız bu dekonta özgü rakam dizileri ayırt eder (banka telefonu, adres gibi ortaklar atılır)
ozgu = {h: p - set().union(*(q for k, q in pdf.items() if k != h)) for h, p in pdf.items()}

dolu = {"_".join(p.stem.split("_")[:2]) for p in GORUNTU.glob("G*_E0_gercek.*")}
plan, sorun = {}, False
for p in sorted(GORUNTU.iterdir()):
    if p.suffix.lower() not in (".png", ".jpg", ".jpeg") or AD.match(p.stem):
        continue
    try:
        okunan = parca(ocr(ac(p))[0])
    except OSError:
        print(f"AÇILAMADI  {p.name}")
        sorun = True
        continue
    puan = sorted(((len(o & okunan), h) for h, o in ozgu.items()), reverse=True)
    (bir, h), (iki, _) = puan[0], puan[1]
    if bir < 2 or bir < 2 * iki + 1 or h in dolu or h in plan.values():
        print(f"BELİRSİZ   {p.name}  (en iyi: {h} {bir}, ikinci: {iki})"
              + ("  bu dekont için zaten görüntü var" if h in dolu or h in plan.values() else ""))
        sorun = True
        continue
    plan[p] = h
    print(f"EŞLEŞTİ    {p.name}  ->  {h}_E0_gercek{p.suffix.lower()}  (özgü parça {bir}, ikinci aday {iki})")
eksik = [h for h in HEDEFLER if h not in dolu and h not in plan.values()]
print(f"\n{len(plan)} eşleşti. Görüntüsü bulunamayan: {', '.join(eksik) or 'yok'}")
if "--uygula" in sys.argv:
    for p, h in plan.items():
        p.rename(GORUNTU / f"{h}_E0_gercek{p.suffix.lower()}")
    print(f"{len(plan)} dosya adlandırıldı.")
elif plan:
    print("Doğruysa: python goruntu_adlandir.py --uygula")
