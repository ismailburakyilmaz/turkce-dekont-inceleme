"""
analiz_pdf.py — YZM365 dekont projesi, 2. adım: PDF metadata ve yapı analizi
Ne yapar?
  orijinal/ klasöründeki her PDF'i SADECE OKUR (hiçbir dosyayı değiştirmez) ve
  şu bilgileri cikti/pdf_analiz.csv dosyasına yazar:
    - Producer / Creator   : PDF'i hangi yazılım üretti?
    - Oluşturma / Değiştirme tarihi
    - PDF sürümü, sayfa sayısı, şifreli mi?
    - %%EOF ve startxref sayısı : 1'den fazlaysa dosyaya sonradan
                                  ekleme yapılmış (artımlı güncelleme)
    - Fontlar              : belgede kullanılan yazı tipleri
    - Dijital imza var mı? : /Sig alanı ve /ByteRange arar
                             (imzanın GEÇERLİ olup olmadığını bu betik
                              kontrol etmez, sadece varlığına bakar)
  Sonunda dosya adının başındaki bankaya göre (ziraat..., garanti...)
  kısa bir özet yazdırır.
Kurulum:   pip install pypdf
Kullanım:  python analiz_pdf.py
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
CIKTI = KOK / "cikti" / "pdf_analiz.csv"
AYRAC = ";"

SUTUNLAR = ["dosya_adi", "banka", "boyut_kb", "pdf_surumu", "sayfa", "sifreli",
            "producer", "creator", "olusturma", "degistirme",
            "eof_sayisi", "startxref_sayisi", "linearize", "artimli_guncelleme",
            "fontlar", "resim_sayisi", "imza_alani", "byterange", "meta_anahtarlar", "icerik_formda", "hata"]


def banka_adi(dosya: Path) -> str:
    """Dosya adının ilk kelimesi banka kabul edilir: 'ziraat (3).pdf' -> ziraat"""
    return re.split(r"[ _(.\-]", dosya.name.lower())[0]


def ham_yapi(veri: bytes) -> dict:
    """PDF'in ham baytlarında yapı işaretlerini sayar.
    Not: "Linearize" edilmiş (hızlı web görüntüleme için düzenlenmiş) PDF'lerde,
    hiçbir ekleme yapılmamış olsa bile doğal olarak 2 adet %%EOF bulunur.
    Bu yüzden linearize dosyada artımlı güncelleme eşiği 2'dir."""
    eof = veri.count(b"%%EOF")
    sxref = len(re.findall(rb"startxref", veri))
    linearize = b"/Linearized" in veri[:2048]
    esik = 2 if linearize else 1
    return {
        "pdf_surumu": veri[:8].decode("latin-1", "replace").strip(),
        "eof_sayisi": eof,
        "startxref_sayisi": sxref,
        "linearize": "evet" if linearize else "hayir",
        "artimli_guncelleme": "evet" if max(eof, sxref) > esik else "hayir",
        "imza_alani": "evet" if re.search(rb"/Type\s*/Sig\b|/FT\s*/Sig\b", veri) else "hayir",
        "byterange": "evet" if b"/ByteRange" in veri else "hayir",
    }


def fontlari_bul(okuyucu: PdfReader) -> str:
    """Tüm sayfalardaki font adlarını toplar (ör. ABCDEF+Arial-Bold).
    Form XObject'lerin içine de bakar: bazı üreticiler (ör. ExpertPdf) sayfanın tüm içeriğini
    tek bir Form XObject'e koyar, fontlar onun kaynaklarında durur (14.12.2026)."""
    fontlar, gorulen = set(), set()

    def tara(kaynak, derinlik=0):
        if kaynak is None or derinlik > 5:
            return
        kaynak = kaynak.get_object()
        if id(kaynak) in gorulen:
            return
        gorulen.add(id(kaynak))
        font_sozluk = kaynak.get("/Font")
        if font_sozluk is not None:
            for f in font_sozluk.get_object().values():
                ad = f.get_object().get("/BaseFont")
                if ad:
                    fontlar.add(str(ad).lstrip("/"))
        xobj = kaynak.get("/XObject")
        if xobj is not None:
            for x in xobj.get_object().values():
                x = x.get_object()
                if x.get("/Subtype") == "/Form":
                    tara(x.get("/Resources"), derinlik + 1)

    for sayfa in okuyucu.pages:
        tara(sayfa.get("/Resources"))
    return ", ".join(sorted(fontlar))


def icerik_formda(sayfa) -> bool:
    """Sayfanın kendi kaynaklarında font yok ama bir Form XObject var mı? (içerik form içinde)"""
    kaynak = sayfa.get("/Resources")
    if kaynak is None:
        return False
    kaynak = kaynak.get_object()
    if kaynak.get("/Font") is not None:
        return False
    xobj = kaynak.get("/XObject")
    if xobj is None:
        return False
    return any(x.get_object().get("/Subtype") == "/Form" for x in xobj.get_object().values())


def pdf_incele(dosya: Path) -> dict:
    satir = {"dosya_adi": dosya.name, "banka": banka_adi(dosya),
             "boyut_kb": round(dosya.stat().st_size / 1024, 1)}
    veri = dosya.read_bytes()             # sadece okuma
    satir.update(ham_yapi(veri))
    try:
        okuyucu = PdfReader(dosya)
        satir["sifreli"] = "evet" if okuyucu.is_encrypted else "hayir"
        if okuyucu.is_encrypted:
            okuyucu.decrypt("")           # parolasız şifrelemeyi açmayı dener
        meta = okuyucu.metadata or {}
        satir["producer"] = str(meta.get("/Producer", ""))
        satir["creator"] = str(meta.get("/Creator", ""))
        satir["olusturma"] = str(meta.get("/CreationDate", ""))
        satir["degistirme"] = str(meta.get("/ModDate", ""))
        satir["sayfa"] = len(okuyucu.pages)
        satir["fontlar"] = fontlari_bul(okuyucu)
        satir["resim_sayisi"] = sum(len(s.images) for s in okuyucu.pages)
        # Yapı parmak izi (14.12.2026, M10 için): metadata'da hangi alanlar var, sayfa içeriği
        # doğrudan mı çiziliyor yoksa tek bir Form XObject'in içine mi konmuş (ör. ExpertPdf).
        satir["meta_anahtarlar"] = ",".join(sorted(str(k) for k in meta.keys()))
        satir["icerik_formda"] = "evet" if all(icerik_formda(sy) for sy in okuyucu.pages) else "hayir"
    except Exception as e:               # bozuk/alışılmadık dosyada çökmesin
        satir["hata"] = f"{type(e).__name__}: {e}"
    return satir


def ozet_yazdir(satirlar: list[dict]) -> None:
    gruplar = defaultdict(list)
    for s in satirlar:
        gruplar[s["banka"]].append(s)
    for banka, liste in sorted(gruplar.items()):
        print(f"\n=== {banka.upper()} ({len(liste)} PDF) ===")
        for alan in ["producer", "creator", "pdf_surumu", "linearize",
                     "artimli_guncelleme", "imza_alani", "sifreli"]:
            sayim = Counter(s.get(alan, "") or "(boş)" for s in liste)
            print(f"  {alan:20}: " + " | ".join(f"{k} x{v}" for k, v in sayim.most_common()))
        font_sayim = Counter(f for s in liste for f in (s.get("fontlar") or "").split(", ") if f)
        print(f"  {'en sık fontlar':20}: " + ", ".join(f for f, _ in font_sayim.most_common(5)))
        hatalar = [s["dosya_adi"] for s in liste if s.get("hata")]
        if hatalar:
            print("  OKUNAMAYAN:", ", ".join(hatalar))


if __name__ == "__main__":
    pdfler = sorted(p for p in ORIJINAL.iterdir() if p.suffix.lower() == ".pdf")
    from kurulum import yalniz_egitim
    pdfler = yalniz_egitim(pdfler)
    if not pdfler:
        sys.exit(f"{ORIJINAL} içinde PDF bulunamadı.")
    satirlar = [pdf_incele(p) for p in pdfler]
    with open(CIKTI, "w", newline="", encoding="utf-8-sig") as f:
        yazici = csv.DictWriter(f, fieldnames=SUTUNLAR, delimiter=AYRAC)
        yazici.writeheader()
        yazici.writerows(satirlar)
    print(f"{len(satirlar)} PDF incelendi -> {CIKTI}")
    ozet_yazdir(satirlar)
