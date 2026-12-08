"""Geçiş takibi: kareler arasında aynı plakayı izler ve okumaları oylayarak anında karar verir.

Kamera ve modelden bağımsızdır; yalnızca (zaman, kutu, metin, güven) alır.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass, field

ARA_SN = 1.2          # bu süreden uzun kaybolan plaka için geçiş bitmiş sayılır
UZAKLIK_KATI = 2.5    # iki okuma arası merkez kayması en çok (kutu genişliği x bu)
ONAY_SAYISI = 3       # oylama sonucu en az bu kadar okumada aynen görülürse karar verilir


def oyla(okumalar):
    """En çok görülen uzunluktaki okumalarda, her karakter yeri için güven ağırlıklı çoğunluk."""
    uzunluk = Counter(len(m) for m, _ in okumalar).most_common(1)[0][0]
    sonuc = ""
    for i in range(uzunluk):
        puan = defaultdict(float)
        for m, g in okumalar:
            if len(m) == uzunluk:
                puan[m[i]] += g
        sonuc += max(puan, key=puan.get)
    return sonuc


@dataclass
class Iz:
    no: int
    ilk: float
    son: float
    kutu: tuple
    okumalar: list = field(default_factory=list)  # (metin, güven)
    karar: str = ""
    karar_zamani: float = 0.0
    en_iyi: tuple = (0.0, None)                    # (güven, kırpık)

    def ayni_sayisi(self, metin):
        return sum(m == metin for m, _ in self.okumalar)


class Takipci:
    def __init__(self):
        self.izler = []
        self.sayac = 0

    def _yakin(self, iz, kutu):
        x1, y1, x2, y2 = iz.kutu
        a1, b1, a2, b2 = kutu
        genislik = max(x2 - x1, a2 - a1)
        dx = (a1 + a2 - x1 - x2) / 2
        dy = (b1 + b2 - y1 - y2) / 2
        uzaklik = (dx * dx + dy * dy) ** 0.5
        return uzaklik if uzaklik <= UZAKLIK_KATI * genislik else None

    def bitenler(self, zaman):
        """Süresi dolan geçişleri çıkarıp döndürür."""
        biten = [iz for iz in self.izler if zaman - iz.son > ARA_SN]
        self.izler = [iz for iz in self.izler if zaman - iz.son <= ARA_SN]
        return biten

    def ekle(self, zaman, tespitler):
        """tespitler: (kutu, metin, güven, kırpık). Kararı yeni verilen ya da değişen geçişleri döndürür."""
        yeni_karar, kullanilan = [], set()
        for kutu, metin, guven, kirpik in tespitler:
            if not metin:
                continue
            adaylar = [(self._yakin(iz, kutu), iz) for iz in self.izler if iz.no not in kullanilan]
            adaylar = [(u, iz) for u, iz in adaylar if u is not None]
            if adaylar:
                iz = min(adaylar, key=lambda a: a[0])[1]
            else:
                self.sayac += 1
                iz = Iz(self.sayac, zaman, zaman, kutu)
                self.izler.append(iz)
            kullanilan.add(iz.no)
            iz.son, iz.kutu = zaman, kutu
            iz.okumalar.append((metin, guven))
            if guven > iz.en_iyi[0]:
                iz.en_iyi = (guven, kirpik)
            sonuc = oyla(iz.okumalar)
            if sonuc != iz.karar and iz.ayni_sayisi(sonuc) >= ONAY_SAYISI:
                iz.karar, iz.karar_zamani = sonuc, zaman
                yeni_karar.append(iz)
        return yeni_karar
