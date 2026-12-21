"""Перевірка пулу підключень і нічної копії на справжньому Postgres (DATABASE_URL)."""
import os, sys
sys.path.insert(0, os.path.abspath('.'))
import db, backup

ok = True
def check(cond, msg):
    global ok
    print(('OK   ' if cond else 'FAIL ') + msg)
    ok = ok and cond

c = db.get_connection()
with c.cursor() as cur:
    cur.execute("CREATE TABLE IF NOT EXISTS pool_t (v INT)")
    cur.execute("DELETE FROM pool_t")
c.commit()
raw = c._conn
c.close()
c.close()  # подвійне закриття не ламає пул
check(len(db._pool) == 1, 'підключення повернулось у пул один раз')

c2 = db.get_connection()
check(c2._conn is raw, 'наступний запит бере те саме підключення')
c2.execute("INSERT INTO pool_t VALUES (1)")
c2.close()  # без commit — запис має зникнути, як і раніше
c3 = db.get_connection()
n = c3.execute("SELECT count(*) FROM pool_t").fetchone()[0]
check(n == 0, 'незбережений запис відкинуто при close()')
c3.close()

with db.get_connection() as c4:
    c4.execute("INSERT INTO pool_t VALUES (2)")
c5 = db.get_connection()
check(c5.execute("SELECT count(*) FROM pool_t").fetchone()[0] == 1, 'with-блок зберігає запис')
c5.close()

raw.close()  # підключення «вмерло» в пулі
c6 = db.get_connection()
check(c6 is not None and c6.execute("SELECT 1").fetchone()[0] == 1, 'мертве підключення замінюється новим')
c6.close()

db.init_db()
r = backup.make_snapshot(force=True)
check(r is not None and r[1] > 10 and r[0] == 1, f'нічна копія зроблена: {r}')
check(backup.make_snapshot(force=True) is None, 'друга копія того ж дня не робиться')
c7 = db.get_connection()
n = c7.execute("SELECT count(*) FROM backup.snapshots WHERE tbl = 'hryaky'").fetchone()[0]
c7.close()
check(n == 1, 'у копії є таблиця hryaky')

print('pool OK' if ok else 'pool FAILED')
sys.exit(0 if ok else 1)
