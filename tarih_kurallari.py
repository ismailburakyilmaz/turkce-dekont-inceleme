"""
tarih_kurallari.py — YZM365 dekont projesi: tarih/zaman kuralları (tespit.py kullanır)

K6 tarih    : Dekonttaki tarih alanları birbiriyle tutarlı mı?
              Hangi alanın neyi gösterdiği DENEYLE belirlendi (aşağıdaki ANLAMLAR).
              Not: Bu ilişkiler veriden otomatik öğrenilmiyor. 19 Garanti dekontunda
              DÜZENLENME = İŞLEM eşitliği 19/19 görüldü, ama ertesi gün indirilen gerçek
              dekontta bozuldu (DÜZENLENME = indirme günü). Otomatik öğrenilseydi
              gerçek dekontlara yanlış alarm verirdi.
K7 uretim   : PDF'in oluşturulma zamanı (metadata), dekontun üzerindeki üretim damgasına
              yakın mı? (Ziraat: alttaki "GG/AA/YYYY-SS:DD:ss INTTVRMN ..." damgası.)
              Kabul aralığı gerçek dekontlardan ÖĞRENİLİR, üstüne TOLERANS_SN eklenir.
K8 bicim    : Tarih/kod alanlarının yazım deseni (99/99/9999 mı 99.99.9999 mı, A99999 ...)
              gerçek dekontlarda görülen desenlerden biri mi? Desenler gerçeklerden öğrenilir.
"""
import re
from datetime import date, datetime, timedelta, timezone

from kurallar import GECTI, KALDI, UYGULANAMAZ, tr_kucuk
from metin_cikar import desen

TR = timezone(timedelta(hours=3))   # dekont üzerindeki saatler Türkiye saati
TOLERANS_SN = 60                    # K7: öğrenilen aralığın iki yanına eklenen pay

TARIH = r"(\d{2}[./]\d{2}[./]\d{4})"

# Alan anlamları ve dayanakları (11.12.2026 deneyleri):
#  Garanti: ertesi gün indirilen dekontta İŞLEM ve SIRA NO işlem gününde kaldı,
#           DÜZENLENME indirme gününü gösterdi; SIRA NO'nun saati işlem anı.
#  Ziraat : virmanda İŞLEM = VALÖR; başkasına havalede VALÖR bir sonraki iş günü; alttaki damga
#           dekontun üretildiği an (PDF oluşturma ile 1-2 sn fark, 19/19).
# Sınırlılık: yalnızca kendi hesaplar arası virman/havale dekontlarıyla doğrulandı.
ANLAMLAR = {
    "garanti": [
        ("sira_no", "==", "islem", "SIRA NO işlemin anını gösterir"),
        ("duzenlenme", ">=", "islem", "dekont işlemden önce düzenlenemez"),
    ],
    "ziraat": [
        # 14.12.2026: başkasına havalede valör bir sonraki iş günü (Pazar işlem -> Pazartesi valör);
        # "eşit" kuralı yalnız virmandan öğrenilmişti, iPhone dış testinde gerçek dekontları kaldırdı
        ("valor", ">=", "islem", "valör işlem gününden önce olamaz"),
        ("alt_damga", ">=", "islem", "dekont işlemden önce üretilemez"),
    ],
}
ADLAR = {"islem": "İŞLEM TARİHİ", "valor": "VALÖR", "duzenlenme": "DÜZENLENME TARİHİ",
         "sira_no": "SIRA NO", "alt_damga": "alttaki üretim damgası"}


def _gun(s: str) -> date:
    g, a, y = re.split(r"[./]", s)
    return date(int(y), int(a), int(g))


def tarih_alanlari(metin: str) -> dict:
    """Metindeki tarih alanları -> {alan: (gün, tam_zaman_ya_da_None)}."""
    t = tr_kucuk(metin)
    al = {}
    m = re.search(r"işlem\s+tarihi\s*:\s*" + TARIH + r"(?:\s*-\s*(\d{2}):(\d{2}):(\d{2}))?", t)
    if m:
        gun = _gun(m.group(1))
        zaman = (datetime(gun.year, gun.month, gun.day, *map(int, m.group(2, 3, 4)), tzinfo=TR)
                 if m.group(2) else None)
        al["islem"] = (gun, zaman)
    m = re.search(r"valör(?:\s+tarihi)?\s*:\s*" + TARIH, t)
    if m:
        al["valor"] = (_gun(m.group(1)), None)
    m = re.search(r"düzenlenme\s+tarihi\s*:\s*" + TARIH, t)
    if m:
        al["duzenlenme"] = (_gun(m.group(1)), None)
    m = re.search(r"sıra\s*no\s*:\s*(\d{4})-(\d{2})-(\d{2})-(\d{2})\.(\d{2})\.(\d{2})", t)
    if m:
        y, a, g, sa, dk, sn = map(int, m.groups())
        al["sira_no"] = (date(y, a, g), datetime(y, a, g, sa, dk, sn, tzinfo=TR))
    # Ziraat alt damga: saatten sonra harfle başlayan bir kod gelir (işlem satırında "-" gelir)
    damgalar = re.findall(r"(\d{2}/\d{2}/\d{4})-(\d{2}):(\d{2}):(\d{2})\s+[a-zçğıöşü]{3,}", t)
    if damgalar:
        g, sa, dk, sn = damgalar[-1]
        gun = _gun(g)
        al["alt_damga"] = (gun, datetime(gun.year, gun.month, gun.day, int(sa), int(dk), int(sn), tzinfo=TR))
    return al


def _uyar(x, op, y) -> bool:
    # İkisinde de saat varsa saatle, yoksa günle karşılaştır
    a, b = (x[1], y[1]) if x[1] and y[1] else (x[0], y[0])
    return a == b if op == "==" else a >= b


def _yaz(v) -> str:
    return v[1].strftime("%d.%m.%Y %H:%M:%S") if v[1] else v[0].strftime("%d.%m.%Y")


def k6_tarih(metin: str, banka: str) -> tuple[str, str]:
    kurallar = ANLAMLAR.get(banka)
    if not kurallar:
        return UYGULANAMAZ, "bu banka için tarih anlamları tanımlı değil"
    al = tarih_alanlari(metin)
    denenen, hatalar = 0, []
    for a, op, b, gerekce in kurallar:
        if a in al and b in al:
            denenen += 1
            if not _uyar(al[a], op, al[b]):
                iliski = "farklı" if op == "==" else "önce"
                hatalar.append(f"{ADLAR[a]} ({_yaz(al[a])}) {ADLAR[b]}'nden ({_yaz(al[b])}) {iliski}; "
                               f"oysa {gerekce}")
    if denenen == 0:
        return UYGULANAMAZ, "tarih alanları bulunamadı"
    return (KALDI, " / ".join(hatalar)) if hatalar else (GECTI, "")


def pdf_olusturma(s: str) -> datetime | None:
    """'D:20261209231130+00'00'' -> saat dilimli datetime."""
    m = re.match(r"D:(\d{14})(Z|[+-]\d{2}'?\d{2}'?)?", s or "")
    if not m:
        return None
    t = datetime.strptime(m.group(1), "%Y%m%d%H%M%S")
    bolge = m.group(2)
    if not bolge or bolge == "Z":
        return t.replace(tzinfo=timezone.utc)
    rak = re.sub(r"\D", "", bolge)
    fark = timedelta(hours=int(rak[:2]), minutes=int(rak[2:4]))
    return t.replace(tzinfo=timezone(fark if bolge[0] == "+" else -fark))


def uretim_farki(metin: str, olusturma: str) -> float | None:
    """PDF oluşturma zamanı - dekonttaki üretim damgası (saniye). Bilgi yoksa None."""
    damga = tarih_alanlari(metin).get("alt_damga")
    t3 = pdf_olusturma(olusturma)
    if not damga or not t3:
        return None
    return (t3 - damga[1]).total_seconds()


def k7_uretim(metin: str, olusturma: str, pr: dict) -> tuple[str, str]:
    aralik = pr.get("uretim_farki_sn")
    if not aralik:
        return UYGULANAMAZ, "bu bankada üretim damgası profili yok"
    fark = uretim_farki(metin, olusturma)
    if fark is None:
        return UYGULANAMAZ, "üretim damgası ya da PDF oluşturma zamanı okunamadı"
    if aralik[0] - TOLERANS_SN <= fark <= aralik[1] + TOLERANS_SN:
        return GECTI, ""
    return KALDI, (f"PDF oluşturma zamanı dekonttaki üretim damgasından {fark:.0f} sn farklı; "
                   f"gerçek dekontlarda {aralik[0]:.0f}–{aralik[1]:.0f} sn")


BICIM_RE = {
    "islem": r"işlem\s+tarihi\s*:\s*(\d[\d/.\-:]*(?:\s*-\s*[a-z]\d+)?)",
    "valor": r"valör(?:\s+tarihi)?\s*:\s*(\d[\d/.\-:]*)",
    "duzenlenme": r"düzenlenme\s+tarihi\s*:\s*(\d[\d/.\-:]*)",
    "sira_no": r"sıra\s*no\s*:\s*(\d[\d/.\-:]*)",
}


def bicimler(metin: str) -> dict:
    """{alan: değerin deseni}  ör. islem -> '99/99/9999-99:99:99 - A99999'"""
    t = tr_kucuk(metin)
    sonuc = {}
    for alan, r in BICIM_RE.items():
        m = re.search(r, t)
        if m:
            sonuc[alan] = desen(" ".join(m.group(1).split()))
    return sonuc


def k8_bicim(metin: str, pr: dict) -> tuple[str, str]:
    bilinen = pr.get("alan_bicimleri") or {}
    var = {a: d for a, d in bicimler(metin).items() if a in bilinen}
    if not var:
        return UYGULANAMAZ, "biçimi bilinen alan bulunamadı"
    yanlis = [f"{ADLAR[a]} '{d}' (beklenen: {', '.join(bilinen[a])})" for a, d in var.items()
              if d not in bilinen[a]]
    return (KALDI, "yazım deseni farklı: " + " / ".join(yanlis)) if yanlis else (GECTI, "")
