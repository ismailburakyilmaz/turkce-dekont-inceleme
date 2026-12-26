"""
sahte_kaydet.py — YZM365 dekont projesi: calisma/ klasöründeki dosyaları manifest'e işler
Ne yapar?
  calisma/ içindeki her PDF'in ADINI okur ve manifest.csv'ye bir satır ekler.
  Dosyaları değiştirmez; SHA-256 özetini alır ve metnini yalnızca OKUR
  (addaki banka ile belgenin içindeki banka aynı mı diye bakmak için).

Dosya adı kuralı:
  G001_garanti_S0_kopya.pdf                     -> değiştirilmemiş kopya
  G001_garanti_S1_tutar_word_tutarsiz.pdf       -> sahte
  G020_ziraat_S2_tutar_chrome-html_tutarli.pdf  -> sahte
  ^^^^ ^^^^^^^ ^^ ^^^^^ ^^^^^^^^^^^ ^^^^^^^^
  grup  banka  no  alan   yöntem    tutarlılık (isteğe bağlı)

Kontroller:
  - Ad kurala uymuyorsa satır EKLENMEZ, uyarı verilir.
  - Addaki banka, manifest'te o grup kimliğinin bankasıyla aynı değilse satır EKLENMEZ.
  - Belgenin METNİNDE başka bir bankanın adı geçiyorsa satır EKLENMEZ
    (ör. Garanti kopyasından yapılmış bir sahteye yanlışlıkla 'G020_ziraat' adı verilmesi).
    Metinden banka okunamıyorsa (ör. Word çıktısı) bu kontrol yapılamaz, bilgi verilir.
  - Manifest'te zaten olan dosyalara dokunulmaz (elle doldurduğun sütunlar korunur).

Kullanım:  python sahte_kaydet.py
Sonra Excel'de doldurman gerekenler: arac_ve_surumu, uzunluk_degisti, kontrol_edildi
"""
import csv
import re
import sys
from datetime import datetime
from pathlib import Path

from kurulum import AYRAC, MANIFEST, MANIFEST_SUTUNLARI, sha256_hesapla
from kurallar import tr_kucuk
from metin_cikar import metin_oku

CALISMA = Path("dekont_projesi") / "calisma"
AD_RE = re.compile(r"^(G\d{3})_([a-zçğıöşü]+)_(S\d+)_(.+)$")


def metindeki_banka(dosya: Path) -> str | None:
    """Belgenin metninde hangi bankanın adı geçiyor? Okunamazsa ya da ikisi de yoksa None."""
    try:
        ham = metin_oku(dosya)
        metin = tr_kucuk(ham) + "\n" + ham.lower()   # 'GARANTI' (noktasız I) da yakalansın
    except Exception:
        return None
    var = [b for b in ("garanti", "ziraat") if b in metin]
    return var[0] if len(var) == 1 else None


def ad_coz(dosya: Path) -> dict | None:
    """Dosya adını parçalarına ayırır. Kurala uymazsa None döner."""
    m = AD_RE.match(dosya.stem)
    if not m:
        return None
    grup, banka, no, kalan = m.groups()
    parcalar = kalan.split("_")
    if no == "S0":
        return {"grup_id": grup, "banka": banka, "no": no, "etiket": "kopya",
                "degisen_alan": "", "yontem": "", "tutarlilik": ""}
    if len(parcalar) < 2:
        return None                               # en az alan ve yöntem olmalı
    if parcalar[0] == "degisiksiz":   # 16.12.2026: içeriği gerçek, yalnız metadata'sı temizlenmiş kopya
        return {"grup_id": grup, "banka": banka, "no": no, "etiket": "temizlenmis",
                "degisen_alan": "", "yontem": parcalar[1], "tutarlilik": ""}
    return {"grup_id": grup, "banka": banka, "no": no, "etiket": "sahte",
            "degisen_alan": parcalar[0], "yontem": parcalar[1],
            "tutarlilik": parcalar[2] if len(parcalar) > 2 else ""}


if __name__ == "__main__":
    if not MANIFEST.exists():
        sys.exit("Önce kurulum.py çalıştırılmalı (manifest yok).")
    with open(MANIFEST, encoding="utf-8-sig") as f:
        # Excel'de içi silinip kalan boş satırları atla
        satirlar = [s for s in csv.DictReader(f, delimiter=AYRAC) if (s.get("dosya_adi") or "").strip()]
    mevcut_adlar = {s["dosya_adi"] for s in satirlar}
    grup_bilgi = {s["dosya_id"]: s for s in satirlar if s.get("etiket") == "gercek"}

    eklenen, uyarilar = 0, []
    for p in sorted(CALISMA.glob("*.pdf")):
        if p.name.startswith("~$") or p.name in mevcut_adlar:
            continue
        if p.name.lower().endswith(".pdf.pdf"):
            uyarilar.append(f"ÇİFT UZANTI, eklenmedi (adı '...pdf.pdf' olmuş, '.pdf' bir kez olmalı): {p.name}")
            continue
        bilgi = ad_coz(p)
        if bilgi is None:
            uyarilar.append(f"AD KURALA UYMUYOR, eklenmedi: {p.name}")
            continue
        orijinal = grup_bilgi.get(bilgi["grup_id"])
        if orijinal is None:
            uyarilar.append(f"{bilgi['grup_id']} manifest'te gerçek dekont olarak yok: {p.name}")
            continue
        if (orijinal.get("banka") or "").lower() != bilgi["banka"]:
            uyarilar.append(f"BANKA UYUŞMUYOR, eklenmedi: {p.name} adında '{bilgi['banka']}', "
                            f"manifest'te {bilgi['grup_id']} = '{orijinal.get('banka')}'")
            continue
        icerik = metindeki_banka(p)
        if icerik is None:
            uyarilar.append(f"BİLGİ: metinden banka okunamadı, içerik-ad kontrolü yapılamadı: {p.name}")
        elif icerik != bilgi["banka"]:
            uyarilar.append(f"İÇERİK UYUŞMUYOR, eklenmedi: {p.name} adında '{bilgi['banka']}', "
                            f"ama belgenin metninde '{icerik}' geçiyor. Hangi kopyadan yaptığını kontrol et.")
            continue
        satirlar.append({
            "dosya_id": p.stem, "grup_id": bilgi["grup_id"], "dosya_adi": p.name,
            "banka": bilgi["banka"], "islem_turu": orijinal.get("islem_turu", ""),
            "format": "pdf", "etiket": bilgi["etiket"], "yontem": bilgi["yontem"],
            "degisen_alan": bilgi["degisen_alan"], "tutarlilik": bilgi["tutarlilik"],
            "olusturan": "ben" if bilgi["etiket"] == "sahte" else "kopya",
            "tarih": datetime.now().date().isoformat(), "sha256": sha256_hesapla(p),
            "bolum": orijinal.get("bolum", ""),   # sahte, orijinalinin bölümünde kalır
        })
        eklenen += 1

    with open(MANIFEST, "w", newline="", encoding="utf-8-sig") as f:
        yazici = csv.DictWriter(f, fieldnames=MANIFEST_SUTUNLARI, delimiter=AYRAC,
                                extrasaction="ignore")
        yazici.writeheader()
        yazici.writerows(satirlar)

    kok = CALISMA.parent
    kayip = [s["dosya_adi"] for s in satirlar
             if not (kok / "orijinal" / s["dosya_adi"]).exists() and not (CALISMA / s["dosya_adi"]).exists()]
    for ad in kayip:
        uyarilar.append(f"MANIFEST'TE VAR AMA KLASÖRDE YOK (satırı Excel'de sil): {ad}")

    print(f"{eklenen} yeni satır eklendi -> {MANIFEST} (toplam {len(satirlar)})")
    for u in uyarilar:
        print("  UYARI:", u)
    if eklenen:
        print("Excel'de doldur: arac_ve_surumu, uzunluk_degisti, kontrol_edildi")
