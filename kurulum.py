"""
kurulum.py — YZM365 dekont projesi, 1. adım
Ne yapar?
  1) Proje klasörlerini oluşturur (orijinal, calisma, maskeli, cikti).
  2) orijinal/ içindeki her dosyanın SHA-256 özetini alır.
     - İlk çalıştırmada: özetleri cikti/hash_listesi.csv dosyasına kaydeder.
     - Sonraki çalıştırmalarda: kayıtlı özetlerle karşılaştırır,
       değişen / silinen / yeni eklenen dosyaları bildirir (delil bütünlüğü).
  3) cikti/manifest.csv (etiket dosyası) yoksa başlıklarıyla oluşturur ve
     yeni orijinalleri "gercek" olarak ekler. Banka, işlem türü gibi
     sütunları sen elle doldurursun.
Kullanım:  python kurulum.py            (varsayılan klasör: dekont_projesi)
           python kurulum.py D:\\proje   (başka bir klasör)
"""
import csv
import hashlib
import sys
from datetime import datetime
from pathlib import Path

KOK = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("dekont_projesi")
KLASORLER = ["orijinal", "calisma", "maskeli", "cikti"]
UZANTILAR = {".pdf", ".png", ".jpg", ".jpeg", ".html", ".htm", ".eml"}
AYRAC = ";"  # Türkçe Excel CSV'yi ; ile ayrılmış bekler

HASH_DOSYASI = KOK / "cikti" / "hash_listesi.csv"
MANIFEST = KOK / "cikti" / "manifest.csv"
MANIFEST_SUTUNLARI = [
    "dosya_id", "grup_id", "dosya_adi", "banka", "islem_turu", "format",
    "etiket", "yontem", "degisen_alan", "tutarlilik", "uzunluk_degisti",
    "kontrol_edildi", "arac_ve_surumu", "olusturan", "tarih", "sha256",
    "bolum",   # egitim / test (bolme.py yazar; sahte ve kopyalar orijinalinden alır)
]


def sha256_hesapla(yol: Path) -> str:
    """Dosyayı 64 KB'lık parçalar halinde okuyup SHA-256 özetini döndürür."""
    h = hashlib.sha256()
    with open(yol, "rb") as f:                 # "rb": ikili (binary) okuma
        for parca in iter(lambda: f.read(65536), b""):
            h.update(parca)
    return h.hexdigest()


def orijinalleri_bul() -> list[Path]:
    """orijinal/ klasöründeki desteklenen dosyaları alfabetik sırayla verir."""
    return sorted(p for p in (KOK / "orijinal").iterdir()
                  if p.is_file() and p.suffix.lower() in UZANTILAR)


def hash_kaydet(dosyalar: list[Path]) -> dict[str, str]:
    """İlk çalıştırma: özetleri hesaplayıp CSV'ye yazar."""
    ozetler = {}
    with open(HASH_DOSYASI, "w", newline="", encoding="utf-8") as f:
        yazici = csv.writer(f, delimiter=AYRAC)
        yazici.writerow(["dosya_adi", "boyut_bayt", "sha256", "kayit_zamani"])
        for d in dosyalar:
            ozet = sha256_hesapla(d)
            ozetler[d.name] = ozet
            yazici.writerow([d.name, d.stat().st_size, ozet,
                             datetime.now().isoformat(timespec="seconds")])
    print(f"{len(dosyalar)} dosyanın özeti kaydedildi -> {HASH_DOSYASI}")
    return ozetler


def hash_dogrula(dosyalar: list[Path]) -> dict[str, str]:
    """Sonraki çalıştırmalar: kayıtlı özetlerle karşılaştırır."""
    with open(HASH_DOSYASI, encoding="utf-8-sig") as f:
        kayitli = {s["dosya_adi"]: s["sha256"] for s in csv.DictReader(f, delimiter=AYRAC)}
    simdiki = {d.name: sha256_hesapla(d) for d in dosyalar}

    degisen = [a for a in kayitli if a in simdiki and kayitli[a] != simdiki[a]]
    silinen = [a for a in kayitli if a not in simdiki]
    yeni = [a for a in simdiki if a not in kayitli]

    if degisen or silinen:
        print("UYARI! Delil bütünlüğü bozulmuş olabilir:")
        for a in degisen:
            print("  DEĞİŞMİŞ:", a)
        for a in silinen:
            print("  SİLİNMİŞ:", a)
    else:
        print(f"Kayıtlı {len(kayitli)} dosyanın hepsi değişmemiş. ✔")

    if yeni:  # yeni gelen orijinalleri listeye ekle
        with open(HASH_DOSYASI, "a", newline="", encoding="utf-8") as f:
            yazici = csv.writer(f, delimiter=AYRAC)
            for a in yeni:
                yazici.writerow([a, (KOK / "orijinal" / a).stat().st_size,
                                 simdiki[a],
                                 datetime.now().isoformat(timespec="seconds")])
        print(f"{len(yeni)} yeni orijinal eklendi:", ", ".join(yeni))
    return simdiki


def manifest_guncelle(ozetler: dict[str, str]) -> None:
    """Manifest'e henüz olmayan orijinalleri 'gercek' satırı olarak ekler."""
    mevcut = []
    if MANIFEST.exists():
        with open(MANIFEST, encoding="utf-8-sig") as f:
            mevcut = list(csv.DictReader(f, delimiter=AYRAC))
    kayitli_adlar = {s["dosya_adi"] for s in mevcut}
    sira = sum(1 for s in mevcut if s["etiket"] == "gercek")

    yeni_satirlar = []
    for ad in sorted(ozetler):
        if ad in kayitli_adlar:
            continue
        sira += 1
        kimlik = f"G{sira:03d}"                 # G001, G002, ...
        yeni_satirlar.append({
            "dosya_id": kimlik, "grup_id": kimlik, "dosya_adi": ad,
            "format": Path(ad).suffix.lower().lstrip("."),
            "etiket": "gercek", "olusturan": "banka",
            "tarih": datetime.now().date().isoformat(), "sha256": ozetler[ad],
        })

    with open(MANIFEST, "w", newline="", encoding="utf-8-sig") as f:
        yazici = csv.DictWriter(f, fieldnames=MANIFEST_SUTUNLARI, delimiter=AYRAC)
        yazici.writeheader()
        yazici.writerows(mevcut + yeni_satirlar)
    print(f"Manifest: {len(mevcut) + len(yeni_satirlar)} satır "
          f"({len(yeni_satirlar)} yeni) -> {MANIFEST}")


if __name__ == "__main__":
    for k in KLASORLER:
        (KOK / k).mkdir(parents=True, exist_ok=True)
    (KOK / ".gitignore").write_text(
        "# Kişisel veri: dekontlar depoya yüklenmez\n"
        "orijinal/\ncalisma/\nmaskeli/\ncikti/\n", encoding="utf-8")

    dosyalar = orijinalleri_bul()
    if not dosyalar:
        print(f"Klasörler hazır. Dekontlarını şuraya kopyala: {KOK / 'orijinal'}")
        print("Sonra bu betiği tekrar çalıştır.")
        sys.exit(0)

    ozetler = hash_dogrula(dosyalar) if HASH_DOSYASI.exists() else hash_kaydet(dosyalar)
    manifest_guncelle(ozetler)


def yalniz_egitim(pdfler):
    """14.12.2026 sızıntı kuralı: kural geliştirmeye/profil çıkarmaya yarayan HER betik, orijinallerden
    yalnız EĞİTİM bölümündekileri kullanır. Test gerçekleri yalnız son ölçümde (tespit.py --test) değerlendirilir.
    Manifest'te bölüm yoksa (bolme öncesi) uyarıp hepsini döndürür."""
    import csv as _csv
    bolum = {}
    if MANIFEST.exists():
        with open(MANIFEST, encoding="utf-8-sig") as f:
            bolum = {s["dosya_adi"]: (s.get("bolum") or "").strip() for s in _csv.DictReader(f, delimiter=AYRAC)}
    if not any(bolum.get(p.name) for p in pdfler):
        print("UYARI: bölme bilgisi yok; tüm orijinaller kullanılıyor.")
        return list(pdfler)
    secilen = [p for p in pdfler if bolum.get(p.name) == "egitim"]
    print(f"Yalnız eğitim orijinalleri: {len(secilen)} / {len(pdfler)} (test gerçekleri dışarıda).")
    return secilen
