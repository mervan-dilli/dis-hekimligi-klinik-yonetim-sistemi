from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import Kullanici, Hasta, Randevu, TedaviKatalogu, Odeme
from app.routers.muhasebe import Gider
from app import security

router = APIRouter(prefix="/api/v1/admin", tags=["Admin"])
admin_yetki = security.require_roles("ADMIN")


def _sifre_hashle(sifre: str) -> str:
    if hasattr(security, "hash_password"):
        return security.hash_password(sifre)
    if hasattr(security, "get_password_hash"):
        return security.get_password_hash(sifre)
    if hasattr(security, "pwd_context"):
        return security.pwd_context.hash(sifre)
    from passlib.context import CryptContext
    return CryptContext(schemes=["bcrypt"], deprecated="auto").hash(sifre)


class PersonelOlusturRequest(BaseModel):
    kullanici_adi: str = Field(..., min_length=3, max_length=50)
    sifre: str = Field(..., min_length=4)
    ad_soyad: str = Field(..., min_length=3, max_length=100)
    rol: str  # DOKTOR | SEKRETER | MUHASEBE | ADMIN
    uzmanlik_alani: Optional[str] = None


class TedaviRequest(BaseModel):
    tedavi_adi: str = Field(..., min_length=2, max_length=150)
    varsayilan_ucret: float = Field(..., ge=0)
    aciklama: Optional[str] = None


@router.get("/ozet")
def klinik_ozeti(
    db: Session = Depends(get_db),
    _: Kullanici = Depends(admin_yetki),
):
    toplam_hasta = db.query(func.count(Hasta.HastaId)).scalar() or 0
    toplam_randevu = db.query(func.count(Randevu.RandevuId)).scalar() or 0
    aktif_personel = (
        db.query(func.count(Kullanici.KullaniciId))
        .filter(Kullanici.AktifMi == True)
        .scalar() or 0
    )
    toplam_tedavi = db.query(func.count(TedaviKatalogu.TedaviId)).scalar() or 0
    toplam_gelir = float(
        db.query(func.coalesce(func.sum(Odeme.OdenenTutar), 0))
        .filter(Odeme.OdemeDurumu.in_(["ODENDI", "KISMI"]), Odeme.OdenenTutar > 0)
        .scalar() or 0
    )
    toplam_gider = float(
        db.query(func.coalesce(func.sum(Gider.Tutar), 0)).scalar() or 0
    )

    return {
        "toplam_hasta": toplam_hasta,
        "toplam_randevu": toplam_randevu,
        "aktif_personel": aktif_personel,
        "toplam_tedavi": toplam_tedavi,
        "toplam_gelir": toplam_gelir,
        "toplam_gider": toplam_gider,
        "net_bakiye": toplam_gelir - toplam_gider,
    }


@router.get("/personeller")
def personelleri_listele(
    db: Session = Depends(get_db),
    _: Kullanici = Depends(admin_yetki),
):
    liste = db.query(Kullanici).order_by(Kullanici.Rol.asc(), Kullanici.AdSoyad.asc()).all()
    return [
        {
            "id": u.KullaniciId,
            "kullanici_adi": u.KullaniciAdi,
            "ad_soyad": u.AdSoyad,
            "rol": u.Rol,
            "uzmanlik": u.UzmanlikAlani,
            "aktif_mi": bool(u.AktifMi),
        }
        for u in liste
    ]


@router.post("/personeller")
def personel_ekle(
    body: PersonelOlusturRequest,
    db: Session = Depends(get_db),
    _: Kullanici = Depends(admin_yetki),
):
    mevcut = db.query(Kullanici).filter(Kullanici.KullaniciAdi == body.kullanici_adi.strip()).first()
    if mevcut:
        raise HTTPException(status_code=400, detail="Bu kullanıcı adı zaten kullanılıyor.")

    rol = body.rol.upper()
    if rol not in ("DOKTOR", "SEKRETER", "MUHASEBE", "ADMIN"):
        raise HTTPException(status_code=400, detail="Geçersiz rol.")

    yeni = Kullanici(
        KullaniciAdi=body.kullanici_adi.strip(),
        SifreHash=_sifre_hashle(body.sifre),
        AdSoyad=body.ad_soyad.strip(),
        Rol=rol,
        UzmanlikAlani=body.uzmanlik_alani.strip() if body.uzmanlik_alani else None,
        AktifMi=True,
    )
    db.add(yeni)
    db.commit()
    return {"mesaj": f"{yeni.AdSoyad} ({rol}) başarıyla eklendi."}


@router.patch("/personeller/{kullanici_id}/durum")
def personel_durum_degistir(
    kullanici_id: int,
    db: Session = Depends(get_db),
    admin: Kullanici = Depends(admin_yetki),
):
    if kullanici_id == admin.KullaniciId:
        raise HTTPException(status_code=400, detail="Kendi admin hesabınızı pasif yapamazsınız.")

    user = db.query(Kullanici).filter(Kullanici.KullaniciId == kullanici_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Personel bulunamadı.")

    user.AktifMi = not bool(user.AktifMi)
    db.commit()
    return {"mesaj": "Personel durumu güncellendi.", "aktif_mi": bool(user.AktifMi)}


@router.get("/tedaviler")
def tedavileri_listele(
    db: Session = Depends(get_db),
    _: Kullanici = Depends(admin_yetki),
):
    tedaviler = db.query(TedaviKatalogu).order_by(TedaviKatalogu.TedaviAdi.asc()).all()
    return [
        {
            "tedavi_id": t.TedaviId,
            "tedavi_adi": t.TedaviAdi,
            "varsayilan_ucret": float(t.VarsayilanUcret or 0),
            "aciklama": getattr(t, "Aciklama", None) or "",
        }
        for t in tedaviler
    ]


@router.post("/tedaviler")
def tedavi_ekle(
    body: TedaviRequest,
    db: Session = Depends(get_db),
    _: Kullanici = Depends(admin_yetki),
):
    yeni = TedaviKatalogu(
        TedaviAdi=body.tedavi_adi.strip(),
        VarsayilanUcret=float(body.varsayilan_ucret),
    )
    if hasattr(TedaviKatalogu, "Aciklama") and body.aciklama is not None:
        yeni.Aciklama = body.aciklama.strip()
    db.add(yeni)
    db.commit()
    return {"mesaj": "Tedavi kataloğa eklendi."}


@router.put("/tedaviler/{tedavi_id}")
def tedavi_guncelle(
    tedavi_id: int,
    body: TedaviRequest,
    db: Session = Depends(get_db),
    _: Kullanici = Depends(admin_yetki),
):
    tedavi = db.query(TedaviKatalogu).filter(TedaviKatalogu.TedaviId == tedavi_id).first()
    if not tedavi:
        raise HTTPException(status_code=404, detail="Tedavi bulunamadı.")

    tedavi.TedaviAdi = body.tedavi_adi.strip()
    tedavi.VarsayilanUcret = float(body.varsayilan_ucret)
    if hasattr(TedaviKatalogu, "Aciklama") and body.aciklama is not None:
        tedavi.Aciklama = body.aciklama.strip()
    db.commit()
    return {"mesaj": "Tedavi bilgileri güncellendi."}


@router.delete("/tedaviler/{tedavi_id}")
def tedavi_sil(
    tedavi_id: int,
    db: Session = Depends(get_db),
    _: Kullanici = Depends(admin_yetki),
):
    tedavi = db.query(TedaviKatalogu).filter(TedaviKatalogu.TedaviId == tedavi_id).first()
    if not tedavi:
        raise HTTPException(status_code=404, detail="Tedavi bulunamadı.")
    try:
        db.delete(tedavi)
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Bu tedavi geçmiş randevu veya işlemlerde kullanıldığı için silinemez.",
        )
    return {"mesaj": "Tedavi silindi."}


class GirisBilgileriGuncelleRequest(BaseModel):
    kullanici_adi: Optional[str] = Field(None, min_length=3)
    yeni_sifre: Optional[str] = Field(None, min_length=4)


@router.patch("/personeller/{kullanici_id}/giris-bilgileri")
def personel_giris_bilgileri_guncelle(
    kullanici_id: int,
    body: GirisBilgileriGuncelleRequest,
    db: Session = Depends(get_db),
    _: Kullanici = Depends(admin_yetki),
):
    user = db.query(Kullanici).filter(Kullanici.KullaniciId == kullanici_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Personel bulunamadı.")

    if body.kullanici_adi:
        temiz_kadi = body.kullanici_adi.strip()
        cakisan = (
            db.query(Kullanici)
            .filter(
                Kullanici.KullaniciAdi == temiz_kadi,
                Kullanici.KullaniciId != kullanici_id,
            )
            .first()
        )
        if cakisan:
            raise HTTPException(
                status_code=400,
                detail="Bu kullanıcı adı başka bir personel tarafından kullanılıyor.",
            )
        user.KullaniciAdi = temiz_kadi

    if body.yeni_sifre:
        user.SifreHash = _sifre_hashle(body.yeni_sifre)

    db.commit()
    return {"mesaj": f"{user.AdSoyad} için giriş bilgileri güncellendi."}