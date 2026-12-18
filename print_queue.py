import sqlite3
import threading

from datetime import datetime


DB_FILE = (
    "/opt/telegram-print-bot/"
    "print_queue.db"
)


_db_lock = threading.Lock()


def get_connection():

    conn = sqlite3.connect(
        DB_FILE,
        timeout=30
    )

    conn.row_factory = sqlite3.Row

    return conn


def init_db():

    with _db_lock:

        conn = get_connection()

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS print_jobs (

                id INTEGER PRIMARY KEY AUTOINCREMENT,

                telegram_user_id INTEGER NOT NULL,

                telegram_username TEXT,

                chat_id INTEGER,

                filename TEXT NOT NULL,

                file_path TEXT NOT NULL,

                pages TEXT,

                copies INTEGER NOT NULL DEFAULT 1,

                orientation TEXT NOT NULL DEFAULT 'portrait',

                scale INTEGER NOT NULL DEFAULT 100,

                scale_mode TEXT NOT NULL DEFAULT 'percent',

                status TEXT NOT NULL DEFAULT 'pending',

                created_at TEXT NOT NULL,

                started_at TEXT,

                completed_at TEXT,

                error TEXT,

                cups_job_id TEXT

            )
            """
        )

        # ---------------------------------------------------------
        # Миграция старой базы
        # ---------------------------------------------------------

        columns = {

            row["name"]

            for row in conn.execute(
                "PRAGMA table_info(print_jobs)"
            ).fetchall()

        }

        if "chat_id" not in columns:

            conn.execute(
                """
                ALTER TABLE print_jobs
                ADD COLUMN chat_id INTEGER
                """
            )

        if "cups_job_id" not in columns:

            conn.execute(
                """
                ALTER TABLE print_jobs
                ADD COLUMN cups_job_id TEXT
                """
            )

        if "scale" not in columns:

            conn.execute(
                """
                ALTER TABLE print_jobs
                ADD COLUMN scale INTEGER NOT NULL DEFAULT 100
                """
            )

        # Новый режим масштабирования. У старых записей
        # применяется значение по умолчанию 'percent',
        # то есть прежнее поведение сохранено.

        if "scale_mode" not in columns:

            conn.execute(
                """
                ALTER TABLE print_jobs
                ADD COLUMN scale_mode TEXT NOT NULL
                DEFAULT 'percent'
                """
            )

        conn.commit()

        conn.close()


def add_job(
    telegram_user_id,
    telegram_username,
    chat_id,
    filename,
    file_path,
    pages,
    copies,
    orientation,
    scale=100,
    scale_mode="percent"
):

    with _db_lock:

        conn = get_connection()

        cursor = conn.execute(
            """
            INSERT INTO print_jobs (

                telegram_user_id,

                telegram_username,

                chat_id,

                filename,

                file_path,

                pages,

                copies,

                orientation,

                scale,

                scale_mode,

                status,

                created_at

            )

            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
            """,

            (
                telegram_user_id,

                telegram_username,

                chat_id,

                filename,

                file_path,

                pages,

                copies,

                orientation,

                scale,

                scale_mode,

                datetime.now().isoformat(
                    timespec="seconds"
                )
            )
        )

        job_id = cursor.lastrowid

        conn.commit()

        conn.close()

        return job_id


def get_next_job():

    with _db_lock:

        conn = get_connection()

        row = conn.execute(
            """
            SELECT *
            FROM print_jobs
            WHERE status = 'pending'
            ORDER BY id ASC
            LIMIT 1
            """
        ).fetchone()

        conn.close()

        return row


def get_job(job_id):

    with _db_lock:

        conn = get_connection()

        row = conn.execute(
            """
            SELECT *
            FROM print_jobs
            WHERE id = ?
            """,
            (
                job_id,
            )
        ).fetchone()

        conn.close()

        return row


def mark_printing(
    job_id,
    cups_job_id=None
):

    with _db_lock:

        conn = get_connection()

        conn.execute(
            """
            UPDATE print_jobs

            SET
                status = 'printing',
                started_at = ?,
                cups_job_id = ?

            WHERE id = ?
            """,

            (
                datetime.now().isoformat(
                    timespec="seconds"
                ),

                cups_job_id,

                job_id
            )
        )

        conn.commit()

        conn.close()


def set_cups_job_id(
    job_id,
    cups_job_id
):

    with _db_lock:

        conn = get_connection()

        conn.execute(
            """
            UPDATE print_jobs
            SET cups_job_id = ?
            WHERE id = ?
            """,

            (
                cups_job_id,
                job_id
            )
        )

        conn.commit()

        conn.close()


def mark_completed(
    job_id
):

    with _db_lock:

        conn = get_connection()

        conn.execute(
            """
            UPDATE print_jobs

            SET
                status = 'completed',
                completed_at = ?,
                error = NULL

            WHERE id = ?
            """,

            (
                datetime.now().isoformat(
                    timespec="seconds"
                ),

                job_id
            )
        )

        conn.commit()

        conn.close()


def mark_failed(
    job_id,
    error
):

    with _db_lock:

        conn = get_connection()

        conn.execute(
            """
            UPDATE print_jobs

            SET
                status = 'failed',
                completed_at = ?,
                error = ?

            WHERE id = ?
            """,

            (
                datetime.now().isoformat(
                    timespec="seconds"
                ),

                str(error),

                job_id
            )
        )

        conn.commit()

        conn.close()


def mark_cancelled(
    job_id,
    error=None
):

    with _db_lock:

        conn = get_connection()

        conn.execute(
            """
            UPDATE print_jobs

            SET
                status = 'cancelled',
                completed_at = ?,
                error = ?

            WHERE id = ?
            AND status IN ('pending', 'printing')
            """,

            (
                datetime.now().isoformat(
                    timespec="seconds"
                ),

                str(error)
                if error
                else None,

                job_id
            )
        )

        conn.commit()

        conn.close()


def get_queue():

    with _db_lock:

        conn = get_connection()

        rows = conn.execute(
            """
            SELECT *
            FROM print_jobs

            WHERE status IN (
                'pending',
                'printing'
            )

            ORDER BY id ASC
            """
        ).fetchall()

        conn.close()

        return rows


def get_user_jobs(
    telegram_user_id
):

    with _db_lock:

        conn = get_connection()

        rows = conn.execute(
            """
            SELECT *
            FROM print_jobs

            WHERE telegram_user_id = ?

            ORDER BY id DESC

            LIMIT 20
            """,

            (
                telegram_user_id,
            )
        ).fetchall()

        conn.close()

        return rows


def get_cancelable_job(
    job_id,
    telegram_user_id
):

    with _db_lock:

        conn = get_connection()

        row = conn.execute(
            """
            SELECT *
            FROM print_jobs

            WHERE id = ?

            AND telegram_user_id = ?

            AND status IN (
                'pending',
                'printing'
            )
            """,

            (
                job_id,
                telegram_user_id
            )
        ).fetchone()

        conn.close()

        return row


def recover_stuck_jobs():

    with _db_lock:

        conn = get_connection()

        conn.execute(
            """
            UPDATE print_jobs

            SET
                status = 'pending',
                started_at = NULL,
                cups_job_id = NULL

            WHERE status = 'printing'
            """
        )

        conn.commit()

        conn.close()
