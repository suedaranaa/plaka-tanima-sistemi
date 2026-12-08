"""Geçiş testi: önce video kaydeder, sonra her kareyi işler, her geçiş için oylamayla tek plaka verir.

Kullanım: anpr/.venv/Scripts/python.exe araclar/gecis_testi.py <bekleme_sn> <kayit_sn>
Çıktı: kayitlar/<tarih>/gecis/<saat>/  (video.mp4, okumalar.csv, her geçişin en iyi plaka kırpığı)
"""
import csv
import os
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import cv2
from fast_alpr import ALPR

os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp"
kok = Path(__file__).resolve().parent.parent
ayar = {}
for s in (kok / ".env").read_text(encoding="utf-8").splitlines():
    if "=" in s and not s.startswith("#"):
        a, d = s.split("=", 1)
        ayar[a.strip()] = d.strip().strip('"').strip("'")
adres = f"rtsp://{ayar.get('KAMERA_KULLANICI','admin')}:{quote(ayar['KAMERA_SIFRE'], safe='')}@{ayar['KAMERA_IP']}:554/cam/realmonitor?channel=1&subtype=0"

bekle, sure = int(sys.argv[1]), int(sys.argv[2])
klasor = kok / "kayitlar" / datetime.now().strftime("%Y-%m-%d") / "gecis" / datetime.now().strftime("%H%M%S")
klasor.mkdir(parents=True, exist_ok=True)
# OpenCV'nin video yazıcısı Türkçe harfli yolu açamayabilir; göreli yol kullanılır.
os.chdir(klasor)

# ---------- 1) Kayıt (model çalışmaz, bu yüzden kare kaçmaz) ----------
time.sleep(bekle)
cap = cv2.VideoCapture(adres, cv2.CAP_FFMPEG)
ok, kare = cap.read()
if not ok:
    sys.exit("Kameradan görüntü alınamadı.")
h, w = kare.shape[:2]
yazici = cv2.VideoWriter("video.mp4", cv2.VideoWriter_fourcc(*"mp4v"), 25, (w, h))
if not yazici.isOpened():
    sys.exit("Video dosyası açılamadı.")
print("KAYIT BAŞLADI", datetime.now().strftime("%H:%M:%S"), flush=True)
zamanlar, t0 = [], time.time()
while ok and time.time() - t0 < sure:
    yazici.write(kare)
    zamanlar.append(time.time() - t0)
    ok, kare = cap.read()
cap.release()
yazici.release()
print(f"KAYIT BİTTİ: {len(zamanlar)} kare, {zamanlar[-1]:.1f} sn", flush=True)

# ---------- 2) Her kareyi işle ----------
modeller = [ALPR(detector_model=f"yolo-v9-{m}-license-plate-end2end", ocr_model="cct-s-v2-global-model",
                 detector_conf_thresh=0.4) for m in ("s-608", "t-640")]


def ortusme(a, b):
    k = max(0, min(a.x2, b.x2) - max(a.x1, b.x1)) * max(0, min(a.y2, b.y2) - max(a.y1, b.y1))
    t = (a.x2 - a.x1) * (a.y2 - a.y1) + (b.x2 - b.x1) * (b.y2 - b.y1) - k
    return k / t if t else 0


video = cv2.VideoCapture("video.mp4")
okumalar = []  # (zaman, metin, güven, kırpık)
for i, zaman in enumerate(zamanlar):
    ok, kare = video.read()
    if not ok:
        break
    secilen = []
    for r in sorted([r for m in modeller for r in m.predict(kare)], key=lambda r: -r.detection.confidence):
        if all(ortusme(r.detection.bounding_box, q.detection.bounding_box) < 0.5 for q in secilen):
            secilen.append(r)
    for r in secilen:
        b = r.detection.bounding_box
        if r.ocr and r.ocr.text:
            okumalar.append((zaman, r.ocr.text, r.detection.confidence,
                             kare[max(int(b.y1), 0):int(b.y2), max(int(b.x1), 0):int(b.x2)].copy()))
    if i % 100 == 0:
        print(f"işlenen kare {i}/{len(zamanlar)}", flush=True)

with open("okumalar.csv", "w", newline="", encoding="utf-8") as f:
    yaz = csv.writer(f)
    yaz.writerow(["saniye", "okunan", "bulma_guveni"])
    for z, m, g, _ in okumalar:
        yaz.writerow([round(z, 2), m, round(g, 3)])

# ---------- 3) Geçişlere ayır ve oyla ----------
gecisler = []
for o in okumalar:
    if gecisler and o[0] - gecisler[-1][-1][0] <= 1.0:  # 1 sn'den kısa ara aynı geçiş sayılır
        gecisler[-1].append(o)
    else:
        gecisler.append([o])


def oyla(liste):
    """En çok görülen uzunluktaki okumalarda, her karakter yeri için güven ağırlıklı çoğunluk."""
    uzunluk = Counter(len(o[1]) for o in liste).most_common(1)[0][0]
    sonuc = ""
    for i in range(uzunluk):
        puan = defaultdict(float)
        for o in liste:
            if len(o[1]) == uzunluk:
                puan[o[1][i]] += o[2]
        sonuc += max(puan, key=puan.get)
    return sonuc


print(f"\nToplam okuma: {len(okumalar)}, geçiş sayısı: {len(gecisler)}")
for n, g in enumerate(gecisler, 1):
    if len(g) < 3:
        print(f"{n}. geçiş ({g[0][0]:.1f} sn): yalnız {len(g)} okuma, sonuç verilmedi: {[o[1] for o in g]}")
        continue
    karar = oyla(g)
    cv2.imwrite(f"gecis_{n}.png", max(g, key=lambda o: o[2])[3])
    print(f"{n}. geçiş ({g[0][0]:.1f}-{g[-1][0]:.1f} sn): KARAR = {karar}  ({len(g)} okuma, "
          f"aynısı {sum(o[1] == karar for o in g)} kez)  en çok görülenler: {Counter(o[1] for o in g).most_common(3)}")
print("Klasör:", klasor)
