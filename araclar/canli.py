"""Canlı izleme: kameradan akan görüntüde bulunan plakaları tarayıcıda gösterir.

Çalıştır:  anpr/.venv/Scripts/python.exe araclar/canli.py     Aç: http://localhost:8765
İki dedektör birlikte çalışır (yakın ve uzak plakalar için).
Dikkat: test amaçlı olarak kameradan kareleri "kayitlar/" klasörüne kaydeder.
Bulunan plaka saniyede en çok bir kez, plaka yokken iki saniyede bir kare saklanır.
"""
import csv, json, os, threading, time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

import cv2
import numpy as np
from fast_alpr import ALPR

os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp"
kok = Path(__file__).resolve().parent.parent
ayar = {}
for s in (kok / ".env").read_text(encoding="utf-8").splitlines():
    if "=" in s and not s.startswith("#"):
        a, d = s.split("=", 1); ayar[a.strip()] = d.strip().strip('"').strip("'")
adres = f"rtsp://{ayar.get('KAMERA_KULLANICI','admin')}:{quote(ayar['KAMERA_SIFRE'], safe='')}@{ayar['KAMERA_IP']}:554/cam/realmonitor?channel=1&subtype=0"

klasor = kok / "kayitlar" / datetime.now().strftime("%Y-%m-%d")
for alt in ("kare", "plaka", "isaretli"):
    (klasor / alt).mkdir(parents=True, exist_ok=True)
csv_yol = klasor / "sonuclar.csv"

alpr = ALPR(detector_model=ayar.get("ANPR_DETECTOR_MODEL", "yolo-v9-s-608-license-plate-end2end"), ocr_model="cct-s-v2-global-model", detector_conf_thresh=0.4)
# İkinci model: uzaktaki (küçük) plakalarda daha iyi. İkisi birlikte çalışır.
alpr_uzak = ALPR(detector_model="yolo-v9-t-640-license-plate-end2end", ocr_model="cct-s-v2-global-model", detector_conf_thresh=0.4)


def ortusme(a, b):
    x1, y1 = max(a.x1, b.x1), max(a.y1, b.y1)
    x2, y2 = min(a.x2, b.x2), min(a.y2, b.y2)
    k = max(0, x2 - x1) * max(0, y2 - y1)
    t = (a.x2 - a.x1) * (a.y2 - a.y1) + (b.x2 - b.x1) * (b.y2 - b.y1) - k
    return k / t if t else 0


def iki_modelle(kare):
    """İki modelin bulduklarını birleştirir; aynı plakayı ikisi de bulduysa güveni yüksek olan kalır."""
    hepsi = sorted(alpr.predict(kare) + alpr_uzak.predict(kare), key=lambda r: -r.detection.confidence)
    secilen = []
    for r in hepsi:
        if all(ortusme(r.detection.bounding_box, q.detection.bounding_box) < 0.5 for q in secilen):
            secilen.append(r)
    return secilen


durum = {"kare": None, "sonuc": [], "fps_kamera": 0.0, "bulma_ms": 0, "son_okunan": [], "baslangic": time.time(), "okunan_toplam": 0}
kilit = threading.Lock()
calisiyor = True


def kaydet(yol, img):
    cv2.imencode(".png", img)[1].tofile(str(yol))


def okuyucu():
    cap = cv2.VideoCapture(adres, cv2.CAP_FFMPEG)
    n, t0 = 0, time.time()
    while calisiyor:
        ok, kare = cap.read()
        if not ok:
            time.sleep(0.5); cap.release(); cap = cv2.VideoCapture(adres, cv2.CAP_FFMPEG); continue
        with kilit:
            durum["kare"] = kare
        n += 1
        if time.time() - t0 >= 2:
            durum["fps_kamera"] = round(n / (time.time() - t0), 1); n, t0 = 0, time.time()


def dedektor():
    son_kayit = 0
    while calisiyor:
        with kilit:
            kare = None if durum["kare"] is None else durum["kare"].copy()
        if kare is None:
            time.sleep(0.1); continue
        t = time.perf_counter()
        sonuc = iki_modelle(kare)
        ms = round((time.perf_counter() - t) * 1000)
        liste = []
        for r in sonuc:
            b = r.detection.bounding_box
            liste.append({"kutu": (int(b.x1), int(b.y1), int(b.x2), int(b.y2)), "metin": r.ocr.text if r.ocr else "", "guven": round(r.detection.confidence, 2)})
        with kilit:
            durum["sonuc"], durum["bulma_ms"] = liste, ms
        # Plaka bulunamayan anlar da kaydedilir (2 saniyede bir), yoksa kaçırmalar görünmez.
        if not liste and time.time() - son_kayit >= 2:
            son_kayit = time.time()
            ad = datetime.now().strftime("%H%M%S_%f")[:10]
            kaydet(klasor / "kare" / f"{ad}.png", kare)
            yeni = not csv_yol.exists()
            with open(csv_yol, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if yeni:
                    w.writerow(["dosya", "kaynak", "saat", "bulundu", "okunan", "bulma_guveni", "ocr_guveni", "x1", "y1", "x2", "y2", "gercek_plaka"])
                w.writerow([ad, "canli", datetime.now().strftime("%H:%M:%S"), 0, "", "", "", "", "", "", "", ""])
        if liste and time.time() - son_kayit >= 1:
            son_kayit = time.time()
            ad = datetime.now().strftime("%H%M%S_%f")[:10]
            isaretli = kare.copy()
            for i, p in enumerate(liste):
                x1, y1, x2, y2 = p["kutu"]
                kaydet(klasor / "plaka" / f"{ad}_{i}.png", kare[max(y1, 0):y2, max(x1, 0):x2])
                cv2.rectangle(isaretli, (x1, y1), (x2, y2), (0, 255, 0), 3)
            kaydet(klasor / "kare" / f"{ad}.png", kare); kaydet(klasor / "isaretli" / f"{ad}.png", isaretli)
            yeni = not csv_yol.exists()
            with open(csv_yol, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if yeni:
                    w.writerow(["dosya", "kaynak", "saat", "bulundu", "okunan", "bulma_guveni", "ocr_guveni", "x1", "y1", "x2", "y2", "gercek_plaka"])
                for p in liste:
                    w.writerow([ad, "canli", datetime.now().strftime("%H:%M:%S"), 1, p["metin"], p["guven"], "", *p["kutu"], ""])
            with kilit:
                durum["okunan_toplam"] += 1
                durum["son_okunan"] = ([f'{datetime.now().strftime("%H:%M:%S")}  {p["metin"]}  (güven {p["guven"]})' for p in liste] + durum["son_okunan"])[:8]


SAYFA = """<!doctype html><meta charset=utf-8><title>Canlı izleme</title>
<body style="margin:0;background:#111;color:#eee;font:15px sans-serif;display:flex;gap:16px;padding:12px">
<div><img src="/video" style="width:960px;border:2px solid #444"></div>
<div style="min-width:320px"><h3>Programın gördüğü</h3><div id=d>...</div><h3>Son okumalar</h3><pre id=s></pre></div>
<script>setInterval(async()=>{const j=await (await fetch('/durum')).json();
document.getElementById('d').innerHTML='Kamera: '+j.fps_kamera+' kare/sn<br>Bulma süresi: '+j.bulma_ms+' ms<br>Şu an: '+(j.sonuc.length?j.sonuc.map(p=>p.metin+' ('+p.guven+')').join(', '):'plaka yok')+'<br>Kaydedilen: '+j.okunan_toplam;
document.getElementById('s').textContent=j.son_okunan.join('\n')},500)</script>"""


class Is(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):
        if self.path == "/durum":
            with kilit:
                veri = {k: v for k, v in durum.items() if k != "kare"}
            g = json.dumps(veri).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(g)
        elif self.path == "/video":
            self.send_response(200); self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=kare"); self.end_headers()
            try:
                while True:
                    with kilit:
                        kare = None if durum["kare"] is None else durum["kare"].copy()
                        sonuc = list(durum["sonuc"])
                    if kare is None:
                        time.sleep(0.1); continue
                    for p in sonuc:
                        x1, y1, x2, y2 = p["kutu"]
                        cv2.rectangle(kare, (x1, y1), (x2, y2), (0, 255, 0), 4)
                        cv2.putText(kare, f'{p["metin"]} {p["guven"]}', (x1, max(y1 - 12, 30)), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (0, 255, 0), 3)
                    kare = cv2.resize(kare, (1280, 720))
                    ok, jpg = cv2.imencode(".jpg", kare, [cv2.IMWRITE_JPEG_QUALITY, 70])
                    self.wfile.write(b"--kare\r\nContent-Type: image/jpeg\r\n\r\n" + jpg.tobytes() + b"\r\n")
                    time.sleep(0.06)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
        else:
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(SAYFA.encode())


threading.Thread(target=okuyucu, daemon=True).start()
threading.Thread(target=dedektor, daemon=True).start()
print("Hazır: http://localhost:8765  (durdurmak için Ctrl+C)", flush=True)
ThreadingHTTPServer(("127.0.0.1", 8765), Is).serve_forever()
