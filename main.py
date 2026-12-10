import os
import asyncio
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
from storage import Storage, ADMIN_IDS

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
PUBLIC_URL = os.getenv("PUBLIC_URL", "https://chess-arena-qs9s.onrender.com").rstrip("/")

app = FastAPI()
bot = Bot(token=BOT_TOKEN) if BOT_TOKEN else None
dp = Dispatcher()
store = Storage()


@app.get("/", response_class=HTMLResponse)
async def serve_index():
    with open("index.html", "r", encoding="utf-8") as f:
        html = f.read()
    return HTMLResponse(
        content=html,
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@app.post("/api/profile/sync")
async def sync_profile(request: Request):
    data = await request.json()
    uid = str(data.get("id") or "guest")
    p = store.ensure_profile(
        uid,
        name=str(data.get("name") or "Игрок"),
        username=str(data.get("username") or ""),
        photo_url=str(data.get("photo_url") or ""),
    )
    return JSONResponse(p)


@app.post("/api/profile/result")
async def record_result(request: Request):
    data = await request.json()
    uid = str(data.get("id") or "guest")
    p = store.ensure_profile(
        uid,
        name=str(data.get("name") or "Игрок"),
        username=str(data.get("username") or ""),
        photo_url=str(data.get("photo_url") or ""),
    )
    if p.get("banned"):
        return JSONResponse({"ok": False, "error": "Аккаунт заблокирован"}, status_code=403)

    raw = store.profiles[uid]
    outcome = data.get("outcome")
    opponent = str(data.get("opponent") or "Соперник")
    tc = str(data.get("tc") or "3|2")
    reason = str(data.get("reason") or "")
    moves_count = int(data.get("moves_count") or 0)

    if outcome in ("win", "loss", "draw"):
        raw["games"] = int(raw.get("games", 0)) + 1
        if outcome == "win":
            raw["wins"] = int(raw.get("wins", 0)) + 1
            raw["rating"] = min(3500, int(raw.get("rating", 1200)) + 12)
        elif outcome == "loss":
            raw["losses"] = int(raw.get("losses", 0)) + 1
            raw["rating"] = max(100, int(raw.get("rating", 1200)) - 10)
        elif outcome == "draw":
            raw["draws"] = int(raw.get("draws", 0)) + 1

        raw["recent_games"].insert(
            0,
            {
                "id": uuid.uuid4().hex[:8],
                "opponent": opponent,
                "tc": tc,
                "outcome": outcome,
                "reason": reason,
                "moves_count": moves_count,
            },
        )
        raw["recent_games"] = raw["recent_games"][:20]
        store.save()

    return JSONResponse(store.ensure_profile(uid))


@app.get("/api/leaderboard")
async def leaderboard():
    items = []
    for p in store.profiles.values():
        if p.get("banned"):
            continue
        items.append(
            {
                "id": p["id"],
                "name": p.get("name") or "Игрок",
                "username": p.get("username") or "",
                "rating": int(p.get("rating", 1200)),
                "games": int(p.get("games", 0)),
                "wins": int(p.get("wins", 0)),
                "losses": int(p.get("losses", 0)),
                "draws": int(p.get("draws", 0)),
            }
        )
    items.sort(key=lambda x: (x["rating"], x["wins"]), reverse=True)
    return JSONResponse({"ok": True, "leaders": items[:30]})


@app.get("/api/admin/overview")
async def admin_overview(admin_id: str):
    if str(admin_id) not in ADMIN_IDS:
        return JSONResponse({"ok": False, "error": "Нет доступа"}, status_code=403)
    users_list = sorted(
        store.profiles.values(),
        key=lambda x: int(x.get("rating", 1200)),
        reverse=True,
    )
    return JSONResponse(
        {
            "ok": True,
            "total_users": len(store.profiles),
            "active_rooms": len(store.rooms),
            "total_challenges": len(store.challenges),
            "users": users_list[:60],
        }
    )


@app.post("/api/admin/user")
async def admin_edit_user(request: Request):
    data = await request.json()
    if str(data.get("admin_id")) not in ADMIN_IDS:
        return JSONResponse({"ok": False, "error": "Нет доступа"}, status_code=403)
    target_id = str(data.get("target_id") or "").strip()
    if not target_id:
        return JSONResponse({"ok": False, "error": "Укажи ID"}, status_code=400)

    updated = store.adjust_stats(
        target_id=target_id,
        rating=data["rating"] if data.get("rating") not in (None, "") else None,
        games_delta=int(data.get("games_delta") or 0),
        wins_delta=int(data.get("wins_delta") or 0),
        losses_delta=int(data.get("losses_delta") or 0),
        draws_delta=int(data.get("draws_delta") or 0),
        banned=data.get("banned") if isinstance(data.get("banned"), bool) else None,
        reset_stats=bool(data.get("reset_stats")),
    )
    return JSONResponse({"ok": True, "user": updated})


@app.post("/api/admin/broadcast")
async def admin_broadcast(request: Request):
    data = await request.json()
    if str(data.get("admin_id")) not in ADMIN_IDS:
        return JSONResponse({"ok": False, "error": "Нет доступа"}, status_code=403)
    text = str(data.get("text") or "").strip()
    if not text:
        return JSONResponse({"ok": False, "error": "Текст рассылки пуст"}, status_code=400)
    if not bot:
        return JSONResponse({"ok": False, "error": "BOT_TOKEN не задан"}, status_code=400)

    sent = 0
    failed = 0
    for uid, p in store.profiles.items():
        if p.get("banned") or not uid.isdigit():
            continue
        try:
            await bot.send_message(chat_id=int(uid), text=text)
            sent += 1
            await asyncio.sleep(0.03)
        except Exception:
            failed += 1

    return JSONResponse({"ok": True, "sent": sent, "failed": failed})


@app.post("/api/challenge/send")
async def send_challenge(request: Request):
    data = await request.json()
    from_id = str(data.get("from_id") or "")
    to_id = str(data.get("to_id") or "").strip()
    tc = str(data.get("tc") or "3|2")
    if not from_id or not to_id:
        return JSONResponse({"ok": False, "error": "Не указан соперник"}, status_code=400)

    sender = store.ensure_profile(
        from_id,
        name=str(data.get("from_name") or "Игрок"),
        username=str(data.get("from_username") or ""),
        photo_url=str(data.get("photo_url") or ""),
    )
    if sender.get("banned"):
        return JSONResponse({"ok": False, "error": "Аккаунт заблокирован"}, status_code=403)

    ch = store.new_challenge(from_id, to_id, tc)
    return JSONResponse({"ok": True, "challenge": ch})


@app.get("/api/challenges/{user_id}")
async def get_challenges(user_id: str):
    uid = str(user_id)
    incoming = [c for c in store.challenges.values() if c["to_id"] == uid and c["status"] == "pending"]
    outgoing = [c for c in store.challenges.values() if c["from_id"] == uid][-10:]
    return JSONResponse({"incoming": incoming, "outgoing": outgoing})


@app.post("/api/challenge/{challenge_id}/respond")
async def respond_challenge(challenge_id: str, request: Request):
    data = await request.json()
    action = data.get("action")
    ch = store.challenges.get(challenge_id)
    if not ch:
        return JSONResponse({"ok": False, "error": "Запрос не найден"}, status_code=404)

    ch["status"] = "accepted" if action == "accept" else "declined"
    if action == "accept":
        store.link_friends(ch["from_id"], ch["to_id"])
        store.ensure_room(ch["room_id"], ch["tc"])
    store.save()
    return JSONResponse({"ok": True, "challenge": ch})


@app.post("/api/room/{room_id}/join")
async def join_room(room_id: str, request: Request):
    data = await request.json()
    uid = str(data.get("user_id") or f"u-{uuid.uuid4().hex[:6]}")
    name = str(data.get("name") or "Игрок")
    username = str(data.get("username") or "")
    photo_url = str(data.get("photo_url") or "")
    prof = store.ensure_profile(uid, name, username, photo_url)
    if prof.get("banned"):
        return JSONResponse({"ok": False, "error": "Аккаунт заблокирован"}, status_code=403)

    room = store.ensure_room(room_id)
    players = room["players"]
    role = "spectator"

    if players["w"] and players["w"]["id"] == uid:
        players["w"]["name"] = name
        players["w"]["username"] = username
        role = "w"
    elif players["b"] and players["b"]["id"] == uid:
        players["b"]["name"] = name
        players["b"]["username"] = username
        role = "b"
    elif players["w"] is None:
        players["w"] = {"id": uid, "name": name, "username": username}
        role = "w"
    elif players["b"] is None:
        players["b"] = {"id": uid, "name": name, "username": username}
        role = "b"

    if players["w"] and players["b"]:
        store.link_friends(players["w"]["id"], players["b"]["id"])

    return JSONResponse({"role": role, "room": room})


@app.get("/api/room/{room_id}")
async def get_room(room_id: str):
    return JSONResponse(store.ensure_room(room_id))


@app.post("/api/room/{room_id}/move")
async def post_move(room_id: str, request: Request):
    data = await request.json()
    room = store.ensure_room(room_id)
    room["lastMove"] = data.get("move")
    room["moveSeq"] = int(room.get("moveSeq", 0)) + 1
    room["turn"] = data.get("turn", "w")
    return JSONResponse({"ok": True, "moveSeq": room["moveSeq"]})


@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    u = message.from_user
    if u:
        store.ensure_profile(
            str(u.id),
            name=u.full_name or u.first_name or "Игрок",
            username=u.username or "",
        )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Открыть Chess Arena", web_app=WebAppInfo(url=f"{PUBLIC_URL}/"))]
        ]
    )
    await message.answer(
        "Chess Arena — выбирай время и соперника (бот, друг или локально), поднимайся в рейтинге и играй.",
        reply_markup=kb,
    )


@dp.inline_query()
async def inline_game_invite(inline_query: types.InlineQuery):
    sender = inline_query.from_user.first_name or "Игрок"
    username = f" (@{inline_query.from_user.username})" if inline_query.from_user.username else ""

    presets = [
        ("bullet", "Bullet (1|0)", "1|0", "1 мин + 0 сек"),
        ("blitz", "Blitz (3|2)", "3|2", "3 мин + 2 сек"),
        ("rapid", "Rapid (10|5)", "10|5", "10 мин + 5 сек"),
    ]

    q = (inline_query.query or "").strip()
    if "+" in q or "|" in q:
        sep = "+" if "+" in q else "|"
        parts = [p.strip() for p in q.split(sep)]
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            m, s = int(parts[0]), int(parts[1])
            presets.insert(0, ("custom", f"Своя партия ({m}|{s})", f"{m}|{s}", f"{m} мин + {s} сек"))

    results = []
    for key, title, tc, desc in presets:
        room_id = f"r-{uuid.uuid4().hex[:7]}"
        store.ensure_room(room_id, tc)
        game_url = f"{PUBLIC_URL}/?room={room_id}&tc={tc}"

        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="Присоединиться", web_app=WebAppInfo(url=game_url))]
            ]
        )

        text = f"{sender}{username} вызывает на партию в шахматы.\nФормат: {title} ({desc})"
        results.append(
            InlineQueryResultArticle(
                id=f"{key}-{room_id}",
                title=title,
                description=desc,
                input_message_content=InputTextMessageContent(message_text=text),
                reply_markup=kb,
            )
        )

    await inline_query.answer(results, cache_time=1, is_personal=True)


@app.post("/webhook")
async def telegram_webhook(request: Request):
    if not bot:
        return {"ok": False}
    update_data = await request.json()
    update = types.Update.model_validate(update_data)
    await dp.feed_update(bot, update)
    return {"ok": True}


@app.on_event("startup")
async def on_startup():
    if bot and BOT_TOKEN and PUBLIC_URL.startswith("https://"):
        await bot.set_webhook(f"{PUBLIC_URL}/webhook")


@app.on_event("shutdown")
async def on_shutdown():
    if bot:
        await bot.session.close()
