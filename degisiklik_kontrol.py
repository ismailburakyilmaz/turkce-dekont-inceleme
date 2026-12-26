"""
degisiklik_kontrol.py — YZM365 dekont projesi: sahte setinin KALİTE KONTROLÜ
Ne yapar?
  calisma/ içindeki her sahteyi kendi S0 kopyasıyla alan alan karşılaştırır:
  rakamla tutar, Hesabınızdan tutarı, yazıyla tutar, IBAN'lar, alıcı adı, tarih alanları.
  Her alan için: aynı / DEĞİŞTİ (uzunluk aynı / uzunluk değişti) / okunamadı.
  Dosya adındaki "değişen alan" gerçekten değişmiş mi, başka bir alan da değişmiş mi bakar.
  Değerleri ekrana BASMAZ; yalnızca alan adları ve durum.
  Araç sonucu (skor) göstermez; bu yüzden test sahteleri için de çalıştırılabilir.
Notlar:
  - Word çıktısında metnin bir kısmı okunamadığından bazı alanlar "okunamadı" çıkar.
  - edge-html sahtelerinde alttaki damga e-postanın anıdır (PDF'inkinden farklıdır);
    bu yüzden o alan karşılaştırılmaz.
Kullanım: python degisiklik_kontrol.py [G013 G025 ...]   (kimlik verilmezse hepsi)
"""
import re
import sys
from pathlib import Path

from kurallar import ANA_TUTAR_RE, HESABINIZDAN_RE
from metin_cikar import IBAN_RE, metin_oku
from tarih_kurallari import bicimler, tarih_alanlari

CALISMA = Path("dekont_projesi") / "calisma"
AD_RE = re.compile(r"^(G\d{3})_([a-zçğıöşü]+)_(S\d+)_(.+)$")
# dosya adındaki alan -> bu alan değiştiyse beklenen karşılaştırma alanları
BEKLENEN = {"tutar": {"tutar", "hesabinizdan", "yaziyla"}, "iban": {"iban"},
            "tarih": {"islem", "valor", "duzenlenme", "sira_no", "alt_damga"}, "alici": {"alici"},
            # plan v2 (14.12.2026): maske = IBAN'ın yıldız düzeni. gonderen = SAYIN bloğundaki ad; bu alan
            # otomatik okunmuyor (beklenen boş): yalnız BAŞKA alanın değişmediği kontrol edilir, ad gözle bakılır.
            "maske": {"iban"}, "gonderen": set()}


def ilk(desen, metin, bayrak=0):
    m = re.search(desen, metin, bayrak)
    return " ".join(m.group(1).split()) if m else None


def alanlar(metin: str) -> dict:
    a = {
        "tutar": (m.group(1) if (m := ANA_TUTAR_RE.search(metin)) else None),
        "hesabinizdan": (m.group(1) if (m := HESABINIZDAN_RE.search(metin)) else None),
        "yaziyla": ilk(r"(?:YALNIZ|Yalnız|yalnız)\s*[#(]?\s*([^\n)#]+)", metin),
        "iban": " | ".join(" ".join(x.split()) for x in IBAN_RE.findall(metin)) or None,
        "alici": ilk(r"^\s*ALACAKLI\s*:\s*(.+)$", metin, re.MULTILINE)
                 or ilk(r"Alacaklı Adı Soyadı\s*:\s*(.+)", metin),
    }
    for k, v in tarih_alanlari(metin).items():
        a[k] = v[1].isoformat() if v[1] else v[0].isoformat()
    return a


if __name__ == "__main__":
    secili = set(sys.argv[1:])
    sahteler = sorted(p for p in CALISMA.glob("*.pdf")
                      if not p.name.startswith("~$") and "_S0_" not in p.name
                      and (not secili or p.name[:4] in secili))
    sorunlu = 0
    for p in sahteler:
        m = AD_RE.match(p.stem)
        if not m:
            print(f"{p.name}: ad kurala uymuyor, atlandı")
            continue
        gid, banka, _, kalan = m.groups()
        alan_adi, yontem = (kalan.split("_") + [""])[:2]
        kopya = CALISMA / f"{gid}_{banka}_S0_kopya.pdf"
        if not kopya.exists():
            print(f"{p.name}: S0 kopyası yok ({kopya.name})")
            sorunlu += 1
            continue
        m_once, m_sonra = metin_oku(kopya), metin_oku(p)
        once, sonra = alanlar(m_once), alanlar(m_sonra)
        degisen, uzunluk, okunamayan = [], False, []
        for k in sorted(set(once) | set(sonra)):
            if k == "alt_damga" and "html" in yontem:
                continue
            a, b = once.get(k), sonra.get(k)
            if a is None and b is None:
                continue
            if a is None or b is None:
                okunamayan.append(k)
            elif a != b:
                farkli = len(a) != len(b)
                uzunluk |= farkli
                degisen.append(k + (" (uzunluk değişti)" if farkli else ""))
        beklenen = BEKLENEN.get(alan_adi, set())
        degisen_adlar = {d.split()[0] for d in degisen}
        notlar = []
        if beklenen and not (degisen_adlar & beklenen):
            if beklenen & set(okunamayan):
                notlar.append(f"?? '{alan_adi}' alanı sahtede okunamadı; değişikliği gözle kontrol et")
            else:
                notlar.append(f"!! adında '{alan_adi}' yazıyor ama o alan DEĞİŞMEMİŞ görünüyor")
        if "bicimsiz" in p.stem:   # 14.12.2026: biçimsiz sahtede en az bir tarih alanının YAZIM DESENİ değişmeli
            b0, b1 = bicimler(m_once), bicimler(m_sonra)
            bozuk = [a for a in b1 if a in b0 and b1[a] != b0[a]]
            if bozuk:
                degisen.append(f"(biçim: {', '.join(bozuk)})")
            else:
                notlar.append("!! adında 'bicimsiz' yazıyor ama hiçbir tarih alanının yazım deseni değişmemiş")
        if alan_adi == "gonderen":
            notlar.append("?? gönderen adı otomatik okunmuyor; SAYIN bloğunu gözle kontrol et")
        disarida = degisen_adlar - beklenen
        if disarida:
            notlar.append(f"!! beklenmeyen alan da değişmiş: {', '.join(sorted(disarida))}")
        if notlar:
            sorunlu += 1
        print(f"{p.name}")
        print(f"    değişen: {', '.join(degisen) or '-'}"
              + (f" | okunamayan: {', '.join(okunamayan)}" if okunamayan else ""))
        print(f"    uzunluk_degisti önerisi: {'evet' if uzunluk else 'hayır'}")
        for n in notlar:
            print("    " + n)
    print(f"\n{len(sahteler)} sahte kontrol edildi; dikkat gerektiren: {sorunlu}")
    print("Not: Word çıktılarında 'okunamayan' alanlar normaldir; o dosyaları gözle kontrol et.")
