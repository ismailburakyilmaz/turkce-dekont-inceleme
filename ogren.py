"""
ogren.py: YZM365. Kural ağırlıklarını lojistik regresyonla (LR) öğrenir, kuralları dondurur,
test tarafını BİR KEZ ölçer.

  python ogren.py          -> yalnız EĞİTİM: LR + gruplu çapraz doğrulama + dondurma (model_lr.json)
  python ogren.py --test   -> SON ÖLÇÜM: test grupları, bir kez (test_olcumu.txt varsa çalışmaz)

Test görülmeden verilen kararlar (26.12.2026):
  * Girdi: 19 kuralın sonucu. KALDI = 1; GEÇTİ ve UYGULANAMAZ = 0.
  * Eğitim: eğitim gerçekleri + orijinal_ek (iPhone, gerçek) + eğitim sahteleri.
    S0 kopyaları (aynı gerçeğin tekrarı) ve metadata'sı temizlenmiş kontroller LR'ye GİRMEZ.
  * L2 düzenlileştirme, C = 1.0 (ayarlanmaz); class_weight = balanced; eşik p >= 0.5.
  * Çapraz doğrulama 5 katlı ve gruplu: bir orijinal ile bütün sahteleri hep aynı katta.
  * LR-A: 19 kuralın hepsi. LR-B: metadata sözlüğüne dayanan 4 kural (M1, M4, K7, M10a) olmadan.
  * Elle verilen ağırlıklar (eşik 50) asıl araçtır; LR karşılaştırma için yanında raporlanır.
"""
import csv
import hashlib
import json
import math
import random
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold

from tespit import AGIRLIK, AYRAC, KOK

CIKTI = KOK / "cikti"
MODEL = CIKTI / "model_lr.json"
RAPOR = CIKTI / "test_olcumu.txt"
KURALLAR = list(AGIRLIK)
KOR = ["M1_uretici", "M4_olusturma", "K7_uretim", "M10a_yol_meta"]   # degerlendir.py bölüm 5 ile aynı
DAYANIKLI = [k for k in KURALLAR if k not in KOR]
ICERIK = [k for k in KURALLAR if k.startswith("K") and k != "K7_uretim"]
ESIK, ESIK_P, C, KAT, TEKRAR, TOHUM = 50, 0.5, 1.0, 5, 2000, 20261226
BETIKLER = ["tespit.py", "analiz_pdf.py", "metin_cikar.py", "kurallar.py", "tarih_kurallari.py"]
satirlar_cikti = []


def yaz(s=""):
    print(s)
    satirlar_cikti.append(str(s))


def oku(yol: Path) -> list[dict]:
    if not yol.exists():
        sys.exit(f"{yol} yok. Önce: python tespit.py ; python tespit.py orijinal_ek ; python tespit.py calisma")
    with open(yol, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f, delimiter=AYRAC))


def ozet(yol: Path) -> str:
    return hashlib.sha256(yol.read_bytes()).hexdigest()


def veri() -> list[dict]:
    """Üç tespit CSV'sini manifest ile birleştirir; eksik, bayat ya da tutarsız veri varsa durur."""
    manifest = {m["dosya_adi"]: m for m in oku(CIKTI / "manifest.csv") if m.get("dosya_adi")}
    hepsi = []
    for klasor in ("orijinal", "calisma", "orijinal_ek"):
        yol = CIKTI / f"tespit_{klasor}.csv"
        satirlar = oku(yol)
        dosyalar = [p for p in (KOK / klasor).rglob("*.pdf") if not p.name.startswith("~$")]
        if {s["dosya_adi"] for s in satirlar} != {p.name for p in dosyalar}:
            sys.exit(f"{yol.name} ile {klasor} klasöründeki dosyalar aynı değil. tespit.py'yi yeniden çalıştır.")
        en_yeni = max([p.stat().st_mtime for p in dosyalar] + [Path(b).stat().st_mtime for b in BETIKLER])
        if yol.stat().st_mtime < en_yeni:
            sys.exit(f"{yol.name} eski: bir PDF ya da betik ondan sonra değişmiş. tespit.py'yi yeniden çalıştır.")
        for s in satirlar:
            if klasor == "orijinal_ek":
                s.update(etiket="gercek", bolum="egitim", grup="EK_" + s["dosya_adi"], yontem="", ek=True)
            else:
                m = manifest.get(s["dosya_adi"])
                if not m or m.get("bolum") not in ("egitim", "test") or not m.get("grup_id"):
                    sys.exit(f"manifest'te kayıt, bolum ya da grup_id eksik: {s['dosya_adi']}")
                etiket = "gercek" if klasor == "orijinal" else m.get("etiket")
                if etiket not in ("gercek", "sahte", "kopya", "temizlenmis"):
                    sys.exit(f"manifest'te etiket eksik ya da bilinmiyor: {s['dosya_adi']} ({etiket!r})")
                s.update(etiket=etiket, bolum=m["bolum"], grup=m["grup_id"], yontem=m.get("yontem", ""), ek=False)
            s["skor"] = int(s["skor"])
            hepsi.append(s)
    eg = {s["grup"] for s in hepsi if s["bolum"] == "egitim"}
    te = {s["grup"] for s in hepsi if s["bolum"] == "test"}
    assert not eg & te, "SIZINTI: aynı grup hem eğitimde hem testte"
    return hepsi


def matris(satirlar, kurallar, kor=()):
    return np.array([[1.0 if s.get(k) == "KALDI" and k not in kor else 0.0 for k in kurallar] for s in satirlar])


def lr():
    return LogisticRegression(C=C, class_weight="balanced", max_iter=5000)


def olasilik(model: dict, satirlar, kor=()):
    z = matris(satirlar, model["kurallar"], kor) @ np.array(model["katsayi"]) + model["sabit"]
    return 1 / (1 + np.exp(-z))


def el_skoru(s, kurallar) -> int:
    return min(100, sum(AGIRLIK[k] for k in kurallar if s.get(k) == "KALDI"))


def ust_alt(k, n, guven=0.95):
    """Clopper-Pearson (kesin binom) aralığı, ikiye bölme ile."""
    a = (1 - guven) / 2
    kuyruk = lambda p, i0, i1: sum(math.comb(n, i) * p**i * (1 - p)**(n - i) for i in range(i0, i1 + 1))
    def coz(f):
        lo, hi = 0.0, 1.0
        for _ in range(60):
            m = (lo + hi) / 2
            lo, hi = (m, hi) if f(m) else (lo, m)
        return lo
    alt = 0.0 if k == 0 else coz(lambda p: kuyruk(p, k, n) < a)
    ust = 1.0 if k == n else coz(lambda p: kuyruk(p, 0, k) > a)
    return alt, ust


def oran(k, n):
    if not n:
        return "0/0"
    alt, ust = ust_alt(k, n)
    return f"{k}/{n} (%{100*k/n:.0f}; %95 GA %{100*alt:.0f}-%{100*ust:.0f})"


def bootstrap(satirlar, dogru):
    """Orijinal dekont (grup) düzeyinde yeniden örnekleme: dogru(s) oranının %95 aralığı."""
    gruplar = {}
    for s in satirlar:
        gruplar.setdefault(s["grup"], []).append(bool(dogru(s)))
    adlar, r, degerler = sorted(gruplar), random.Random(TOHUM), []
    for _ in range(TEKRAR):
        x = [v for g in r.choices(adlar, k=len(adlar)) for v in gruplar[g]]
        degerler.append(sum(x) / len(x))
    degerler.sort()
    return f"%{100*degerler[int(.025*TEKRAR)]:.0f}-%{100*degerler[int(.975*TEKRAR)-1]:.0f} ({len(adlar)} grup)"


def rapor(gercek, sahte, modeller):
    yontemler = [("Elle ağırlık, skor >= 50", lambda s: s["skor"] >= ESIK)]
    for ad, m in modeller.items():
        yontemler.append((f"{ad}, p >= 0.5", lambda s, m=m: olasilik(m, [s])[0] >= ESIK_P))
    for ad, f in yontemler:
        yaz(f"{ad}")
        yaz(f"  yanlış alarm (gerçek): {oran(sum(f(s) for s in gercek), len(gercek))}")
        yaz(f"  yakalanan sahte      : {oran(sum(f(s) for s in sahte), len(sahte))}")
        yaz(f"    grup bootstrap     : {bootstrap(sahte, f)}")
    yaz(f"Gerçekte skor > 0 olan: {sum(s['skor'] > 0 for s in gercek)}/{len(gercek)}")
    yaz(f"İçerik kurallarından en az biri (K7 hariç): {sum(el_skoru(s, ICERIK) > 0 for s in sahte)}/{len(sahte)}")
    yaz("Taklit senaryosu (metadata sözlüğü kusursuz kopyalanmış sayılır: " + ", ".join(KOR) + " kör):")
    yaz(f"  en az bir kural : {sum(el_skoru(s, DAYANIKLI) > 0 for s in sahte)}/{len(sahte)}")
    yaz(f"  elle, skor >= 50: {sum(el_skoru(s, DAYANIKLI) >= ESIK for s in sahte)}/{len(sahte)}")
    for ad, m in modeller.items():
        yaz(f"  {ad}, p >= 0.5: {int((olasilik(m, sahte, KOR) >= ESIK_P).sum())}/{len(sahte)}")


def egit(hepsi):
    eg = [s for s in hepsi if s["bolum"] == "egitim" and s["etiket"] in ("gercek", "sahte")]
    y = np.array([s["etiket"] == "sahte" for s in eg], dtype=int)
    gruplar = np.array([s["grup"] for s in eg])
    yaz(f"Eğitim: {int((1-y).sum())} gerçek ({sum(s['ek'] for s in eg)} iPhone dahil), {int(y.sum())} sahte, "
        f"{len(set(gruplar))} grup. Test dosyaları kullanılmadı.")
    farkli = len({tuple(r) for r in matris([s for s in eg if s["etiket"] == "gercek"], KURALLAR)})
    yaz(f"Gerçeklerin kural vektörü çeşidi: {farkli} (1 ise bütün gerçekler aynı: hiçbir kuralda KALDI yok, "
        "ayırma problemi eğitimde önemsizleşir)")
    modeller = {}
    for ad, kurallar in (("LR-A", KURALLAR), ("LR-B", DAYANIKLI)):
        X, cv = matris(eg, kurallar), np.zeros(len(eg))
        for tr, te in GroupKFold(n_splits=KAT).split(X, y, gruplar):
            assert not set(gruplar[tr]) & set(gruplar[te])
            cv[te] = lr().fit(X[tr], y[tr]).predict_proba(X[te])[:, 1]
        m = lr().fit(X, y)
        modeller[ad] = {"kurallar": kurallar, "katsayi": m.coef_[0].tolist(), "sabit": float(m.intercept_[0])}
        yaz(f"\n=== {ad} ({len(kurallar)} kural) ===")
        yaz(f"Çapraz doğrulama: yanlış alarm {int((cv[y==0] >= ESIK_P).sum())}/{int((y==0).sum())}, "
            f"yakalanan {int((cv[y==1] >= ESIK_P).sum())}/{int(y.sum())}")
        yaz(f"{'kural':<17}{'elle':>6}{'LR katsayı':>12}{'eğitimde KALDI':>16}")
        for k, b in sorted(zip(kurallar, m.coef_[0]), key=lambda t: -t[1]):
            yaz(f"{k:<17}{AGIRLIK[k]:>6}{b:>12.2f}{int(matris(eg, [k]).sum()):>16}")
        yaz(f"{'sabit':<23}{m.intercept_[0]:>12.2f}")
    yaz("\n=== Eğitim özeti (modelin öğrendiği veri; asıl sonuç testtir) ===")
    rapor([s for s in eg if s["etiket"] == "gercek"], [s for s in eg if s["etiket"] == "sahte"], modeller)
    return modeller


if __name__ == "__main__":
    if RAPOR.exists():
        sys.exit(f"Test ölçümü zaten yapılmış: {RAPOR}. Model ve kurallar artık değiştirilmez, ölçüm tekrarlanmaz.")
    hepsi = veri()
    betik_ozet = {b: ozet(Path(b)) for b in BETIKLER + ["ogren.py"]}
    manifest_ozet = ozet(CIKTI / "manifest.csv")
    if "--test" not in sys.argv:
        modeller = egit(hepsi)
        MODEL.write_text(json.dumps({"tarih": datetime.now().isoformat(timespec="seconds"), "agirlik": AGIRLIK,
                                     "modeller": modeller, "betikler": betik_ozet, "manifest": manifest_ozet},
                                    ensure_ascii=False, indent=2), encoding="utf-8")
        (CIKTI / "egitim_lr.txt").write_text("\n".join(satirlar_cikti), encoding="utf-8")
        print(f"\nDONDURULDU -> {MODEL} (kural betiklerinin ve manifest'in SHA-256 özetleriyle)")
    else:
        if not MODEL.exists():
            sys.exit("Önce: python ogren.py")
        d = json.loads(MODEL.read_text(encoding="utf-8"))
        degisen = [b for b, h in betik_ozet.items() if d["betikler"].get(b) != h]
        if d["manifest"] != manifest_ozet:
            degisen.append("manifest.csv")
        if degisen:
            sys.exit(f"Dondurmadan sonra değişmiş: {', '.join(degisen)}. Test açılmadı.")
        te = [s for s in hepsi if s["bolum"] == "test"]
        sec = lambda e: [s for s in te if s["etiket"] == e]
        gercek, sahte = sec("gercek"), sec("sahte")
        yaz(f"SON TEST ÖLÇÜMÜ {datetime.now():%d.%m.%Y %H:%M} | dondurma: {d['tarih']}")
        yaz(f"Test: {len(gercek)} gerçek, {len(sahte)} sahte, {len({s['grup'] for s in te})} grup\n")
        rapor(gercek, sahte, d["modeller"])
        yaz(f"\nDeğiştirilmemiş kopya skorları: {[s['skor'] for s in sec('kopya')]}")
        yaz(f"Metadata'sı temizlenmiş gerçek skorları: {[s['skor'] for s in sec('temizlenmis')]}")
        yaz("\nYönteme göre (skor >= 50 | taklitte skor >= 50):")
        for y in sorted({s["yontem"] for s in sahte}):
            g = [s for s in sahte if s["yontem"] == y]
            yaz(f"  {y:<27}{sum(s['skor'] >= ESIK for s in g)}/{len(g)} | "
                f"{sum(el_skoru(s, DAYANIKLI) >= ESIK for s in g)}/{len(g)}")
        yaz("\nKural tablosu (KALDI): gerçek / sahte")
        for k in KURALLAR:
            yaz(f"  {k:<17}{int(matris(gercek, [k]).sum()):>4} /{int(matris(sahte, [k]).sum()):>4}")
        kacan = [s for s in te if (s["etiket"] == "sahte") != (s["skor"] >= ESIK) and s["etiket"] in ("gercek", "sahte")]
        yaz("\nElle ağırlıkta yanlış sınıflanan dosyalar: " + (", ".join(f"{s['dosya_adi']} [{s['skor']}]" for s in kacan) or "yok"))
        yaz("Not: aralıklar dekont sayısının azlığını gösterir; bootstrap %100-%100 ise hiç hata görülmemiştir, "
            "hatanın imkânsız olduğu anlamına gelmez.")
        RAPOR.write_text("\n".join(satirlar_cikti), encoding="utf-8")
        print(f"\nKaydedildi -> {RAPOR}")
