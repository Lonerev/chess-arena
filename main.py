import os
import uuid
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from aiogram import Bot, Dispatcher, types
from aiogram.filters import CommandStart
from aiogram.types import (
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    WebAppInfo,
    InlineQueryResultArticle,
    InputTextMessageContent,
)

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
PUBLIC_URL = os.getenv("PUBLIC_URL", "https://chess-arena-qs9s.onrender.com").rstrip("/")

app = FastAPI()
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# Простое хранилище комнат в памяти (для бесплатного Render подойдёт для тестов и игр с друзьями)
rooms: dict[str, dict] = {}


@app.get("/", response_class=HTMLResponse)
async def serve_index():
    with open("index.html", "r", encoding="utf-8") as f:
        return f.read()


@app.get("/api/room/{room_id}")
async def get_room(room_id: str):
    room = rooms.setdefault(room_id, {"lastMove": None, "turn": "w"})
    return JSONResponse(room)


@app.post("/api/room/{room_id}/move")
async def post_move(room_id: str, request: Request):
    data = await request.json()
    room = rooms.setdefault(room_id, {"lastMove": None, "turn": "w"})
    room["lastMove"] = data.get("move")
    room["turn"] = data.get("turn", "w")
    return JSONResponse({"ok": True})


@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Открыть Chess Arena",
                    web_app=WebAppInfo(url=f"{PUBLIC_URL}/"),
                )
            ]
        ]
    )
    await message.answer(
        "Добро пожаловать в **Chess Arena**. Выбирай режим, контроль времени и стиль доски:",
        reply_markup=kb,
        parse_mode="Markdown",
    )


@dp.inline_query()
async def inline_game_invite(inline_query: types.InlineQuery):
    sender = inline_query.from_user.first_name or "Игрок"
    username = f" (@{inline_query.from_user.username})" if inline_query.from_user.username else ""

    presets = [
        ("bullet", "Bullet (1|0)", "1|0", "Таймер: 1 мин + 0 сек. Случайный цвет."),
        ("blitz", "Blitz (3|2)", "3|2", "Таймер: 3 мин + 2 сек. Случайный цвет."),
        ("rapid", "Rapid (10|5)", "10|5", "Таймер: 10 мин + 5 сек. Случайный цвет."),
    ]

    results = []
    for key, title, tc, desc in presets:
        room_id = f"r-{uuid.uuid4().hex[:7]}"
        rooms.setdefault(room_id, {"lastMove": None, "turn": "w"})
        game_url = f"{PUBLIC_URL}/?room={room_id}&tc={tc}"

        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="Присоединиться",
                        web_app=WebAppInfo(url=game_url),
                    )
                ]
            ]
        )

        text = (
            f"Пользователь **{sender}**{username} хочет сыграть в шахматы.\n\n"
            f"Формат: **{title}**\n"
            f"{desc}\n\n"
            f"Нажмите кнопку ниже, чтобы войти в игру."
        )

        results.append(
            InlineQueryResultArticle(
                id=f"{key}-{room_id}",
                title=title,
                description=desc,
                input_message_content=InputTextMessageContent(
                    message_text=text,
                    parse_mode="Markdown",
                ),
                reply_markup=kb,
            )
        )

    await inline_query.answer(results, cache_time=1, is_personal=True)


@app.post("/webhook")
async def telegram_webhook(request: Request):
    update_data = await request.json()
    update = types.Update.model_validate(update_data)
    await dp.feed_update(bot, update)
    return {"ok": True}


@app.on_event("startup")
async def on_startup():
    if BOT_TOKEN and PUBLIC_URL.startswith("https://"):
        await bot.set_webhook(f"{PUBLIC_URL}/webhook")


@app.on_event("shutdown")
async def on_shutdown():
    await bot.session.close()
