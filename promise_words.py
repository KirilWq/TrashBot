"""
🤞 Як бот впізнає обіцянку у звичайному повідомленні: «завтра точно в зал», «з понеділка кидаю курити».

Тут лише слова й дати, без Telegram, бази й ШІ. parse() повертає, про що обіцянка і коли спитати,
або None. Краще пропустити десять обіцянок, ніж раз чіплятись до того, хто нічого не обіцяв,
тому питання, «може», «якщо», чужі слова й серйозні теми (лікарні, війна, смерть) бот не чіпає.
"""
import re
from datetime import datetime, timedelta

MAX_LEN = 220            # довші повідомлення це вже розповідь
ASK_FROM, ASK_TO = 10, 21.5   # питаємо лише вдень (за Києвом)


def _rx(*parts):
    return re.compile(r'(?<![\w\'])(?:' + '|'.join(parts) + r')(?![\w\'])')


# ---------------------------------------------------------------- теми

TOPICS = (
    ('quit', re.compile(r"(?:кин\w+|кида\w+|завяз\w+|зав'яз\w+|брош\w+|броса\w+|quit\w*|stop)\s+(?:\w+\s+)?"
                        r"(?:пити|палити|курит\w*|пить|бухат\w*|вейп\w*|сигарет\w*|smok\w+|drink\w+|vap\w+)")),
    ('gym', _rx(r"(?:спорт)?зал(?:у|і|е|ом)?", r"качалк\w+", r"тренуван\w+", r"тренуват\w+", r"тренуюс\w", r"потренуюс\w", r"тренировк\w+",
                r"пробіжк\w+", r"пробежк\w+", r"побіжу", r"побегу", r"бігатиму", r"бігати", r"бегать", r"gym", r"workout",
                r"work out", r"jogging", r"running")),
    ('study', _rx(r"курсов\w+", r"диплом\w*", r"домашк\w+", r"дз", r"лаб[ауиіы]", r"конспект\w*", r"реферат\w*", r"урок\w*",
                  r"вивчу", r"вчитиму\w*", r"вчитис\w", r"вчити", r"выучу", r"учить", r"учиться", r"study", r"homework")),
    ('sleep', _rx(r"ляжу", r"лягаю", r"лягу", r"висплюс\w", r"высплюсь", r"встану", r"встаю", r"прокинус\w", r"проснусь",
                  r"wake up", r"get up", r"go to bed", r"go to sleep")),
    ('clean', _rx(r"прибер\w+", r"поприбираю", r"прибиратиму", r"прибирати", r"приберус\w", r"помию", r"вимию", r"посуд\w*",
                  r"пропилосошу", r"уберу\w*", r"уборк\w+", r"помою", r"пропылесошу", r"clean\w*", r"dishes")),
    ('debt', _rx(r"борг\w*", r"долг\w*", r"поверну (?:гроші|бабки|бабло)", r"віддам (?:гроші|бабки|бабло)",
                 r"верну (?:деньги|бабки|бабло)", r"отдам (?:деньги|бабки|бабло)", r"pay (?:you )?back")),
    ('work', _rx(r"звіт\w*", r"про[єе]кт\w*", r"дороблю", r"доробляю", r"допишу", r"доделаю", r"отч[её]т\w*", r"презентац\w+",
                 r"report", r"project", r"finish")),
)


def topic_of(text):
    for name, rx in TOPICS:
        if rx.search(text):
            return name
    return 'any'


# ---------------------------------------------------------------- хто що зробить

_VERBS = _rx(
    # українською
    r"піду", r"поїду", r"йду", r"іду", r"їду", r"зроблю", r"роблю", r"куплю", r"почну", r"починаю", r"кину", r"кидаю",
    r"здам", r"вивчу", r"сяду", r"сідаю", r"напишу", r"подзвоню", r"зателефоную", r"наберу", r"приберу", r"приберуся",
    r"приберусь", r"поприбираю", r"помию", r"вимию", r"полагоджу", r"відремонтую", r"допишу", r"дороблю", r"закінчу",
    r"встану", r"прокинусь", r"прокинуся", r"ляжу", r"лягаю", r"висплюсь", r"висплюся", r"побіжу", r"прийду", r"приїду",
    r"зайду", r"заїду", r"принесу", r"привезу", r"віддам", r"поверну", r"скину", r"надішлю", r"відправлю", r"запишусь",
    r"запишуся", r"займусь", r"займуся", r"візьмусь", r"візьмуся", r"схожу", r"сходжу", r"приготую", r"зварю", r"спечу",
    r"прочитаю", r"подивлюсь", r"подивлюся", r"пограю", r"зіграю", r"покажу", r"розкажу", r"оплачу", r"заберу",
    r"поставлю", r"намалюю", r"зберу", r"розберу", r"потренуюсь", r"потренуюся", r"тренуюсь", r"тренуюся", r"пропилосошу",
    r"зав'яжу", r"\w{2,}тиму(?:сь|ся)?",
    # російською
    r"пойду", r"поеду", r"иду", r"еду", r"сделаю", r"начну", r"начинаю", r"брошу", r"бросаю", r"сдам", r"выучу",
    r"позвоню", r"уберу", r"уберусь", r"помою", r"починю", r"доделаю", r"закончу", r"проснусь", r"лягу", r"высплюсь",
    r"побегу", r"приду", r"приеду", r"отдам", r"верну", r"отправлю", r"займусь", r"возьмусь", r"съезжу", r"заеду",
    r"приготовлю", r"сварю", r"прочитаю", r"посмотрю", r"поиграю", r"сыграю", r"расскажу", r"нарисую", r"соберу",
    r"разберу", r"потренируюсь", r"пропылесошу", r"завяжу",
    # англійською
    r"i'll \w+", r"i will \w+", r"i'?m gonna \w+", r"i am gonna \w+", r"i'?m going to \w+", r"i am going to \w+", r"imma \w+",
    # буду + що робити
    r"буду (?:\w+ ){0,2}?\w+(?:ти|тися|тись|ть|ться)",
)
_GYM_NO_VERB = _rx(r"(?:в|у|до|на) (?:спорт)?зал(?:у)?", r"(?:в|у|до|на) качалк\w", r"на тренуванн\w", r"на тренировку",
                   r"на пробіжку", r"на пробежку", r"to the gym")
_SURE = _rx(r"точно", r"стопудово", r"сто пудів", r"сто пудов", r"по-?любому", r"обов'язково", r"обязательно", r"нарешті",
            r"наконец(?:-то)?", r"залізно", r"железно", r"definitely", r"for sure", r"finally")
_VOW = _rx(r"обіцяю", r"клянус[ья]?", r"присягаюс[ья]", r"зуб даю", r"даю зуб", r"даю слово", r"слово даю", r"слово честі",
           r"бля буду", r"обещаю", r"i promise", r"i swear")
_VOW_INF = _rx(r"(?:обіцяю|присягаюс[ья]|обещаю|клянус[ья]?) (?:\w+ ){0,2}?\w{2,}(?:ти|тися|тись|ть|ться)", r"i promise (?:not )?to \w+")
_NOT = _rx(r"не (?:\w+ )?\w+", r"ні(?:коли|чого)", r"никогда", r"won't", r"will not", r"not", r"never")

# Одне з цього в реченні, і бот мовчить
_HEDGE = _rx(r"може", r"можливо", r"мабуть", r"напевно", r"напевне", r"певно", r"якщо", r"якби", r"хіба", r"навряд", r"наче",
             r"типу", r"думаю", r"здається", r"хочу", r"хотілось", r"треба", r"надо", r"нужно", r"хотелось", r"би", r"б", r"спробую", r"постараюс\w", r"жартую", r"коли-небудь",
             r"может", r"возможно", r"наверное", r"наверно", r"если", r"вряд", r"кажется", r"бы", r"попробую", r"шучу",
             r"maybe", r"perhaps", r"might", r"if", r"probably", r"i think", r"i guess", r"want", r"need", r"try", r"kidding")
_OTHERS = _rx(r"ти", r"він", r"вона", r"воно", r"вони", r"ви", r"хто", r"хтось", r"ты", r"он", r"она", r"они", r"вы", r"кто",
              r"he", r"she", r"they", r"who", r"сказа\w+", r"каза\w+", r"каже", r"кажуть", r"каже?ш", r"говор\w+", r"пише",
              r"пишет", r"said", r"says", r"told")
# Про таке не жартуємо (бере й pig_ai.py)
SERIOUS = re.compile(
    r"помр|вмр[уе]|здохн|сдохн|умр[уеё]|смерт|повіш|повеш|суїцид|суицид|самогуб|самоуб|вкорот|порізат|порежу|поріжу|"
    r"вб['’]?[юеє]|уб[ьи]ю|убить|вбити|заріж|зареж|застрел|похорон|поминк|цвинтар|кладбищ|лікар|врач|аналіз|анализ|"
    r"операці|операци|хімі[яюої]|химиотерап|діагноз|диагноз|психолог|психіатр|психиатр|терапевт|аборт|наркот|"
    r"фронт|військ|войск|воєн|воен|армі|арми|тцк|мобіліз|мобилиз|повістк|повестк|бригад|позиці[їйю]|позици[июй]|"
    r"евакуац|эвакуац|обстріл|обстрел|тривог|(?<!\w)суд(?!\w)|(?<!\w)суд[іу](?!\w)|поліці|полици|розлуч|развод|"
    r"\bkill|\bdie\b|suicid|funeral|hospital|surgery|doctor|clinic|\barmy\b|\bcourt\b|police|divorce")

# ---------------------------------------------------------------- коли

_DAYS = (
    (r"понеділ(?:ок|ка)", r"понедельник\w?", r"monday"), (r"вівтор(?:ок|ка)", r"вторник\w?", r"tuesday"),
    (r"серед[уи]", r"сред[уы]", r"wednesday"), (r"четвер(?:га)?", r"четверга?", r"thursday"),
    (r"п'?ятниц[юі]", r"пятниц[уы]", r"friday"), (r"субот[уи]", r"суббот[уы]", r"saturday"),
    (r"неділ[юі]", r"воскресень[ея]", r"sunday"),
)
_WEEKDAYS = [_rx(r"(?:в|у|з|із|с|со|во|on|from|next|this) (?:цей |цю |эту |этот |наступн\w+ |следующ\w+ )?(?:" + '|'.join(d) + ')')
             for d in _DAYS]
_AFTER_TOMORROW = _rx(r"післязавтра", r"після завтра", r"послезавтра", r"after tomorrow")
_TOMORROW = _rx(r"завтра", r"tomorrow")
_TODAY = _rx(r"сьогодні", r"сьодні", r"сегодня", r"today", r"tonight")
_WEEKEND = _rx(r"на вихідних", r"на ці вихідні", r"на выходных", r"(?:this|on the) weekend")
_NEXT_WEEK = _rx(r"на (?:наступному|наступний|тому|следующей|той) (?:тижні|тиждень|неделе)", r"next week")
_NEW_YEAR = _rx(r"(?:з|із|після|с|со|после) нового року", r"(?:с|после) нового года", r"(?:in|from|after) (?:the )?new year")
_IN_DAYS = _rx(r"(?:через|за|in) (\d{1,2}|два|три|две|two|three) (?:дні|днів|дня|дней|days)")
_IN_WEEK = _rx(r"через тиждень", r"через неделю", r"in a week")
_NUM = {'два': 2, 'две': 2, 'two': 2, 'три': 3, 'three': 3}

_MORNING = _rx(r"вранці", r"зранку", r"рано", r"утром", r"с утра", r"morning", r"early")
_EVENING = _rx(r"ввечері", r"увечері", r"вечором", r"вечером", r"evening", r"tonight", r"ніч", r"вночі", r"ночью", r"night")
_BEDTIME = _rx(r"ляжу", r"лягаю", r"лягу", r"висплюс\w", r"высплюсь", r"go to bed", r"go to sleep")
_DAYTIME = _rx(r"вдень", r"в обід", r"днем", r"в обед", r"afternoon")
_HOUR = re.compile(r"(?<!\w)(?:о|об|в|у|к|at|до) (\d{1,2})(?::(\d\d))?(?![\w:])(?! ?(?:год|час|хв|мин|кг|грн|раз|min|hour|%|₴))")


def normalize(text):
    t = text.lower().replace('ё', 'е')
    t = re.sub(r"[’ʼ`´‘]", "'", t)
    return re.sub(r'[ \t\xa0]+', ' ', t).strip()


def _day_and_kind(s, now):
    """(дата, 'day'|'span') або None. Після опівночі «завтра» це той день, що вже почався."""
    today = now.date()
    evening_of = today - timedelta(days=1) if now.hour < 4 else today
    m = _IN_DAYS.search(s)
    if m:
        n = _NUM.get(m.group(1)) or int(m.group(1))
        return (today + timedelta(days=n), 'day') if 1 <= n <= 30 else None
    if _AFTER_TOMORROW.search(s):
        return evening_of + timedelta(days=2), 'day'
    if _TOMORROW.search(s):
        return evening_of + timedelta(days=1), 'day'
    if _TODAY.search(s):
        return today, 'day'
    if _NEW_YEAR.search(s):
        year = now.year + (1 if now.month > 1 else 0)
        return datetime(year, 1, 3).date(), 'span'
    for i, rx in enumerate(_WEEKDAYS):
        if rx.search(s):
            return today + timedelta(days=(i - today.weekday() - 1) % 7 + 1), 'day'
    if _WEEKEND.search(s):
        ahead = (6 - today.weekday()) % 7
        return today + timedelta(days=ahead or (0 if now.hour < 15 else 7)), 'span'
    if _NEXT_WEEK.search(s):
        return today + timedelta(days=(6 - today.weekday()) + 7), 'span'
    if _IN_WEEK.search(s):
        return today + timedelta(days=7), 'span'
    return None


def _ask_at(day, kind, s, now, jitter):
    """Коли питати: щоб справа вже встигла статись, але не вночі."""
    at = lambda d, h, m=0: datetime(d.year, d.month, d.day, h, m, tzinfo=now.tzinfo)
    next_day = day + timedelta(days=1)
    hour = _HOUR.search(s) if kind == 'day' else None
    if hour and int(hour.group(1)) < 24:
        h = int(hour.group(1))
        if 1 <= h <= 7 and not _MORNING.search(s) and topic_of(s) != 'sleep':
            h += 12
        due = at(day, h, int(hour.group(2) or 0) % 60) + timedelta(hours=2)
    elif _EVENING.search(s) or _BEDTIME.search(s):
        due = at(next_day, 11)
    elif _MORNING.search(s):
        due = at(day, 12)
    elif _DAYTIME.search(s):
        due = at(day, 17)
    else:
        due = at(day, 20)
    due += timedelta(minutes=jitter)
    return fit(due, now)


def fit(due, now):
    """Зсуває час у денне вікно й не раніше, ніж за годину."""
    if due < now + timedelta(hours=1):
        due = (now + timedelta(days=1)).replace(hour=11, minute=due.minute, second=0, microsecond=0)
    h = due.hour + due.minute / 60
    if h > ASK_TO:
        due = (due + timedelta(days=1)).replace(hour=11)
    elif h < ASK_FROM:
        due = due.replace(hour=ASK_FROM if due.hour >= 4 else 11)
    return due


def _strip_quotes(text):
    text = re.sub(r'«[^»]*»|"[^"]*"|“[^”]*”|„[^“”]*[“”]', ' … ', text)
    return '\n'.join(line for line in text.split('\n') if not line.lstrip().startswith('>'))


def _parse_sentence(s, now, jitter):
    if '?' in s or '…' in s or _HEDGE.search(s) or _OTHERS.search(s):
        return None
    vow = bool(_VOW.search(s))
    clauses = [c.strip() for c in re.split(r'[,()]|:(?!\d)| - | – | — ', s) if c.strip()]
    acts, whens = [], []
    for i, c in enumerate(clauses):
        neg = _NOT.search(c)
        if (_VERBS.search(c) or (vow and _VOW_INF.search(c))) and (not neg or vow):
            acts.append((i, bool(neg)))
        elif not neg and _GYM_NO_VERB.search(c) and (vow or _SURE.search(s) or len(s.split()) <= 5):
            acts.append((i, False))
        if _day_and_kind(c, now):
            whens.append(i)
    if not acts:
        return None
    for i, hold in acts:
        for j in whens:
            # «завтра, чесно, піду»: сусідній шматок рахується, лише коли в ньому саме слово «завтра»
            if i == j or (abs(i - j) <= 2 and len(clauses[j].split()) == 1) or (vow and abs(i - j) <= 2):
                day, kind = _day_and_kind(clauses[j], now)
                topic = 'hold' if hold else topic_of(clauses[i])
                return topic, _ask_at(day, kind, clauses[j] + ' ' + clauses[i], now, jitter)
    if vow and not whens:   # «обіцяю кинути курити»: дати нема, спитаємо за два дні
        i, hold = acts[0]
        day = now.date() + timedelta(days=2)
        return ('hold' if hold else topic_of(clauses[i])), _ask_at(day, 'span', '', now, jitter)
    return None


def parse(text, now, jitter=0):
    """(тема, datetime коли спитати) або None. now з часовим поясом чату."""
    if not text or len(text) > MAX_LEN or 'http' in text:
        return None
    t = normalize(text)
    if SERIOUS.search(t):
        return None
    for s in re.split(r'(?<=[.!?;\n])\s*|\n+', _strip_quotes(t)):
        found = _parse_sentence(s.rstrip('.!; '), now, jitter) if s.strip() else None
        if found:
            return found
    return None


# ---------------------------------------------------------------- відповідь словами на питання бота

_A_LATER = _rx(r"завтра", r"потім", r"пізніше", r"ще ні", r"ще не", r"не встиг\w*", r"потом", r"позже", r"еще нет", r"еще не",
               r"не успел\w*", r"tomorrow", r"later", r"not yet")
_A_NO = _rx(r"ні", r"нє", r"не", r"неа", r"нєа", r"нет", r"забив", r"забила", r"забил", r"проспа\w+", r"злив\w*", r"no", r"nope", r"nah",
            r"didn't", r"failed")
_A_YES = _rx(r"так", r"да", r"ага", r"угу", r"є", r"есть", r"було", r"было", r"зроб\w+", r"сдела\w+", r"сходи\w+", r"ходи\w+",
             r"зда\w+", r"сда\w+", r"тримаюс\w", r"держусь", r"звісно", r"конечно", r"готово", r"вийшло", r"получилось",
             r"yes", r"yep", r"yeah", r"yup", r"done", r"did", r"sure")


def answer(text):
    """'y', 'n', 'l' (пізніше) або None. Лише короткі відповіді, з довгими бот не вгадує."""
    t = normalize(text or '')
    if not t or len(t.split()) > 6 or '?' in t:
        return None
    if _A_LATER.search(t):
        return 'l'
    if _A_NO.search(t):
        return 'n'
    return 'y' if _A_YES.search(t) else None
