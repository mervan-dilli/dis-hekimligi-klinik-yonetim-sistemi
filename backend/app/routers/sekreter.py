import urllib.parse
from datetime import date, time, datetime, timedelta
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import (
    Kullanici, Hasta, RandevuTalebi, Randevu, TedaviKatalogu,
    HastaIslemi, HastaFotografi
)
from app.security import require_roles

router = APIRouter(prefix="/api/v1/sekreter", tags=["Sekreter"])
sekreter_yetki = require_roles("SEKRETER")

class ManuelRandevuRequest(BaseModel):
    tc_kimlik_no: str = Field(..., min_length=11, max_length=11)
    ad_soyad: str = Field(..., min_length=3)
    telefon: str = Field(..., min_length=10, max_length=11)
    doktor_id: int
    tedavi_id: int
    randevu_tarihi: date
    baslangic_saati: str  # Örn: "14:00"
    notlar: Optional[str] = None

def _saat_cakisma_kontrol(db: Session, doktor_id: int, tarih: date, baslangic: time, bitis: time):
    cakisma = db.query(Randevu).filter(
        Randevu.DoktorId == doktor_id,
        Randevu.RandevuTarihi == tarih,
        Randevu.Durum != "IPTAL",
        Randevu.BaslangicSaati < bitis,
        Randevu.BitisSaati > baslangic,
    ).first()
    if cakisma:
        raise HTTPException(status_code=409, detail="Bu saatte doktorun hastası var")

def _whatsapp_linki_olustur(telefon: str, ad_soyad: str, tarih: date, saat: str, doktor_adi: str) -> str:
    temiz_tel = "".join(filter(str.isdigit, telefon))
    if temiz_tel.startswith("0"):
        temiz_tel = "90" + temiz_tel[1:]
    elif not temiz_tel.startswith("90"):
        temiz_tel = "90" + temiz_tel
    mesaj = (
        f"Sayın {ad_soyad}, İnci Diş Kliniği randevunuz onaylanmıştır. "
        f"Doktor: {doktor_adi}, Tarih: {tarih.strftime('%d.%m.%Y')}, Saat: {saat}. Sağlıklı günler dileriz."
    )
    return f"https://wa.me/{temiz_tel}?text={urllib.parse.quote(mesaj)}"

@router.get("/talepler")
def bekleyen_talepler(db: Session = Depends(get_db), _: Kullanici = Depends(sekreter_yetki)):
    talepler = (
        db.query(RandevuTalebi, TedaviKatalogu.TedaviAdi, Kullanici.AdSoyad)
        .join(TedaviKatalogu, RandevuTalebi.TedaviId == TedaviKatalogu.TedaviId)
        .outerjoin(Kullanici, RandevuTalebi.DoktorId == Kullanici.KullaniciId)
        .filter(RandevuTalebi.Durum == "BEKLIYOR")
        .order_by(RandevuTalebi.TalepTarihi.desc())
        .all()
    )
    return [
        {
            "talep_id": t.TalepId,
            "tc_kimlik_no": t.TCKimlikNo,
            "ad_soyad": t.AdSoyad,
            "telefon": t.Telefon,
            "tedavi_id": t.TedaviId,
            "tedavi_adi": tedavi_adi,
            "doktor_id": t.DoktorId,
            "doktor_adi": doktor_adi or "Belirtilmedi",
            "randevu_tarihi": str(t.RandevuTarihi) if t.RandevuTarihi else None,
            "baslangic_saati": t.BaslangicSaati.strftime("%H:%M") if t.BaslangicSaati else None,
            "talep_tarihi": t.TalepTarihi,
        }
        for t, tedavi_adi, doktor_adi in talepler
    ]

@router.post("/talepler/{talep_id}/onayla")
def talep_onayla(
    talep_id: int,
    db: Session = Depends(get_db),
    sekreter: Kullanici = Depends(sekreter_yetki),
):
    talep = db.query(RandevuTalebi).filter(RandevuTalebi.TalepId == talep_id).first()
    if not talep or talep.Durum != "BEKLIYOR":
        raise HTTPException(status_code=404, detail="Bekleyen talep bulunamadı")

    if not talep.DoktorId or not talep.RandevuTarihi or not talep.BaslangicSaati:
        raise HTTPException(status_code=400, detail="Talepte doktor, tarih veya saat bilgisi eksik")

    doktor = db.query(Kullanici).filter(Kullanici.KullaniciId == talep.DoktorId).first()
    baslangic_dt = datetime.combine(talep.RandevuTarihi, talep.BaslangicSaati)
    bitis = (baslangic_dt + timedelta(hours=1)).time()

    _saat_cakisma_kontrol(db, talep.DoktorId, talep.RandevuTarihi, talep.BaslangicSaati, bitis)

    hasta = db.query(Hasta).filter(Hasta.TCKimlikNo == talep.TCKimlikNo).first()
    if not hasta:
        hasta = Hasta(
            TCKimlikNo=talep.TCKimlikNo,
            AdSoyad=talep.AdSoyad,
            Telefon=talep.Telefon,
            KVKKOnayi=True,
        )
        db.add(hasta)
        db.flush()

    randevu = Randevu(
        HastaId=hasta.HastaId,
        DoktorId=talep.DoktorId,
        TedaviId=talep.TedaviId,
        RandevuTarihi=talep.RandevuTarihi,
        BaslangicSaati=talep.BaslangicSaati,
        BitisSaati=bitis,
        Durum="PLANLANDI",
        OlusturanId=sekreter.KullaniciId,
    )
    db.add(randevu)

    talep.Durum = "ONAYLANDI"
    talep.IslemYapanId = sekreter.KullaniciId
    db.commit()

    saat_str = talep.BaslangicSaati.strftime("%H:%M")
    wa_link = _whatsapp_linki_olustur(
        hasta.Telefon, hasta.AdSoyad, talep.RandevuTarihi, saat_str, doktor.AdSoyad
    )
    return {
        "mesaj": "Talep onaylandı ve randevu oluşturuldu.",
        "randevu_id": randevu.RandevuId,
        "whatsapp_url": wa_link,
    }

@router.get("/doktorlar/{doktor_id}/saatler")
def doktor_gunluk_saatleri(
    doktor_id: int,
    tarih: date = Query(...),
    db: Session = Depends(get_db),
    _: Kullanici = Depends(sekreter_yetki),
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

@router.post("/randevular")
def manuel_randevu_olustur(
    body: ManuelRandevuRequest,
    db: Session = Depends(get_db),
    sekreter: Kullanici = Depends(sekreter_yetki),
):
    doktor = db.query(Kullanici).filter(Kullanici.KullaniciId == body.doktor_id, Kullanici.Rol == "DOKTOR").first()
    if not doktor:
        raise HTTPException(status_code=404, detail="Doktor bulunamadı")

    baslangic_dt = datetime.strptime(body.baslangic_saati, "%H:%M")
    baslangic = baslangic_dt.time()
    bitis = (baslangic_dt + timedelta(hours=1)).time()
    _saat_cakisma_kontrol(db, body.doktor_id, body.randevu_tarihi, baslangic, bitis)

    hasta = db.query(Hasta).filter(Hasta.TCKimlikNo == body.tc_kimlik_no).first()
    if not hasta:
        hasta = Hasta(
            TCKimlikNo=body.tc_kimlik_no,
            AdSoyad=body.ad_soyad,
            Telefon=body.telefon,
            KVKKOnayi=True,
        )
        db.add(hasta)
        db.flush()

    randevu = Randevu(
        HastaId=hasta.HastaId,
        DoktorId=body.doktor_id,
        TedaviId=body.tedavi_id,
        RandevuTarihi=body.randevu_tarihi,
        BaslangicSaati=baslangic,
        BitisSaati=bitis,
        Durum="PLANLANDI",
        Notlar=body.notlar,
        OlusturanId=sekreter.KullaniciId,
    )
    db.add(randevu)
    db.commit()

    wa_link = _whatsapp_linki_olustur(
        hasta.Telefon, hasta.AdSoyad, body.randevu_tarihi, body.baslangic_saati, doktor.AdSoyad
    )
    return {"mesaj": "Randevu oluşturuldu.", "randevu_id": randevu.RandevuId, "whatsapp_url": wa_link}

@router.get("/hastalar")
def hastalari_ara(
    tc: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: Kullanici = Depends(sekreter_yetki),
):
    sorgu = db.query(Hasta)
    if tc:
        sorgu = sorgu.filter(Hasta.TCKimlikNo.contains(tc))
    return sorgu.order_by(Hasta.KayitTarihi.desc()).all()

@router.get("/hastalar/{hasta_id}/islemler")
def hasta_islemleri_goruntule(
    hasta_id: int,
    db: Session = Depends(get_db),
    _: Kullanici = Depends(sekreter_yetki),
):
    islemler = (
        db.query(HastaIslemi, TedaviKatalogu.TedaviAdi, Kullanici.AdSoyad)
        .join(TedaviKatalogu, HastaIslemi.TedaviId == TedaviKatalogu.TedaviId)
        .join(Kullanici, HastaIslemi.DoktorId == Kullanici.KullaniciId)
        .filter(HastaIslemi.HastaId == hasta_id)
        .order_by(HastaIslemi.IslemTarihi.desc())
        .all()
    )
    fotograflar = db.query(HastaFotografi).filter(HastaFotografi.HastaId == hasta_id).all()
    return {
        "islemler": [
            {
                "islem_id": i.IslemId,
                "tedavi_adi": tedavi_adi,
                "doktor_adi": doktor_adi,
                "dis_numarasi": i.DisNumarasi,
                "klinik_notlar": i.KlinikNotlar,
                "toplam_tutar": float(i.ToplamTutar),
                "islem_tarihi": i.IslemTarihi,
            }
            for i, tedavi_adi, doktor_adi in islemler
        ],
        "fotograflar": [
            {
                "fotograf_id": f.FotografId,
                "tip": f.FotografTipi,
                "url": f"/api/v1/medya/fotograf/{f.FotografId}",
                "yukleme_tarihi": f.YuklemeTarihi,
            }
            for f in fotograflar
        ],
    }
class DurumGuncelleRequest(BaseModel):
    durum: str  # PLANLANDI | TAMAMLANDI | IPTAL


@router.post("/talepler/{talep_id}/reddet")
def talep_reddet(
    talep_id: int,
    db: Session = Depends(get_db),
    sekreter: Kullanici = Depends(sekreter_yetki),
):
    talep = db.query(RandevuTalebi).filter(RandevuTalebi.TalepId == talep_id).first()
    if not talep or talep.Durum != "BEKLIYOR":
        raise HTTPException(status_code=404, detail="Bekleyen talep bulunamadı")
    talep.Durum = "REDDEDILDI"
    talep.IslemYapanId = sekreter.KullaniciId
    db.commit()
    return {"mesaj": "Talep reddedildi."}


@router.get("/randevular")
def tum_randevular(
    db: Session = Depends(get_db),
    _: Kullanici = Depends(sekreter_yetki),
):
    kayitlar = (
        db.query(Randevu, Hasta.AdSoyad, Hasta.Telefon, Kullanici.AdSoyad, TedaviKatalogu.TedaviAdi)
        .join(Hasta, Randevu.HastaId == Hasta.HastaId)
        .join(Kullanici, Randevu.DoktorId == Kullanici.KullaniciId)
        .join(TedaviKatalogu, Randevu.TedaviId == TedaviKatalogu.TedaviId)
        .order_by(Randevu.RandevuTarihi.desc(), Randevu.BaslangicSaati.asc())
        .all()
    )
    return [
        {
            "randevu_id": r.RandevuId,
            "hasta_adi": hasta_adi,
            "telefon": telefon,
            "doktor_id": r.DoktorId,
            "doktor_adi": doktor_adi,
            "tedavi_adi": tedavi_adi,
            "tarih": str(r.RandevuTarihi),
            "baslangic": r.BaslangicSaati.strftime("%H:%M"),
            "bitis": r.BitisSaati.strftime("%H:%M"),
            "durum": r.Durum,
        }
        for r, hasta_adi, telefon, doktor_adi, tedavi_adi in kayitlar
    ]


@router.patch("/randevular/{randevu_id}/durum")
def randevu_durum_guncelle(
    randevu_id: int,
    body: DurumGuncelleRequest,
    db: Session = Depends(get_db),
    _: Kullanici = Depends(sekreter_yetki),
):
    randevu = db.query(Randevu).filter(Randevu.RandevuId == randevu_id).first()
    if not randevu:
        raise HTTPException(status_code=404, detail="Randevu bulunamadı")
    randevu.Durum = body.durum.upper()
    db.commit()
    return {"mesaj": "Randevu durumu güncellendi."}


@router.get("/doktorlar/{doktor_id}/takvim")
def doktor_saatlik_takvim(
    doktor_id: int,
    tarih: date = Query(...),
    db: Session = Depends(get_db),
    _: Kullanici = Depends(sekreter_yetki),
):
    randevular = (
        db.query(Randevu, Hasta.AdSoyad, Hasta.Telefon, TedaviKatalogu.TedaviAdi)
        .join(Hasta, Randevu.HastaId == Hasta.HastaId)
        .join(TedaviKatalogu, Randevu.TedaviId == TedaviKatalogu.TedaviId)
        .filter(
            Randevu.DoktorId == doktor_id,
            Randevu.RandevuTarihi == tarih,
            Randevu.Durum != "IPTAL",
        )
        .all()
    )

    slotlar = []
    for saat in range(9, 18):
        baslangic = time(saat, 0)
        bitis = time(saat + 1, 0)
        eslesen = next(
            (item for item in randevular if item[0].BaslangicSaati < bitis and item[0].BitisSaati > baslangic),
            None,
        )
        if eslesen:
            r, hasta_adi, telefon, tedavi_adi = eslesen
            slotlar.append({
                "baslangic": f"{saat:02d}:00",
                "bitis": f"{saat + 1:02d}:00",
                "dolu": True,
                "randevu_id": r.RandevuId,
                "hasta_adi": hasta_adi,
                "telefon": telefon,
                "tedavi_adi": tedavi_adi,
                "durum": r.Durum,
            })
        else:
            slotlar.append({
                "baslangic": f"{saat:02d}:00",
                "bitis": f"{saat + 1:02d}:00",
                "dolu": False,
                "randevu_id": None,
                "hasta_adi": None,
                "telefon": None,
                "tedavi_adi": None,
                "durum": None,
            })
    return slotlar