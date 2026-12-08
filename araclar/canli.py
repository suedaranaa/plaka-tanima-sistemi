"""Canlı plaka okuma: geçen aracın plakasını, araç henüz görüntüdeyken söyler.

Çalıştır:  anpr/.venv/Scripts/python.exe araclar/canli.py     Aç: http://localhost:8765
Seçenekler: --sure <sn>    bu kadar saniye sonra kendiliğinden kapanır
            --kare-kaydet  incelemek için saniyede bir kareyi de saklar (kişi görüntüsü içerir)

Nasıl çalışır: ekran kartı ayarlıysa (.env: EKRAN_KARTI) her turda en güncel kare iki modele verilir;
işlemcide tek bir modele verilir (iki model sırayla; son bulan model önceliklidir). Okumalar geçişlere ayrılır; aynı sonuç 3 kez görülünce karar hemen ekrana yazılır.
Varsayılan olarak yalnızca metin kaydı ve geçiş başına bir plaka kırpığı saklanır.
"""
import argparse
import csv
import json
import os
import sys
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

import cv2

kok = Path(__file__).resolve().parent.parent
ayar = {}
for s in (kok / ".env").read_text(encoding="utf-8").splitlines():
    if "=" in s and not s.startswith("#"):
        a, d = s.split("=", 1)
        ayar[a.strip()] = d.strip().strip('"').strip("'")
KART = ayar.get("EKRAN_KARTI", "")
if KART and ayar.get("DML_KLASORU"):
    # DirectML sürümü ayrı bir klasördeyse, onnxruntime oradan yüklenir.
    sys.path.insert(0, str(kok / ayar["DML_KLASORU"]))

import onnxruntime  # noqa: E402
from fast_alpr import ALPR  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from takip import Takipci  # noqa: E402

os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp"
sys.path.insert(0, str(kok / "anpr" / "src"))
from anpr.postprocess.turkish import parse_turkish_plate  # noqa: E402

secenek = argparse.ArgumentParser()
secenek.add_argument("--sure", type=int, default=0)
secenek.add_argument("--kare-kaydet", action="store_true")
secenek, _ = secenek.parse_known_args()

adres = (f"rtsp://{ayar.get('KAMERA_KULLANICI', 'admin')}:{quote(ayar['KAMERA_SIFRE'], safe='')}"
         f"@{ayar['KAMERA_IP']}:554/cam/realmonitor?channel=1&subtype=0")

klasor = kok / "kayitlar" / datetime.now().strftime("%Y-%m-%d") / "canli"
(klasor / "plaka").mkdir(parents=True, exist_ok=True)
if secenek.kare_kaydet:
    (klasor / "kare").mkdir(exist_ok=True)

KART_VAR = bool(KART) and "DmlExecutionProvider" in onnxruntime.get_available_providers()
kart_ayari = {}
if KART_VAR:
    so = onnxruntime.SessionOptions()
    so.enable_mem_pattern = False
    so.execution_mode = onnxruntime.ExecutionMode.ORT_SEQUENTIAL
    saglayici = [("DmlExecutionProvider", {"device_id": int(KART)}), "CPUExecutionProvider"]
    kart_ayari = dict(detector_providers=saglayici, detector_sess_options=so,
                      ocr_providers=saglayici, ocr_sess_options=so)
MODELLER = {m: ALPR(detector_model=f"yolo-v9-{m}-license-plate-end2end", ocr_model="cct-s-v2-global-model",
                    detector_conf_thresh=0.4, **kart_ayari) for m in ("t-640", "s-608")}


def ortusme(a, b):
    k = max(0, min(a.x2, b.x2) - max(a.x1, b.x1)) * max(0, min(a.y2, b.y2) - max(a.y1, b.y1))
    t = (a.x2 - a.x1) * (a.y2 - a.y1) + (b.x2 - b.x1) * (b.y2 - b.y1) - k
    return k / t if t else 0


def iki_model(kare):
    """Her kareye iki model; aynı plakayı ikisi de bulursa güveni yüksek olan kalır."""
    secilen = []
    for r in sorted([r for m in MODELLER.values() for r in m.predict(kare)], key=lambda r: -r.detection.confidence):
        if all(ortusme(r.detection.bounding_box, q.detection.bounding_box) < 0.5 for q in secilen):
            secilen.append(r)
    return secilen

kilit = threading.Lock()
durum = {"kare": None, "sira": 0, "kutular": [], "kutu_zamani": 0.0, "fps_kamera": 0.0, "tur_ms": 0,
         "simdi": "", "gecisler": []}


def kaydet_resim(yol, img):
    cv2.imencode(".jpg", img)[1].tofile(str(yol))


def csv_ekle(ad, basliklar, satir):
    yol = klasor / ad
    yeni = not yol.exists()
    with open(yol, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if yeni:
            w.writerow(basliklar)
        w.writerow(satir)


def okuyucu():
    cap = cv2.VideoCapture(adres, cv2.CAP_FFMPEG)
    n, t0 = 0, time.time()
    while True:
        ok, kare = cap.read()
        if not ok:
            time.sleep(0.5)
            cap.release()
            cap = cv2.VideoCapture(adres, cv2.CAP_FFMPEG)
            continue
        with kilit:
            durum["kare"] = kare
            durum["sira"] += 1
        n += 1
        if time.time() - t0 >= 2:
            durum["fps_kamera"] = round(n / (time.time() - t0), 1)
            n, t0 = 0, time.time()


def gecis_bitti(iz):
    saat = datetime.fromtimestamp(iz.ilk).strftime("%H:%M:%S")
    if iz.karar:
        gecerli = "evet" if parse_turkish_plate(iz.karar) else "hayır"
        gecikme = round(iz.karar_zamani - iz.ilk, 2)
        if iz.en_iyi[1] is not None and iz.en_iyi[1].size:
            kaydet_resim(klasor / "plaka" / f"{saat.replace(':', '')}_{iz.no}.jpg", iz.en_iyi[1])
    else:
        gecerli, gecikme = "", ""
    csv_ekle("gecisler.csv",
             ["saat", "gecis", "karar", "okuma_sayisi", "ayni", "karar_gecikmesi_sn", "gorunme_sn", "tr_bicimi"],
             [saat, iz.no, iz.karar, len(iz.okumalar), iz.ayni_sayisi(iz.karar), gecikme,
              round(iz.son - iz.ilk, 2), gecerli])


def isleyici():
    takipci, son_sira, tur, tercih, bos_tur, son_kare_kaydi = Takipci(), 0, 0, None, 0, 0.0
    while True:
        with kilit:
            sira, kare = durum["sira"], durum["kare"]
        if kare is None or sira == son_sira:
            time.sleep(0.005)
            continue
        son_sira, zaman = sira, time.time()
        tur += 1
        # Ekran kartında her kareye iki model yetişir. İşlemcide tek model: son bulan önceliklidir,
        # her 3 turda bir öteki de denenir, kimse bulmuyorsa sırayla.
        if KART_VAR:
            ad = "ikisi"
        elif tercih is None:
            ad = ("t-640", "s-608")[tur % 2]
        else:
            ad = tercih if tur % 3 else ("s-608" if tercih == "t-640" else "t-640")
        sonuc = iki_model(kare) if ad == "ikisi" else MODELLER[ad].predict(kare)
        ms = round((time.time() - zaman) * 1000)
        tespitler = []
        for r in sonuc:
            b = r.detection.bounding_box
            kutu = (int(b.x1), int(b.y1), int(b.x2), int(b.y2))
            metin = r.ocr.text if r.ocr else ""
            tespitler.append((kutu, metin, float(r.detection.confidence),
                              kare[max(kutu[1], 0):kutu[3], max(kutu[0], 0):kutu[2]].copy()))
        if tespitler:
            tercih, bos_tur = ad, 0
        else:
            bos_tur += 1
            if bos_tur >= 6:
                tercih = None
        for iz in takipci.bitenler(zaman):
            gecis_bitti(iz)
        for iz in takipci.ekle(zaman, tespitler):
            saat = datetime.now().strftime("%H:%M:%S")
            gecikme = iz.karar_zamani - iz.ilk
            gecerli = "" if parse_turkish_plate(iz.karar) else "  (standart TR biçimi değil)"
            print(f"{saat}  KARAR: {iz.karar}  ({gecikme:.1f} sn içinde){gecerli}", flush=True)
            with kilit:
                digerleri = [g for g in durum["gecisler"] if g["no"] != iz.no]
                durum["gecisler"] = ([{"no": iz.no, "yazi": f"{saat}  {iz.karar}  ({gecikme:.1f} sn){gecerli}",
                                       "plaka": iz.karar}] + digerleri)[:10]
        for _, metin, guven, _k in tespitler:
            csv_ekle("okumalar.csv", ["saat", "model", "okunan", "guven"],
                     [datetime.now().strftime("%H:%M:%S.%f")[:11], ad, metin, round(guven, 3)])
        if secenek.kare_kaydet and zaman - son_kare_kaydi >= 1:
            son_kare_kaydi = zaman
            kaydet_resim(klasor / "kare" / f"{datetime.now().strftime('%H%M%S_%f')[:10]}.jpg", kare)
        with kilit:
            durum["tur_ms"] = ms
            if tespitler:
                durum["kutular"] = [(k, m) for k, m, _, _ in tespitler]
                durum["kutu_zamani"] = time.time()
            acik = [iz for iz in takipci.izler if iz.karar]
            durum["simdi"] = acik[-1].karar if acik else ""


SAYFA = """<!doctype html><meta charset=utf-8><title>Canlı plaka okuma</title>
<body style="margin:0;background:#111;color:#eee;font:15px sans-serif;display:flex;gap:16px;padding:12px">
<div><img src="/video" style="width:860px;border:2px solid #444"></div>
<div style="min-width:320px"><div id=k style="font:bold 44px monospace;color:#4ade80;min-height:56px"></div>
<div id=d>...</div><h3>Geçişler</h3><pre id=s></pre></div>
<script>setInterval(async()=>{const j=await (await fetch('/durum')).json();
document.getElementById('k').textContent=j.simdi;
document.getElementById('d').textContent='Kamera: '+j.fps_kamera+' kare/sn · işleme: '+j.tur_ms+' ms';
document.getElementById('s').textContent=j.gecisler.map(g=>g.yazi).join('\\n')},200)</script>"""


class Sunucu(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def baslik(self, tur):
        self.send_response(200)
        self.send_header("Content-Type", tur)
        self.end_headers()

    def do_GET(self):
        if self.path == "/durum":
            with kilit:
                veri = {k: durum[k] for k in ("fps_kamera", "tur_ms", "simdi", "gecisler")}
            self.baslik("application/json")
            self.wfile.write(json.dumps(veri).encode())
        elif self.path == "/video":
            self.baslik("multipart/x-mixed-replace; boundary=kare")
            try:
                while True:
                    with kilit:
                        kare = durum["kare"]
                        kutular = durum["kutular"] if time.time() - durum["kutu_zamani"] < 0.5 else []
                    if kare is None:
                        time.sleep(0.1)
                        continue
                    kucuk = cv2.resize(kare, (960, 540))
                    for (x1, y1, x2, y2), metin in kutular:
                        cv2.rectangle(kucuk, (x1 // 2, y1 // 2), (x2 // 2, y2 // 2), (0, 255, 0), 2)
                        cv2.putText(kucuk, metin, (x1 // 2, max(y1 // 2 - 8, 20)), cv2.FONT_HERSHEY_SIMPLEX,
                                    0.8, (0, 255, 0), 2)
                    jpg = cv2.imencode(".jpg", kucuk, [cv2.IMWRITE_JPEG_QUALITY, 65])[1].tobytes()
                    self.wfile.write(b"--kare\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n")
                    time.sleep(0.1)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
        else:
            self.baslik("text/html; charset=utf-8")
            self.wfile.write(SAYFA.encode())


if __name__ == "__main__":
    if secenek.sure:
        zamanlayici = threading.Timer(secenek.sure, lambda: os._exit(0))
        zamanlayici.daemon = True
        zamanlayici.start()
    threading.Thread(target=okuyucu, daemon=True).start()
    threading.Thread(target=isleyici, daemon=True).start()
    print("İşleme:", f"ekran kartı {KART} (DirectML), her karede iki model" if KART_VAR else "işlemci", flush=True)
    print("Hazır: http://localhost:8765  (durdurmak için Ctrl+C)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8765), Sunucu).serve_forever()
