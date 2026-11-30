from datetime import date, time, datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import Kullanici, TedaviKatalogu, RandevuTalebi, Randevu

router = APIRouter(prefix="/api/v1/public", tags=["Public Vitrin"])

class RandevuTalebiOlustur(BaseModel):
    tc_kimlik_no: str = Field(..., min_length=11, max_length=11)
    ad_soyad: str = Field(..., min_length=3)
    telefon: str = Field(..., min_length=10, max_length=11)
    tedavi_id: int
    doktor_id: int
    randevu_tarihi: date
    baslangic_saati: str  # Örn: "10:00"

@router.get("/klinik-bilgi")
def klinik_bilgi():
    return {
        "ad": "İnci Diş Kliniği",
        "slogan": "Sağlıklı ve Estetik Gülüşler İçin Modern Diş Hekimliği",
        "adres": "Diyarbakır İnci Diş Kliniği, Kayapınar / Diyarbakır",
        "telefon": "0553 939 80 99",
        "calisma_saatleri": "Pazartesi - Cumartesi: 09:00 - 18:00",
        "konum": {"enlem": 37.9344, "boylam": 40.1815},
    }

@router.get("/doktorlar")
def doktorlari_listele(db: Session = Depends(get_db)):
    doktorlar = db.query(Kullanici).filter(
        Kullanici.Rol == "DOKTOR", Kullanici.AktifMi == True
    ).all()
    return [
        {
            "id": d.KullaniciId,
            "ad_soyad": d.AdSoyad,
            "uzmanlik": d.UzmanlikAlani or "Diş Hekimi",
        }
        for d in doktorlar
    ]

@router.get("/tedaviler")
def tedavileri_listele(db: Session = Depends(get_db)):
    return db.query(TedaviKatalogu).filter(TedaviKatalogu.AktifMi == True).all()

@router.get("/doktorlar/{doktor_id}/saatler")
def public_doktor_saatleri(
    doktor_id: int,
    tarih: date = Query(...),
    db: Session = Depends(get_db),
):
    mevcut_randevular = db.query(Randevu).filter(
        Randevu.DoktorId == doktor_id,
        Randevu.RandevuTarihi == tarih,
        Randevu.Durum != "IPTAL",
    ).all()

    slotlar = []
    for saat in range(9, 18):
        baslangic = time(saat, 0)
        bitis = time(saat + 1, 0)
        dolu_mu = any(r.BaslangicSaati < bitis and r.BitisSaati > baslangic for r in mevcut_randevular)
        slotlar.append({
            "baslangic": f"{saat:02d}:00",
            "bitis": f"{saat + 1:02d}:00",
            "dolu": dolu_mu,
            "uyari": "Bu saatte doktorun hastası var" if dolu_mu else None,
        })
    return slotlar

@router.post("/randevu-talebi")
def randevu_talebi_olustur(body: RandevuTalebiOlustur, db: Session = Depends(get_db)):
    tedavi = db.query(TedaviKatalogu).filter(TedaviKatalogu.TedaviId == body.tedavi_id).first()
    if not tedavi:
        raise HTTPException(status_code=404, detail="Seçilen tedavi bulunamadı")

    baslangic_dt = datetime.strptime(body.baslangic_saati, "%H:%M")
    baslangic = baslangic_dt.time()
    bitis = (baslangic_dt + timedelta(hours=1)).time()

    cakisma = db.query(Randevu).filter(
        Randevu.DoktorId == body.doktor_id,
        Randevu.RandevuTarihi == body.randevu_tarihi,
        Randevu.Durum != "IPTAL",
        Randevu.BaslangicSaati < bitis,
        Randevu.BitisSaati > baslangic,
    ).first()
    if cakisma:
        raise HTTPException(status_code=409, detail="Bu saatte doktorun hastası var, lütfen başka bir saat seçin.")

    talep = RandevuTalebi(
        TCKimlikNo=body.tc_kimlik_no,
        AdSoyad=body.ad_soyad,
        Telefon=body.telefon,
        TedaviId=body.tedavi_id,
        DoktorId=body.doktor_id,
        RandevuTarihi=body.randevu_tarihi,
        BaslangicSaati=baslangic,
        Durum="BEKLIYOR",
    )
    db.add(talep)
    db.commit()
    db.refresh(talep)
    return {
        "mesaj": "Randevu talebiniz alındı. Sekreterimiz onayladığında WhatsApp üzerinden bilgilendirileceksiniz.",
        "talep_id": talep.TalepId,
    }