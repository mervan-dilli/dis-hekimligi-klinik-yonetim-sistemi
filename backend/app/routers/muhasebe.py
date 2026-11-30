import urllib.parse
from io import BytesIO
from datetime import date, datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from fpdf import FPDF
from pydantic import BaseModel, Field
from sqlalchemy import Column, Integer, String, Numeric, DateTime, ForeignKey, func, extract, Date
from sqlalchemy.orm import Session
from app.database import get_db, Base
from app.models import Kullanici, Hasta, HastaIslemi, TedaviKatalogu, Odeme
from app.security import require_roles

router = APIRouter(prefix="/api/v1/muhasebe", tags=["Muhasebe"])
muhasebe_yetki = require_roles("MUHASEBE")


class Gider(Base):
    __tablename__ = "Giderler"
    __table_args__ = {"extend_existing": True}

    GiderId = Column(Integer, primary_key=True, index=True)
    Aciklama = Column(String(255), nullable=False)
    Tutar = Column(Numeric(10, 2), nullable=False)
    GiderTarihi = Column(DateTime, nullable=False, default=datetime.now)
    KaydedenId = Column(Integer, ForeignKey("Kullanicilar.KullaniciId"), nullable=False)


class OdemeOlusturRequest(BaseModel):
    islem_id: int
    odenen_tutar: float
    odeme_durumu: str  # ODENDI | KISMI | BEKLIYOR
    odeme_yontemi: Optional[str] = "NAKIT"


class GiderOlusturRequest(BaseModel):
    aciklama: str = Field(..., min_length=2, max_length=255)
    tutar: float = Field(..., gt=0)


@router.get("/islemler")
def tum_islemler(
    db: Session = Depends(get_db),
    _: Kullanici = Depends(muhasebe_yetki),
):
    islemler = (
        db.query(HastaIslemi, Hasta.AdSoyad, TedaviKatalogu.TedaviAdi)
        .join(Hasta, HastaIslemi.HastaId == Hasta.HastaId)
        .join(TedaviKatalogu, HastaIslemi.TedaviId == TedaviKatalogu.TedaviId)
        .order_by(HastaIslemi.IslemTarihi.desc())
        .all()
    )

    sonuc = []
    for islem, hasta_adi, tedavi_adi in islemler:
        odenen = (
            db.query(func.coalesce(func.sum(Odeme.OdenenTutar), 0))
            .filter(
                Odeme.IslemId == islem.IslemId,
                Odeme.OdemeDurumu.in_(["ODENDI", "KISMI"]),
            )
            .scalar()
        )
        toplam = float(islem.ToplamTutar or 0)
        odenen_f = float(odenen or 0)
        kalan = max(toplam - odenen_f, 0)
        sonuc.append({
            "islem_id": islem.IslemId,
            "hasta_id": islem.HastaId,
            "hasta_adi": hasta_adi,
            "tedavi_adi": tedavi_adi,
            "tarih": islem.IslemTarihi.strftime("%d.%m.%Y") if islem.IslemTarihi else "",
            "toplam_tutar": toplam,
            "odenen_tutar": odenen_f,
            "kalan_borc": kalan,
        })
    return sonuc


@router.post("/odemeler")
def odeme_kaydet(
    body: OdemeOlusturRequest,
    db: Session = Depends(get_db),
    muhasebe: Kullanici = Depends(muhasebe_yetki),
):
    islem = db.query(HastaIslemi).filter(HastaIslemi.IslemId == body.islem_id).first()
    if not islem:
        raise HTTPException(status_code=404, detail="İşlem bulunamadı")

    gercek_tutar = 0.0 if body.odeme_durumu == "BEKLIYOR" else float(body.odenen_tutar)

    yeni_odeme = Odeme(
        IslemId=islem.IslemId,
        HastaId=islem.HastaId,
        OdenenTutar=gercek_tutar,
        OdemeDurumu=body.odeme_durumu,
        OdemeYontemi=body.odeme_yontemi,
        KaydedenId=muhasebe.KullaniciId,
    )
    db.add(yeni_odeme)
    db.commit()
    db.refresh(yeni_odeme)

    wa_url = None
    if gercek_tutar > 0:
        hasta = db.query(Hasta).filter(Hasta.HastaId == islem.HastaId).first()
        tedavi = db.query(TedaviKatalogu).filter(TedaviKatalogu.TedaviId == islem.TedaviId).first()
        if hasta and hasta.Telefon:
            temiz_tel = "".join(filter(str.isdigit, hasta.Telefon))
            if temiz_tel.startswith("0"):
                temiz_tel = "90" + temiz_tel[1:]
            elif not temiz_tel.startswith("90"):
                temiz_tel = "90" + temiz_tel

            odenen_toplam = float(
                db.query(func.coalesce(func.sum(Odeme.OdenenTutar), 0))
                .filter(
                    Odeme.IslemId == islem.IslemId,
                    Odeme.OdemeDurumu.in_(["ODENDI", "KISMI"]),
                )
                .scalar() or 0
            )
            kalan = max(float(islem.ToplamTutar or 0) - odenen_toplam, 0)
            tedavi_adi = tedavi.TedaviAdi if tedavi else "Diş Tedavisi"
            mesaj = (
                f"Sayın {hasta.AdSoyad}, İnci Diş Kliniği ödeme makbuzunuz:\n"
                f"• İşlem: {tedavi_adi}\n"
                f"• Ödenen Tutar: {gercek_tutar:,.0f} TL ({body.odeme_yontemi})\n"
                f"• Kalan Bakiye: {kalan:,.0f} TL\n"
                f"Sağlıklı gülüşler dileriz."
            )
            wa_url = f"https://wa.me/{temiz_tel}?text={urllib.parse.quote(mesaj)}"

    return {
        "mesaj": "Ödeme kaydı işlendi.",
        "odeme_id": yeni_odeme.OdemeId,
        "whatsapp_url": wa_url,
    }


@router.get("/gelirler")
def tum_gelirler(
    db: Session = Depends(get_db),
    _: Kullanici = Depends(muhasebe_yetki),
):
    kayitlar = (
        db.query(Odeme, Hasta.AdSoyad, TedaviKatalogu.TedaviAdi)
        .join(Hasta, Odeme.HastaId == Hasta.HastaId)
        .join(HastaIslemi, Odeme.IslemId == HastaIslemi.IslemId)
        .join(TedaviKatalogu, HastaIslemi.TedaviId == TedaviKatalogu.TedaviId)
        .filter(
            Odeme.OdemeDurumu.in_(["ODENDI", "KISMI"]),
            Odeme.OdenenTutar > 0,
        )
        .order_by(Odeme.OdemeTarihi.desc())
        .all()
    )
    return [
        {
            "odeme_id": o.OdemeId,
            "hasta_adi": hasta_adi,
            "tedavi_adi": tedavi_adi,
            "odenen_tutar": float(o.OdenenTutar or 0),
            "odeme_durumu": o.OdemeDurumu,
            "odeme_yontemi": o.OdemeYontemi or "NAKIT",
            "tarih": o.OdemeTarihi.strftime("%d.%m.%Y") if o.OdemeTarihi else "",
            "saat": o.OdemeTarihi.strftime("%H:%M") if o.OdemeTarihi else "",
        }
        for o, hasta_adi, tedavi_adi in kayitlar
    ]


@router.get("/giderler")
def tum_giderler(
    db: Session = Depends(get_db),
    _: Kullanici = Depends(muhasebe_yetki),
):
    giderler = db.query(Gider).order_by(Gider.GiderTarihi.desc()).all()
    return [
        {
            "gider_id": g.GiderId,
            "aciklama": g.Aciklama,
            "tutar": float(g.Tutar or 0),
            "tarih": g.GiderTarihi.strftime("%d.%m.%Y") if g.GiderTarihi else "",
            "saat": g.GiderTarihi.strftime("%H:%M") if g.GiderTarihi else "",
        }
        for g in giderler
    ]


@router.post("/giderler")
def gider_ekle(
    body: GiderOlusturRequest,
    db: Session = Depends(get_db),
    muhasebe: Kullanici = Depends(muhasebe_yetki),
):
    yeni_gider = Gider(
        Aciklama=body.aciklama.strip(),
        Tutar=float(body.tutar),
        GiderTarihi=datetime.now(),
        KaydedenId=muhasebe.KullaniciId,
    )
    db.add(yeni_gider)
    db.commit()
    return {"mesaj": "Gider kaydedildi."}


@router.delete("/giderler/{gider_id}")
def gider_sil(
    gider_id: int,
    db: Session = Depends(get_db),
    _: Kullanici = Depends(muhasebe_yetki),
):
    gider = db.query(Gider).filter(Gider.GiderId == gider_id).first()
    if not gider:
        raise HTTPException(status_code=404, detail="Gider bulunamadı")
    db.delete(gider)
    db.commit()
    return {"mesaj": "Gider silindi."}


AY_KISA = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]


@router.get("/bakiye")
def bakiye_ozeti(
    db: Session = Depends(get_db),
    _: Kullanici = Depends(muhasebe_yetki),
):
    bugun = date.today()

    toplam_gelir = float(
        db.query(func.coalesce(func.sum(Odeme.OdenenTutar), 0))
        .filter(Odeme.OdemeDurumu.in_(["ODENDI", "KISMI"]), Odeme.OdenenTutar > 0)
        .scalar() or 0
    )
    toplam_gider = float(
        db.query(func.coalesce(func.sum(Gider.Tutar), 0)).scalar() or 0
    )

    gunluk_gelir = float(
        db.query(func.coalesce(func.sum(Odeme.OdenenTutar), 0))
        .filter(
            func.cast(Odeme.OdemeTarihi, Date) == bugun,
            Odeme.OdemeDurumu.in_(["ODENDI", "KISMI"]),
            Odeme.OdenenTutar > 0,
        )
        .scalar() or 0
    )
    gunluk_gider = float(
        db.query(func.coalesce(func.sum(Gider.Tutar), 0))
        .filter(func.cast(Gider.GiderTarihi, Date) == bugun)
        .scalar() or 0
    )

    aylik_gelir = float(
        db.query(func.coalesce(func.sum(Odeme.OdenenTutar), 0))
        .filter(
            extract("year", Odeme.OdemeTarihi) == bugun.year,
            extract("month", Odeme.OdemeTarihi) == bugun.month,
            Odeme.OdemeDurumu.in_(["ODENDI", "KISMI"]),
            Odeme.OdenenTutar > 0,
        )
        .scalar() or 0
    )
    aylik_gider = float(
        db.query(func.coalesce(func.sum(Gider.Tutar), 0))
        .filter(
            extract("year", Gider.GiderTarihi) == bugun.year,
            extract("month", Gider.GiderTarihi) == bugun.month,
        )
        .scalar() or 0
    )

    islemler = db.query(HastaIslemi).all()
    toplam_bekleyen = 0.0
    for islem in islemler:
        odenen = float(
            db.query(func.coalesce(func.sum(Odeme.OdenenTutar), 0))
            .filter(
                Odeme.IslemId == islem.IslemId,
                Odeme.OdemeDurumu.in_(["ODENDI", "KISMI"]),
            )
            .scalar() or 0
        )
        kalan = max(float(islem.ToplamTutar or 0) - odenen, 0)
        toplam_bekleyen += kalan

    son_6_ay = []
    for i in range(5, -1, -1):
        ay_index = bugun.year * 12 + (bugun.month - 1) - i
        yil = ay_index // 12
        ay = (ay_index % 12) + 1

        m_gelir = float(
            db.query(func.coalesce(func.sum(Odeme.OdenenTutar), 0))
            .filter(
                extract("year", Odeme.OdemeTarihi) == yil,
                extract("month", Odeme.OdemeTarihi) == ay,
                Odeme.OdemeDurumu.in_(["ODENDI", "KISMI"]),
                Odeme.OdenenTutar > 0,
            )
            .scalar() or 0
        )
        m_gider = float(
            db.query(func.coalesce(func.sum(Gider.Tutar), 0))
            .filter(
                extract("year", Gider.GiderTarihi) == yil,
                extract("month", Gider.GiderTarihi) == ay,
            )
            .scalar() or 0
        )
        son_6_ay.append({
            "ay": AY_KISA[ay - 1],
            "gelir": m_gelir,
            "gider": m_gider,
        })

    return {
        "toplam_gelir": toplam_gelir,
        "toplam_gider": toplam_gider,
        "net_bakiye": toplam_gelir - toplam_gider,
        "gunluk_gelir": gunluk_gelir,
        "gunluk_gider": gunluk_gider,
        "aylik_gelir": aylik_gelir,
        "aylik_gider": aylik_gider,
        "toplam_bekleyen": toplam_bekleyen,
        "son_6_ay": son_6_ay,
    }


def _tr_temizle(metin: str) -> str:
    donusum = str.maketrans("çğıöşüÇĞİÖŞÜ₺", "cgiosuCGIOSU ")
    return str(metin or "").translate(donusum)


@router.get("/odemeler/{odeme_id}/makbuz")
def odeme_makbuzu_pdf(odeme_id: int, db: Session = Depends(get_db)):
    odeme = db.query(Odeme).filter(Odeme.OdemeId == odeme_id).first()
    if not odeme:
        raise HTTPException(status_code=404, detail="Ödeme bulunamadı")

    hasta = db.query(Hasta).filter(Hasta.HastaId == odeme.HastaId).first()
    islem = db.query(HastaIslemi).filter(HastaIslemi.IslemId == odeme.IslemId).first()
    tedavi = (
        db.query(TedaviKatalogu).filter(TedaviKatalogu.TedaviId == islem.TedaviId).first()
        if islem else None
    )

    odenen_toplam = float(
        db.query(func.coalesce(func.sum(Odeme.OdenenTutar), 0))
        .filter(
            Odeme.IslemId == odeme.IslemId,
            Odeme.OdemeDurumu.in_(["ODENDI", "KISMI"]),
        )
        .scalar() or 0
    )
    toplam_islem = float(islem.ToplamTutar or 0) if islem else float(odeme.OdenenTutar or 0)
    kalan_borc = max(toplam_islem - odenen_toplam, 0.0)

    tarih_str = odeme.OdemeTarihi.strftime("%d.%m.%Y") if odeme.OdemeTarihi else "-"
    saat_str = odeme.OdemeTarihi.strftime("%H:%M") if odeme.OdemeTarihi else "-"
    hasta_adi = hasta.AdSoyad if hasta else "-"
    hasta_tel = hasta.Telefon if (hasta and hasta.Telefon) else "-"
    tedavi_adi = tedavi.TedaviAdi if tedavi else "Dis Tedavisi"
    dis_no = f"Dis #{islem.DisNumarasi}" if (islem and islem.DisNumarasi) else "Genel"

    yontem_map = {
        "NAKIT": "Nakit",
        "KART": "Kredi Karti",
        "KREDI_KARTI": "Kredi Karti",
        "HAVALE": "Havale / EFT",
        "EFT": "Havale / EFT",
    }
    yontem_str = yontem_map.get(odeme.OdemeYontemi or "NAKIT", odeme.OdemeYontemi or "Nakit")

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # 1. ÜST KURUMSAL BANT (Lacivert + Turkuaz Çizgi)
    pdf.set_fill_color(15, 23, 42)  # #0F172A
    pdf.rect(0, 0, 210, 42, "F")
    pdf.set_fill_color(13, 148, 136)  # #0D9488
    pdf.rect(0, 42, 210, 3, "F")

    # Klinik Adı & Alt Başlık
    pdf.set_xy(15, 11)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 20)
    pdf.cell(120, 10, _tr_temizle("INCI DIS KLINIGI"), ln=True)

    pdf.set_x(15)
    pdf.set_text_color(94, 234, 212)  # #5EEAD4
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(120, 6, _tr_temizle("TAHSILAT VE ODEME MAKBUZU"), ln=True)

    # Sağ Üst Makbuz No Kutusu
    pdf.set_fill_color(30, 41, 59)  # #1E293B
    pdf.rect(142, 10, 53, 22, "F")
    pdf.set_xy(142, 13)
    pdf.set_text_color(148, 163, 184)
    pdf.set_font("Helvetica", "B", 8)
    pdf.cell(53, 5, "MAKBUZ NO", align="C", ln=True)
    pdf.set_x(142)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(53, 9, f"#{odeme.OdemeId:05d}", align="C")

    # 2. HASTA & İŞLEM BİLGİ KARTLARI (Yan Yana 2 Kutu)
    y_kart = 54
    pdf.set_fill_color(248, 250, 252)  # #F8FAFC
    pdf.set_draw_color(226, 232, 240)  # #E2E8F0
    pdf.rect(15, y_kart, 87, 34, "DF")
    pdf.rect(108, y_kart, 87, 34, "DF")

    # Sol Kart: Hasta Bilgileri
    pdf.set_xy(20, y_kart + 4)
    pdf.set_text_color(13, 148, 136)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(77, 5, "HASTA BILGILERI", ln=True)

    pdf.set_x(20)
    pdf.set_text_color(15, 23, 42)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(77, 7, _tr_temizle(hasta_adi), ln=True)

    pdf.set_x(20)
    pdf.set_text_color(100, 116, 139)
    pdf.set_font("Helvetica", "", 9.5)
    pdf.cell(77, 6, _tr_temizle(f"Telefon: {hasta_tel}"), ln=True)
    pdf.set_x(20)
    pdf.cell(77, 6, _tr_temizle(f"Islem Bolgesi: {dis_no}"), ln=True)

    # Sağ Kart: Ödeme Bilgileri
    pdf.set_xy(113, y_kart + 4)
    pdf.set_text_color(13, 148, 136)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(77, 5, "MAKBUZ DETAYI", ln=True)

    pdf.set_x(113)
    pdf.set_text_color(15, 23, 42)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(77, 6.5, _tr_temizle(f"Tarih: {tarih_str}  |  Saat: {saat_str}"), ln=True)

    pdf.set_x(113)
    pdf.set_text_color(100, 116, 139)
    pdf.set_font("Helvetica", "", 9.5)
    pdf.cell(77, 6, _tr_temizle(f"Odeme Yontemi: {yontem_str}"), ln=True)
    pdf.set_x(113)
    pdf.cell(77, 6, _tr_temizle(f"Durum: {odeme.OdemeDurumu or 'ODENDI'}"), ln=True)

    # 3. TEDAVİ VE TUTAR TABLOSU
    y_tablo = 98
    pdf.set_xy(15, y_tablo)
    pdf.set_fill_color(15, 23, 42)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(95, 10, "  UYGULANAN TEDAVI / HIZMET", fill=True)
    pdf.cell(42, 10, "ODEME YONTEMI", align="C", fill=True)
    pdf.cell(43, 10, "TAHSILAT  ", align="R", fill=True, ln=True)

    pdf.set_x(15)
    pdf.set_fill_color(255, 255, 255)
    pdf.set_draw_color(226, 232, 240)
    pdf.set_text_color(15, 23, 42)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(95, 13, _tr_temizle(f"  {tedavi_adi}"), border="LB", fill=True)
    pdf.set_font("Helvetica", "", 10.5)
    pdf.cell(42, 13, _tr_temizle(yontem_str), border="B", align="C", fill=True)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(43, 13, f"{float(odeme.OdenenTutar or 0):,.2f} TL  ", border="RB", align="R", fill=True, ln=True)

    # 4. ÖZET VE TOPLAM TAHSİLAT KUTUSU
    y_ozet = 128
    pdf.set_xy(115, y_ozet)
    pdf.set_text_color(100, 116, 139)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(42, 7, "Toplam Islem Tutari:", align="L")
    pdf.set_text_color(15, 23, 42)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(38, 7, f"{toplam_islem:,.2f} TL", align="R", ln=True)

    pdf.set_x(115)
    pdf.set_text_color(100, 116, 139)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(42, 7, "Kalan Bakiye:", align="L")
    pdf.set_text_color(239, 68, 68) if kalan_borc > 0 else pdf.set_text_color(16, 185, 129)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(38, 7, f"{kalan_borc:,.2f} TL", align="R", ln=True)

    # Vurgulu Tahsilat Kutusu
    pdf.set_xy(15, y_ozet + 20)
    pdf.set_fill_color(240, 253, 250)  # #F0FDFA
    pdf.set_draw_color(13, 148, 136)   # #0D9488
    pdf.set_line_width(0.6)
    pdf.rect(15, y_ozet + 20, 180, 18, "DF")
    pdf.set_line_width(0.2)

    pdf.set_xy(21, y_ozet + 25)
    pdf.set_text_color(15, 118, 110)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(90, 8, "TAHSIL EDILEN TUTAR")

    pdf.set_text_color(15, 23, 42)
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(78, 8, f"{float(odeme.OdenenTutar or 0):,.2f} TL", align="R")

    # 5. İMZA & KAŞE ALANI
    y_imza = 205
    pdf.set_draw_color(203, 213, 225)
    pdf.line(20, y_imza + 16, 85, y_imza + 16)
    pdf.line(125, y_imza + 16, 190, y_imza + 16)

    pdf.set_text_color(100, 116, 139)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_xy(20, y_imza + 19)
    pdf.cell(65, 5, "ODEYEN (HASTA / YAKINI)", align="C")

    pdf.set_xy(125, y_imza + 19)
    pdf.cell(65, 5, "TAHSIL EDEN (KLINIK KASE / IMZA)", align="C")

    # 6. ALT BİLGİ (FOOTER)
    pdf.set_draw_color(226, 232, 240)
    pdf.line(15, 270, 195, 270)
    pdf.set_xy(15, 273)
    pdf.set_text_color(148, 163, 184)
    pdf.set_font("Helvetica", "I", 9)
    pdf.cell(
        180,
        5,
        _tr_temizle("Saglikli gulusler dileriz - Inci Dis Klinigi Yonetim Sistemi | Bilgi amacli tahsilat belgesidir."),
        align="C",
    )

    pdf_bytes = bytes(pdf.output())
    return StreamingResponse(
        BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename=makbuz_{odeme_id}.pdf"},
    )