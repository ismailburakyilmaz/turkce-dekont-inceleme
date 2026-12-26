"""
satir_fark.py: YZM365. Bir sahteyi kendi S0 kopyasıyla karşılaştırır, metinde NEREDE değişiklik
olduğunu gösterir. Değer göstermez: yalnız etiket ve maskeli desen (rakam -> 9, harf -> A).

Neden: Acrobat düzenlenen alanda etiketi değerden ayırıyor; degisiklik_kontrol.py o alanları
"okunamayan" sayıyor. Bu betik satır sırasına bakmaz, metni parçalara (harf/rakam/yıldız dizileri)
böler ve iki dosyadaki parçaları sayarak karşılaştırır. Böylece okuma sırası bozulsa da
hangi etiketin değerinin değiştiği görülür.

Kullanım (proje kökünde):
  python satir_fark.py G009 G037            -> bu grupların bütün sahteleri
  python satir_fark.py G009 --yontem acrobat -> yalnız adında "acrobat" geçenler
  python satir_fark.py --yontem acrobat      -> calisma'daki bütün acrobat sahteleri
"""
import re
import sys
from collections import Counter
from pathlib import Path

from metin_cikar import metin_oku

CALISMA = Path("dekont_projesi") / "calisma"
PARCA = re.compile(r"[0-9A-Za-zÇĞİÖŞÜçğıöşüÂâÎîÛû*]+")
HARF = r"[A-Za-zÇĞİÖŞÜçğıöşüÂâÎîÛû]"


def desen(metin: str) -> str:
    return re.sub(HARF, "A", re.sub(r"\d", "9", metin))


def etiket(satir: str) -> str:
    if ":" in satir:
        e = satir.split(":", 1)[0].strip()
        if e:
            return e
    d = desen(satir.strip())
    return "(etiketsiz) " + (d[:30] + "…" if len(d) > 30 else d)


def parca_etiketleri(metin: str) -> list:
    """(parça, o parçanın bulunduğu satırın etiketi) listesi."""
    sonuc = []
    for satir in metin.splitlines():
        e = etiket(satir)
        for p in PARCA.findall(satir):
            sonuc.append((p, e))
    return sonuc


def karsilastir(kopya: Path, sahte: Path):
    a = parca_etiketleri(metin_oku(kopya))
    b = parca_etiketleri(metin_oku(sahte))
    ca, cb = Counter(p for p, _ in a), Counter(p for p, _ in b)
    cikan_say = ca - cb
    giren_say = cb - ca

    # Çıkan parçaları S0'daki etiketlerine bağla (S0 güvenilir okunuyor)
    cikan = {}
    kalan = Counter(cikan_say)
    for p, e in a:
        if kalan[p] > 0:
            kalan[p] -= 1
            cikan.setdefault(e, []).append(desen(p))
    giren = [desen(p) for p, _ in b if giren_say[p] > 0 and not giren_say.subtract({p: 1})]
    return cikan, giren


def sahteleri_bul(gruplar, yontem):
    dosyalar = sorted(CALISMA.glob("G*_S*.pdf"))
    secilen = []
    for d in dosyalar:
        parcalar = d.stem.split("_")
        if len(parcalar) < 3 or parcalar[2] == "S0":
            continue
        if gruplar and parcalar[0] not in gruplar:
            continue
        if yontem and yontem not in d.stem:
            continue
        secilen.append(d)
    return secilen


if __name__ == "__main__":
    argv = sys.argv[1:]
    yontem = None
    if "--yontem" in argv:
        i = argv.index("--yontem")
        yontem = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    gruplar = set(argv)

    sahteler = sahteleri_bul(gruplar, yontem)
    if not sahteler:
        sys.exit("Eşleşen sahte bulunamadı.")
    for sahte in sahteler:
        g, banka = sahte.stem.split("_")[:2]
        kopya = CALISMA / f"{g}_{banka}_S0_kopya.pdf"
        print(f"== {sahte.name}")
        if not kopya.exists():
            print(f"   !! S0 kopyası yok: {kopya.name}")
            continue
        cikan, giren = karsilastir(kopya, sahte)
        if not cikan and not giren:
            print("   metin aynı (değişiklik metinde görünmüyor)")
            continue
        print(f"   değişen etiket sayısı: {len(cikan)}")
        for e, ps in cikan.items():
            print(f"   - {e}: çıkan {' '.join(ps)}")
        if giren:
            ek = " …" if len(giren) > 40 else ""
            print(f"   + giren parçalar ({len(giren)}): {' '.join(giren[:40])}{ek}")
    print(f"\n{len(sahteler)} sahte karşılaştırıldı. Her dosyada yalnız beklenen etiketler listelenmeli.")
