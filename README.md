# Plaka Tanıma Sistemi

IP kamera görüntüsünden Türk araç plakalarını bulup okuyan sistem. Geliştirme aşamasındadır;
kamera bağlantısı henüz yapılmadı.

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
