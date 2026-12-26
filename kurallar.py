"""
kurallar.py — YZM365 dekont projesi, 4. adım: metin kuralları
Ne yapar?
  Her PDF'in metnini okur ve şu kuralları uygular. Her kural üç sonuçtan birini verir:
     GECTI        : kural uygulandı, sorun yok
     KALDI        : tutarsızlık bulundu (şüphe sebebi)
     UYGULANAMAZ  : gerekli alan yok / maskeli (şüphe sebebi DEĞİL)

  K1 yazi_rakam  : Yazıyla tutar (YALNIZ ...) rakamla yazılan ana tutara eşit mi?
  K2 tutar_ic    : Belgede rakamla geçen tutarlar birbiriyle tutarlı mı?
                   (Ziraat: "Havale Tutarı" = "Hesabınızdan ... TL")
  K3 iban_mod97  : Tam (yıldızsız) IBAN'lar mod-97 kontrolünden geçiyor mu?
  K4 maske       : Yıldızlı IBAN'ların deseni, o bankanın gerçek dekontlarında
                   görülen desenlerden biri mi? (desenler gerçek dosyalardan öğrenilir)

Kullanım:  python kurallar.py
Not: metin_cikar.py ile aynı klasörde olmalı (oradaki fonksiyonları kullanır).
"""
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from metin_cikar import IBAN_RE, banka_adi, desen, metin_oku, mod97_gecerli

KOK = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("dekont_projesi")
ORIJINAL = KOK / "orijinal"
PROFIL = KOK / "cikti" / "banka_profili.json"
SONUC_CSV = KOK / "cikti" / "kural_sonuclari.csv"
AYRAC = ";"
GECTI, KALDI, UYGULANAMAZ = "GECTI", "KALDI", "UYGULANAMAZ"

# ---------------------------------------------------------------- Türkçe sayılar
SAYI_KELIMELERI = {
    "sıfır": 0, "bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5, "altı": 6,
    "yedi": 7, "sekiz": 8, "dokuz": 9, "on": 10, "yirmi": 20, "otuz": 30,
    "kırk": 40, "elli": 50, "altmış": 60, "yetmiş": 70, "seksen": 80, "doksan": 90,
}
CARPANLAR = {"bin": 1_000, "milyon": 1_000_000, "milyar": 1_000_000_000}
# Uzun kelimeler önce denenir (ör. "altmış" "altı"dan önce, "seksen" "sekiz"den önce)
TUM_KELIMELER = sorted(list(SAYI_KELIMELERI) + list(CARPANLAR) + ["yüz"], key=len, reverse=True)


def tr_kucuk(metin: str) -> str:
    """Türkçe'ye uygun küçük harf: İ->i, I->ı (Python'un lower()'ı bunu yanlış yapar)."""
    return metin.replace("İ", "i").replace("I", "ı").lower()


def kelimelere_bol(bitisik: str) -> list[str] | None:
    """'ikibinyüzelliüç' -> ['iki','bin','yüz','elli','üç']. Bölünemezse None."""
    kelimeler, i = [], 0
    while i < len(bitisik):
        for k in TUM_KELIMELER:
            if bitisik.startswith(k, i):
                kelimeler.append(k)
                i += len(k)
                break
        else:
            return None                       # tanınmayan harf dizisi
    return kelimeler


def kelimeden_sayi(bitisik: str) -> int | None:
    """Bitişik Türkçe sayı metnini tam sayıya çevirir. 'bindokuzyüzyirmisekiz' -> 1928"""
    if not bitisik:
        return 0
    kelimeler = kelimelere_bol(bitisik)
    if kelimeler is None:
        return None
    toplam, grup = 0, 0
    for k in kelimeler:
        if k in SAYI_KELIMELERI:
            grup += SAYI_KELIMELERI[k]
        elif k == "yüz":
            grup = (grup or 1) * 100           # "yüz" tek başına = 100
        else:                                  # bin / milyon / milyar
            toplam += (grup or 1) * CARPANLAR[k]   # "bin" tek başına = 1000
            grup = 0
    return toplam + grup


def yaziyla_tutar_kurus(metin: str) -> int | None:
    """'YALNIZ İkiBinYüzElliÜçTL.' -> 215300 (kuruş cinsinden). Bulamazsa None."""
    m = re.search(r"(?:YALNIZ|Yalnız|yalnız)\s*[#(]?\s*([^\n)#]+)", metin)
    if not m:
        return None
    yakala = m.group(1)
    if ":" in yakala:   # aynı satırda sonraki alan da gelmiş (ör. "DörtBinYirmiTL. TUTAR :"): etiketi at
        yakala = re.sub(r"\s*[A-ZÇĞİÖŞÜ]{2,}(?:\s+[A-ZÇĞİÖŞÜ]{2,})*\s*$", "", yakala.split(":")[0])
    ifade = re.sub(r"[\s.,]", "", tr_kucuk(yakala))     # boşluk, nokta ve virgülleri at
    m2 = re.fullmatch(r"(.*?)(?:tl|try|türklirası)(.*?)(?:kr|kuruş)?", ifade)
    if not m2:
        return None
    lira = kelimeden_sayi(m2.group(1))
    kurus = kelimeden_sayi(m2.group(2)) if m2.group(2) else 0
    if lira is None or kurus is None:
        return None
    return lira * 100 + kurus


def rakam_kurus(tutar: str) -> int:
    """'2.153,00' -> 215300 ; '1.928,35' -> 192835 (Türk biçimi: nokta binlik, virgül ondalık)."""
    return int(tutar.replace(".", "").replace(",", ""))


ANA_TUTAR_RE = re.compile(r"(?:TUTAR|Havale Tutarı)\s*:?\s*-?\s*(\d{1,3}(?:\.\d{3})*,\d{2})")
HESABINIZDAN_RE = re.compile(r"Hesabınızdan\s+(\d{1,3}(?:\.\d{3})*,\d{2})")
KOMISYON_RE = re.compile(r"Komisyon\s*:\s*(\d{1,3}(?:\.\d{3})*,\d{2})")
# Garanti FAST (14.12.2026): MASRAF + BSMV = KOMİSYON TOPLAMI; yazıyla tutar yalnız TUTAR'ı gösterir.
_TL = r"(\d{1,3}(?:\.\d{3})*,\d{2})"
MASRAF_RE = re.compile(r"MASRAF\s*:\s*" + _TL)
BSMV_RE = re.compile(r"BSMV\s*:\s*" + _TL)
KOM_TOPLAM_RE = re.compile(r"KOM[İI]SYON\s+TOPLAMI\s*:\s*" + _TL)


# ---------------------------------------------------------------- Kurallar
# 14.12.2026: Başkasına yapılan Ziraat havalesinde komisyon kesiliyor; "Hesabınızdan ... çekilmiştir"
# = Havale Tutarı + Komisyon ve yazıyla tutar bu TOPLAMI gösteriyor. Virmanda komisyon 0 olduğu için
# eski kurallar (havale = hesaptan çekilen = yazıyla) yalnız virmanda doğruydu.
def k1_yazi_rakam(metin: str) -> tuple[str, str]:
    """Yazıyla tutar, rakamla yazılmış tutarla aynı mı? Belgede 'Hesabınızdan ... çekilmiştir'
    satırı varsa (Ziraat) yazıyla tutar o toplamla, yoksa (Garanti) ana TUTAR ile karşılaştırılır."""
    toplam = HESABINIZDAN_RE.search(metin)
    ana = toplam or ANA_TUTAR_RE.search(metin)
    yazi = yaziyla_tutar_kurus(metin)
    if not ana or yazi is None:
        return UYGULANAMAZ, "ana tutar veya yazıyla tutar okunamadı"
    rakam = rakam_kurus(ana.group(1))
    if rakam == yazi:
        return GECTI, ""
    return KALDI, f"rakamla {rakam/100:.2f} ≠ yazıyla {yazi/100:.2f}"


def k2_tutar_ic(metin: str) -> tuple[str, str]:
    """Belgenin kendi içindeki toplama: Ziraat'te hesaptan çekilen = Havale Tutarı + Komisyon
    (komisyon satırı yoksa 0); Garanti'de MASRAF + BSMV = KOMİSYON TOPLAMI."""
    ana = ANA_TUTAR_RE.search(metin)
    ikinci = HESABINIZDAN_RE.search(metin)
    if not ikinci:
        m, b, t = MASRAF_RE.search(metin), BSMV_RE.search(metin), KOM_TOPLAM_RE.search(metin)
        if not (m and b and t):
            return UYGULANAMAZ, "ikinci tutar alanı yok"
        beklenen = rakam_kurus(m.group(1)) + rakam_kurus(b.group(1))
        if beklenen == rakam_kurus(t.group(1)):
            return GECTI, ""
        return KALDI, (f"komisyon toplamı ({rakam_kurus(t.group(1))/100:.2f}) ≠ masraf + BSMV "
                       f"({beklenen/100:.2f})")
    if not ana:
        return UYGULANAMAZ, "ana tutar okunamadı"
    kom = KOMISYON_RE.search(metin)
    komisyon = rakam_kurus(kom.group(1)) if kom else 0
    beklenen = rakam_kurus(ana.group(1)) + komisyon
    if beklenen == rakam_kurus(ikinci.group(1)):
        return GECTI, ""
    return KALDI, (f"hesaptan çekilen ({rakam_kurus(ikinci.group(1))/100:.2f}) ≠ havale tutarı + komisyon "
                   f"({beklenen/100:.2f})")


def k3_iban_mod97(metin: str) -> tuple[str, str]:
    tamlar = [i for i in (m.group().strip() for m in IBAN_RE.finditer(metin)) if "*" not in i]
    if not tamlar:
        return UYGULANAMAZ, "tam IBAN yok (maskeli)"
    gecersiz = [i for i in tamlar if not mod97_gecerli(i)]
    if gecersiz:
        return KALDI, f"{len(gecersiz)} IBAN mod-97'den geçmedi"
    return GECTI, ""


def k4_maske(metin: str, banka: str, profil: dict) -> tuple[str, str]:
    yildizlilar = [desen(m.group().strip()) for m in IBAN_RE.finditer(metin) if "*" in m.group()]
    bilinen = set(profil.get(banka, {}).get("maske_desenleri", []))
    if not yildizlilar or not bilinen:
        return UYGULANAMAZ, "yıldızlı IBAN yok veya banka profili yok"
    yabanci = [d for d in yildizlilar if d not in bilinen]
    if yabanci:
        return KALDI, f"bilinmeyen maske deseni: {yabanci[0]}"
    return GECTI, ""


# ---------------------------------------------------------------- Profil
def profil_olustur(dosyalar: list[Path]) -> dict:
    """GERÇEK dosyalardan her bankanın maske desenlerini öğrenir.
    Önemli: Değerlendirmede bu profil yalnızca EĞİTİM kısmındaki gerçek
    dosyalardan oluşturulmalıdır (test verisini görmemeli)."""
    profil = defaultdict(lambda: {"maske_desenleri": set()})
    for p in dosyalar:
        metin = metin_oku(p)
        for m in IBAN_RE.finditer(metin):
            if "*" in m.group():
                profil[banka_adi(p)]["maske_desenleri"].add(desen(m.group().strip()))
    return {b: {"maske_desenleri": sorted(v["maske_desenleri"])} for b, v in profil.items()}


def dosyayi_degerlendir(p: Path, profil: dict) -> dict:
    metin = metin_oku(p)
    b = banka_adi(p)
    sonuc = {"dosya_adi": p.name, "banka": b}
    for ad, (durum, aciklama) in {
        "K1_yazi_rakam": k1_yazi_rakam(metin),
        "K2_tutar_ic": k2_tutar_ic(metin),
        "K3_iban_mod97": k3_iban_mod97(metin),
        "K4_maske": k4_maske(metin, b, profil),
    }.items():
        sonuc[ad] = durum
        sonuc[ad + "_not"] = aciklama
    return sonuc


if __name__ == "__main__":
    pdfler = sorted(p for p in ORIJINAL.iterdir() if p.suffix.lower() == ".pdf")
    from kurulum import yalniz_egitim
    pdfler = yalniz_egitim(pdfler)
    profil = profil_olustur(pdfler)            # şimdilik tüm orijinallerden
    PROFIL.write_text(json.dumps(profil, ensure_ascii=False, indent=2), encoding="utf-8")

    sonuclar = [dosyayi_degerlendir(p, profil) for p in pdfler]
    with open(SONUC_CSV, "w", newline="", encoding="utf-8-sig") as f:
        yazici = csv.DictWriter(f, fieldnames=list(sonuclar[0].keys()), delimiter=AYRAC)
        yazici.writeheader()
        yazici.writerows(sonuclar)
    print(f"{len(sonuclar)} dosya değerlendirildi -> {SONUC_CSV}")
    print(f"Banka profili -> {PROFIL}\n")

    kurallar = ["K1_yazi_rakam", "K2_tutar_ic", "K3_iban_mod97", "K4_maske"]
    gruplar = defaultdict(list)
    for s in sonuclar:
        gruplar[s["banka"]].append(s)
    for b, liste in sorted(gruplar.items()):
        print(f"=== {b.upper()} ({len(liste)} dosya) ===")
        for k in kurallar:
            sayim = Counter(s[k] for s in liste)
            print(f"  {k:15}: " + " | ".join(f"{d} x{n}" for d, n in sayim.most_common()))
        kalanlar = [(s["dosya_adi"], k, s[k + "_not"]) for s in liste for k in kurallar if s[k] == KALDI]
        for ad, k, n in kalanlar:
            print(f"    KALDI -> {ad}: {k} ({n})")
