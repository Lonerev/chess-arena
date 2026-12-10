import asyncio
import logging
import os

from aiogram import Bot, Dispatcher, Router
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(level=logging.INFO)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip()

router = Router()

def main_keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="♟ Играть в Chess Arena", web_app=WebAppInfo(url=WEBAPP_URL))]
    ])

@router.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "♞ <b>Добро пожаловать в Chess Arena!</b>\n\n"
        "Твоя шахматная арена уже ждёт. Нажми кнопку ниже, чтобы открыть игру прямо в Telegram.",
        reply_markup=main_keyboard(),
        parse_mode="HTML"
    )

@router.message(Command("play"))
async def play(message: Message):
    await message.answer("Открывай шахматную арену:", reply_markup=main_keyboard())

@router.message()
async def fallback(message: Message):
    await message.answer("Чтобы открыть игру, отправь /start или нажми /play.")

async def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is missing. Add it to the .env file.")
    if not WEBAPP_URL.startswith("https://"):
        raise RuntimeError("WEBAPP_URL must be a public HTTPS URL for Telegram Mini Apps.")
    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()
    dp.include_router(router)
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()

if __name__ == "__main__":
    asyncio.run(main())
