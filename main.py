import os
import json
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
ADMIN_IDS = {"6547342820"}
DATA_FILE = "chess_data.json"

app = FastAPI()
bot = Bot(token=BOT_TOKEN) if BOT_TOKEN else None
dp = Dispatcher()

rooms: dict[str, dict] = {}
profiles: dict[str, dict] = {}
challenges: dict[str, dict] = {}


def load_data():
    global profiles, challenges
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                raw = json.load(f)
                profiles = raw.get("profiles", {})
                challenges = raw.get("challenges", {})
        except Exception:
            pass


def save_data():
    try:
        tmp = DATA_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"profiles": profiles, "challenges": challenges}, f, ensure_ascii=False, indent=2)
        os.replace(tmp, DATA_FILE)
    except Exception:
        pass


load_data()


def ensure_profile(user_id: str, name: str = "Игрок", username: str = "", photo_url: str = "") -> dict:
    uid = str(user_id)
    p = profiles.get(uid)
    if not p:
        p = {
            "id": uid,
            "name": name or "Игрок",
            "username": username.lstrip("@") if username else "",
            "photo_url": photo_url or "",
            "rating": 1200,
            "games": 0,
            "wins": 0,
            "losses": 0,
            "draws": 0,
            "friends": [],
            "recent_games": [],
            "banned": False,
        }
        profiles[uid] = p
        save_data()
    else:
        changed = False
        if name and name != "Игрок" and p.get("name") != name:
            p["name"] = name
            changed = True
        if username and p.get("username") != username.lstrip("@"):
            p["username"] = username.lstrip("@")
            changed = True
        if photo_url and p.get("photo_url") != photo_url:
            p["photo_url"] = photo_url
            changed = True
        if changed:
            save_data()
    p["is_admin"] = uid in ADMIN_IDS
    return p


def link_friends(a_id: str, b_id: str):
    if not a_id or not b_id or a_id == b_id:
        return
    pa = ensure_profile(a_id)
    pb = ensure_profile(b_id)
    if not any(f["id"] == b_id for f in pa["friends"]):
        pa["friends"].append({"id": b_id, "name": pb["name"], "username": pb["username"]})
    if not any(f["id"] == a_id for f in pb["friends"]):
        pb["friends"].append({"id": a_id, "name": pa["name"], "username": pa["username"]})
    save_data()


def ensure_room(room_id: str, tc: str = "3|2") -> dict:
    return rooms.setdefault(
        room_id,
        {
            "id": room_id,
            "tc": tc,
            "players": {"w": None, "b": None},
            "lastMove": None,
            "moveSeq": 0,
            "turn": "w",
        },
    )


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
    p = ensure_profile(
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
    outcome = data.get("outcome")
    opponent = str(data.get("opponent") or "Соперник")
    tc = str(data.get("tc") or "3|2")
    reason = str(data.get("reason") or "")
    moves_count = int(data.get("moves_count") or 0)

    p = ensure_profile(
        uid,
        name=str(data.get("name") or "Игрок"),
        username=str(data.get("username") or ""),
        photo_url=str(data.get("photo_url") or ""),
    )

    if outcome in ("win", "loss", "draw"):
        p["games"] += 1
        if outcome == "win":
            p["wins"] += 1
            p["rating"] = min(3000, p["rating"] + 12)
        elif outcome == "loss":
            p["losses"] += 1
            p["rating"] = max(400, p["rating"] - 10)
        elif outcome == "draw":
            p["draws"] += 1

        p["recent_games"].insert(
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
        p["recent_games"] = p["recent_games"][:20]
        save_data()

    return JSONResponse(p)


@app.get("/api/admin/overview")
async def admin_overview(admin_id: str):
    if str(admin_id) not in ADMIN_IDS:
        return JSONResponse({"ok": False, "error": "Нет доступа"}, status_code=403)
    users_list = sorted(profiles.values(), key=lambda x: x.get("rating", 1200), reverse=True)
    return JSONResponse(
        {
            "ok": True,
            "total_users": len(profiles),
            "active_rooms": len(rooms),
            "total_challenges": len(challenges),
            "users": users_list[:50],
        }
    )


@app.post("/api/admin/user")
async def admin_edit_user(request: Request):
    data = await request.json()
    if str(data.get("admin_id")) not in ADMIN_IDS:
        return JSONResponse({"ok": False, "error": "Нет доступа"}, status_code=403)
    target_id = str(data.get("target_id") or "")
    if not target_id:
        return JSONResponse({"ok": False, "error": "Укажи ID"}, status_code=400)
    p = ensure_profile(target_id)
    if "rating" in data and data["rating"] is not None:
        p["rating"] = max(100, min(3500, int(data["rating"])))
    if "reset_stats" in data and data["reset_stats"]:
        p["games"] = 0
        p["wins"] = 0
        p["losses"] = 0
        p["draws"] = 0
        p["recent_games"] = []
    save_data()
    return JSONResponse({"ok": True, "user": p})


@app.post("/api/challenge/send")
async def send_challenge(request: Request):
    data = await request.json()
    from_id = str(data.get("from_id") or "")
    to_id = str(data.get("to_id") or "").strip().lstrip("@")
    tc = str(data.get("tc") or "3|2")
    if not from_id or not to_id:
        return JSONResponse({"ok": False, "error": "Не указан соперник"}, status_code=400)

    sender = ensure_profile(
        from_id,
        name=str(data.get("from_name") or "Игрок"),
        username=str(data.get("from_username") or ""),
        photo_url=str(data.get("photo_url") or ""),
    )

    resolved_to = to_id
    if to_id not in profiles:
        for pid, prof in profiles.items():
            if prof.get("username", "").lower() == to_id.lower():
                resolved_to = pid
                break

    ensure_profile(resolved_to, name=f"Игрок {resolved_to}")
    link_friends(from_id, resolved_to)

    room_id = f"r-{uuid.uuid4().hex[:7]}"
    ensure_room(room_id, tc)

    ch_id = f"ch-{uuid.uuid4().hex[:8]}"
    ch = {
        "id": ch_id,
        "from_id": from_id,
        "from_name": sender["name"],
        "to_id": resolved_to,
        "tc": tc,
        "room_id": room_id,
        "status": "pending",
    }
    challenges[ch_id] = ch
    save_data()
    return JSONResponse({"ok": True, "challenge": ch})


@app.get("/api/challenges/{user_id}")
async def get_challenges(user_id: str):
    uid = str(user_id)
    incoming = [c for c in challenges.values() if c["to_id"] == uid and c["status"] == "pending"]
    outgoing = [c for c in challenges.values() if c["from_id"] == uid][-10:]
    return JSONResponse({"incoming": incoming, "outgoing": outgoing})


@app.post("/api/challenge/{challenge_id}/respond")
async def respond_challenge(challenge_id: str, request: Request):
    data = await request.json()
    action = data.get("action")
    ch = challenges.get(challenge_id)
    if not ch:
        return JSONResponse({"ok": False, "error": "Запрос не найден"}, status_code=404)

    ch["status"] = "accepted" if action == "accept" else "declined"
    if action == "accept":
        link_friends(ch["from_id"], ch["to_id"])
        ensure_room(ch["room_id"], ch["tc"])
    save_data()
    return JSONResponse({"ok": True, "challenge": ch})


@app.post("/api/room/{room_id}/join")
async def join_room(room_id: str, request: Request):
    data = await request.json()
    uid = str(data.get("user_id") or f"u-{uuid.uuid4().hex[:6]}")
    name = str(data.get("name") or "Игрок")
    username = str(data.get("username") or "")
    photo_url = str(data.get("photo_url") or "")
    ensure_profile(uid, name, username, photo_url)

    room = ensure_room(room_id)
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
        link_friends(players["w"]["id"], players["b"]["id"])

    return JSONResponse({"role": role, "room": room})


@app.get("/api/room/{room_id}")
async def get_room(room_id: str):
    return JSONResponse(ensure_room(room_id))


@app.post("/api/room/{room_id}/move")
async def post_move(room_id: str, request: Request):
    data = await request.json()
    room = ensure_room(room_id)
    room["lastMove"] = data.get("move")
    room["moveSeq"] = int(room.get("moveSeq", 0)) + 1
    room["turn"] = data.get("turn", "w")
    return JSONResponse({"ok": True, "moveSeq": room["moveSeq"]})


@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    u = message.from_user
    if u:
        ensure_profile(str(u.id), name=u.full_name or u.first_name or "Игрок", username=u.username or "")
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Открыть Chess Arena", web_app=WebAppInfo(url=f"{PUBLIC_URL}/"))]
        ]
    )
    await message.answer(
        "Chess Arena готова к запуску. Выбирай режим, таймер, отправляй вызовы друзьям и настраивай стиль.",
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
        ensure_room(room_id, tc)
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
