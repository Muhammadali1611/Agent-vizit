# -*- coding: utf-8 -*-
"""
AGENTLAR HUDUD BOTI
Har kuni soat 8:20 (Toshkent) da ikkita alohida xabar yuboradi:
SUXOY agentlari va PENO PLAST agentlari — har biri RASM (bugungi kun yashil)
va tagida bugungi hududlar matni bilan. Guruhlar: jadval_rasm.py ichidagi GURUHLAR.
Buyruqlar: /start /bugun /ertaga /hafta /stop
/start bosgan har bir odam obunachilar ro'yxatiga yoziladi (Supabase) va har kuni 8:20 da jadval oladi.
Hududlarni o'zgartirish: jadval_rasm.py ichidagi REGION qismi.
"""

import os
import sys
import asyncio
import logging
from datetime import time, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from telegram import Update, Bot
from telegram.error import Forbidden
from telegram.constants import ParseMode
from telegram.ext import Application, CommandHandler

from jadval_rasm import KUNLAR, REGION, GURUHLAR, rasm_yasash

# ============ SOZLAMALAR ============
BOT_TOKEN = os.environ.get("BOT_TOKEN", "8950532180:AAEHDGIcobPIr2gMm0zw4c9j27wa5K8BArE")

# 8:20 da xabar keladigan ID lar ro'yxati.
OLUVCHILAR = [
    7242956193,      # siz
    525237955,       # Menejer
]

# Obunachilar bazasi (Supabase). Kalit - ochiq "publishable" kalit, faqat obuna funksiyalariga ruxsat bor.
SUPABASE_URL = os.environ.get("SUPABASE_URL", "https://qzemxaplmsrraojkzidz.supabase.co")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "sb_publishable_gI375UfsdjUXFc1eAE0Qcw_etU_guDy")

SOAT, DAQIQA = 8, 20
TZ = ZoneInfo("Asia/Tashkent")
# ====================================

logging.basicConfig(level=logging.INFO)


def kun_nomi(offset=0):
    return KUNLAR[(datetime.now(TZ) + timedelta(days=offset)).weekday()]


def sana(offset=0):
    return (datetime.now(TZ) + timedelta(days=offset)).strftime("%d.%m.%Y")


def matn(kun, sana_txt, guruh, agentlar):
    bosh = f"<b>{guruh} | {kun.upper()} | {sana_txt}</b>\n"
    if kun == "Juma":
        return bosh + "\nBugun dam olish kuni."
    qator = [bosh + f"Bugungi {guruh.lower()} agentlari hududi:", ""]
    for i, ag in enumerate(agentlar, 1):
        qator.append(f"{i}. <b>{ag}</b> — {REGION[ag].get(kun, '-')}")
    return "\n".join(qator)


async def rasm_yubor(bot, chat_id, offset=0):
    kun, s = kun_nomi(offset), sana(offset)
    for guruh, agentlar in GURUHLAR:
        await bot.send_photo(chat_id=chat_id, photo=rasm_yasash(kun, s, agentlar, guruh),
                             caption=matn(kun, s, guruh, agentlar), parse_mode=ParseMode.HTML)


async def _rpc(nom, params=None):
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.post(f"{SUPABASE_URL}/rest/v1/rpc/{nom}", json=params or {},
                         headers={"apikey": SUPABASE_KEY, "Authorization": f"Bearer {SUPABASE_KEY}"})
        r.raise_for_status()
        return r.json() if r.content else None


async def obunachilar():
    """Bazadagi obunachilar + OLUVCHILAR (baza ishlamasa ham shu ikkisiga boradi)."""
    royxat = list(OLUVCHILAR)
    try:
        for cid in await _rpc("agent_vizit_royxat"):
            if int(cid) not in royxat:
                royxat.append(int(cid))
    except Exception as e:
        logging.warning("Obunachilar ro'yxatini olib bo'lmadi: %s", e)
    return royxat


async def start(update, context):
    u = update.effective_user
    ism = " ".join(x for x in [u.first_name, u.last_name] if x) if u else ""
    if u and u.username:
        ism += f" (@{u.username})"
    try:
        await _rpc("agent_vizit_obuna", {"p_chat_id": update.effective_chat.id, "p_ism": ism})
        holat = "Siz obuna bo'ldingiz. Har kuni soat 8:20 da agentlar hudud jadvali sizga keladi."
    except Exception as e:
        logging.warning("Obuna yozilmadi: %s", e)
        holat = "Obunani yozib bo'lmadi, birozdan keyin /start ni qayta bosing."
    await update.message.reply_text(
        "Assalomu alaykum! Bu - agentlar hudud jadvali boti.\n\n"
        f"{holat}\n\n"
        "Buyruqlar:\n/bugun - bugungi jadval\n/ertaga - ertangi jadval\n/hafta - haftalik jadval\n"
        "/stop - kunlik xabarni to'xtatish",
    )
    await rasm_yubor(context.bot, update.effective_chat.id, 0)


async def stop(update, context):
    try:
        await _rpc("agent_vizit_bekor", {"p_chat_id": update.effective_chat.id})
    except Exception as e:
        logging.warning("Obuna bekor qilinmadi: %s", e)
    await update.message.reply_text("Kunlik xabar to'xtatildi. Qayta yoqish uchun /start bosing.")


async def bugun(update, context):
    await rasm_yubor(context.bot, update.effective_chat.id, 0)


async def ertaga(update, context):
    await rasm_yubor(context.bot, update.effective_chat.id, 1)


async def hafta(update, context):
    for guruh, agentlar in GURUHLAR:
        await context.bot.send_photo(chat_id=update.effective_chat.id,
                                     photo=rasm_yasash(None, None, agentlar, guruh),
                                     caption=f"{guruh} agentlari haftalik hudud jadvali")


async def hammaga_yubor(bot, oluvchilar):
    for oluvchi in oluvchilar:
        try:
            await rasm_yubor(bot, oluvchi, 0)
        except Forbidden as e:
            # Botni bloklagan bo'lsa - ro'yxatdan chiqaramiz
            logging.warning("Bot bloklangan (%s): %s", oluvchi, e)
            if oluvchi not in OLUVCHILAR:
                try:
                    await _rpc("agent_vizit_bekor", {"p_chat_id": oluvchi})
                except Exception:
                    pass
        except Exception as e:
            logging.warning("Xabar yuborilmadi (%s): %s", oluvchi, e)


async def kunlik_yuborish(context):
    await hammaga_yubor(context.bot, await obunachilar())


async def bir_marta_yuborish(oluvchilar):
    """Railway cron (har kuni 8:20) uchun: rasmni yuboradi va dastur tugaydi."""
    async with Bot(BOT_TOKEN) as bot:
        await hammaga_yubor(bot, oluvchilar if oluvchilar is not None else await obunachilar())
    logging.info("Kunlik jadval yuborildi, dastur tugadi.")


def main():
    # 1) Cron rejimi: faqat 8:20 xabarini yuborib chiqib ketadi
    if "--send-today" in sys.argv or os.environ.get("BOT_MODE") == "send":
        asyncio.run(bir_marta_yuborish(None))
        return
    # Test: faqat birinchi oluvchiga (sizga) yuboradi
    if "--test" in sys.argv:
        asyncio.run(bir_marta_yuborish(OLUVCHILAR[:1]))
        return

    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("bugun", bugun))
    app.add_handler(CommandHandler("ertaga", ertaga))
    app.add_handler(CommandHandler("hafta", hafta))
    app.add_handler(CommandHandler("stop", stop))

    domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN")
    if domain:
        # 2) Webhook rejimi (Railway, "uxlash" yoqilgan). 8:20 xabarini cron servis yuboradi.
        url_path = "tg-" + BOT_TOKEN.split(":")[0]
        secret = BOT_TOKEN.split(":")[-1][:32].replace("-", "_")
        logging.info("Bot webhook rejimida: https://%s/%s", domain, url_path)
        app.run_webhook(
            listen="0.0.0.0",
            port=int(os.environ.get("PORT", "8080")),
            url_path=url_path,
            webhook_url=f"https://{domain}/{url_path}",
            secret_token=secret,
            allowed_updates=Update.ALL_TYPES,
        )
    else:
        # 3) Lokal/oddiy rejim: polling + 8:20 dagi avtomatik yuborish
        app.job_queue.run_daily(kunlik_yuborish, time=time(hour=SOAT, minute=DAQIQA, tzinfo=TZ), name="kunlik_jadval")
        logging.info("Bot ishga tushdi. Kunlik yuborish: %02d:%02d (Toshkent)", SOAT, DAQIQA)
        app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
