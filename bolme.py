"""
bolme.py — YZM365 dekont projesi: gerçek dekontları EĞİTİM / TEST gruplarına ayırır (bir kez)
Neden?
  Kuralları ve ağırlıkları yalnızca eğitim gruplarıyla geliştirmek; test gruplarının
  sonuçlarına en sonda bir kez bakmak. Bir orijinal ve ondan türeyen tüm sahte/kopyalar
  aynı bölümde kalır (gruplu bölme -> sızıntı yok).
Kurallar (11.12.2026'da kararlaştırıldı):
  - Her bankadan TEST_SAYISI gerçek dekont test'e, geri kalanı eğitime.
  - Pilot orijinalleri (ZORUNLU_EGITIM) eğitime: üzerlerinde kurallar geliştirildi.
  - Kura sabit tohumla (SEED) çekilir: aynı manifest'le her seferinde aynı sonuç.
  - Başka kişilerden gelecek dekontlar bu bölmeye girmez; ayrı "dis_test" seti olur.
  - Bölme yapılmışsa betik tekrar ÇALIŞMAZ (sonradan değiştirmek, teste göre ayar yapmaktır).
Kullanım:  python bolme.py
"""
import csv
import random
import sys
from collections import Counter

from kurulum import AYRAC, MANIFEST, MANIFEST_SUTUNLARI

SEED = 20261211
TEST_SAYISI = 6
ZORUNLU_EGITIM = {"G001", "G020"}

if __name__ == "__main__":
    with open(MANIFEST, encoding="utf-8-sig") as f:
        satirlar = [s for s in csv.DictReader(f, delimiter=AYRAC) if (s.get("dosya_adi") or "").strip()]
    gercekler = [s for s in satirlar if s.get("etiket") == "gercek"]
    if any((s.get("bolum") or "").strip() for s in gercekler):
        sys.exit("Bölme zaten yapılmış (manifest'te 'bolum' dolu). Değiştirilmez.")

    bolum = {}
    for banka in sorted({s["banka"] for s in gercekler}):
        adaylar = sorted(s["dosya_id"] for s in gercekler
                         if s["banka"] == banka and s["dosya_id"] not in ZORUNLU_EGITIM)
        test = set(random.Random(f"{SEED}-{banka}").sample(adaylar, TEST_SAYISI))
        for s in gercekler:
            if s["banka"] == banka:
                bolum[s["dosya_id"]] = "test" if s["dosya_id"] in test else "egitim"

    eksik = []
    for s in satirlar:
        s["bolum"] = bolum.get(s["dosya_id"] if s.get("etiket") == "gercek" else s.get("grup_id"), "")
        if not s["bolum"]:
            eksik.append(s["dosya_adi"])

    with open(MANIFEST, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_SUTUNLARI, delimiter=AYRAC, extrasaction="ignore")
        w.writeheader()
        w.writerows(satirlar)

    print(f"Bölme yazıldı -> {MANIFEST}  (seed={SEED})")
    for banka in sorted({s["banka"] for s in gercekler}):
        say = Counter(bolum[s["dosya_id"]] for s in gercekler if s["banka"] == banka)
        testler = sorted(k for k, v in bolum.items() if v == "test"
                         and any(g["dosya_id"] == k and g["banka"] == banka for g in gercekler))
        print(f"  {banka}: eğitim {say['egitim']}, test {say['test']}  -> test: {', '.join(testler)}")
    print("Sahte/kopya satırları:", dict(Counter(s["bolum"] for s in satirlar if s.get("etiket") != "gercek")))
    for a in eksik:
        print("  UYARI: bölümü bulunamadı:", a)
