from sqlalchemy import (
    Column, Integer, BigInteger, String, Boolean, DateTime, Date, Time,
    Numeric, SmallInteger, ForeignKey, Text
)
from sqlalchemy.sql import func
from app.database import Base

class Kullanici(Base):
    __tablename__ = "Kullanicilar"
    KullaniciId = Column(Integer, primary_key=True, index=True)
    KullaniciAdi = Column(String(50), unique=True, nullable=False)
    SifreHash = Column(String(255), nullable=False)
    AdSoyad = Column(String(100), nullable=False)
    Rol = Column(String(20), nullable=False)  # DOKTOR, SEKRETER, MUHASEBE
    UzmanlikAlani = Column(String(100), nullable=True)
    Telefon = Column(String(20), nullable=True)
    AktifMi = Column(Boolean, default=True, nullable=False)
    OlusturmaTarihi = Column(DateTime, server_default=func.sysdatetime())

class TedaviKatalogu(Base):
    __tablename__ = "TedaviKatalogu"
    TedaviId = Column(Integer, primary_key=True, index=True)
    TedaviAdi = Column(String(150), unique=True, nullable=False)
    Aciklama = Column(String(500), nullable=True)
    VarsayilanUcret = Column(Numeric(10, 2), default=0, nullable=False)
    SureDakika = Column(Integer, default=30, nullable=False)
    AktifMi = Column(Boolean, default=True, nullable=False)

class Hasta(Base):
    __tablename__ = "Hastalar"
    HastaId = Column(Integer, primary_key=True, index=True)
    TCKimlikNo = Column(String(11), unique=True, index=True, nullable=False)
    AdSoyad = Column(String(100), nullable=False)
    Telefon = Column(String(20), nullable=False)
    KVKKOnayi = Column(Boolean, default=True, nullable=False)
    KayitTarihi = Column(DateTime, server_default=func.sysdatetime())

class RandevuTalebi(Base):
    __tablename__ = "RandevuTalepleri"
    TalepId = Column(Integer, primary_key=True, index=True)
    TCKimlikNo = Column(String(11), nullable=False)
    AdSoyad = Column(String(100), nullable=False)
    Telefon = Column(String(20), nullable=False)
    TedaviId = Column(Integer, ForeignKey("TedaviKatalogu.TedaviId"), nullable=False)
    DoktorId = Column(Integer, ForeignKey("Kullanicilar.KullaniciId"), nullable=True)
    RandevuTarihi = Column(Date, nullable=True)
    BaslangicSaati = Column(Time, nullable=True)
    Durum = Column(String(20), default="BEKLIYOR", nullable=False)
    TalepTarihi = Column(DateTime, server_default=func.sysdatetime())
    IslemYapanId = Column(Integer, ForeignKey("Kullanicilar.KullaniciId"), nullable=True)

class Randevu(Base):
    __tablename__ = "Randevular"
    RandevuId = Column(Integer, primary_key=True, index=True)
    HastaId = Column(Integer, ForeignKey("Hastalar.HastaId"), nullable=False)
    DoktorId = Column(Integer, ForeignKey("Kullanicilar.KullaniciId"), nullable=False)
    TedaviId = Column(Integer, ForeignKey("TedaviKatalogu.TedaviId"), nullable=False)
    RandevuTarihi = Column(Date, nullable=False)
    BaslangicSaati = Column(Time, nullable=False)
    BitisSaati = Column(Time, nullable=False)
    Durum = Column(String(20), default="PLANLANDI", nullable=False)
    Notlar = Column(String(500), nullable=True)
    OlusturanId = Column(Integer, ForeignKey("Kullanicilar.KullaniciId"), nullable=False)
    OlusturmaTarihi = Column(DateTime, server_default=func.sysdatetime())

class HastaIslemi(Base):
    __tablename__ = "HastaIslemleri"
    IslemId = Column(Integer, primary_key=True, index=True)
    RandevuId = Column(Integer, ForeignKey("Randevular.RandevuId"), nullable=True)
    HastaId = Column(Integer, ForeignKey("Hastalar.HastaId"), nullable=False)
    DoktorId = Column(Integer, ForeignKey("Kullanicilar.KullaniciId"), nullable=False)
    TedaviId = Column(Integer, ForeignKey("TedaviKatalogu.TedaviId"), nullable=False)
    DisNumarasi = Column(SmallInteger, nullable=True)
    KlinikNotlar = Column(Text, nullable=True)
    ToplamTutar = Column(Numeric(10, 2), default=0, nullable=False)
    IslemTarihi = Column(DateTime, server_default=func.sysdatetime())

class HastaFotografi(Base):
    __tablename__ = "HastaFotograflari"
    FotografId = Column(Integer, primary_key=True, index=True)
    HastaId = Column(Integer, ForeignKey("Hastalar.HastaId"), nullable=False)
    IslemId = Column(Integer, ForeignKey("HastaIslemleri.IslemId"), nullable=True)
    DisNumarasi = Column(Integer, nullable=True)
    DosyaYolu = Column(String(500), nullable=False)
    FotografTipi = Column(String(30), default="INTRAORAL", nullable=False)
    YukleyenId = Column(Integer, ForeignKey("Kullanicilar.KullaniciId"), nullable=False)
    YuklemeTarihi = Column(DateTime, server_default=func.sysdatetime())

class Odeme(Base):
    __tablename__ = "Odemeler"
    OdemeId = Column(Integer, primary_key=True, index=True)
    IslemId = Column(Integer, ForeignKey("HastaIslemleri.IslemId"), nullable=False)
    HastaId = Column(Integer, ForeignKey("Hastalar.HastaId"), nullable=False)
    OdenenTutar = Column(Numeric(10, 2), default=0, nullable=False)
    OdemeDurumu = Column(String(20), nullable=False)  # ODENDI, KISMI, BEKLIYOR
    OdemeYontemi = Column(String(20), nullable=True)  # NAKIT, KREDI_KARTI, HAVALE
    OdemeTarihi = Column(DateTime, server_default=func.sysdatetime())
    KaydedenId = Column(Integer, ForeignKey("Kullanicilar.KullaniciId"), nullable=False)

class DenetimLogu(Base):
    __tablename__ = "DenetimLoglari"
    LogId = Column(BigInteger, primary_key=True, index=True)
    KullaniciId = Column(Integer, ForeignKey("Kullanicilar.KullaniciId"), nullable=True)
    Eylem = Column(String(100), nullable=False)
    HedefTablo = Column(String(50), nullable=False)
    HedefId = Column(String(50), nullable=True)
    IPAdresi = Column(String(45), nullable=True)
    OlusturmaTarihi = Column(DateTime, server_default=func.sysdatetime())