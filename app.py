"""
app.py: dekont ön eleme aracının arayüzü (Streamlit). Kuralları değiştirmez; tespit.py ve goruntu.py'yi çağırır.
Yalnız bu bilgisayarda çalıştır (proje kökünde):
  python -m streamlit run app.py --server.address localhost --browser.gatherUsageStats false
Yüklenen dosya geçici klasöre yazılır, inceleme bitince silinir; hiçbir yere gönderilmez.
"""
import hashlib
import json
import re
import tempfile
from datetime import datetime
from html import escape
from pathlib import Path

import streamlit as st

import tespit
from tespit import AGIRLIK, KOK

ESIK = 50
# kural -> (kısa ad, neye bakar / neden önemli)
KURAL = {
    "M1_uretici": ("Dosyayı üreten program", "Her program PDF'e kendi adını yazar. Bankanın kullandığı programdan farklıysa dosya başka yerde kaydedilmiştir."),
    "M2_artimli": ("Sonradan eklenmiş bölüm", "Bankanın dosyası tek seferde yazılır. Sonradan eklenen bölüm, dosyanın yeniden kaydedildiğini gösterir."),
    "M3_font": ("Yazı tipleri", "Bankanın dekontunda hiç kullanılmayan bir yazı tipi var mı?"),
    "M4_olusturma": ("Oluşturma tarihi", "Garanti dekontlarında bu tarih hep aynıdır (şablonun tarihi). Farklıysa dosya yeniden üretilmiştir."),
    "M5_pdf_surumu": ("PDF sürümü", "Dosyanın PDF sürümü bankanınkiyle aynı mı?"),
    "M6_sayfa": ("Sayfa sayısı", "Gerçek dekontlar tek sayfa. Word'de açılıp kaydedilenler bazen iki sayfaya taşar."),
    "M7_linearize": ("Yeniden kaydetme izi", "Bazı programlar kaydederken dosyayı internet için yeniden düzenler. Bankanın dosyalarında bu iz yok."),
    "M8_resim": ("Gömülü resim sayısı", "Word, kaydederken sayfaya görünmez küçük resimler ekler."),
    "M9_boyut": ("Dosya boyutu", "Gerçek dekontların boyutu birbirine çok yakındır. Düzenlenen dosya genelde büyür."),
    "M10a_yol_meta": ("Üretim yolu bütünlüğü", "Bütün özellikler aynı anda tek bir gerçek üretim yoluna uyuyor mu?"),
    "M10b_yol_govde": ("Üretim yolu, metadata hariç", "Aynı soru, sahtecinin değiştirebileceği künye bilgisi kullanılmadan."),
    "K1_yazi_rakam": ("Yazıyla ve rakamla tutar", "Rakamla yazılan tutar ile yazıyla yazılan tutar aynı mı?"),
    "K2_tutar_ic": ("Tutarların toplamı", "Tutarlar toplandığında uyuşuyor mu? Örneğin havale ve komisyon, hesaptan çekilen tutarı vermeli."),
    "K3_iban_mod97": ("IBAN sağlaması", "IBAN'ın kontrol rakamları doğru mu? Rastgele değiştirilen bir hane burada yakalanır."),
    "K4_maske": ("IBAN'ın yıldızlı düzeni", "Banka IBAN'ı hep aynı yerlerinden gizler. Yıldızların yeri değişmiş mi?"),
    "K5_sablon": ("Dekont şablonu", "Bankanın her dekontunda bulunan alanlar yerinde mi?"),
    "K6_tarih": ("Tarihlerin tutarlılığı", "İşlem, valör, düzenlenme tarihi ve sıra no birbiriyle uyuşuyor mu?"),
    "K8_bicim": ("Tarih ve kod biçimi", "Tarihler bankanın yazdığı biçimde mi (nokta, eğik çizgi)?"),
    "K7_uretim": ("Üretim zamanı", "Dekontun üzerindeki saat ile dosyanın oluşturulma saati uyuşuyor mu?"),
}
GRUPLAR = [
    ("Dosya yapısı", "Dosya nasıl üretilmiş?", [k for k in KURAL if k.startswith("M")]),
    ("İçerik", "Yazan bilgiler birbiriyle uyuşuyor mu?", [k for k in KURAL if k.startswith("K") and k != "K7_uretim"]),
    ("Zaman", "Dosyanın saati ile dekontun saati uyuşuyor mu?", ["K7_uretim"]),
]
SONUC = {"KALDI": "⚠️ Uyarı", "GECTI": "✅ Geçti"}
YOK = "➖ Uygulanamaz"
RENK = {"supheli": "#b42318", "zayif": "#b54708", "temiz": "#067647", "belirsiz": "#475467"}


@st.cache_resource(show_spinner="Banka profilleri öğreniliyor…")
def profil():
    return tespit.profil_ogren(tespit.profil_kaynaklari()[0])


def kilit_gecerli() -> bool:
    yol = KOK / "cikti" / "model_lr.json"
    if not yol.exists():
        return False
    kayit = json.loads(yol.read_text(encoding="utf-8"))["betikler"]
    return all(hashlib.sha256(Path(b).read_bytes()).hexdigest() == h for b, h in kayit.items())


def maskele(kural: str, metin: str) -> str:
    """İçerik gerekçelerindeki tutar ve tarihleri gizler (rakam -> •)."""
    if not kural.startswith("K"):
        return metin
    return re.sub(r"mod-97|\d", lambda m: m[0] if len(m[0]) > 1 else "•", metin)


# ------------------------------------------------------------------ inceleme (ekrandan bağımsız)
def pdf_incele(yol: Path) -> dict:
    tespit._OKUNAN.pop(yol, None)
    s = tespit.degerlendir(yol, profil())
    tespit._OKUNAN.pop(yol, None)
    if "M1_uretici" not in s:
        return {"tur": "PDF", "banka": "Tanınmadı", "skor": None, "sinif": "belirsiz", "baslik": "Değerlendirilemedi",
                "aciklama": f"{s['gerekceler']}. Araç yalnız Ziraat ve Garanti dekontlarını tanır. Bankadan doğrulayın.",
                "kurallar": {}, "gerekce": {}}
    skor = s["skor"]
    if skor >= ESIK:
        sinif, baslik = "supheli", "Şüpheli"
        ac = ("Dosya, bankanın ürettiği dekontlara uymuyor. Bu, içeriğin kesin değiştirildiği anlamına gelmez. "
              "İşlem yapmadan önce bankadan doğrulayın.")
    elif skor > 0:
        sinif, baslik, ac = "zayif", "Zayıf işaret var", f"Skor eşiğin ({ESIK}) altında. Yine de bankadan doğrulayın."
    else:
        sinif, baslik = "temiz", "Bilinen bir düzenleme izi yok"
        ac = "Bu, dekontun gerçek olduğunu ya da paranın geldiğini kanıtlamaz. Hesap hareketinizi kontrol edin."
    ger = dict(p.split(": ", 1) for p in s["gerekceler"].split(" | ") if ": " in p)
    if "M7_linearize" in ger:
        ger["M7_linearize"] = "dosya web görünümü için yeniden düzenlenmiş (linearize); bankanın dosyalarında bu yok"
    return {"tur": "PDF", "banka": s["banka"].capitalize(), "skor": skor, "sinif": sinif, "baslik": baslik,
            "aciklama": ac, "kurallar": {k: s.get(k) for k in KURAL}, "gerekce": ger}


def goruntu_incele(yol: Path) -> dict:
    import goruntu as g
    metin, _ = g.ocr(g.ac(yol))
    banka = next((b for b in ("ziraat", "garanti") if b in metin.lower()), None)
    r = {"K1_yazi_rakam": g.k1_yazi_rakam(metin), "K2_tutar_ic": g.k2_tutar_ic(metin),
         "K3_iban_mod97": g.k3_iban_mod97(metin)}
    try:
        r["K6_tarih"] = g.k6_tarih(metin, banka) if banka else (g.UYGULANAMAZ, "banka okunamadı")
    except ValueError:
        r["K6_tarih"] = (g.UYGULANAMAZ, "tarih okunamadı")
    if any(d == "KALDI" for d, _ in r.values()):
        sinif, baslik = "supheli", "Yazılarda çelişki var"
        ac = "Yazı okuma hatası da olabilir. İşlem yapmadan önce bankadan doğrulayın."
    elif all(d == g.UYGULANAMAZ for d, _ in r.values()):
        sinif, baslik, ac = "belirsiz", "Görüntü yeterince okunamadı", "Bir sonuç çıkarılamaz. Bankadan doğrulayın."
    else:
        sinif, baslik = "belirsiz", "Okunan alanlarda çelişki yok"
        ac = ("Tutarlı yapılmış bir sahte de böyle görünür. Görüntü yerine PDF isteyin ve hesap hareketinizi "
              "kontrol edin.")
    return {"tur": "Görüntü", "banka": banka.capitalize() if banka else "Okunamadı", "skor": None, "sinif": sinif,
            "baslik": baslik, "aciklama": ac, "kurallar": {k: d for k, (d, _) in r.items()},
            "gerekce": {k: n for k, (_, n) in r.items() if n}}


# ------------------------------------------------------------------ indirilebilir inceleme raporu
def rapor_html(r: dict, gizle: bool) -> str:
    e = escape
    satir = "".join(
        f"<tr class='{'u' if d == 'KALDI' else ''}'><td>{k.split('_')[0]}</td><td>{e(KURAL[k][0])}</td>"
        f"<td>{e(SONUC.get(d, YOK).split(' ', 1)[1])}</td><td>{AGIRLIK[k] if r['skor'] is not None else '-'}</td>"
        f"<td>{e(maskele(k, r['gerekce'].get(k, '')) if gizle else r['gerekce'].get(k, ''))}</td></tr>"
        for k, d in r["kurallar"].items())
    kunye = [("Dosya adı", r["ad"]), ("Dosya türü", r["tur"]), ("Boyut", f"{r['bayt']:,} bayt".replace(",", ".")),
             ("SHA-256", r["sha"]), ("İnceleme zamanı", r["zaman"]), ("Ait göründüğü banka", r["banka"]),
             ("Kural sürümü", "Test ölçümünde kullanılan sürümle aynı" if kilit_gecerli() else "Ölçülen sürümden farklı ya da kilit yok")]
    return f"""<!DOCTYPE html><html lang="tr"><meta charset="utf-8"><title>Dekont inceleme raporu</title>
<style>body{{font:14px/1.5 Arial,sans-serif;max-width:820px;margin:32px auto;padding:0 16px;color:#1d2939}}
h1{{font-size:22px}}h2{{font-size:16px;margin-top:28px}}table{{border-collapse:collapse;width:100%}}
td,th{{border:1px solid #d0d5dd;padding:6px 8px;text-align:left;vertical-align:top}}td:last-child{{overflow-wrap:anywhere}}
th{{background:#f2f4f7}}.u td{{background:#fef3f2}}.s{{border-left:6px solid {RENK[r['sinif']]};padding:8px 16px;background:#f9fafb}}
.s b{{font-size:18px;color:{RENK[r['sinif']]}}}@media print{{body{{margin:0}}}}</style>
<h1>Dekont ön inceleme raporu</h1>
<table>{''.join(f'<tr><th style="width:190px">{e(a)}</th><td>{e(str(b))}</td></tr>' for a, b in kunye)}</table>
<h2>Sonuç</h2><div class="s"><b>{e(r['baslik'])}{f" · Şüphe skoru {r['skor']} / 100" if r['skor'] is not None else ''}</b><br>{e(r['aciklama'])}</div>
<h2>Kurallar</h2><table><tr><th>No</th><th>Kontrol</th><th>Sonuç</th><th>Ağırlık</th><th>Gerekçe</th></tr>{satir}</table>
<h2>Bu rapor nasıl okunmalı</h2><p>Rapor bir ön elemedir, sahtelik hükmü ya da bilirkişi raporu değildir. Uyarı veren kuralların
ağırlıkları toplanır, toplam en fazla 100 sayılır; {ESIK} ve üstü şüphelidir. Kesin doğrulama yalnız bankanın kayıtlarıyla yapılır.
{'Gerekçelerdeki tutar ve tarihler gizlenmiştir (rakamlar • olarak gösterilir).' if gizle else ''}</p>
<p>Türkçe Dekont İnceleme · İsmail Burak Yılmaz</p></html>"""


# ------------------------------------------------------------------ ekran
def kart(r):
    renk = RENK[r["sinif"]]
    skor = "" if r["skor"] is None else f"""
<div style="display:flex;align-items:baseline;gap:8px;margin-top:4px"><span style="font-size:3rem;font-weight:700;line-height:1.1">{r['skor']}</span><span>/ 100 şüphe skoru</span></div>
<div style="position:relative;height:12px;border-radius:6px;background:rgba(128,128,128,.25);margin:10px 0 4px"><div style="width:{r['skor']}%;height:100%;border-radius:6px;background:{renk}"></div><div style="position:absolute;left:{ESIK}%;top:-4px;width:2px;height:20px;background:currentColor"></div></div>
<div style="text-align:center;font-size:.85rem">eşik {ESIK}</div>"""
    st.html(f"""<div style="border:1px solid rgba(128,128,128,.35);border-left:8px solid {renk};border-radius:8px;padding:16px 20px">
<div style="display:inline-block;background:{renk};color:#fff;font-weight:600;border-radius:6px;padding:2px 12px;font-size:1.05rem">{escape(r['baslik'])}</div>{skor}
<div style="margin-top:10px">{escape(r['aciklama'])}</div></div>""")


def goster(r, gizle):
    kart(r)
    a, b, c = st.columns(3)
    a.metric("Ait göründüğü banka", r["banka"])
    b.metric("Dosya türü", r["tur"])
    c.metric("Uyarı veren kontrol", f"{sum(d == 'KALDI' for d in r['kurallar'].values())} / {len(r['kurallar'])}")
    if r["tur"] == "Görüntü":
        st.info("Ekran görüntüsünde dosyanın üretim izleri kaybolur. Bu yüzden yalnız okunan yazıların birbiriyle "
                "uyuşup uyuşmadığına bakılır ve skor verilmez.")
    st.download_button("İnceleme raporunu indir", rapor_html(r, gizle).encode("utf-8"),
                       file_name=f"inceleme_{r['sha'][:8]}.html", mime="text/html", type="primary",
                       help="Tarayıcıda açılır. PDF yapmak için Ctrl+P ile yazdırıp PDF olarak kaydedin.")
    if r["kurallar"]:
        st.subheader("Kontroller")
    for ad, soru, kurallar in GRUPLAR:
        var = [k for k in kurallar if k in r["kurallar"]]
        if not var:
            continue
        uyari = [k for k in var if r["kurallar"][k] == "KALDI"]
        durum = f"⚠️ {len(uyari)} uyarı" if uyari else "uyarı yok"
        with st.expander(f"**{ad}** · {soru} · {durum}", expanded=bool(uyari)):
            for k in sorted(var, key=lambda k: (r["kurallar"][k] != "KALDI", r["kurallar"][k] != "GECTI", -AGIRLIK[k])):
                d, puan = r["kurallar"][k], ""
                if d == "KALDI" and r["skor"] is not None:
                    puan = f" · +{AGIRLIK[k]} puan"
                st.markdown(f"**{KURAL[k][0]}** · {SONUC.get(d, YOK)}{puan}")
                st.caption(KURAL[k][1])
                if d == "KALDI":
                    n = r["gerekce"].get(k, "")
                    st.code(maskele(k, n) if gizle else n, language=None, wrap_lines=True)
    st.caption(f"SHA-256 (dosyanın parmak izi): {r['sha']}")


st.set_page_config(page_title="Dekont ön eleme", page_icon="🔎")
with st.sidebar:
    st.header("Nasıl çalışır?")
    st.markdown("1. **Dosya yapısı:** Bankanın dekontu hangi programla, nasıl üretiliyorsa dosya ona uyuyor mu?\n"
                "2. **İçerik:** Tutar, yazıyla tutar, IBAN ve tarihler birbiriyle uyuşuyor mu?\n"
                "3. **Zaman:** Dosyanın saati ile dekontun saati aynı mı?")
    st.markdown(f"Uyarı veren her kontrol puan ekler. **{ESIK} ve üstü şüphelidir.**")
    gizle = st.toggle("Tutar ve tarihleri gizle", value=True, help="Gerekçelerdeki rakamlar • olarak gösterilir.")
    st.divider()
    st.markdown("**Araç neyi göremez?**\n- Gerçek bir dekontun başka bir ödeme için yeniden gönderilmesini\n"
                "- Ekran görüntüsünde çelişki bırakmayan değişiklikleri (ör. yalnız alıcı adı)\n"
                "- Ziraat ve Garanti dışındaki bankaları")
    st.divider()
    st.caption("Kural sürümü: " + ("test ölçümünde kullanılan sürümle aynı ✔" if kilit_gecerli()
                                   else "ölçülen sürümden farklı ya da kilit yok"))
    st.caption("Dosya yalnız bu bilgisayarda incelenir ve kaydedilmez.")
    st.caption("Türkçe Dekont İnceleme · İsmail Burak Yılmaz")

st.title("Banka dekontu ön eleme aracı")
st.write("Ziraat ve Garanti dekontlarında düzenleme izi arar, bulduğunu gerekçesiyle gösterir. "
         "Kesin hüküm vermez; son söz bankanın kayıtlarındadır.")
dosya = st.file_uploader("Dekontu yükleyin (PDF ya da ekran görüntüsü)", type=["pdf", "png", "jpg", "jpeg"])
if dosya:
    veri = dosya.getvalue()
    sha = hashlib.sha256(veri).hexdigest()
    anahtar = (sha, dosya.name)
    if st.session_state.get("anahtar") != anahtar:
        with st.spinner("İnceleniyor…"), tempfile.TemporaryDirectory() as t:
            yol = Path(t) / Path(dosya.name).name
            yol.write_bytes(veri)
            r = (pdf_incele if yol.suffix.lower() == ".pdf" else goruntu_incele)(yol)
        r.update(ad=dosya.name, bayt=len(veri), sha=sha, zaman=datetime.now().strftime("%d.%m.%Y %H:%M:%S"))
        st.session_state.update(anahtar=anahtar, sonuc=r)
    goster(st.session_state["sonuc"], gizle)
