import os
import hmac
import hashlib
import json
import time
import secrets
from decimal import Decimal
import urllib.request
import urllib.parse

import psycopg
from eth_account import Account
from eth_account.messages import encode_defunct
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field
from urllib.parse import parse_qsl
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL")
ADMIN_USER_ID = os.getenv("ADMIN_USER_ID")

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


# ---------------- DATABASE ----------------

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

        db.execute("""
            ALTER TABLE users
            ADD COLUMN IF NOT EXISTS wallet_verified BOOLEAN NOT NULL DEFAULT FALSE
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS wallet_challenges (
                challenge_id TEXT PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                wallet_address TEXT NOT NULL,
                message TEXT NOT NULL,
                expires_at DOUBLE PRECISION NOT NULL,
                used BOOLEAN NOT NULL DEFAULT FALSE,
                created_at DOUBLE PRECISION NOT NULL
            )
        """)

        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_wallet_challenges_user
            ON wallet_challenges(user_id, created_at DESC)
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS system_settings (
                setting_key TEXT PRIMARY KEY,
                setting_value TEXT NOT NULL,
                updated_at DOUBLE PRECISION NOT NULL,
                updated_by BIGINT
            )
        """)
        db.execute("""
            INSERT INTO system_settings (setting_key, setting_value, updated_at)
            VALUES ('claim_enabled', 'false', %s)
            ON CONFLICT (setting_key) DO NOTHING
        """, (time.time(),))

        db.execute("""
            CREATE TABLE IF NOT EXISTS eth_payment_intents (
                intent_id TEXT PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                wallet_address TEXT NOT NULL,
                treasury_address TEXT NOT NULL,
                amount_wei NUMERIC(78, 0) NOT NULL,
                eth_usd_price NUMERIC(24, 8) NOT NULL,
                expires_at DOUBLE PRECISION NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                tx_hash TEXT UNIQUE,
                created_at DOUBLE PRECISION NOT NULL,
                paid_at DOUBLE PRECISION
            )
        """)
        db.execute("""
            CREATE INDEX IF NOT EXISTS idx_eth_intents_user
            ON eth_payment_intents(user_id, created_at DESC)
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id BIGSERIAL PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                task_type TEXT NOT NULL,
                target TEXT DEFAULT '',
                reward INTEGER NOT NULL DEFAULT 0,
                is_active BOOLEAN DEFAULT TRUE,
                created_at DOUBLE PRECISION DEFAULT 0
            )
        """)

        db.execute("""
            CREATE TABLE IF NOT EXISTS user_tasks (
                id BIGSERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES users(user_id),
                task_id BIGINT NOT NULL REFERENCES tasks(id),
                status TEXT NOT NULL DEFAULT 'pending',
                claimed_at DOUBLE PRECISION DEFAULT 0,
                approved_at DOUBLE PRECISION DEFAULT 0,
                UNIQUE(user_id, task_id)
            )
        """)


@app.on_event("startup")
def startup_event():
    init_db()


# ---------------- TELEGRAM VERIFICATION ----------------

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

        if not hmac.compare_digest(calculated_hash, received_hash):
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


def get_telegram_user(request: Request):
    init_data = request.headers.get("X-Telegram-Init-Data")
    telegram_user = verify_telegram_data(init_data)
    user_id = telegram_user.get("id")

    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="Invalid Telegram user"
        )

    return int(user_id)


def require_admin(user_id: int):
    if not ADMIN_USER_ID:
        raise HTTPException(
            status_code=503,
            detail="Admin ID is not configured"
        )

    if user_id != int(ADMIN_USER_ID):
        raise HTTPException(
            status_code=403,
            detail="Admin access required"
        )


# ---------------- TELEGRAM MEMBERSHIP ----------------

def check_telegram_membership(user_id: int, target: str):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/getChatMember"

    payload = urllib.parse.urlencode({
        "chat_id": target,
        "user_id": user_id
    }).encode()

    try:
        req = urllib.request.Request(url, data=payload)

        with urllib.request.urlopen(req, timeout=10) as response:
            result = json.loads(response.read().decode())

        if not result.get("ok"):
            return False

        status = result["result"].get("status")

        return status in [
            "creator",
            "administrator",
            "member"
        ]

    except Exception:
        return False


# ---------------- REQUEST MODELS ----------------

class TaskCreate(BaseModel):
    title: str = Field(min_length=2, max_length=150)
    description: str = Field(default="", max_length=500)
    task_type: str
    target: str = ""
    reward: int = Field(gt=0, le=100000)


# ---------------- WALLET VERIFICATION MODELS ----------------

class WalletChallengeRequest(BaseModel):
    wallet_address: str = Field(min_length=42, max_length=42)


class WalletVerifyRequest(BaseModel):
    challenge_id: str = Field(min_length=20, max_length=100)
    wallet_address: str = Field(min_length=42, max_length=42)
    signature: str = Field(min_length=130, max_length=132)


# ---------------- HOME ----------------

@app.get("/")
def home():
    return {"message": "MineNova API is running!"}


# ---------------- USER ACCOUNT ----------------

@app.get("/me")
def get_my_account(request: Request):
    user_id = get_telegram_user(request)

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


# ---------------- REFERRAL DASHBOARD ----------------

@app.get("/referrals")
def get_my_referrals(request: Request):
    user_id = get_telegram_user(request)

    try:
        with get_db() as db:

            user = db.execute(
                """
                SELECT user_id
                FROM users
                WHERE user_id = %s
                """,
                (user_id,)
            ).fetchone()

            if user is None:
                raise HTTPException(
                    status_code=404,
                    detail="User not found"
                )

            referral_rows = db.execute(
                """
                SELECT user_id, username
                FROM users
                WHERE referred_by = %s
                ORDER BY user_id DESC
                """,
                (user_id,)
            ).fetchall()

        referral_count = len(referral_rows)

        return {
            "success": True,
            "referral_count": referral_count,
            "referral_reward": 100,
            "total_referral_rewards": referral_count * 100,
            "referral_link": (
                f"https://t.me/MineNova_OfficialBot?start=ref_{user_id}"
            ),
            "referrals": [
                {
                    "username": row[1] or "Telegram User",
                    "user_id": row[0]
                }
                for row in referral_rows
            ]
        }

    except HTTPException:
        raise

    except psycopg.Error:
        raise HTTPException(
            status_code=503,
            detail="Database temporarily unavailable"
        )


# ---------------- WALLET OWNERSHIP VERIFICATION ----------------

BNB_TESTNET_CHAIN_ID = 97
WALLET_CHALLENGE_TTL = 300


def is_valid_evm_address(address: str) -> bool:
    return (
        isinstance(address, str)
        and len(address) == 42
        and address.startswith("0x")
        and all(char in "0123456789abcdefABCDEF" for char in address[2:])
    )


@app.get("/wallet")
def get_wallet(request: Request):
    user_id = get_telegram_user(request)

    try:
        with get_db() as db:
            user = db.execute(
                """
                SELECT wallet_address, wallet_verified
                FROM users
                WHERE user_id = %s
                """,
                (user_id,)
            ).fetchone()

        if user is None:
            raise HTTPException(status_code=404, detail="User not found")

        return {
            "success": True,
            "wallet_address": user[0] or "",
            "wallet_verified": bool(user[1])
        }

    except HTTPException:
        raise
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Database temporarily unavailable")


@app.post("/wallet/challenge")
def create_wallet_challenge(challenge_data: WalletChallengeRequest, request: Request):
    user_id = get_telegram_user(request)
    address = challenge_data.wallet_address.strip()

    if not is_valid_evm_address(address):
        raise HTTPException(status_code=400, detail="Invalid BNB Chain wallet address")

    now = time.time()
    challenge_id = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(24)
    expires_at = now + WALLET_CHALLENGE_TTL
    message = (
        "MineNova Wallet Ownership Verification\n"
        "Domain: minenova.onrender.com\n"
        f"Telegram User ID: {user_id}\n"
        f"Wallet Address: {address}\n"
        f"Chain ID: {BNB_TESTNET_CHAIN_ID}\n"
        f"Nonce: {nonce}\n"
        f"Issued At: {int(now)}\n"
        f"Expiration Time: {int(expires_at)}\n"
        "Purpose: Prove control of this wallet. No transaction will be sent."
    )

    try:
        with get_db() as db:
            user = db.execute(
                "SELECT user_id FROM users WHERE user_id = %s",
                (user_id,)
            ).fetchone()
            if user is None:
                raise HTTPException(status_code=404, detail="User not found")

            db.execute(
                """
                INSERT INTO wallet_challenges
                (challenge_id, user_id, wallet_address, message, expires_at, created_at)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (challenge_id, user_id, address, message, expires_at, now)
            )

        return {
            "success": True,
            "challenge_id": challenge_id,
            "message": message,
            "expires_in": WALLET_CHALLENGE_TTL,
            "chain_id": BNB_TESTNET_CHAIN_ID
        }

    except HTTPException:
        raise
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Database temporarily unavailable")


@app.post("/wallet/verify")
def verify_wallet_signature(verification: WalletVerifyRequest, request: Request):
    user_id = get_telegram_user(request)
    address = verification.wallet_address.strip()

    if not is_valid_evm_address(address):
        raise HTTPException(status_code=400, detail="Invalid BNB Chain wallet address")

    try:
        with get_db() as db:
            challenge = db.execute(
                """
                SELECT wallet_address, message, expires_at, used
                FROM wallet_challenges
                WHERE challenge_id = %s AND user_id = %s
                FOR UPDATE
                """,
                (verification.challenge_id, user_id)
            ).fetchone()

            if challenge is None:
                raise HTTPException(status_code=400, detail="Verification request not found. Please reconnect.")

            challenge_address, message, expires_at, used = challenge

            if used:
                raise HTTPException(status_code=409, detail="This verification request was already used")

            if time.time() > expires_at:
                raise HTTPException(status_code=400, detail="Verification expired. Please try again.")

            if challenge_address.lower() != address.lower():
                raise HTTPException(status_code=400, detail="Wallet address does not match the challenge")

            try:
                recovered = Account.recover_message(
                    encode_defunct(text=message),
                    signature=verification.signature
                )
            except Exception:
                raise HTTPException(status_code=400, detail="Invalid wallet signature")

            if recovered.lower() != address.lower():
                raise HTTPException(status_code=400, detail="Signature does not prove ownership of this wallet")

            updated = db.execute(
                """
                UPDATE users
                SET wallet_address = %s, wallet_verified = TRUE
                WHERE user_id = %s
                RETURNING wallet_address, wallet_verified
                """,
                (address, user_id)
            ).fetchone()

            if updated is None:
                raise HTTPException(status_code=404, detail="User not found")

            db.execute(
                "UPDATE wallet_challenges SET used = TRUE WHERE challenge_id = %s",
                (verification.challenge_id,)
            )

        return {
            "success": True,
            "wallet_address": updated[0],
            "wallet_verified": bool(updated[1]),
            "message": "Wallet ownership verified successfully!"
        }

    except HTTPException:
        raise
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Database temporarily unavailable")


# ---------------- MINING ----------------

@app.post("/mine")
def mine_points(request: Request):
    user_id = get_telegram_user(request)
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

            if mining_days >= 15:
                raise HTTPException(
                    status_code=403,
                    detail="15-day mining campaign completed"
                )

            remaining = 86400 - (now - (last_mined or 0))

            if remaining > 0:
                raise HTTPException(
                    status_code=429,
                    detail=f"Mining available in {int(remaining)} seconds"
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


# ---------------- TASK LIST ----------------

@app.get("/tasks")
def get_tasks(request: Request):
    user_id = get_telegram_user(request)

    try:
        with get_db() as db:
            rows = db.execute(
                """
                SELECT
                    t.id,
                    t.title,
                    t.description,
                    t.task_type,
                    t.target,
                    t.reward,
                    ut.status
                FROM tasks t
                LEFT JOIN user_tasks ut
                    ON t.id = ut.task_id
                    AND ut.user_id = %s
                WHERE t.is_active = TRUE
                ORDER BY t.id
                """,
                (user_id,)
            ).fetchall()

        return {
            "tasks": [
                {
                    "id": row[0],
                    "title": row[1],
                    "description": row[2],
                    "task_type": row[3],
                    "target": row[4],
                    "reward": row[5],
                    "status": row[6] or "not_started"
                }
                for row in rows
            ]
        }

    except psycopg.Error:
        raise HTTPException(
            status_code=503,
            detail="Database temporarily unavailable"
        )


# ---------------- CLAIM TASK ----------------

@app.post("/tasks/{task_id}/claim")
def claim_task(task_id: int, request: Request):
    user_id = get_telegram_user(request)
    now = time.time()

    try:
        with get_db() as db:
            task = db.execute(
                """
                SELECT id, task_type, target, reward, is_active
                FROM tasks
                WHERE id = %s
                """,
                (task_id,)
            ).fetchone()

            if task is None or not task[4]:
                raise HTTPException(
                    status_code=404,
                    detail="Task not found or inactive"
                )

            task_type = task[1]
            target = task[2]
            reward = task[3]

            allowed_types = [
                "telegram_channel",
                "telegram_community",
                "youtube",
                "instagram",
                "daily_checkin"
            ]

            if task_type not in allowed_types:
                raise HTTPException(
                    status_code=400,
                    detail="Unsupported task type"
                )

            existing = db.execute(
                """
                SELECT status, claimed_at
                FROM user_tasks
                WHERE user_id = %s AND task_id = %s
                FOR UPDATE
                """,
                (user_id, task_id)
            ).fetchone()

            # DAILY CHECK-IN: one reward every 24 hours
            if task_type == "daily_checkin":
                if existing:
                    old_status, old_claimed_at = existing

                    if now - (old_claimed_at or 0) < 86400:
                        remaining = int(
                            86400 - (now - (old_claimed_at or 0))
                        )
                        raise HTTPException(
                            status_code=429,
                            detail=f"Next check-in available in {remaining} seconds"
                        )

                    db.execute(
                        """
                        UPDATE user_tasks
                        SET status = 'approved',
                            claimed_at = %s,
                            approved_at = %s
                        WHERE user_id = %s AND task_id = %s
                        """,
                        (now, now, user_id, task_id)
                    )

                else:
                    db.execute(
                        """
                        INSERT INTO user_tasks
                        (user_id, task_id, status, claimed_at, approved_at)
                        VALUES (%s, %s, 'approved', %s, %s)
                        """,
                        (user_id, task_id, now, now)
                    )

                db.execute(
                    """
                    UPDATE users
                    SET balance = balance + %s
                    WHERE user_id = %s
                    """,
                    (reward, user_id)
                )

                return {
                    "success": True,
                    "status": "approved",
                    "reward": reward,
                    "message": "Daily check-in successful!"
                }

            # Other tasks cannot be claimed twice while pending or approved
            if existing:
                old_status = existing[0]

                if old_status in ["pending", "approved"]:
                    raise HTTPException(
                        status_code=409,
                        detail=f"Task already submitted: {old_status}"
                    )

            if task_type in [
                "telegram_channel",
                "telegram_community"
            ]:
                if not target:
                    raise HTTPException(
                        status_code=400,
                        detail="Task target is not configured"
                    )

                if not check_telegram_membership(user_id, target):
                    raise HTTPException(
                        status_code=403,
                        detail="Please join the Telegram channel or group first"
                    )

                status = "approved"
                approved_at = now

            else:
                status = "pending"
                approved_at = 0

            if existing:
                db.execute(
                    """
                    UPDATE user_tasks
                    SET status = %s,
                        claimed_at = %s,
                        approved_at = %s
                    WHERE user_id = %s AND task_id = %s
                    """,
                    (
                        status,
                        now,
                        approved_at,
                        user_id,
                        task_id
                    )
                )
            else:
                db.execute(
                    """
                    INSERT INTO user_tasks
                    (user_id, task_id, status, claimed_at, approved_at)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (
                        user_id,
                        task_id,
                        status,
                        now,
                        approved_at
                    )
                )

            if status == "approved":
                db.execute(
                    """
                    UPDATE users
                    SET balance = balance + %s
                    WHERE user_id = %s
                    """,
                    (reward, user_id)
                )

        return {
            "success": True,
            "status": status,
            "reward": reward if status == "approved" else 0,
            "message": (
                "Task completed and reward added!"
                if status == "approved"
                else "Task submitted. Waiting for admin approval."
            )
        }

    except psycopg.Error:
        raise HTTPException(
            status_code=503,
            detail="Database temporarily unavailable"
        )


# ---------------- ADMIN: CREATE TASK ----------------

@app.post("/admin/tasks")
def create_task(task_data: TaskCreate, request: Request):
    user_id = get_telegram_user(request)
    require_admin(user_id)

    allowed_types = [
        "telegram_channel",
        "telegram_community",
        "youtube",
        "instagram",
        "daily_checkin"
    ]

    if task_data.task_type not in allowed_types:
        raise HTTPException(
            status_code=400,
            detail="Invalid task type"
        )

    if task_data.task_type in [
        "telegram_channel",
        "telegram_community",
        "youtube",
        "instagram"
    ] and not task_data.target.strip():
        raise HTTPException(
            status_code=400,
            detail="Task target or link is required"
        )

    try:
        with get_db() as db:
            task = db.execute(
                """
                INSERT INTO tasks
                (title, description, task_type, target, reward, is_active, created_at)
                VALUES (%s, %s, %s, %s, %s, TRUE, %s)
                RETURNING id
                """,
                (
                    task_data.title,
                    task_data.description,
                    task_data.task_type,
                    task_data.target,
                    task_data.reward,
                    time.time()
                )
            ).fetchone()

        return {
            "success": True,
            "task_id": task[0],
            "message": "Task created successfully"
        }

    except psycopg.Error:
        raise HTTPException(
            status_code=503,
            detail="Database temporarily unavailable"
        )


# ---------------- ADMIN: VIEW PENDING SUBMISSIONS ----------------

@app.get("/admin/tasks/{task_id}/submissions")
def get_task_submissions(task_id: int, request: Request):
    admin_id = get_telegram_user(request)
    require_admin(admin_id)

    try:
        with get_db() as db:
            rows = db.execute(
                """
                SELECT
                    ut.user_id,
                    u.username,
                    ut.status,
                    ut.claimed_at
                FROM user_tasks ut
                JOIN users u ON u.user_id = ut.user_id
                WHERE ut.task_id = %s
                  AND ut.status = 'pending'
                ORDER BY ut.claimed_at
                """,
                (task_id,)
            ).fetchall()

        return {
            "submissions": [
                {
                    "user_id": row[0],
                    "username": row[1],
                    "status": row[2],
                    "claimed_at": row[3]
                }
                for row in rows
            ]
        }

    except psycopg.Error:
        raise HTTPException(
            status_code=503,
            detail="Database temporarily unavailable"
        )


# ---------------- ADMIN: APPROVE ONE MEMBER ----------------

@app.post("/admin/tasks/{task_id}/submissions/{member_id}/approve")
def approve_one_task(task_id: int, member_id: int, request: Request):
    admin_id = get_telegram_user(request)
    require_admin(admin_id)

    try:
        with get_db() as db:
            submission = db.execute(
                """
                SELECT ut.status, t.reward
                FROM user_tasks ut
                JOIN tasks t ON t.id = ut.task_id
                WHERE ut.task_id = %s
                  AND ut.user_id = %s
                FOR UPDATE OF ut
                """,
                (task_id, member_id)
            ).fetchone()

            if submission is None:
                raise HTTPException(
                    status_code=404,
                    detail="Submission not found"
                )

            if submission[0] != "pending":
                raise HTTPException(
                    status_code=409,
                    detail=f"Submission is already {submission[0]}"
                )

            reward = submission[1]

            db.execute(
                """
                UPDATE user_tasks
                SET status = 'approved',
                    approved_at = %s
                WHERE task_id = %s AND user_id = %s
                """,
                (time.time(), task_id, member_id)
            )

            db.execute(
                """
                UPDATE users
                SET balance = balance + %s
                WHERE user_id = %s
                """,
                (reward, member_id)
            )

        return {
            "success": True,
            "member_id": member_id,
            "reward": reward,
            "message": "Member task approved and reward added"
        }

    except psycopg.Error:
        raise HTTPException(
            status_code=503,
            detail="Database temporarily unavailable"
        )


# ---------------- ADMIN: REJECT ONE MEMBER ----------------

@app.post("/admin/tasks/{task_id}/submissions/{member_id}/reject")
def reject_one_task(task_id: int, member_id: int, request: Request):
    admin_id = get_telegram_user(request)
    require_admin(admin_id)

    try:
        with get_db() as db:
            submission = db.execute(
                """
                SELECT status
                FROM user_tasks
                WHERE task_id = %s AND user_id = %s
                FOR UPDATE
                """,
                (task_id, member_id)
            ).fetchone()

            if submission is None:
                raise HTTPException(
                    status_code=404,
                    detail="Submission not found"
                )

            if submission[0] != "pending":
                raise HTTPException(
                    status_code=409,
                    detail=f"Submission is already {submission[0]}"
                )

            db.execute(
                """
                UPDATE user_tasks
                SET status = 'rejected'
                WHERE task_id = %s AND user_id = %s
                """,
                (task_id, member_id)
            )

        return {
            "success": True,
            "member_id": member_id,
            "message": "Task submission rejected"
        }

    except psycopg.Error:
        raise HTTPException(
            status_code=503,
            detail="Database temporarily unavailable"
        )


# ---------------- ETHEREUM MAINNET CLAIM FEE ----------------
# $11.11 USD quoted in ETH using CoinGecko; each quote is locked for 10 minutes.
ETH_MAINNET_CHAIN_ID = 1
ETH_FEE_USD = "11.11"
ETH_QUOTE_TTL = 600
ETH_RPC_URL = os.getenv("ETH_MAINNET_RPC_URL")
ETH_TREASURY_ADDRESS = os.getenv("CLAIM_FEE_TREASURY", "").strip()


class EthPaymentVerifyRequest(BaseModel):
    intent_id: str = Field(min_length=20, max_length=100)
    tx_hash: str = Field(pattern=r"^0x[0-9a-fA-F]{64}$")


def eth_rpc(method: str, params: list):
    if not ETH_RPC_URL:
        raise HTTPException(status_code=503, detail="Ethereum Mainnet RPC is not configured")
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    req = urllib.request.Request(ETH_RPC_URL, data=payload,
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=12) as response:
            result = json.loads(response.read().decode())
        if result.get("error") or "result" not in result:
            raise ValueError("RPC error")
        return result["result"]
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=502, detail="Ethereum RPC temporarily unavailable")


def get_live_eth_usd_price() -> Decimal:
    url = "https://api.coingecko.com/api/v3/simple/price?ids=ethereum&vs_currencies=usd"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "MineNova/1.0"})
        with urllib.request.urlopen(req, timeout=10) as response:
            data = json.loads(response.read().decode())
        price = Decimal(str(data["ethereum"]["usd"]))
        if price <= 0:
            raise ValueError("Invalid ETH price")
        return price
    except Exception:
        raise HTTPException(status_code=502, detail="Live ETH/USD quote is temporarily unavailable")


def claims_are_enabled(db=None) -> bool:
    if db is not None:
        row = db.execute("SELECT setting_value FROM system_settings WHERE setting_key = 'claim_enabled'").fetchone()
        return bool(row and str(row[0]).lower() == "true")
    with get_db() as conn:
        row = conn.execute("SELECT setting_value FROM system_settings WHERE setting_key = 'claim_enabled'").fetchone()
    return bool(row and str(row[0]).lower() == "true")


class ClaimSettingsRequest(BaseModel):
    enabled: bool


@app.get("/campaign/status")
def campaign_status():
    enabled = claims_are_enabled()
    return {"claim_enabled": enabled}


@app.get("/admin/dashboard")
def admin_dashboard(request: Request):
    admin_id = get_telegram_user(request)
    require_admin(admin_id)
    try:
        with get_db() as db:
            stats = db.execute("""
                SELECT COUNT(*), COALESCE(SUM(balance), 0),
                       COUNT(*) FILTER (WHERE mining_days >= 1),
                       COUNT(*) FILTER (WHERE wallet_verified = TRUE),
                       COUNT(*) FILTER (WHERE mining_days >= 15)
                FROM users
            """).fetchone()
            users = db.execute("""
                SELECT user_id, username, balance, mining_days, wallet_address, wallet_verified
                FROM users ORDER BY balance DESC, user_id
            """).fetchall()
            payments = db.execute("""
                SELECT intent_id, user_id, wallet_address, amount_wei, eth_usd_price,
                       status, tx_hash, created_at, paid_at
                FROM eth_payment_intents ORDER BY created_at DESC LIMIT 200
            """).fetchall()
            enabled = claims_are_enabled(db)
        return {
            "claim_enabled": enabled,
            "stats": {"total_members": stats[0], "total_points": stats[1],
                      "members_mined": stats[2], "verified_wallets": stats[3],
                      "members_at_15_days": stats[4]},
            "members": [{"user_id": r[0], "username": r[1], "balance": r[2],
                         "mining_days": r[3] or 0, "wallet_address": r[4] or "",
                         "wallet_verified": bool(r[5])} for r in users],
            "eth_payments": [{"intent_id": r[0], "user_id": r[1], "wallet_address": r[2],
                              "amount_wei": str(r[3]), "eth_usd_price": str(r[4]),
                              "status": r[5], "tx_hash": r[6] or "",
                              "created_at": r[7], "paid_at": r[8]} for r in payments]
        }
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Database temporarily unavailable")


@app.post("/admin/claim-settings")
def update_claim_settings(settings: ClaimSettingsRequest, request: Request):
    admin_id = get_telegram_user(request)
    require_admin(admin_id)
    try:
        with get_db() as db:
            db.execute("""
                INSERT INTO system_settings (setting_key, setting_value, updated_at, updated_by)
                VALUES ('claim_enabled', %s, %s, %s)
                ON CONFLICT (setting_key) DO UPDATE
                SET setting_value = EXCLUDED.setting_value,
                    updated_at = EXCLUDED.updated_at,
                    updated_by = EXCLUDED.updated_by
            """, ("true" if settings.enabled else "false", time.time(), admin_id))
        return {"success": True, "claim_enabled": settings.enabled,
                "message": "Member claim/payment visibility is now " + ("ON" if settings.enabled else "OFF")}
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Database temporarily unavailable")


@app.post("/payments/eth/quote")
def create_eth_payment_quote(request: Request):
    user_id = get_telegram_user(request)
    if not claims_are_enabled():
        raise HTTPException(status_code=403, detail="Claim and payment window is not open yet.")
    if not is_valid_evm_address(ETH_TREASURY_ADDRESS):
        raise HTTPException(status_code=503, detail="ETH treasury address is not configured correctly")
    try:
        with get_db() as db:
            user = db.execute("SELECT wallet_address, wallet_verified FROM users WHERE user_id = %s", (user_id,)).fetchone()
            if user is None:
                raise HTTPException(status_code=404, detail="User not found")
            wallet_address, wallet_verified = user
            if not wallet_address or not wallet_verified:
                raise HTTPException(status_code=403, detail="Verify your wallet ownership before requesting a payment quote")

        price = get_live_eth_usd_price()
        amount_wei = int((Decimal(ETH_FEE_USD) / price * Decimal(10**18)).to_integral_value(rounding="ROUND_CEILING"))
        now = time.time()
        expires_at = now + ETH_QUOTE_TTL
        intent_id = secrets.token_urlsafe(32)
        with get_db() as db:
            db.execute("""
                INSERT INTO eth_payment_intents
                (intent_id, user_id, wallet_address, treasury_address, amount_wei, eth_usd_price, expires_at, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """, (intent_id, user_id, wallet_address, ETH_TREASURY_ADDRESS, str(amount_wei), str(price), expires_at, now))
        return {
            "success": True, "intent_id": intent_id, "chain_id": ETH_MAINNET_CHAIN_ID,
            "asset": "ETH", "fee_usd": ETH_FEE_USD, "eth_usd_price": str(price),
            "amount_wei": str(amount_wei), "amount_eth": format(Decimal(amount_wei) / Decimal(10**18), "f"),
            "treasury_address": ETH_TREASURY_ADDRESS, "wallet_address": wallet_address,
            "expires_at": int(expires_at), "expires_in": ETH_QUOTE_TTL
        }
    except HTTPException:
        raise
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Database temporarily unavailable")


@app.post("/payments/eth/verify")
def verify_eth_payment(payment: EthPaymentVerifyRequest, request: Request):
    user_id = get_telegram_user(request)
    if not claims_are_enabled():
        raise HTTPException(status_code=403, detail="Claim and payment window is not open yet.")
    tx_hash = payment.tx_hash.lower()
    try:
        with get_db() as db:
            intent = db.execute("""
                SELECT wallet_address, treasury_address, amount_wei, expires_at, status, tx_hash
                FROM eth_payment_intents WHERE intent_id = %s AND user_id = %s FOR UPDATE
            """, (payment.intent_id, user_id)).fetchone()
            if intent is None:
                raise HTTPException(status_code=404, detail="Payment quote not found")
            wallet, treasury, expected_wei, expires_at, status, previous_hash = intent
            if status == "paid":
                if previous_hash == tx_hash:
                    return {"success": True, "status": "paid", "tx_hash": tx_hash, "message": "Payment already verified"}
                raise HTTPException(status_code=409, detail="This payment quote has already been used")
            if time.time() > expires_at:
                raise HTTPException(status_code=410, detail="Payment quote expired; request a new quote")
            user = db.execute("SELECT wallet_address, wallet_verified FROM users WHERE user_id = %s", (user_id,)).fetchone()
            if not user or not user[1] or user[0].lower() != wallet.lower():
                raise HTTPException(status_code=403, detail="Verified wallet no longer matches this payment quote")

            tx = eth_rpc("eth_getTransactionByHash", [tx_hash])
            receipt = eth_rpc("eth_getTransactionReceipt", [tx_hash])
            if tx is None or receipt is None:
                raise HTTPException(status_code=202, detail="Transaction not found or not mined yet")
            if receipt.get("status") != "0x1":
                raise HTTPException(status_code=400, detail="Ethereum transaction failed")
            if int(eth_rpc("eth_chainId", []), 16) != ETH_MAINNET_CHAIN_ID:
                raise HTTPException(status_code=503, detail="Configured RPC is not connected to Ethereum Mainnet")
            tx_chain_id = tx.get("chainId")
            if tx_chain_id is not None and int(tx_chain_id, 16) != ETH_MAINNET_CHAIN_ID:
                raise HTTPException(status_code=400, detail="Transaction is not on Ethereum Mainnet")
            if (tx.get("from") or "").lower() != wallet.lower():
                raise HTTPException(status_code=400, detail="Payment sender does not match the verified wallet")
            if (tx.get("to") or "").lower() != treasury.lower():
                raise HTTPException(status_code=400, detail="Payment recipient does not match the MineNova treasury")
            if int(tx.get("value", "0x0"), 16) != int(expected_wei):
                raise HTTPException(status_code=400, detail="Payment amount does not match the locked quote")
            if tx.get("input", "0x") not in ("0x", "0x0"):
                raise HTTPException(status_code=400, detail="Only a direct native ETH transfer is accepted")
            latest_block = int(eth_rpc("eth_blockNumber", []), 16)
            paid_block = int(receipt["blockNumber"], 16)
            confirmations = latest_block - paid_block + 1
            if confirmations < 3:
                raise HTTPException(status_code=202, detail=f"Waiting for confirmations ({confirmations}/3)")
            try:
                db.execute("""
                    UPDATE eth_payment_intents SET status = 'paid', tx_hash = %s, paid_at = %s
                    WHERE intent_id = %s
                """, (tx_hash, time.time(), payment.intent_id))
            except psycopg.errors.UniqueViolation:
                raise HTTPException(status_code=409, detail="This transaction has already been used")
        return {"success": True, "status": "paid", "tx_hash": tx_hash,
                "confirmations": confirmations,
                "message": "ETH payment verified. Claim authorization is a separate step."}
    except HTTPException:
        raise
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Database temporarily unavailable")
