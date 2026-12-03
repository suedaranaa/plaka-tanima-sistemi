# Plaka Tanıma Sistemi

IP kamera görüntüsünden Türk araç plakalarını bulup okuyan sistem. Geliştirme aşamasındadır:
kameradan canlı okuma çalışıyor; gerçek araçla saha denemesi henüz yapılmadı.

## Hedeflenen akış

1. IP kameradan (RTSP) görüntü alma
2. Görüntüde plakanın yerini bulma
3. Plakayı kesme ve düzeltme
4. Karakterleri okuma
5. Türk plaka kuralına göre doğrulama
6. Kaydetme ve gösterme

## Temel alınan proje

MIT lisanslı
[mftnakrsu/Automatic_Number_Plate_Recognition_YOLO_OCR](https://github.com/mftnakrsu/Automatic_Number_Plate_Recognition_YOLO_OCR)
projesi temel alınmaktadır. Kodu bu depoya dahil değildir.

## Kurulum (Windows, Python 3.12)

```powershell
git clone https://github.com/mftnakrsu/Automatic_Number_Plate_Recognition_YOLO_OCR.git anpr
```

```powershell
python -m venv anpr\.venv
```

```powershell
anpr\.venv\Scripts\python.exe -m pip install -e .\anpr
```

Bir fotoğraftaki plakayı okumak için:

```powershell
anpr\.venv\Scripts\anpr.exe infer anpr\tests\fixtures\sample_plate.jpg
```

## Kamera ile kullanım

`.env.example` dosyasını `.env` adıyla kopyalayıp kamera bilgilerini yazın.

Canlı izleme (tarayıcıda `http://localhost:8765`):

```powershell
anpr\.venv\Scripts\python.exe araclar\canli.py
```

Geçiş testi (önce 20 saniye bekler, 20 saniye video kaydeder, sonra her geçiş için tek plaka verir):

```powershell
anpr\.venv\Scripts\python.exe araclar\gecis_testi.py 20 20
```

İki dedektör birlikte çalışır: `yolo-v9-s-608` yakın plakalarda, `yolo-v9-t-640` uzak plakalarda
daha başarılı oldu (iç mekânda, kâğıt test plakasıyla yapılan sınırlı ölçüm).

Her iki araç da test için kameradan alınan görüntüleri `kayitlar/` klasörüne yazar. Bu klasör
depoya gönderilmez; görüntülerde kişi ve plaka bulunabileceği için KVKK'ya göre işlem yapın.

## Bilinen sınırlar

- 2.8 mm geniş açılı lensle plaka uzakta çok küçülür.
- Baş aşağı plaka yanlış okunur.
- Doğrulama kuralı yalnızca standart Türk plaka biçimini kabul eder; özel plakalar henüz desteklenmiyor.
- Geçiş testi aracı canlı değil, kayıttan çalışır.
