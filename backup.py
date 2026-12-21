"""
Нічна копія даних: раз на добу після 04:00 за Києвом усі таблиці схеми public
копіюються в одну таблицю backup.snapshots (день, таблиця, усі рядки як JSON).
Зберігаються останні KEEP_DAYS днів.

Відновити одну таблицю (приклад, у SQL-редакторі Supabase):
    -- подивитись, які дні є
    SELECT day, count(*) FROM backup.snapshots GROUP BY day ORDER BY day DESC;
    -- повернути таблицю hryaky на 21.12.2026
    BEGIN;
    DELETE FROM public.hryaky;
    INSERT INTO public.hryaky
    SELECT * FROM jsonb_populate_recordset(NULL::public.hryaky,
        (SELECT data FROM backup.snapshots WHERE day = '2026-12-21' AND tbl = 'hryaky'));
    COMMIT;
"""
import logging
from datetime import datetime, timedelta

from db import get_connection

logger = logging.getLogger(__name__)

KEEP_DAYS = 7
RUN_AFTER_HOUR = 4  # за Києвом


def _kyiv_now():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo('Europe/Kiev'))
    except Exception:
        return datetime.utcnow() + timedelta(hours=2)


def make_snapshot(force=False):
    """Робить копію, якщо сьогодні її ще немає. Повертає (днів, таблиць, рядків) або None."""
    now = _kyiv_now()
    if not force and now.hour < RUN_AFTER_HOUR:
        return None
    day = now.strftime('%Y-%m-%d')
    conn = get_connection()
    if not conn:
        return None
    try:
        with conn.cursor() as cur:
            cur.execute("CREATE SCHEMA IF NOT EXISTS backup")
            cur.execute("""CREATE TABLE IF NOT EXISTS backup.snapshots (
                day DATE NOT NULL, tbl TEXT NOT NULL, n_rows INTEGER NOT NULL,
                data JSONB NOT NULL, created_at TIMESTAMPTZ DEFAULT now(),
                PRIMARY KEY (day, tbl))""")
            conn.commit()
            # одна копія на день, навіть якщо бот запущено кілька разів
            cur.execute("SELECT pg_try_advisory_xact_lock(724001)")
            if not cur.fetchone()[0]:
                conn.rollback()
                return None
            cur.execute("SELECT 1 FROM backup.snapshots WHERE day = %s LIMIT 1", (day,))
            if cur.fetchone():
                conn.rollback()
                return None
            cur.execute("""SELECT tablename FROM pg_tables
                           WHERE schemaname = 'public' AND tablename NOT LIKE 'backup%'
                           ORDER BY tablename""")
            tables = [r[0] for r in cur.fetchall()]
            total = 0
            for t in tables:
                ident = '"' + t.replace('"', '""') + '"'
                cur.execute(f"""INSERT INTO backup.snapshots (day, tbl, n_rows, data)
                                SELECT %s, %s, count(*), coalesce(jsonb_agg(x), '[]'::jsonb)
                                FROM public.{ident} x RETURNING n_rows""", (day, t))
                total += cur.fetchone()[0]
            cur.execute("DELETE FROM backup.snapshots WHERE day < %s::date - %s", (day, KEEP_DAYS - 1))
            cur.execute("SELECT count(DISTINCT day) FROM backup.snapshots")
            days = cur.fetchone()[0]
        conn.commit()
        logger.info(f"💾 Нічна копія {day}: {len(tables)} таблиць, {total} рядків (зберігається днів: {days})")
        return days, len(tables), total
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.error(f"❌ Нічна копія не вдалась: {e}", exc_info=True)
        return None
    finally:
        conn.close()


def backup_job():
    """Фонова задача (раз на 10 хвилин): робить копію раз на добу після 04:00."""
    make_snapshot()
