"""
tespit.py — YZM365 dekont projesi, 5. adım: birleşik tespit aracı (kural tabanlı)
Ne yapar?
  1) GERÇEK dekontlardan (varsayılan: dekont_projesi/orijinal) her bankanın
     "parmak izi profilini" öğrenir: Producer, Creator, PDF sürümü, fontlar,
     sabit oluşturma tarihi, şablon etiketleri, IBAN maske desenleri.
  2) İncelenecek klasördeki her PDF'e metadata (M) ve metin (K) kurallarını
     uygular; her dosya için şüphe skoru (0-100) ve gerekçe listesi üretir.

Kurallar:
  M1 uretici      : Dosyanın üretim yolu (Producer/Creator) bankanın bilinen yollarından biri mi?
                    Diğer yapı kuralları (M2-M9) ve K7 o yolun kendi profiliyle uygulanır.
                    (sürüm numaraları karşılaştırılmaz: 'Skia/PDF m157' ~ 'Skia/PDF m158')
  M2 artimli      : Dosyada birden fazla revizyon bölümü (artımlı güncelleme yapısı) var mı?
                    (Sonradan ekleme de olabilir, kaydeden programın kendi yapısı da.)
  M3 font         : Profilde olmayan bir font kullanılmış mı?
  M4 olusturma    : Bankanın oluşturma tarihi sabitse (Garanti), aynı mı?
  M5 pdf_surumu   : PDF sürümü profildeki ile aynı mı?
  M6 sayfa        : Sayfa sayısı bankanın gerçek dekontlarındakiyle aynı mı?
  M7 linearize    : Dosya "linearize" mi? Bankanın gerçek dosyalarıyla aynı mı?
  M8 resim        : Gömülü resim sayısı bankanın gerçek dekontlarındaki aralıkta mı?
  M9 boyut        : Dosya boyutu, yolun gerçek dekontlarının aralığının ±%10'u içinde mi?
                    (Gerçeklerde yayılım %3'ün altında; pay tutar/ad uzunluğu farkları için.)
  M10a/M10b yol   : (16.12'de ikiye ayrıldı; a: 4 test birlikte, b: metadata hariç yalnız gövde)
                    Metadata alan kümesi, içerik yapısı, font aileleri ve boyut AYNI ANDA tek bir
                    bilinen üretim yoluna uyuyor mu? (karışık özellikli dosya = şüpheli)
  K1-K4           : kurallar.py'deki metin kuralları
  K5 sablon       : Zorunlu şablon etiketleri eksik mi / bilinmeyen etiket var mı?
                    Şablon işlem türüne göre (standart / fast) ayrı öğrenilir; türün
                    en az 3 gerçek örneği yoksa K5 uygulanamaz.
                    (adres satırındaki "MAH. ... SK. NO:" gibi ifadeler etiket sayılmaz)
  K6 tarih        : Tarih alanları birbiriyle tutarlı mı? (alan anlamları deneyle belirlendi)
  K7 uretim       : PDF oluşturma zamanı, dekonttaki üretim damgasına yakın mı? (Ziraat)
  K8 bicim        : Tarih/kod alanlarının yazım deseni gerçeklerdekiyle aynı mı?
                    (K6-K8 ayrıntısı: tarih_kurallari.py)

Kullanım:
  python tespit.py                -> orijinal/ klasörünü inceler (profil de oradan:
                                     kendi kendini test, yanlış alarm kontrolü)
  python tespit.py calisma        -> dekont_projesi/calisma/ içindekileri inceler,
                                     profil yalnızca orijinal/ gerçeklerinden öğrenilir
  python tespit.py deneme/orijinal -> proje kökünde var olan bir klasör de verilebilir
Değerlendirme modu (varsayılan "dışarıda bırakma"):
  gerçek dosya kendisi HARİÇ, sahte/kopya kendi orijinali (manifest'teki G kimliği) HARİÇ
  öğrenilen profille değerlendirilir. --tum eklenirse eski davranış (herkese tüm gerçeklerin
  profili; iyimser). Örn: python tespit.py --tum
Not: metin_cikar.py, kurallar.py ve analiz_pdf.py ile aynı klasörde olmalı.
"""
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

from analiz_pdf import pdf_incele
from kurallar import (GECTI, KALDI, UYGULANAMAZ, k1_yazi_rakam, k2_tutar_ic,
                      k3_iban_mod97, k4_maske, tr_kucuk)
from metin_cikar import ETIKET_RE, IBAN_RE, banka_adi, desen, metin_oku
from tarih_kurallari import bicimler, k6_tarih, k7_uretim, k8_bicim, uretim_farki

KOK = Path("dekont_projesi")
GERCEK_KLASOR = KOK / "orijinal"
# Ek gerçek dekontlar (ör. iPhone'dan gelen Ziraat dekontları): profile katılır, ama 38'lik setin
# hash kaydına, manifestine ve eğitim/test bölmesine girmez (14.12.2026).
EK_GERCEK_KLASOR = KOK / "orijinal_ek"
_argumanlar = [a for a in sys.argv[1:] if not a.startswith("--")]
TUM_PROFIL = "--tum" in sys.argv      # eski davranış: herkes aynı (tüm gerçeklerden) profille
_arg = Path(_argumanlar[0]) if _argumanlar else Path("orijinal")
# Proje kökünde böyle bir klasör varsa (ör. deneme\orijinal) onu, yoksa dekont_projesi/<ad> kullan
HEDEF_KLASOR = _arg if _argumanlar and _arg.is_dir() else KOK / _arg
PROFIL_JSON = KOK / "cikti" / "tam_profil.json"
SONUC_CSV = KOK / "cikti" / f"tespit_{'_'.join(_arg.parts)}.csv"
AYRAC = ";"

# Her kuralın şüphe skoruna katkısı (toplam 100'ü geçerse 100'de kesilir).
# Bu ağırlıklar ŞİMDİLİK elle verildi; ileride model (LR/RF) ile öğrenilecek.
AGIRLIK = {"M1_uretici": 40, "M2_artimli": 35, "M3_font": 30, "M4_olusturma": 30,
           "M5_pdf_surumu": 20, "M6_sayfa": 20, "M7_linearize": 20, "M8_resim": 30, "M9_boyut": 20, "M10a_yol_meta": 15, "M10b_yol_govde": 15, "K1_yazi_rakam": 40, "K2_tutar_ic": 40,
           "K3_iban_mod97": 35, "K4_maske": 30, "K5_sablon": 25,
           "K6_tarih": 40, "K7_uretim": 35, "K8_bicim": 25}


# Maske kuralı (K4) profil gerektirdiği için burada yok; ayrıca uygulanır.
METIN_KURALLARI = {"K1_yazi_rakam": k1_yazi_rakam, "K2_tutar_ic": k2_tutar_ic,
                   "K3_iban_mod97": k3_iban_mod97}


def font_adi(f: str) -> str:
    """'LZFOAW+Arial-BoldMT' -> 'Arial-BoldMT' (rastgele alt küme önekini atar)."""
    return f.split("+", 1)[-1]


def manifest_bankalari() -> dict:
    """manifest.csv'den kimlik -> banka eşlemesi (ör. G001 -> garanti)."""
    yol = KOK / "cikti" / "manifest.csv"
    if not yol.exists():
        return {}
    with open(yol, encoding="utf-8-sig") as f:
        return {s["dosya_id"]: (s.get("banka") or "").strip().lower()
                for s in csv.DictReader(f, delimiter=AYRAC) if s.get("dosya_id")}


MANIFEST_BANKA = manifest_bankalari()


def manifest_orijinal_adlari() -> dict:
    """manifest.csv'den grup kimliği -> orijinal dosya adı (ör. G001 -> 'garanti (1).pdf')."""
    yol = KOK / "cikti" / "manifest.csv"
    if not yol.exists():
        return {}
    with open(yol, encoding="utf-8-sig") as f:
        return {s["dosya_id"]: s["dosya_adi"] for s in csv.DictReader(f, delimiter=AYRAC)
                if s.get("etiket") == "gercek" and s.get("dosya_id")}


def manifest_bolumleri() -> dict:
    """manifest.csv'den dosya adı -> bölüm ('egitim' / 'test' / '')."""
    yol = KOK / "cikti" / "manifest.csv"
    if not yol.exists():
        return {}
    with open(yol, encoding="utf-8-sig") as f:
        return {s["dosya_adi"]: (s.get("bolum") or "").strip() for s in csv.DictReader(f, delimiter=AYRAC)
                if s.get("dosya_adi")}


def profil_kaynaklari() -> tuple:
    """Profilin öğrenileceği gerçek dekontlar (14.12.2026 sızıntı düzeltmesi):
    YALNIZ eğitim bölümündeki orijinaller + orijinal_ek (geliştirme verisi).
    TEST bölümündeki gerçekler hiçbir modda profile girmez (11.12'deki bölme kararı:
    'eğitim grubu öğrenir, test grubu yalnız en sonda ölçülür'). Bölmesi bilinmeyen bir
    orijinal varsa betik DURUR: hangi tarafa ait olduğu bilinmeyen dosyadan öğrenilmez."""
    bolum = manifest_bolumleri()
    orijinaller = sorted(p for p in GERCEK_KLASOR.iterdir() if p.suffix.lower() == ".pdf")
    bilinmeyen = [p.name for p in orijinaller if bolum.get(p.name) not in ("egitim", "test")]
    if bilinmeyen:
        sys.exit("DURDU: manifest'te bölümü olmayan orijinal var (önce kurulum/bolme): " + ", ".join(bilinmeyen))
    kaynak = [p for p in orijinaller if bolum[p.name] == "egitim"]
    if EK_GERCEK_KLASOR.is_dir():
        kaynak += sorted(p for p in EK_GERCEK_KLASOR.iterdir() if p.suffix.lower() == ".pdf")
    sizan = [p.name for p in kaynak if bolum.get(p.name) == "test"]
    assert not sizan, f"TEST gerçeği profile girdi: {sizan}"   # emniyet: bir daha olmasın
    return kaynak, sum(bolum[p.name] == "test" for p in orijinaller)


_OKUNAN = {}


def oku(p: Path) -> tuple[dict, str]:
    """pdf_incele + metin_oku, sonuç bellekte tutulur (dışarıda bırakmada aynı dosya çok kez gerekir)."""
    if p not in _OKUNAN:
        _OKUNAN[p] = (pdf_incele(p), metin_oku(p))
    return _OKUNAN[p]


def iddia_edilen_banka(metin: str, dosya: Path, profil: dict | None = None) -> str:
    """Belge hangi bankadan geldiğini iddia ediyor? Sırayla:
    1) metinde banka adı geçiyor mu,
    2) dosya adı manifest kimliğiyle (G001...) başlıyorsa manifest'teki banka,
    3) profil verilmişse: alan etiketleri en çok hangi bankanın şablonuna benziyor,
    4) son çare: dosya adının ilk kelimesi ('garanti (3).pdf' -> garanti)."""
    kucuk = metin.lower()
    if "ziraat" in kucuk:
        return "ziraat"
    if "garanti" in kucuk:
        return "garanti"
    kimlik = re.match(r"(G\d{3})", dosya.name)
    if kimlik and MANIFEST_BANKA.get(kimlik.group(1)):
        return MANIFEST_BANKA[kimlik.group(1)]
    if profil:
        var = etiketler(metin)
        benzerlik = {b: len(var & set(pr["bilinen_etiketler"])) for b, pr in profil.items()}
        en_iyi = max(benzerlik, key=benzerlik.get)
        if benzerlik[en_iyi] > 0:
            return en_iyi
    return banka_adi(dosya)


def etiketler(metin: str) -> set[str]:
    return {e.strip() for e in ETIKET_RE.findall(metin)}


# ------------------------------------------------------------------ profil
def profil_ogren(gercekler: list[Path]) -> dict:
    """Yalnızca GERÇEK dosyalardan bankaların parmak izini çıkarır.
    Dosya yapısıyla ilgili bilgiler (üretici, font, boyut, K7 aralığı, beklenen kurallar) her
    ÜRETİM YOLU için ayrı öğrenilir: aynı bankanın gerçek dekontu cihaza göre farklı yoldan
    üretilebiliyor (Ziraat: Android -> WebView/Skia, iPhone -> ExpertPdf; 14.12.2026).
    İçerik bilgileri (etiketler, şablon, maske, yazım deseni) banka düzeyinde kalır."""
    ham, yol_ham = {}, {}
    for p in gercekler:
        meta, metin = oku(p)
        b = iddia_edilen_banka(metin, p)
        h = ham.setdefault(b, {"etiket_listeleri": [], "maske": set(), "bicim": {}})
        y = yol_ham.setdefault((b, yol_anahtari(meta)), {
            "boyut": [], "resim": [], "linearize": set(), "sayfa": set(), "producer": set(),
            "creator": set(), "surum": set(), "font": set(), "olusturma": set(), "uygulanan": [],
            "uretim": [], "anahtar": set(), "form": set()})
        y["sayfa"].add(meta.get("sayfa"))
        y["linearize"].add(meta.get("linearize"))
        y["boyut"].append(meta["boyut_kb"])
        if meta.get("resim_sayisi") is not None:
            y["resim"].append(meta["resim_sayisi"])
        y["producer"].add(meta.get("producer", ""))
        y["creator"].add(meta.get("creator", ""))
        y["surum"].add(meta.get("pdf_surumu", ""))
        y["font"].update(font_adi(f) for f in (meta.get("fontlar") or "").split(", ") if f)
        y["olusturma"].add(meta.get("olusturma", ""))
        y["anahtar"].add(meta.get("meta_anahtarlar", ""))
        y["form"].add(meta.get("icerik_formda", ""))
        h["etiket_listeleri"].append(etiketler(metin))
        h["maske"].update(desen(m.group().strip()) for m in IBAN_RE.finditer(metin) if "*" in m.group())
        uygulanan = {ad for ad, f in METIN_KURALLARI.items() if f(metin)[0] != UYGULANAMAZ}
        if k6_tarih(metin, b)[0] != UYGULANAMAZ:
            uygulanan.add("K6_tarih")
        fark = uretim_farki(metin, meta.get("olusturma", ""))
        if fark is not None:
            y["uretim"].append(fark)
            uygulanan.add("K7_uretim")
        for alan, d in bicimler(metin).items():
            h["bicim"].setdefault(alan, set()).add(d)
        y["uygulanan"].append(uygulanan)

    def yapi(y: dict) -> dict:
        return {
            "dosya_sayisi": len(y["boyut"]),
            "producer": sorted(y["producer"]), "creator": sorted(y["creator"]),
            "pdf_surumu": sorted(y["surum"]), "sayfa": sorted(x for x in y["sayfa"] if x),
            "linearize": sorted(x for x in y["linearize"] if x),
            "resim_aralik": [min(y["resim"]), max(y["resim"])] if y["resim"] else None,
            "boyut_kb_aralik": [min(y["boyut"]), max(y["boyut"])], "fontlar": sorted(y["font"]),
            # Tüm gerçeklerde aynı oluşturma tarihi varsa (şablon tarihi) kaydet
            "sabit_olusturma": next(iter(y["olusturma"])) if len(y["olusturma"]) == 1 else None,
            # K7: PDF oluşturma - üretim damgası farkının gerçeklerdeki aralığı (sn)
            "uretim_farki_sn": [min(y["uretim"]), max(y["uretim"])] if y["uretim"] else None,
            # Bu yolun HER gerçek dekontunda uygulanabilen kurallar: sahtede "uygulanamaz"
            # çıkarsa alan bozulmuş/silinmiş demektir.
            "beklenen_kurallar": sorted(set.intersection(*y["uygulanan"])) if y["uygulanan"] else [],
            # M10: yolun yapı parmak izi
            "meta_anahtarlar": sorted(y["anahtar"]), "icerik_formda": sorted(y["form"]),
            "font_aileleri": sorted({font_ailesi(f) for f in y["font"]}),
        }

    profil = {}
    for b, h in ham.items():
        listeler = h["etiket_listeleri"]
        yollar = {r: yapi(y) for (bb, r), y in yol_ham.items() if bb == b}
        # banka düzeyi: tüm yolların birleşimi (bilinmeyen bir yolda geri dönüş olarak kullanılır)
        tum = {k: [] for k in ("boyut", "resim", "uygulanan", "uretim")}
        tum.update({k: set() for k in ("linearize", "sayfa", "producer", "creator", "surum", "font", "olusturma",
                                       "anahtar", "form")})
        for (bb, _), y in yol_ham.items():
            if bb == b:
                for k in tum:
                    (tum[k].extend if isinstance(tum[k], list) else tum[k].update)(y[k])
        profil[b] = {
            **yapi(tum),
            "yollar": yollar,
            "zorunlu_etiketler": sorted(set.intersection(*listeler)) if listeler else [],
            "bilinen_etiketler": sorted(set.union(*listeler)) if listeler else [],
            # K5: şablon işlem türüne göre ayrı öğrenilir (ör. virman ile FAST'in etiketleri farklı)
            "sablonlar": {
                tur: {"ornek": len(l), "zorunlu": sorted(set.intersection(*l)), "bilinen": sorted(set.union(*l))}
                for tur in sorted({islem_turu(e) for e in listeler})
                for l in [[e for e in listeler if islem_turu(e) == tur]]
            },
            "maske_desenleri": sorted(h["maske"]),
            # K8: tarih/kod alanlarının gerçeklerde görülen yazım desenleri
            "alan_bicimleri": {a: sorted(v) for a, v in sorted(h["bicim"].items())},
        }
    return profil


# ------------------------------------------------------------------ M kuralları
def surumsuz(ad) -> str:
    """'Skia/PDF m157' -> 'Skia/PDF m9'. Sürüm numaraları karşılaştırılmaz:
    Ziraat PDF'i müşterinin telefonundaki tarayıcıda üretilir; tarayıcı sürümü
    kişiye ve güncellemeye göre değişir, bu tek başına sahtelik değildir."""
    return re.sub(r"\d+", "9", ad or "")


BOYUT_PAY = 0.10   # M9/M10: gerçeklerin boyut aralığının iki yanına %10 pay (gerçeklerde yayılım %3'ün altında)


def font_ailesi(f: str) -> str:
    """'ABCDEF+Arial-BoldMT' -> 'arial', 'FrutigerRoman' -> 'frutiger', 'CourierNewPSMT' -> 'couriernew'."""
    ad = re.split(r"[-,]", font_adi(f))[0].lower()
    ad = re.sub(r"(psmt|mt|ps)$", "", ad)
    return re.sub(r"(bold|roman|black|italic|oblique|regular|light|medium)$", "", ad)


def boyut_uyar(bk, aralik) -> bool:
    return bool(aralik) and bk is not None and aralik[0] * (1 - BOYUT_PAY) <= bk <= aralik[1] * (1 + BOYUT_PAY)


def m10_yol_butunlugu(meta: dict, banka_pr: dict, govde: bool = False) -> tuple[str, str]:
    """Gerçek bir dekont TEK bir üretim yolundan çıkar: metadata alan kümesi, içeriğin form içinde
    olup olmadığı, font aileleri ve boyut aynı anda tek bir bilinen yola uymalı. Özellikleri farklı
    yollara dağılmış bir dosya (ör. Android'in metadata'sı + iPhone'un fontu) karışıktır (14.12.2026)."""
    yollar = banka_pr.get("yollar") or {}
    if not yollar:
        return UYGULANAMAZ, "bu bankada yol profili yok"
    aileler = {font_ailesi(f) for f in (meta.get("fontlar") or "").split(", ") if f}
    testler = {
        "metadata alanları": lambda y: meta.get("meta_anahtarlar", "") in y["meta_anahtarlar"],
        "içerik yapısı": lambda y: meta.get("icerik_formda", "") in y["icerik_formda"],
        "fontlar": lambda y: aileler <= set(y["font_aileleri"]),
        "boyut": lambda y: boyut_uyar(meta.get("boyut_kb"), y["boyut_kb_aralik"]),
    }
    # 16.12.2026: M10 ikiye ayrıldı (14.12 gerekçesinin tutarlı uygulaması). M10a = 4 test birlikte
    # (metadata alan kümesi dahil; metadata sözlüğü taklit edilirse kör kabul edilir). M10b = yalnız GÖVDE
    # testleri (içerik yapısı, fontlar, boyut) tek bir yola uyuyor mu; metadata taklidinden etkilenmez.
    if govde:
        testler.pop("metadata alanları")
    if any(all(t(y) for t in testler.values()) for y in yollar.values()):
        return GECTI, ""
    parca = []
    for ad, t in testler.items():
        uyan = [r.split(" / ")[0] for r, y in yollar.items() if t(y)]
        parca.append(f"{ad}: {', '.join(uyan) if uyan else 'hiçbiri'}")
    return KALDI, "özellikler tek bir gerçek üretim yoluna uymuyor (" + "; ".join(parca) + ")"


def yol_anahtari(meta: dict) -> str:
    """Üretim yolu = üretici + oluşturan program, sürüm numaraları atılmış."""
    return f"{surumsuz(meta.get('producer'))} / {surumsuz(meta.get('creator'))}"


def yol_profili(meta: dict, pr: dict) -> dict | None:
    """Dosyanın üretim yolu bu bankada biliniyorsa o yolun alt profili, değilse None."""
    return (pr.get("yollar") or {}).get(yol_anahtari(meta))


def m_kurallari(meta: dict, banka_pr: dict) -> dict:
    s = {}
    yol = yol_profili(meta, banka_pr)
    if yol is not None:
        s["M1_uretici"] = (GECTI, "")
        pr = yol
    else:
        bilinen = "; ".join((banka_pr.get("yollar") or {}).keys())
        s["M1_uretici"] = (KALDI, f"üretici '{meta.get('producer')}' / '{meta.get('creator')}' bankanın bilinen "
                                  f"üretim yollarından hiçbiri değil ({bilinen})")
        pr = banka_pr   # bilinmeyen yol: diğer yapı kuralları bankanın tüm yollarının birleşimine göre

    if meta.get("artimli_guncelleme") == "evet":
        s["M2_artimli"] = (KALDI, f"dosyada birden fazla revizyon bölümü var (%%EOF x{meta.get('eof_sayisi')}); bankanın dosyalarında tek bölüm var")
    else:
        s["M2_artimli"] = (GECTI, "")

    fontlar = {font_adi(f) for f in (meta.get("fontlar") or "").split(", ") if f}
    yabanci = sorted(fontlar - set(pr["fontlar"]))
    s["M3_font"] = (KALDI, "profilde olmayan font: " + ", ".join(yabanci)) if yabanci else (GECTI, "")

    if pr["sabit_olusturma"] is None:
        s["M4_olusturma"] = (UYGULANAMAZ, "bankanın sabit oluşturma tarihi yok")
    elif meta.get("olusturma") == pr["sabit_olusturma"]:
        s["M4_olusturma"] = (GECTI, "")
    else:
        s["M4_olusturma"] = (KALDI, "oluşturma tarihi bankanın şablon tarihinden farklı")

    if meta.get("pdf_surumu") in pr["pdf_surumu"]:
        s["M5_pdf_surumu"] = (GECTI, "")
    else:
        s["M5_pdf_surumu"] = (KALDI, f"PDF sürümü {meta.get('pdf_surumu')} beklenmiyor")
    ba, bk = pr.get("boyut_kb_aralik"), meta.get("boyut_kb")
    if not ba or bk is None:
        s["M9_boyut"] = (UYGULANAMAZ, "boyut bilgisi yok")
    elif boyut_uyar(bk, ba):
        s["M9_boyut"] = (GECTI, "")
    else:
        s["M9_boyut"] = (KALDI, f"{bk} KB; bankanın dekontları {ba[0]}-{ba[1]} KB")
    ra, rs = pr.get("resim_aralik"), meta.get("resim_sayisi")
    if not ra or rs is None:
        s["M8_resim"] = (UYGULANAMAZ, "resim bilgisi yok")
    elif ra[0] <= rs <= ra[1]:
        s["M8_resim"] = (GECTI, "")
    else:
        s["M8_resim"] = (KALDI, f"{rs} gömülü resim; bankanın dekontlarında {ra[0]}-{ra[1]}")
    if not pr.get("linearize"):
        s["M7_linearize"] = (UYGULANAMAZ, "profilde bilgi yok")
    elif meta.get("linearize") in pr["linearize"]:
        s["M7_linearize"] = (GECTI, "")
    else:
        s["M7_linearize"] = (KALDI, f"linearize={meta.get('linearize')}; bankanın dosyaları {pr['linearize']}")
    if not pr.get("sayfa"):
        s["M6_sayfa"] = (UYGULANAMAZ, "profilde sayfa bilgisi yok")
    elif meta.get("sayfa") in pr["sayfa"]:
        s["M6_sayfa"] = (GECTI, "")
    else:
        s["M6_sayfa"] = (KALDI, f"{meta.get('sayfa')} sayfa; bankanın dekontları {pr['sayfa']} sayfa")
    return s


# Adres satırlarında geçen "NO:" gibi ifadeler alan etiketi değildir (maskesiz dekontta
# müşteri adresi açık yazılır; 11.12.2026'da maskesiz gerçek Ziraat dekontunda yanlış alarm verdi).
# "no", "kat", "daire" tek başına yetmez: "Referans No" gibi gerçek bir etiketi gizlemesin.
ADRES_KELIMELERI = {"mah", "mahallesi", "sk", "sok", "sokak", "sokağı", "cad", "cd", "caddesi",
                    "bulvarı", "blv", "apt", "apartmanı", "çıkmazı", "çkm", "sitesi", "köyü", "mevkii"}


def adres_gibi(etiket: str) -> bool:
    kelimeler = {k.strip(".") for k in tr_kucuk(etiket).split()}
    return bool(kelimeler & ADRES_KELIMELERI)


MIN_SABLON_ORNEK = 3   # bir işlem türünün şablonu en az bu kadar gerçek örnekten öğrenilmeli


def islem_turu(etiket_kumesi: set[str]) -> str:
    """Etiketlerden işlem türü: 'FAST REF NO' gibi bir etiket varsa 'fast', yoksa 'standart'.
    (11.12.2026: tek Garanti FAST dekontu dışarıda bırakma testinde K5 yanlış alarmı verdi.)"""
    return "fast" if any("fast" in tr_kucuk(e).split() for e in etiket_kumesi) else "standart"


def k5_sablon(metin: str, pr: dict) -> tuple[str, str]:
    var = etiketler(metin)
    tur = islem_turu(var)
    sablon = pr.get("sablonlar", {}).get(tur)
    if not sablon or sablon["ornek"] < MIN_SABLON_ORNEK:
        n = sablon["ornek"] if sablon else 0
        return UYGULANAMAZ, f"'{tur}' işlem türü için yeterli gerçek örnek yok ({n} < {MIN_SABLON_ORNEK})"
    eksik = sorted(set(sablon["zorunlu"]) - var)
    fazla = sorted(e for e in var - set(sablon["bilinen"]) if not adres_gibi(e))
    if not eksik and not fazla:
        return GECTI, ""
    parca = []
    if eksik:
        parca.append("eksik alan: " + ", ".join(eksik[:3]))
    if fazla:
        parca.append("bilinmeyen alan: " + ", ".join(fazla[:3]))
    return KALDI, " / ".join(parca)


# ------------------------------------------------------------------ değerlendirme
def degerlendir(p: Path, profil: dict) -> dict:
    sonuc = {"dosya_adi": p.name}
    try:
        meta, metin = oku(p)
    except Exception as e:
        sonuc.update(banka="?", skor=100, gerekceler=f"dosya okunamadı ({type(e).__name__})")
        return sonuc
    b = iddia_edilen_banka(metin, p, profil)
    sonuc["banka"] = b
    pr = profil.get(b)
    if pr is None:
        sonuc.update(skor=50, gerekceler="bu banka için profil yok (bilinmeyen banka)")
        return sonuc

    kurallar = m_kurallari(meta, pr)
    kurallar.update({
        "K1_yazi_rakam": k1_yazi_rakam(metin),
        "K2_tutar_ic": k2_tutar_ic(metin),
        "K3_iban_mod97": k3_iban_mod97(metin),
        "K4_maske": k4_maske(metin, b, {b: pr}),
        "K5_sablon": k5_sablon(metin, pr),
        "K6_tarih": k6_tarih(metin, b),
        "M10a_yol_meta": m10_yol_butunlugu(meta, pr),
        "M10b_yol_govde": m10_yol_butunlugu(meta, pr, govde=True),
        "K7_uretim": k7_uretim(metin, meta.get("olusturma", ""), yol_profili(meta, pr) or pr),
        "K8_bicim": k8_bicim(metin, pr),
    })
    for k in (yol_profili(meta, pr) or pr).get("beklenen_kurallar", []):
        if kurallar[k][0] == UYGULANAMAZ:
            kurallar[k] = (KALDI, "bu bankanın tüm gerçek dekontlarında bulunan alan okunamadı/eksik")
    skor = min(100, sum(AGIRLIK[k] for k, (d, _) in kurallar.items() if d == KALDI))
    for k, (d, _) in kurallar.items():
        sonuc[k] = d
    sonuc["skor"] = skor
    sonuc["gerekceler"] = " | ".join(f"{k}: {n}" for k, (d, n) in kurallar.items() if d == KALDI)
    return sonuc


if __name__ == "__main__":
    gercekler, test_disarida = profil_kaynaklari()
    profil = profil_ogren(gercekler)
    PROFIL_JSON.write_text(json.dumps(profil, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Profil {len(gercekler)} gerçek dosyadan öğrenildi (yalnız eğitim + orijinal_ek; "
          f"{test_disarida} test gerçeği profile GİRMEDİ) -> {PROFIL_JSON}")

    # "~$" ile başlayanlar Word'ün açık belge için oluşturduğu geçici kilit dosyalarıdır, PDF değildir
    hedefler = sorted(p for p in HEDEF_KLASOR.rglob("*.pdf") if not p.name.startswith("~$"))
    if not hedefler:
        sys.exit(f"{HEDEF_KLASOR} içinde PDF yok.")

    if TUM_PROFIL:
        print("Mod: --tum (her dosya tüm gerçeklerden öğrenilen profille). İyimser sonuç verir.")
        if HEDEF_KLASOR == GERCEK_KLASOR:
            print("UYARI: Hedef = profil kaynağı; her gerçek kendisini de içeren profille test ediliyor.")
        sonuclar = [degerlendir(p, profil) for p in hedefler]
    else:
        # Dışarıda bırakma: gerçek dosya kendisi HARİÇ, sahte/kopya kendi orijinali HARİÇ
        # öğrenilen profille değerlendirilir (profil test edilen belgeyi "görmemiş" olur).
        print("Mod: dışarıda bırakma (her dosya, kendisi / kendi orijinali hariç öğrenilen profille).")
        orijinal_adi = manifest_orijinal_adlari()
        onbellek = {}
        sonuclar = []
        for p in hedefler:
            if p.parent.resolve() in (GERCEK_KLASOR.resolve(), EK_GERCEK_KLASOR.resolve()):
                haric = p.name
            else:
                g = re.match(r"(G\d{3})_", p.name)
                haric = orijinal_adi.get(g.group(1)) if g else None
            if haric not in onbellek:
                onbellek[haric] = profil_ogren([x for x in gercekler if x.name != haric]) if haric else profil
            sonuclar.append(degerlendir(p, onbellek[haric]))

    alanlar = ["dosya_adi", "banka", "skor"] + list(AGIRLIK) + ["gerekceler"]
    with open(SONUC_CSV, "w", newline="", encoding="utf-8-sig") as f:
        yazici = csv.DictWriter(f, fieldnames=alanlar, delimiter=AYRAC, extrasaction="ignore")
        yazici.writeheader()
        yazici.writerows(sonuclar)

    print(f"\n{len(sonuclar)} dosya incelendi -> {SONUC_CSV}")
    # Test bölümündeki dosyalar ekranda gösterilmez (son ölçüme kadar bakılmaz; --test ile açılır).
    # Sonuçları CSV'de durur; özet için: python degerlendir.py (varsayılan yalnız eğitim)
    yol = KOK / "cikti" / "manifest.csv"
    bolum = {}
    if yol.exists():
        with open(yol, encoding="utf-8-sig") as f:
            bolum = {r["dosya_adi"]: r.get("bolum", "") for r in csv.DictReader(f, delimiter=AYRAC)}
    gorunen = [s for s in sonuclar if "--test" in sys.argv or bolum.get(s["dosya_adi"]) != "test"]
    gizli = len(sonuclar) - len(gorunen)
    dagilim = Counter("0 (temiz)" if s["skor"] == 0 else "1-49" if s["skor"] < 50 else "50-100"
                      for s in gorunen)
    print("Skor dağılımı:", " | ".join(f"{k}: {v}" for k, v in sorted(dagilim.items())))
    for s in gorunen:
        if s["skor"] > 0:
            print(f"  [{s['skor']:3}] {s['dosya_adi']}: {s['gerekceler']}")
    if gizli:
        print(f"  ({gizli} test dosyası gizlendi; skor dağılımına dahil değil)")
