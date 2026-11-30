import os
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.database import get_db, Base, engine
from app.models import Kullanici, HastaFotografi
from app.security import verify_password, create_access_token, require_roles
from app.routers import public, sekreter, doktor, muhasebe, admin

# Tabloları otomatik oluştur (Render'daki yeni veritabanı için)
Base.metadata.create_all(bind=engine)

from seed import seed_all
seed_all()

app = FastAPI(title="İnci Diş Kliniği API (DentFlow)", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(public.router)
app.include_router(sekreter.router)
app.include_router(doktor.router)
app.include_router(muhasebe.router)
app.include_router(admin.router)


class LoginRequest(BaseModel):
    kullanici_adi: str
    sifre: str
    beklenen_rol: str


@app.get("/")
def root():
    return {"mesaj": "İnci Diş Kliniği API çalışıyor."}


@app.post("/api/v1/auth/login")
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(Kullanici).filter(
        Kullanici.KullaniciAdi == body.kullanici_adi,
        Kullanici.AktifMi == True,
    ).first()

    if not user or not verify_password(body.sifre, user.SifreHash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Kullanıcı adı veya şifre hatalı",
        )

    if user.Rol != body.beklenen_rol.upper():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Bu hesap {body.beklenen_rol} girişi için yetkili değil",
        )

    token = create_access_token({"sub": str(user.KullaniciId), "rol": user.Rol})
    return {
        "access_token": token,
        "token_type": "bearer",
        "kullanici": {
            "id": user.KullaniciId,
            "ad_soyad": user.AdSoyad,
            "rol": user.Rol,
            "uzmanlik": user.UzmanlikAlani,
        },
    }


@app.get("/api/v1/medya/fotograf/{fotograf_id}")
def fotograf_getir(
    fotograf_id: int,
    db: Session = Depends(get_db),
):
    foto = db.query(HastaFotografi).filter(HastaFotografi.FotografId == fotograf_id).first()
    if not foto or not os.path.exists(foto.DosyaYolu):
        raise HTTPException(status_code=404, detail="Fotoğraf bulunamadı")
    return FileResponse(foto.DosyaYolu)