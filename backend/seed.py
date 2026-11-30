from app.database import SessionLocal
from app.models import Kullanici, TedaviKatalogu
from app.security import hash_password


def seed_all():
    db = SessionLocal()
    try:
        ornek_kullanicilar = [
            {
                "KullaniciAdi": "admin",
                "SifreHash": hash_password("admin123"),
                "AdSoyad": "Sistem Yöneticisi",
                "Rol": "ADMIN",
                "UzmanlikAlani": None,
                "Telefon": "05550000000",
            },
            {
                "KullaniciAdi": "dr.ahmet",
                "SifreHash": hash_password("doktor123"),
                "AdSoyad": "Dt. Ahmet Yılmaz",
                "Rol": "DOKTOR",
                "UzmanlikAlani": "İmplantoloji ve Estetik Diş Hekimliği",
                "Telefon": "05551112233",
            },
            {
                "KullaniciAdi": "dr.zeynep",
                "SifreHash": hash_password("doktor123"),
                "AdSoyad": "Uzm. Dt. Zeynep Kaya",
                "Rol": "DOKTOR",
                "UzmanlikAlani": "Ortodonti ve Şeffaf Plak Uzmanı",
                "Telefon": "05554445566",
            },
            {
                "KullaniciAdi": "dr.emre",
                "SifreHash": hash_password("doktor123"),
                "AdSoyad": "Uzm. Dt. Emre Demir",
                "Rol": "DOKTOR",
                "UzmanlikAlani": "Ağız, Diş ve Çene Cerrahisi",
                "Telefon": "05557778899",
            },
            {
                "KullaniciAdi": "sekreter1",
                "SifreHash": hash_password("sekreter123"),
                "AdSoyad": "Ayşe Demir",
                "Rol": "SEKRETER",
                "UzmanlikAlani": None,
                "Telefon": "05552223344",
            },
            {
                "KullaniciAdi": "muhasebe1",
                "SifreHash": hash_password("muhasebe123"),
                "AdSoyad": "Mehmet Kaya",
                "Rol": "MUHASEBE",
                "UzmanlikAlani": None,
                "Telefon": "05553334455",
            },
        ]

        for u in ornek_kullanicilar:
            mevcut = db.query(Kullanici).filter(Kullanici.KullaniciAdi == u["KullaniciAdi"]).first()
            if not mevcut:
                db.add(Kullanici(**u))

        ornek_tedaviler = [
            {"TedaviAdi": "Diş Muayenesi ve Röntgen", "Aciklama": "Dijital röntgen ve detaylı ağız içi muayene.", "VarsayilanUcret": 500, "SureDakika": 20},
            {"TedaviAdi": "Diş Taşı Temizliği", "Aciklama": "Ultrasonik detertraj ve polisaj ile profesyonel temizlik.", "VarsayilanUcret": 1500, "SureDakika": 30},
            {"TedaviAdi": "Kompozit Dolgu", "Aciklama": "Çürük temizliği ve diş renginde estetik dolgu.", "VarsayilanUcret": 2000, "SureDakika": 30},
            {"TedaviAdi": "Kanal Tedavisi", "Aciklama": "Endodontik kök kanal temizliği ve dolgusu.", "VarsayilanUcret": 3500, "SureDakika": 45},
            {"TedaviAdi": "İmplant Tedavisi", "Aciklama": "Eksik dişler için titanyum implant uygulaması.", "VarsayilanUcret": 18000, "SureDakika": 60},
            {"TedaviAdi": "Zirkonyum Kaplama", "Aciklama": "Doğal görünümlü estetik zirkonyum porselen kaplama.", "VarsayilanUcret": 6500, "SureDakika": 45},
            {"TedaviAdi": "Diş Beyazlatma", "Aciklama": "Ofis tipi lazer destekli güvenli diş beyazlatma.", "VarsayilanUcret": 4500, "SureDakika": 45},
            {"TedaviAdi": "Şeffaf Plak Tedavisi", "Aciklama": "Telsiz, çıkarılabilir şeffaf plaklarla diş hizalama.", "VarsayilanUcret": 35000, "SureDakika": 30},
            {"TedaviAdi": "Ortodonti (Diş Teli)", "Aciklama": "Çapraşık dişler için sabit braket ortodonti tedavisi.", "VarsayilanUcret": 28000, "SureDakika": 45},
            {"TedaviAdi": "20'lik Diş Çekimi", "Aciklama": "Gömülü veya yarı gömülü yirmilik diş cerrahi çekimi.", "VarsayilanUcret": 3000, "SureDakika": 40},
            {"TedaviAdi": "Çocuk Diş Hekimliği (Pedodonti)", "Aciklama": "Süt dişi bakımı ve çocuklara özel koruyucu tedaviler.", "VarsayilanUcret": 1200, "SureDakika": 30},
        ]

        for t in ornek_tedaviler:
            mevcut = db.query(TedaviKatalogu).filter(TedaviKatalogu.TedaviAdi == t["TedaviAdi"]).first()
            if not mevcut:
                db.add(TedaviKatalogu(**t))

        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    seed_all()