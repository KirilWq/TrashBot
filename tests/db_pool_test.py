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

# День закоханих: 7–15 лютого за Києвом
w = db.seasonal_window_for_year('valentine', 2027)
check(w == (db._kyiv_ts(2027, 2, 7), db._kyiv_ts(2027, 2, 16)), 'вікно Дня закоханих 7–15 лютого')
check(db.seasonal_window('valentine', db._kyiv_ts(2027, 2, 10)) == w, '10 лютого івент іде')
# Вікторина чату: лише одна перша правильна відповідь
check(db.quiz_party_start(-5, 1), 'вікторина почалась')
check(not db.quiz_party_start(-5, 2), 'другий раунд поки йде перший не починається')
db.quiz_party_set_question(-5, 1, 0, 7)
check(db.quiz_party_answer(-5, 1, 0, 11) and not db.quiz_party_answer(-5, 1, 0, 12), 'перша правильна відповідь лише одна')
db.quiz_party_end(-5, 1)
check(db.quiz_party_start(-5, 3), 'після кінця можна нову')
# Фрази гравців: на перевірці -> схвалено один раз
pid = db.phrase_add(-6, 'insult', 'тестова фраза', 21)
check(pid and db.phrase_decide(pid, -6, True) == ('insult', 'тестова фраза'), 'фразу схвалено')
check(db.phrase_decide(pid, -6, False) is None, 'вдруге фразу не вирішити')
check(db.phrases_approved(-6).get('insult') == ['тестова фраза'], 'схвалена фраза в пулі чату')
# Сезон: переможець місяця нагороджується один раз
m = db._month_key(1)
db._ensure_season()
db._q("INSERT INTO season_points (chat_id, month, user_id, name, kg) VALUES (-7, %s, 31, '@a', 50), (-7, %s, 32, '@b', 90)", (m, m))
closed = db.season_close_month(m)
check(closed == [(-7, 32, '@b', 90)], f'переможець сезону: {closed}')
check(db.season_close_month(m) == [], 'сезон не закривається двічі')
# Перегони: без дублів, лише в стані запису
check(db.race_open(-8, 1) and not db.race_open(-8, 2), 'одні перегони на чат')
check(db.race_join(-8, 1, 41, '@x') == 1 and db.race_join(-8, 1, 41, '@x') is None, 'двічі не записатись')
check(db.race_join(-8, 1, 42, '@y') == 2, 'другий учасник')
check(db.race_set_status(-8, 1, 'run', from_status='join') and db.race_join(-8, 1, 43, '@z') is None, 'після старту запис закрито')
db.race_set_status(-8, 1, 'done')
check(db.race_open(-8, 3), 'нові перегони після кінця')
print('pool OK' if ok else 'pool FAILED')
sys.exit(0 if ok else 1)
