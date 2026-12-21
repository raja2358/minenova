
import os
import hmac
import hashlib
import json
import time

import psycopg
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from urllib.parse import parse_qsl
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN missing in .env")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL missing in environment")

app = FastAPI(title="MineNova API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://raja2358.github.io",
        "http://localhost:5500",
        "http://127.0.0.1:5500"
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


def get_db():
    return psycopg.connect(DATABASE_URL)


def init_db():
    with get_db() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id BIGINT PRIMARY KEY,
                username TEXT,
                balance BIGINT DEFAULT 0,
                last_mined DOUBLE PRECISION DEFAULT 0,
                referred_by BIGINT,
                wallet_address TEXT,
                mining_days INTEGER DEFAULT 0
            )
        """)

        db.execute("""
            ALTER TABLE users
            ADD COLUMN IF NOT EXISTS mining_days INTEGER DEFAULT 0
        """)


@app.on_event("startup")
def startup_event():
    init_db()


def verify_telegram_data(init_data: str):
    if not init_data:
        raise HTTPException(
            status_code=401,
            detail="Telegram data missing"
        )

    try:
        data = dict(parse_qsl(init_data, strict_parsing=True))
        received_hash = data.pop("hash")

        auth_date = int(data.get("auth_date", "0"))

        if time.time() - auth_date > 86400:
            raise HTTPException(
                status_code=401,
                detail="Telegram data expired"
            )

        if auth_date > time.time() + 60:
            raise HTTPException(
                status_code=401,
                detail="Invalid timestamp"
            )

        data_check_string = "\n".join(
            f"{key}={value}"
            for key, value in sorted(data.items())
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

        if not hmac.compare_digest(
            calculated_hash,
            received_hash
        ):
            raise HTTPException(
                status_code=401,
                detail="Invalid Telegram data"
            )

        return json.loads(data["user"])

    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=401,
            detail="Invalid Telegram data"
        )


@app.get("/")
def home():
    return {"message": "MineNova API is running!"}


@app.get("/me")
def get_my_account(request: Request):
    init_data = request.headers.get("X-Telegram-Init-Data")

    telegram_user = verify_telegram_data(init_data)
    user_id = telegram_user.get("id")

    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="Invalid Telegram user"
        )

    try:
        with get_db() as db:
            user = db.execute(
                """
                SELECT user_id, username, balance, mining_days
                FROM users
                WHERE user_id = %s
                """,
                (user_id,)
            ).fetchone()

    except psycopg.Error:
        raise HTTPException(
            status_code=503,
            detail="Database temporarily unavailable"
        )

    if user is None:
        raise HTTPException(
            status_code=404,
            detail="User not found"
        )

    return {
        "user_id": user[0],
        "username": user[1],
        "balance": user[2],
        "mining_days": user[3] or 0,
        "total_mining_days": 15
    }


@app.post("/mine")
def mine_points(request: Request):
    init_data = request.headers.get("X-Telegram-Init-Data")
    telegram_user = verify_telegram_data(init_data)
    user_id = telegram_user.get("id")

    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="Invalid Telegram user"
        )

    now = time.time()

    try:
        with get_db() as db:
            user = db.execute(
                """
                SELECT balance, last_mined, mining_days
                FROM users
                WHERE user_id = %s
                FOR UPDATE
                """,
                (user_id,)
            ).fetchone()

            if user is None:
                raise HTTPException(
                    status_code=404,
                    detail="User not found"
                )

            balance, last_mined, mining_days = user
            mining_days = mining_days or 0

            remaining = 86400 - (now - (last_mined or 0))

            if remaining > 0:
                raise HTTPException(
                    status_code=429,
                    detail=f"Mining available in {int(remaining)} seconds"
                )

            if mining_days >= 15:
                raise HTTPException(
                    status_code=403,
                    detail="15-day mining campaign completed"
                )

            new_balance = balance + 100
            new_mining_days = mining_days + 1

            db.execute(
                """
                UPDATE users
                SET balance = %s,
                    last_mined = %s,
                    mining_days = %s
                WHERE user_id = %s
                """,
                (
                    new_balance,
                    now,
                    new_mining_days,
                    user_id
                )
            )

        return {
            "success": True,
            "reward": 100,
            "balance": new_balance,
            "mining_days": new_mining_days,
            "total_mining_days": 15,
            "message": "Mining successful!"
        }

    except psycopg.Error:
        raise HTTPException(
            status_code=503,
            detail="Database temporarily unavailable"
        )
