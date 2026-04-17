import os

import aiosqlite

DB_PATH = os.getenv("DB_PATH", "./bot.db")

_db: aiosqlite.Connection | None = None


async def _get_db() -> aiosqlite.Connection:
    global _db
    if _db is None:
        _db = await aiosqlite.connect(DB_PATH)
        _db.row_factory = aiosqlite.Row
    return _db


async def init():
    db = await _get_db()
    await db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            user_id   INTEGER PRIMARY KEY,
            username  TEXT,
            full_name TEXT,
            created   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS results (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id   INTEGER NOT NULL,
            section   TEXT NOT NULL,
            correct   INTEGER NOT NULL,
            total     INTEGER NOT NULL,
            ts        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
        );
    """)
    await db.commit()


async def upsert_user(user_id: int, username: str | None, full_name: str | None):
    db = await _get_db()
    await db.execute(
        """INSERT INTO users (user_id, username, full_name)
           VALUES (?, ?, ?)
           ON CONFLICT(user_id) DO UPDATE SET username=excluded.username, full_name=excluded.full_name""",
        (user_id, username, full_name),
    )
    await db.commit()


async def save_result(user_id: int, section: str, correct: int, total: int):
    db = await _get_db()
    await db.execute(
        "INSERT INTO results (user_id, section, correct, total) VALUES (?, ?, ?, ?)",
        (user_id, section, correct, total),
    )
    await db.commit()


async def get_user_stats(user_id: int) -> dict | None:
    db = await _get_db()
    cursor = await db.execute(
        """SELECT COUNT(*) AS quizzes,
                  COALESCE(SUM(correct), 0) AS total_correct,
                  COALESCE(SUM(total), 0) AS total_questions,
                  CASE WHEN SUM(total) > 0
                       THEN CAST(SUM(correct) AS REAL) / SUM(total) * 100
                       ELSE 0 END AS avg_percent
           FROM results WHERE user_id = ?""",
        (user_id,),
    )
    row = await cursor.fetchone()
    if not row or row["quizzes"] == 0:
        return None
    return {
        "quizzes": row["quizzes"],
        "total_correct": row["total_correct"],
        "total_questions": row["total_questions"],
        "avg_percent": row["avg_percent"],
    }
