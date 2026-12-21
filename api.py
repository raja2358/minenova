import sqlite3
import os
import hmac
import hashlib
import json
import time
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from urllib.parse import parse_qsl
from fastapi.middleware.cors import CORSMiddleware
load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
app = FastAPI(title="MineNova API")
if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN missing in .env")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://raja2358.github.io",
        "http://localhost:5500",
        "http://127.0.0.1:5500"
    ],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)
DB_NAME = "minenova.db"
def verify_telegram_data(init_data: str):
    if not init_data:
        raise HTTPException(status_code=401, detail="Telegram data missing")

    try:
        data = dict(parse_qsl(init_data, strict_parsing=True))
        received_hash = data.pop("hash")

        auth_date = int(data.get("auth_date", "0"))

        if time.time() - auth_date > 86400:
            raise HTTPException(status_code=401, detail="Telegram data expired")
        if auth_date > time.time() + 60:
             raise HTTPException(status_code=401, detail="Invalid timestamp")

        data_check_string = "\n".join(
            f"{key}={value}" for key, value in sorted(data.items())
        )

        secret_key = hmac.new(
            b"WebAppData",
            BOT_TOKEN.encode(),
            hashlib.sha256
        ).digest()

        calculated_hash = hmac.new(
            secret_key,
            data_check_string.encode(),
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(calculated_hash, received_hash):
            raise HTTPException(status_code=401, detail="Invalid Telegram data")

        user = json.loads(data["user"])
        return user

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid Telegram data")

@app.get("/")
def home():
    return {"message": "MineNova API is running!"}


# @app.get("/user/{user_id}")
def get_user(user_id: int):
    with sqlite3.connect(DB_NAME) as db:
        user = db.execute(
            "SELECT user_id, username, balance, wallet_address FROM users WHERE user_id = ?",
            (user_id,)
        ).fetchone()

    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    return {
        "user_id": user[0],
        "username": user[1],
        "balance": user[2],
        "wallet_address": user[3]
    }
@app.get("/me")
def get_my_account(request: Request):
    init_data = request.headers.get("X-Telegram-Init-Data")

    telegram_user = verify_telegram_data(init_data)
    user_id = telegram_user.get("id")

    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid Telegram user")

    with sqlite3.connect(DB_NAME) as db:
        user = db.execute(
            "SELECT user_id, username, balance FROM users WHERE user_id = ?",
            (user_id,)
        ).fetchone()

    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    return {
        "user_id": user[0],
        "username": user[1],
        "balance": user[2]
    }
