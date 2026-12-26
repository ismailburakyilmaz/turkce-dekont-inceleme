"""
metin_cikar.py — YZM365 dekont projesi, 3. adım: metin çıkarma ve alan keşfi
Ne yapar?
  orijinal/ klasöründeki her PDF'in metnini OKUR (dosyaları değiştirmez) ve:
    1) Tam metni cikti/metinler/<dosya>.txt olarak kaydeder  (KİŞİSEL VERİ - paylaşma)
    2) Bulduğu alanları cikti/alanlar.csv dosyasına yazar     (KİŞİSEL VERİ - paylaşma)
         - IBAN'lar (tam mı, yıldızlı mı; tamsa mod-97 geçerli mi)
         - tarihler, saatler, tutarlar
         - "YALNIZ ..." gibi yazıyla tutar satırı var mı
    3) Ekrana banka bazında SADECE DESEN özeti yazar (paylaşılabilir):
         rakamlar 9, harfler A olarak gösterilir; yıldızlar ve noktalama kalır.
         Örn: "TR12 **** 3456" -> "AA99 **** 9999"
Kullanım:  python metin_cikar.py
"""
import csv
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

try:
    from pypdf import PdfReader
except ImportError:
    sys.exit("pypdf bulunamadı. Önce şunu çalıştır:  pip install pypdf")

KOK = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("dekont_projesi")
ORIJINAL = KOK / "orijinal"
METIN_KLASORU = KOK / "cikti" / "metinler"
ALANLAR_CSV = KOK / "cikti" / "alanlar.csv"
AYRAC = ";"

# --- Düzenli ifadeler (regex) -------------------------------------------------
# IBAN: TR + 2 rakam, ardından rakam/yıldız/boşluk karışımı (maskeli olabilir)
IBAN_RE = re.compile(r"TR\d{2}(?:[ ]?[\d*]){10,30}")
TARIH_RE = re.compile(r"\b\d{2}[./-]\d{2}[./-]\d{4}\b")
SAAT_RE = re.compile(r"\b\d{2}:\d{2}(?::\d{2})?\b")
# Tutar: 1.250,00 veya 1250,00 veya 1,250.00 + isteğe bağlı TL/TRY
TUTAR_RE = re.compile(r"(?<![\d.,/])\d{1,3}(?:[.,]\d{3})*[.,]\d{2}(?![\d.,/])(?:\s?(?:TL|TRY))?")  # tarihleri yakalamaz
YAZIYLA_RE = re.compile(r"YALNIZ|#.*(?:TL|LİRA|LIRA).*#", re.IGNORECASE)
ETIKET_RE = re.compile(r"^\s*([A-ZÇĞİÖŞÜa-zçğıöşü/ .()]{3,40}?)\s*:", re.MULTILINE)


def desen(metin: str) -> str:
    """Kişisel bilgiyi gizler: rakam -> 9, harf -> A; yıldız ve noktalama kalır."""
    return re.sub(r"[A-Za-zÇĞİÖŞÜçğıöşü]", "A", re.sub(r"\d", "9", metin))


def mod97_gecerli(iban: str) -> bool:
    """Tam (yıldızsız) IBAN için ISO 13616 mod-97 kontrolü. TR IBAN 26 karakterdir."""
    iban = iban.replace(" ", "")
    if len(iban) != 26 or not iban[2:].isdigit():
        return False
    duzenli = iban[4:] + iban[:4]                       # ilk 4 karakter sona
    sayi = "".join(str(int(c, 36)) for c in duzenli)    # T->29, R->27
    return int(sayi) % 97 == 1


def banka_adi(dosya: Path) -> str:
    return re.split(r"[ _(.\-]", dosya.name.lower())[0]


# Ekranda boşluk/tire gibi görünen ama farklı kodlu karakterler -> normal karşılıkları.
# iPhone'daki Ziraat PDF'inde (ExpertPdf) 64 bölünmez boşluk ve yumuşak tire vardı; Android'de 1
# (14.12.2026). Bunlar "Havale Tutarı" gibi aramaları ve etiket karşılaştırmasını bozuyordu.
NORMAL = str.maketrans({"\u00a0": " ", "\u2007": " ", "\u202f": " ", "\u2009": " ", "\u2002": " ",
                        "\u2003": " ", "\u00ad": "-", "\u2010": "-", "\u2011": "-",
                        "\u200b": None, "\u200c": None, "\u200d": None, "\ufeff": None})


def normallestir(metin: str) -> str:
    return metin.translate(NORMAL)


def metin_oku(dosya: Path) -> str:
    okuyucu = PdfReader(dosya)
    return normallestir("\n".join((s.extract_text() or "") for s in okuyucu.pages))


def alanlari_bul(metin: str) -> dict:
    ibanlar = [m.group().strip() for m in IBAN_RE.finditer(metin)]
    iban_bilgi = []
    for i in ibanlar:
        if "*" in i:
            iban_bilgi.append(("yildizli", None))
        else:
            iban_bilgi.append(("tam", mod97_gecerli(i)))
    return {
        "ibanlar": ibanlar,
        "iban_bilgi": iban_bilgi,
        "tarihler": TARIH_RE.findall(metin),
        "saatler": SAAT_RE.findall(metin),
        "tutarlar": TUTAR_RE.findall(metin),
        "yaziyla": bool(YAZIYLA_RE.search(metin)),
        "etiketler": [e.strip() for e in ETIKET_RE.findall(metin)],
    }


if __name__ == "__main__":
    METIN_KLASORU.mkdir(parents=True, exist_ok=True)
    pdfler = sorted(p for p in ORIJINAL.iterdir() if p.suffix.lower() == ".pdf")
    from kurulum import yalniz_egitim
    pdfler = yalniz_egitim(pdfler)
    if not pdfler:
        sys.exit(f"{ORIJINAL} içinde PDF bulunamadı.")

    ozet = defaultdict(lambda: defaultdict(Counter))
    satirlar = []
    for p in pdfler:
        b = banka_adi(p)
        try:
            metin = metin_oku(p)
        except Exception as e:
            print(f"OKUNAMADI: {p.name} ({type(e).__name__})")
            ozet[b]["okunamayan"][p.name] += 1
            continue
        (METIN_KLASORU / (p.stem + ".txt")).write_text(metin, encoding="utf-8")
        a = alanlari_bul(metin)

        ozet[b]["dosya"]["toplam"] += 1
        ozet[b]["metin_var"]["evet" if len(metin.strip()) > 20 else "HAYIR (görüntü olabilir)"] += 1
        ozet[b]["iban_sayisi"][len(a["ibanlar"])] += 1
        for iban, (tur, gecerli) in zip(a["ibanlar"], a["iban_bilgi"]):
            ozet[b]["iban_deseni"][desen(iban)] += 1
            ozet[b]["iban_turu"][tur] += 1
            if tur == "tam":
                ozet[b]["mod97"]["geçerli" if gecerli else "GEÇERSİZ"] += 1
        for t in a["tarihler"]:
            ozet[b]["tarih_deseni"][desen(t)] += 1
        for s in a["saatler"]:
            ozet[b]["saat_deseni"][desen(s)] += 1
        for t in a["tutarlar"]:
            ozet[b]["tutar_deseni"][desen(t)] += 1
        ozet[b]["yaziyla_tutar"]["var" if a["yaziyla"] else "yok"] += 1
        for e in set(a["etiketler"]):
            ozet[b]["etiketler"][e] += 1

        satirlar.append({
            "dosya_adi": p.name, "banka": b, "karakter": len(metin),
            "ibanlar": " | ".join(a["ibanlar"]),
            "iban_turleri": " | ".join(f"{t}:{g}" for t, g in a["iban_bilgi"]),
            "tarihler": " | ".join(a["tarihler"]), "saatler": " | ".join(a["saatler"]),
            "tutarlar": " | ".join(a["tutarlar"]), "yaziyla": a["yaziyla"],
        })

    with open(ALANLAR_CSV, "w", newline="", encoding="utf-8-sig") as f:
        yazici = csv.DictWriter(f, fieldnames=list(satirlar[0].keys()), delimiter=AYRAC)
        yazici.writeheader()
        yazici.writerows(satirlar)
    print(f"{len(satirlar)} PDF okundu. Metinler -> {METIN_KLASORU} | Alanlar -> {ALANLAR_CSV}")
    print("(Bu iki çıktı kişisel veri içerir, paylaşma. Aşağıdaki özet paylaşılabilir.)")

    for b, alanlar in sorted(ozet.items()):
        print(f"\n=== {b.upper()} ===")
        for alan, sayim in alanlar.items():
            ust = sayim.most_common(8 if alan != "etiketler" else 25)
            print(f"  {alan:14}: " + " | ".join(f"{k} x{v}" for k, v in ust))
