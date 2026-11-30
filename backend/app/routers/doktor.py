import os
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import (
    Kullanici, Hasta, Randevu, TedaviKatalogu, HastaIslemi, HastaFotografi
)
from app.security import require_roles

router = APIRouter(prefix="/api/v1/doktor", tags=["Doktor"])
doktor_yetki = require_roles("DOKTOR")


class IslemOlusturRequest(BaseModel):
    hasta_id: int
    randevu_id: Optional[int] = None
    tedavi_id: int
    dis_numarasi: Optional[int] = None
    klinik_notlar: Optional[str] = None
    toplam_tutar: float


class IslemGuncelleRequest(BaseModel):
    tedavi_id: int
    dis_numarasi: Optional[int] = None
    klinik_notlar: Optional[str] = None
    toplam_tutar: float


@router.get("/takvim")
def doktor_takvimi(
    db: Session = Depends(get_db),
    doktor: Kullanici = Depends(doktor_yetki),
):
    randevular = (
        db.query(Randevu, Hasta.AdSoyad, Hasta.TCKimlikNo, TedaviKatalogu.TedaviAdi)
        .join(Hasta, Randevu.HastaId == Hasta.HastaId)
        .outerjoin(TedaviKatalogu, Randevu.TedaviId == TedaviKatalogu.TedaviId)
        .filter(Randevu.DoktorId == doktor.KullaniciId, Randevu.Durum != "IPTAL")
        .order_by(Randevu.RandevuTarihi.desc(), Randevu.BaslangicSaati.asc())
        .all()
    )
    return [
        {
            "randevu_id": r.RandevuId,
            "hasta_id": r.HastaId,
            "hasta_adi": hasta_adi,
            "tc_kimlik_no": tc_no,
            "tedavi_adi": tedavi_adi or "Genel Muayene",
            "tarih": str(r.RandevuTarihi),
            "baslangic": r.BaslangicSaati.strftime("%H:%M") if r.BaslangicSaati else "",
            "bitis": r.BitisSaati.strftime("%H:%M") if r.BitisSaati else "",
            "durum": r.Durum,
        }
        for r, hasta_adi, tc_no, tedavi_adi in randevular
    ]


@router.get("/hastalar/{hasta_id}/dis-durumu")
def hasta_dis_durumu(
    hasta_id: int,
    db: Session = Depends(get_db),
    _: Kullanici = Depends(doktor_yetki),
):
    islemler = (
        db.query(HastaIslemi)
        .filter(HastaIslemi.HastaId == hasta_id)
        .order_by(HastaIslemi.IslemTarihi.desc())
        .all()
    )
    fotograflar = (
        db.query(HastaFotografi)
        .filter(HastaFotografi.HastaId == hasta_id)
        .order_by(HastaFotografi.YuklemeTarihi.desc())
        .all()
    )
    aktif_disler = list(
        {i.DisNumarasi for i in islemler if i.DisNumarasi is not None}
        | {f.DisNumarasi for f in fotograflar if f.DisNumarasi is not None}
    )
    return {
        "islem_yapilan_disler": aktif_disler,
        "islemler": [
            {
                "islem_id": i.IslemId,
                "randevu_id": i.RandevuId,
                "tedavi_id": i.TedaviId,
                "dis_numarasi": i.DisNumarasi,
                "klinik_notlar": i.KlinikNotlar or "",
                "toplam_tutar": float(i.ToplamTutar or 0),
                "islem_tarihi": i.IslemTarihi.strftime("%d.%m.%Y") if i.IslemTarihi else "",
            }
            for i in islemler
        ],
        "fotograflar": [
            {
                "fotograf_id": f.FotografId,
                "dis_numarasi": f.DisNumarasi,
                "tip": f.FotografTipi,
                "url": f"/api/v1/medya/fotograf/{f.FotografId}",
                "yukleme_tarihi": f.YuklemeTarihi.strftime("%d.%m.%Y %H:%M") if f.YuklemeTarihi else "",
            }
            for f in fotograflar
        ],
    }


@router.post("/islemler")
def islem_kaydet(
    body: IslemOlusturRequest,
    db: Session = Depends(get_db),
    doktor: Kullanici = Depends(doktor_yetki),
):
    yeni_islem = HastaIslemi(
        HastaId=body.hasta_id,
        DoktorId=doktor.KullaniciId,
        RandevuId=body.randevu_id,
        TedaviId=body.tedavi_id,
        DisNumarasi=body.dis_numarasi,
        KlinikNotlar=body.klinik_notlar,
        ToplamTutar=body.toplam_tutar,
    )
    db.add(yeni_islem)

    if body.randevu_id:
        randevu = db.query(Randevu).filter(Randevu.RandevuId == body.randevu_id).first()
        if randevu:
            randevu.Durum = "TAMAMLANDI"

    db.commit()
    db.refresh(yeni_islem)
    return {"mesaj": "İşlem kaydedildi.", "islem_id": yeni_islem.IslemId}


@router.put("/islemler/{islem_id}")
def islem_guncelle(
    islem_id: int,
    body: IslemGuncelleRequest,
    db: Session = Depends(get_db),
    _: Kullanici = Depends(doktor_yetki),
):
    islem = db.query(HastaIslemi).filter(HastaIslemi.IslemId == islem_id).first()
    if not islem:
        raise HTTPException(status_code=404, detail="İşlem bulunamadı")

    islem.TedaviId = body.tedavi_id
    islem.DisNumarasi = body.dis_numarasi
    islem.KlinikNotlar = body.klinik_notlar
    islem.ToplamTutar = body.toplam_tutar
    db.commit()
    return {"mesaj": "Mevcut işlem güncellendi (muhasebeye yeni kayıt açılmadı).", "islem_id": islem.IslemId}


@router.post("/hastalar/{hasta_id}/fotograf")
async def fotograf_yukle(
    hasta_id: int,
    fotograf_tipi: str = Form("INTRAORAL"),
    dis_numarasi: Optional[int] = Form(None),
    dosya: UploadFile = File(...),
    db: Session = Depends(get_db),
    doktor: Kullanici = Depends(doktor_yetki),
):
    os.makedirs("uploads", exist_ok=True)
    uzanti = os.path.splitext(dosya.filename)[1] or ".jpg"
    dosya_adi = f"hasta_{hasta_id}_dis_{dis_numarasi or 0}_{int(datetime.now().timestamp())}{uzanti}"
    dosya_yolu = os.path.join("uploads", dosya_adi)

    with open(dosya_yolu, "wb") as f:
        f.write(await dosya.read())

    yeni_foto = HastaFotografi(
        HastaId=hasta_id,
        DisNumarasi=dis_numarasi,
        DosyaYolu=dosya_yolu,
        FotografTipi=fotograf_tipi,
        YukleyenId=doktor.KullaniciId,
    )
    db.add(yeni_foto)
    db.commit()
    return {"mesaj": "Fotoğraf kaydedildi", "dis_numarasi": dis_numarasi}


@router.delete("/fotograflar/{fotograf_id}")
def fotograf_sil(
    fotograf_id: int,
    db: Session = Depends(get_db),
    _: Kullanici = Depends(doktor_yetki),
):
    foto = db.query(HastaFotografi).filter(HastaFotografi.FotografId == fotograf_id).first()
    if not foto:
        raise HTTPException(status_code=404, detail="Fotoğraf bulunamadı")

    if foto.DosyaYolu and os.path.exists(foto.DosyaYolu):
        try:
            os.remove(foto.DosyaYolu)
        except OSError:
            pass

    db.delete(foto)
    db.commit()
    return {"mesaj": "Fotoğraf silindi."}