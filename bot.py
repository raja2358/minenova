
import re
import asyncio
import os
import time
from urllib.parse import quote

import psycopg
from aiogram import Bot, Dispatcher
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    Message,
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    WebAppInfo
)
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("BOT_TOKEN")
DATABASE_URL = os.getenv("DATABASE_URL")

if not TOKEN:
    raise ValueError("BOT_TOKEN missing in .env")

if not DATABASE_URL:
    raise ValueError("DATABASE_URL missing in .env")

DAILY_REWARD = 100
REFERRAL_REWARD = 100

bot = Bot(token=TOKEN)
dp = Dispatcher()

main_keyboard = ReplyKeyboardMarkup(
    keyboard=[
        [
            KeyboardButton(text="/mine"),
            KeyboardButton(text="/balance")
        ],
        [
            KeyboardButton(text="/referral"),
            KeyboardButton(text="/wallet")
        ]
    ],
    resize_keyboard=True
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
                wallet_address TEXT
            )
        """)


def register_user(user_id, username, referrer=None):
    with get_db() as db:
        with db.cursor() as cur:
            cur.execute(
                "SELECT user_id FROM users WHERE user_id = %s",
                (user_id,)
            )

            if cur.fetchone():
                return False

            valid_referrer = None

            if referrer and referrer != user_id:
                cur.execute(
                    "SELECT user_id FROM users WHERE user_id = %s",
                    (referrer,)
                )

                if cur.fetchone():
                    valid_referrer = referrer
                    cur.execute("""
                        UPDATE users
                        SET balance = balance + %s
                        WHERE user_id = %s
                    """, (REFERRAL_REWARD, referrer))

            cur.execute("""
                INSERT INTO users
                (user_id, username, balance, last_mined, referred_by)
                VALUES (%s, %s, 0, 0, %s)
            """, (user_id, username, valid_referrer))

    return True


@dp.message(CommandStart())
async def start_command(message: Message):
    user = message.from_user

    parts = (message.text or "").split(maxsplit=1)
    referrer = None

    if len(parts) > 1 and parts[1].startswith("ref_"):
        try:
            referrer = int(parts[1][4:])
        except ValueError:
            pass

    register_user(user.id, user.username, referrer)

    bot_info = await bot.get_me()
    referral_link = f"https://t.me/{bot_info.username}?start=ref_{user.id}"
    share_url = (
        "https://t.me/share/url?url="
        + quote(referral_link, safe="")
        + "&text="
        + quote(
            "Join me on MineNova! Earn 100 points daily for up to 15 days, "
            "complete available campaign tasks, and earn 100 points per successful referral.",
            safe=""
        )
    )

    await message.answer(
        "🚀 Welcome to MineNova!\n\n"
        "⛏️ DAILY MINING\n"
        "Earn 100 MineNova Points every 24 hours, for up to 15 mining days.\n\n"
        "📋 CAMPAIGN TASKS\n"
        "Complete available tasks to earn extra points. Rewards are shown in the app.\n\n"
        "👥 INVITE FRIENDS\n"
        "Earn 100 MineNova Points for each successful referral.\n\n"
        "💸 No deposit or mining fee is required. Points are campaign points, not withdrawable tokens. "
        "A valid BNB Smart Chain wallet address must be saved; ownership verification and final eligibility checks will be completed before NOVA distribution.\n\n"
        "Tap Open MineNova to get started, or Share Invite to invite friends.",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="🚀 Open MineNova",
                        web_app=WebAppInfo(url="https://raja2358.github.io/minenova/?v=19ee711")
                    )
                ],
                [InlineKeyboardButton(text="📤 Share Invite", url=share_url)]
            ]
        )
    )


@dp.message(Command("mine"))
async def mine_command(message: Message):
    user_id = message.from_user.id
    register_user(user_id, message.from_user.username)

    now = time.time()

    with get_db() as db:
        with db.cursor() as cur:
            cur.execute("""
                SELECT balance, last_mined, mining_days
                FROM users
                WHERE user_id = %s
                FOR UPDATE
            """, (user_id,))

            user = cur.fetchone()
            balance, last_mined, mining_days = user
            mining_days = mining_days or 0

            if mining_days >= 15:
                await message.answer("🎉 Your 15-day MineNova mining campaign is complete!")
                return

            remaining = 86400 - (now - (last_mined or 0))

            if remaining > 0:
                hours = int(remaining // 3600)
                minutes = int((remaining % 3600) // 60)

                await message.answer(
                    f"⏳ Mining already completed!\n\n"
                    f"Next mining in: {hours}h {minutes}m"
                )
                return

            cur.execute("""
                UPDATE users
                SET balance = balance + %s,
                    last_mined = %s,
                    mining_days = mining_days + 1
                WHERE user_id = %s
            """, (DAILY_REWARD, now, user_id))

            new_balance = balance + DAILY_REWARD

    await message.answer(
        "⛏️ Mining Successful!\n\n"
        f"💰 Earned: {DAILY_REWARD} NOVA Points\n"
        f"🏆 Total Balance: {new_balance} NOVA Points\n"
        f"📅 Mining Days: {mining_days + 1} / 15"
    )


@dp.message(Command("balance"))
async def balance_command(message: Message):
    user_id = message.from_user.id

    register_user(user_id, message.from_user.username)

    with get_db() as db:
        result = db.execute(
            "SELECT balance FROM users WHERE user_id = %s",
            (user_id,)
        ).fetchone()

    await message.answer(
        f"💰 MineNova Balance\n\n"
        f"🏆 Your Balance: {result[0]} NOVA Points"
    )


@dp.message(Command("referral"))
async def referral_command(message: Message):
    user_id = message.from_user.id

    register_user(user_id, message.from_user.username)

    bot_info = await bot.get_me()

    referral_link = (
        f"https://t.me/{bot_info.username}?start=ref_{user_id}"
    )

    share_url = (
        "https://t.me/share/url?url="
        + quote(referral_link, safe="")
        + "&text="
        + quote(
            f"Join MineNova with my invite link! Earn 100 points daily for up to 15 days: {referral_link}",
            safe=""
        )
    )

    await message.answer(
        "🎁 MINENOVA — INVITE & EARN\n\n"
        f"👥 Earn {REFERRAL_REWARD} NOVA Points for each successful referral.\n\n"
        "HOW IT WORKS\n"
        "1. Share your personal invite link.\n"
        "2. Your friend opens MineNova using your link and starts the bot.\n"
        f"3. Your {REFERRAL_REWARD}-point reward is credited after successful registration.\n\n"
        f"🔗 YOUR INVITE LINK:\n{referral_link}",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="📤 Share Invite", url=share_url)],
                [InlineKeyboardButton(
                    text="🚀 Open MineNova",
                    web_app=WebAppInfo(url="https://raja2358.github.io/minenova/?v=19ee711")
                )]
            ]
        )
    )


@dp.message(Command("wallet"))
async def wallet_command(message: Message):
    await message.answer(
        "👛 MineNova Wallet\n\n"
        "Open MineNova and save your public BNB Smart Chain (BEP-20) receiving address on the Wallet page.\n"
        "Manual address saving does not verify ownership. Final eligibility and distribution checks will be announced before the claim period.\n\n"
        "⚠️ Never share your private key or recovery phrase.",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="🚀 Open MineNova Wallet",
                        web_app=WebAppInfo(
                            url="https://raja2358.github.io/minenova/?v=19ee711"
                        )
                    )
                ]
            ]
        )
    )


@dp.message(Command("mywallet"))
async def mywallet_command(message: Message):
    user_id = message.from_user.id

    with get_db() as db:
        result = db.execute(
            """
            SELECT wallet_address, wallet_verified
            FROM users
            WHERE user_id = %s
            """,
            (user_id,)
        ).fetchone()

    if not result or not result[0]:
        await message.answer(
            "❌ No wallet registered yet.\n"
            "Open MineNova → Wallet and save your public BNB Smart Chain (BEP-20) address."
        )
        return

    verification_status = "Verified ✓" if result[1] else "NOT VERIFIED"
    await message.answer(
        f"👛 Your MineNova Wallet:\n\n{result[0]}\n"
        f"Status: {verification_status}"
    )


async def main():
    init_db()
    print("MineNova PostgreSQL Mining System is running!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
