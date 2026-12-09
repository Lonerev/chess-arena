import os
from contextlib import asynccontextmanager
from pathlib import Path

from aiogram import Bot, Dispatcher, Router
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "secret").strip()
PUBLIC_URL = os.getenv("PUBLIC_URL", "").strip()

if not BOT_TOKEN:
    raise RuntimeError("Не задана переменная BOT_TOKEN")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
router = Router()
dp.include_router(router)


def build_menu_keyboard() -> InlineKeyboardMarkup:
    webapp_url = f"{PUBLIC_URL.rstrip('/')}/" if PUBLIC_URL else "https://example.com/"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Открыть Chess Arena",
                    web_app=WebAppInfo(url=webapp_url),
                )
            ]
        ]
    )


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    await message.answer(
        "<b>Chess Arena</b> — запускай мини-приложение кнопкой ниже.",
        parse_mode="HTML",
        reply_markup=build_menu_keyboard(),
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    if PUBLIC_URL and PUBLIC_URL.startswith("https://") and "example.com" not in PUBLIC_URL:
        try:
            webhook_url = f"{PUBLIC_URL.rstrip('/')}/webhook/{WEBHOOK_SECRET}"
            await bot.set_webhook(url=webhook_url)
        except Exception as err:
            print(f"Webhook setup warning: {err}")
    try:
        yield
    finally:
        await bot.session.close()


app = FastAPI(title="Chess Arena", lifespan=lifespan)

BASE_DIR = Path(__file__).resolve().parent
if (BASE_DIR / "static").exists():
    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.get("/", response_class=HTMLResponse)
async def mini_app_home() -> HTMLResponse:
    index_file = BASE_DIR / "index.html"
    if index_file.exists():
        return HTMLResponse(content=index_file.read_text(encoding="utf-8"))
    return HTMLResponse(content="<h1>Chess Arena</h1><p>Сервер запущен.</p>", status_code=200)


@app.post("/webhook/{secret}")
async def telegram_webhook(secret: str, request: Request) -> JSONResponse:
    if secret != WEBHOOK_SECRET:
        return JSONResponse(status_code=403, content={"ok": False})
    data = await request.json()
    await dp.feed_raw_update(bot=bot, update=data)
    return JSONResponse(content={"ok": True})
