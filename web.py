import asyncio
import hashlib
import hmac
import json
import logging
import os
import time
from pathlib import Path
from urllib.parse import parse_qsl

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

load_dotenv()
logging.basicConfig(level=logging.INFO)
BASE_DIR = Path(__file__).resolve().parent
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()

app = FastAPI(title="Chess Arena API", version="0.1.0")

# Start the Telegram bot polling process alongside the web server.
_bot_task = None

@app.on_event("startup")
async def start_bot():
    global _bot_task
    if BOT_TOKEN:
        async def runner():
            from bot import main as bot_main
            await bot_main()
        _bot_task = asyncio.create_task(runner())
        logging.info("Telegram bot polling task started.")
    else:
        logging.warning("BOT_TOKEN is not configured; web app will run without bot polling.")

@app.on_event("shutdown")
async def stop_bot():
    if _bot_task:
        _bot_task.cancel()
        try:
            await _bot_task
        except asyncio.CancelledError:
            pass

def validate_telegram_init_data(init_data: str) -> dict:
    if not BOT_TOKEN:
        raise HTTPException(status_code=503, detail="Bot is not configured")
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = pairs.pop("hash", None)
    if not received_hash:
        raise HTTPException(status_code=401, detail="Missing Telegram signature")
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    calculated = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calculated, received_hash):
        raise HTTPException(status_code=401, detail="Invalid Telegram signature")
    auth_date = int(pairs.get("auth_date", "0") or "0")
    if auth_date and time.time() - auth_date > 86400:
        raise HTTPException(status_code=401, detail="Telegram session expired")
    user = {}
    if pairs.get("user"):
        try:
            user = json.loads(pairs["user"])
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="Invalid user payload")
    return {"user": user, "auth_date": auth_date}

@app.get("/health")
async def health():
    return {"ok": True, "service": "Chess Arena"}

@app.post("/api/telegram-auth")
async def telegram_auth(request: Request):
    body = await request.json()
    init_data = body.get("initData", "")
    if not init_data:
        raise HTTPException(status_code=400, detail="initData is required")
    result = validate_telegram_init_data(init_data)
    return JSONResponse({"ok": True, **result})

@app.get("/")
async def index():
    return FileResponse(BASE_DIR / "index.html")

app.mount("/", StaticFiles(directory=BASE_DIR, html=True), name="static")
