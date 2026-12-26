# Türkçe Dekont İnceleme

Bir satıcıya "ödemeyi yaptım" diye gönderilen dekont, bankadan çıktığı hâliyle mi? Bu araç Ziraat ve Garanti'nin PDF
dekontlarını inceler, şüphe skoru (0-100) üretir ve nedenini açıklar.

"Bu belge sahtedir" demez. Bir ön eleme aracıdır; son söz bankanın kayıtlarındadır.

Geliştiren: İsmail Burak Yılmaz, Samsun Üniversitesi Yazılım Mühendisliği

## Nasıl çalışır?

Araç önce gerçek dekontlardan bankanın dosya profilini öğrenir, sonra 19 kontrol uygular:

- **Dosya yapısı (11 kontrol):** Üretici program, font, PDF sürümü, boyut ve yeniden kaydetme izleri bankanınkilere uyuyor mu?
- **İçerik (7 kontrol):** Rakamla ve yazıyla tutar, IBAN sağlaması ve tarihler birbiriyle uyuşuyor mu?
- **Zaman (1 kontrol):** Dosyanın üretim saati dekonttaki saatle uyuşuyor mu?

Skor 50 ve üstündeyse belge şüpheli sayılır. Ekran görüntüsünde dosya izi kalmadığı için yalnız okunan metnin
tutarlılığına bakılır ve skor verilmez.

## Sonuçlar

Kurallar kilitlendikten sonra test kümesi bir kez ölçüldü (12 gerçek, 49 sahte PDF).

| Ölçüt | Sonuç |
| --- | --- |
| Yanlış alarm | 0/12 |
| Yakalanan sahte | 49/49 |
| Yalnız içerik kontrolleriyle yakalanan | 24/49 |
| Metadata kusursuz taklit edilseydi yakalanacak (hesaplama) | 39/49 |

Ekran görüntüleri ayrıca, 10 dekont üzerinde ölçüldü:

| Ölçüt | Özgün görüntü | WhatsApp'tan fotoğraf olarak geçince |
| --- | --- | --- |
| Yanlış alarm | 0/10 | 2/10 |
| Yakalanan sahte | 6/10 | 4/10 |

Örneklem küçüktür ve bütün sahteleri tek kişi üretmiştir. Sonuçlar başka telefonlara, bankalara ve sahtecilere genellenemez.

## Veri neden yok?

Dekontlar, sahteler ve sonuç dosyaları kişisel veri içerdiği için bu depoda **bulunmaz**. Banka profili gerçek
dekontlardan öğrenildiğinden, araç kendi dekontlarınızı eklemeden çalışmaz. Metadata temizleme deneyinin iş planı da
depoya konmamıştır.

## Kurulum (Windows, Python 3.14)

```
python -m pip install -r requirements.txt
```

Ekran görüntüleri için ayrıca Tesseract, Türkçe dil verisiyle kurulmalıdır.

1. `python kurulum.py` klasörleri oluşturur.
2. Kendi dekontlarınızı `dekont_projesi/orijinal/` klasörüne koyup `python kurulum.py` komutunu yeniden çalıştırın.
3. `python bolme.py` eğitim ve test bölmesini yapar. İçindeki sayılar bu projeye göredir (bankada 19 dekont), kendi verinize göre değiştirin.

## Kullanım

| Komut | İş |
| --- | --- |
| `python -m streamlit run app.py --server.address localhost` | Arayüz |
| `python tespit.py calisma` | Klasördeki PDF'leri toplu inceler |
| `python degerlendir.py` | Sonuç tabloları |
| `python ogren.py` | Lojistik regresyon ve kuralları kilitleme |
| `python goruntu.py` | Ekran görüntüsü ölçümü |

Arayüz yalnız kendi bilgisayarınızda çalışır, yüklenen dosya hiçbir yere gönderilmez.

## Dosyalar

- `tespit.py`, `analiz_pdf.py`, `metin_cikar.py`, `kurallar.py`, `tarih_kurallari.py`: inceleme çekirdeği
- `kurulum.py`, `bolme.py`, `sahte_kaydet.py`, `degisiklik_kontrol.py`, `satir_fark.py`: veri kaydı ve kalite kontrolü
- `ogren.py`, `degerlendir.py`: ağırlık öğrenme ve ölçüm
- `goruntu.py`, `goruntu_adlandir.py`, `whatsapp.py`: ekran görüntüsü deneyleri
- `app.py`, `karsilastir.py`: arayüz ve karşılaştırma görselleri

## Yapay zekâ kullanımı

Kodların yazımında yapay zekâ asistanından (Claude) yararlanıldı. Verinin toplanması, sahtelerin üretilmesi, kalite
kontrolü ve deneylerin çalıştırılması bana aittir.
