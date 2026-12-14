"""Joylangan har bir e'lonni Google Sheets jadvaliga yozib boradi (hisobot uchun).

Railway Variables:
  GOOGLE_SHEET_ID     — jadval silkasidagi ID (docs.google.com/spreadsheets/d/<ID>/edit).
                        Bir nechta jadvalga yozish uchun vergul bilan: ID1,ID2
  GOOGLE_CREDENTIALS  — Google service account JSON faylining to'liq matni
  GOOGLE_SHEET_TAB    — varaq nomi (ixtiyoriy, standart: "Reklamalar")
Ikkalasi berilmasa — hech narsa yozilmaydi, bot odatdagidek ishlayveradi.
Jadvalni service account emailiga (…@….iam.gserviceaccount.com) "Muharrir" qilib ulashish shart.
"""
import asyncio
import datetime
import json
import logging
import os

log = logging.getLogger(__name__)

SHEET_IDS = [x for x in os.getenv("GOOGLE_SHEET_ID", "").replace(" ", "").split(",") if x]
CREDS = os.getenv("GOOGLE_CREDENTIALS", "").strip()
TAB = os.getenv("GOOGLE_SHEET_TAB", "Reklamalar").strip() or "Reklamalar"
TZ = datetime.timezone(datetime.timedelta(hours=5))  # Toshkent

HEADER = ["Sana", "Vaqt", "Buyurtma #", "Kategoriya", "Sarlavha", "Tarif (kun)",
          "Summa (so'm)", "To'lov usuli", "Mijoz", "Post silkasi"]

_gc = None
_ws: dict[str, object] = {}


def enabled() -> bool:
    return bool(SHEET_IDS and CREDS)


def _worksheet(sheet_id: str):
    global _gc
    if sheet_id not in _ws:
        import gspread
        if _gc is None:
            _gc = gspread.service_account_from_dict(json.loads(CREDS))
        sh = _gc.open_by_key(sheet_id)
        try:
            ws = sh.worksheet(TAB)
        except gspread.WorksheetNotFound:
            ws = sh.add_worksheet(TAB, rows=1000, cols=len(HEADER))
        if not ws.row_values(1):
            ws.append_row(HEADER)
        _ws[sheet_id] = ws
    return _ws[sheet_id]


def _pay_method(paid_by: str | None) -> str:
    # paid_by: "click:…", "card:…" (CardXabar), "admin:…" (qo'lda), qolgani — Payme guruhidan
    src = (paid_by or "").split(":", 1)[0].lower()
    return {"click": "Click", "card": "Karta", "admin": "Admin (qo'lda)"}.get(src, "Payme" if src else "-")


def _append(sheet_id: str, row: list) -> None:
    try:
        _worksheet(sheet_id).append_row(row, value_input_option="USER_ENTERED")
    except Exception:
        _ws.pop(sheet_id, None)  # keyingi safar qayta ulanadi
        raise


async def log_published(order: dict, link: str, user: dict | None = None) -> None:
    """Kanalga birinchi marta joylangan e'lonni jadvalga yozadi. Xato bo'lsa — faqat logga, botni to'xtatmaydi."""
    if not enabled():
        return
    d = order.get("data") or {}
    now = datetime.datetime.now(TZ)
    client = ""
    if user:
        client = ("@" + user["username"]) if user.get("username") else (user.get("full_name") or "")
    row = [
        now.strftime("%Y-%m-%d"), now.strftime("%H:%M"), order["id"],
        d.get("category", ""), str(d.get("title", ""))[:100],
        int(d.get("_days") or 1), int(order.get("amount") or 0),
        _pay_method(order.get("paid_by")), client or str(order["user_id"]), link,
    ]
    for sid in SHEET_IDS:  # bitta jadvaldagi xato boshqasiga yozishni to'xtatmaydi
        try:
            await asyncio.to_thread(_append, sid, row)
        except Exception:
            log.exception("Google Sheets'ga yozib bo'lmadi (#%s, jadval %s)", order["id"], sid)
