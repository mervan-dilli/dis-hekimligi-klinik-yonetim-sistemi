from app.database import SessionLocal
from app.models import Kullanici
from app.security import hash_password

def seed_users():
    db = SessionLocal()
    try:
        ornek_kullanicilar = [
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
        db.commit()
        print("İnci Diş Kliniği personel hesapları güncellendi.")
    finally:
        db.close()

if __name__ == "__main__":
    seed_users()