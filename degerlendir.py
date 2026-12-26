"""
degerlendir.py — YZM365 dekont projesi: tespit sonuçlarının özeti (rapor tabloları)
Ne yapar?
  tespit.py'nin yazdığı iki sonuç dosyasını manifest ile birleştirir:
    cikti/tespit_orijinal.csv  (gerçekler; önce: python tespit.py)
    cikti/tespit_calisma.csv   (kopya + sahteler; önce: python tespit.py calisma)
  ve şunları basar / yazar:
    1) Genel: yanlış alarm (gerçek skor > 0), yakalama (sahte skor >= ESIK), kopyalar
    2) Kural tablosu: her kural kaç gerçekte / kaç sahtede KALDI, kaç sahteyi TEK BAŞINA yakaladı
    3) Katman ablation: yalnız M (metadata/yapı), yalnız K (içerik), yalnız K7 (zaman; hem metadata
       hem içerik kullandığı için ayrı) kurallarıyla kaç sahte yakalanırdı
    4) Sahte x kural matrisi -> cikti/degerlendirme_matris.csv
UYARI: Profil şu an TÜM gerçeklerden öğreniliyor ve ağırlıklar elle verildi; bu bir pilot
özetidir, gruplu bölmeli (eğitim/test) değerlendirme değildir.
Bölüm: manifest'te 'bolum' doluysa (bolme.py) varsayılan olarak YALNIZ EĞİTİM grupları
özetlenir; test gruplarının sonucu gizli kalır. Son ölçümde bir kez: python degerlendir.py --test
Kullanım:  python tespit.py ; python tespit.py calisma ; python degerlendir.py
"""
import csv
import sys
from pathlib import Path

from tespit import AGIRLIK, AYRAC, KOK

ESIK = 50
GOSTERILEN = "test" if "--test" in sys.argv else "egitim"
CIKTI = KOK / "cikti"
KURALLAR = list(AGIRLIK)
M_KURALLARI = [k for k in KURALLAR if k.startswith("M")]
# K7 hem metadata (PDF oluşturma zamanı) hem içerik (dekonttaki damga) kullanır: ayrı tutulur
CAPRAZ = ["K7_uretim"]
K_KURALLARI = [k for k in KURALLAR if k.startswith("K") and k not in CAPRAZ]


def oku(yol: Path) -> list[dict]:
    if not yol.exists():
        sys.exit(f"{yol} yok. Önce tespit.py'yi çalıştır (bkz. Kullanım).")
    with open(yol, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f, delimiter=AYRAC))


def kalanlar(satir: dict, kurallar=KURALLAR) -> list[str]:
    return [k for k in kurallar if satir.get(k) == "KALDI"]


def katman_skoru(satir: dict, kurallar) -> int:
    return min(100, sum(AGIRLIK[k] for k in kalanlar(satir, kurallar)))


if __name__ == "__main__":
    manifest = {s["dosya_adi"]: s for s in oku(CIKTI / "manifest.csv") if s.get("dosya_adi")}
    gercek = oku(CIKTI / "tespit_orijinal.csv")
    calisma = oku(CIKTI / "tespit_calisma.csv")
    for s in gercek + calisma:
        m = manifest.get(s["dosya_adi"], {})
        s["etiket"] = m.get("etiket") or ("gercek" if s in gercek else "?")
        s["yontem"], s["alan"], s["tutarlilik"] = m.get("yontem", ""), m.get("degisen_alan", ""), m.get("tutarlilik", "")
        s["skor"] = int(s["skor"])
        s["bolum"] = m.get("bolum", "")
    bolumlu = any(s["bolum"] for s in gercek + calisma)
    if bolumlu:
        gizli = sum(s["bolum"] != GOSTERILEN for s in gercek + calisma)
        gercek = [s for s in gercek if s["bolum"] == GOSTERILEN]
        calisma = [s for s in calisma if s["bolum"] == GOSTERILEN]
        print(f"Bölüm: {GOSTERILEN.upper()} grupları gösteriliyor ({gizli} dosya gizli).")
        if GOSTERILEN == "test":
            print("UYARI: Test sonuçları yalnızca SON ölçümde bir kez okunmalı.")
    else:
        print("Bölüm: manifest'te bölme yok (bolme.py çalıştırılmamış); tüm dosyalar gösteriliyor.")
    sahte = [s for s in calisma if s["etiket"] == "sahte"]
    kopya = [s for s in calisma if s["etiket"] == "kopya"]
    temiz = [s for s in calisma if s["etiket"] == "temizlenmis"]
    bilinmeyen = [s["dosya_adi"] for s in calisma if s["etiket"] not in ("sahte", "kopya", "temizlenmis")]

    print("=== 1) Genel ===")
    print(f"Gerçek: {len(gercek)} | skor > 0 (yanlış alarm): {sum(s['skor'] > 0 for s in gercek)}")
    print(f"Sahte : {len(sahte)} | skor >= {ESIK} (yakalandı): {sum(s['skor'] >= ESIK for s in sahte)}")
    print(f"Kopya : {len(kopya)} | skorları: {[s['skor'] for s in kopya]}  (değiştirilmemiş kopya 0 almalı)")
    if temiz:
        print(f"Metadata'sı temizlenmiş GERÇEK içerik: {len(temiz)} | skorları: {[s['skor'] for s in temiz]}"
              "  (içerik gerçek; skor 'bankadan doğrula' anlamına gelir, sahte demek değildir)")
    if bilinmeyen:
        print("UYARI: manifest'te etiketi olmayan dosyalar:", ", ".join(bilinmeyen))

    print(f"\n=== 2) Kural tablosu (KALDI sayıları) ===")
    print(f"{'kural':<16}{'ağırlık':>8}{'gerçek':>8}{'sahte':>7}{'tek başına':>12}")
    for k in KURALLAR:
        g = sum(s.get(k) == "KALDI" for s in gercek)
        h = sum(s.get(k) == "KALDI" for s in sahte)
        tek = sum(kalanlar(s) == [k] for s in sahte)
        print(f"{k:<16}{AGIRLIK[k]:>8}{g:>8}{h:>7}{tek:>12}")

    print(f"\n=== 3) Katman ablation: o katmandan en az bir kuralda KALDI alan sahte sayısı ===")
    print("(Tek kuralın ağırlığı eşiğin altında kalabildiği için burada eşik değil 'en az bir KALDI' sayılır.)")
    for ad, grup in [("M (metadata/yapı)", M_KURALLARI), ("K içerik (K7 hariç)", K_KURALLARI),
                     ("K7 zaman (çapraz)", CAPRAZ)]:
        print(f"  {ad:<22}: {sum(bool(kalanlar(s, grup)) for s in sahte)}/{len(sahte)}")
    print(f"  {'Tüm araç, skor >= ' + str(ESIK):<22}: {sum(s['skor'] >= ESIK for s in sahte)}/{len(sahte)}")
    print("İçerik kurallarının (K1-K6, K8) hiç KALDI vermediği sahteler:")
    for s in sahte:
        if not kalanlar(s, K_KURALLARI):
            print(f"  {s['dosya_adi']}  (yöntem: {s['yontem']}, tutarlılık: {s['tutarlilik'] or '-'})")

    print("\n=== 4) Yönteme göre ===")
    for y in sorted({s["yontem"] for s in sahte}):
        grup = [s for s in sahte if s["yontem"] == y]
        print(f"  {y:<14} {sum(s['skor'] >= ESIK for s in grup)}/{len(grup)} yakalandı")

    # 5) TAKLİT SENARYOSU (16.12.2026) — dosya üretmeden, analitik: sahteci metadata sözlüğünü (Producer,
    # Creator, oluşturma/değiştirme tarihi) gerçek bir dekonttan birebir kopyalasaydı, o sözlüğe dayanan
    # kurallar kör olurdu: M1 (üretici), M4 (oluşturma tarihi), K7 (oluşturma anı - damga) ve metadata alan
    # kümesini de kullanan M10a. M10b (yalnız gövde: içerik yapısı, font, boyut) kalır (16.12.2026 ayrımı;
    # ayrımdan önceki ölçümde M10 tamamen çıkarılmıştı: Edge-HTML 0/10, toplam skor>=50 58/84).
    TAKLITTE_KOR = {"M1_uretici", "M4_olusturma", "K7_uretim", "M10a_yol_meta"}
    dayanikli = [k for k in KURALLAR if k not in TAKLITTE_KOR]
    print("\n=== 5) Taklit senaryosu (analitik, dosya üretilmeden) ===")
    print(f"Varsayım: sahteci metadata sözlüğünü gerçek bir dekonttan kopyalar -> {', '.join(sorted(TAKLITTE_KOR))} kör.")
    print(f"Kalan kurallar: {', '.join(dayanikli)}")
    for y in sorted({s["yontem"] for s in sahte}):
        grup = [s for s in sahte if s["yontem"] == y]
        en_az_bir = sum(bool(kalanlar(s, dayanikli)) for s in grup)
        esik = sum(katman_skoru(s, dayanikli) >= ESIK for s in grup)
        print(f"  {y:<26} en az bir kural: {en_az_bir}/{len(grup)} | skor >= {ESIK}: {esik}/{len(grup)}")
    toplam_bir = sum(bool(kalanlar(s, dayanikli)) for s in sahte)
    toplam_esik = sum(katman_skoru(s, dayanikli) >= ESIK for s in sahte)
    print(f"  {'TOPLAM':<26} en az bir kural: {toplam_bir}/{len(sahte)} | skor >= {ESIK}: {toplam_esik}/{len(sahte)}")
    kacan = [s["dosya_adi"] for s in sahte if not kalanlar(s, dayanikli)]
    if kacan:
        print("  Bu senaryoda HİÇBİR kuralın yakalamadığı sahteler:")
        for d in kacan:
            print(f"    {d}")

    yol = CIKTI / f"degerlendirme_matris_{GOSTERILEN if bolumlu else 'tum'}.csv"
    with open(yol, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=AYRAC)
        w.writerow(["dosya_adi", "yontem", "alan", "tutarlilik", "skor", "M_skor", "K_skor"] + KURALLAR)
        for s in sahte + kopya:
            w.writerow([s["dosya_adi"], s["yontem"], s["alan"], s["tutarlilik"], s["skor"],
                        katman_skoru(s, M_KURALLARI), katman_skoru(s, K_KURALLARI)]
                       + ["X" if s.get(k) == "KALDI" else "" for k in KURALLAR])
    print(f"\nMatris -> {yol}")
