"""
🤞 Як бот впізнає обіцянку у звичайному повідомленні: «завтра точно в зал», «з понеділка кидаю курити».

Тут лише слова й дати, без Telegram, бази й ШІ. parse() повертає, про що обіцянка і коли спитати, або None.
Щоб бот щось записав, у повідомленні має бути дві речі:
- коли: «завтра», «ввечері», «в понеділок», «коли приїду», «через годину», «після роботи», «5 січня»...
- що: дія від першої особи («скину», «поїдемо», «треба здати»), подія («іспит», «концерт») або куди («завтра на пошту»).
Решту речень зі словом про час («завтра», «завтра у нас тренування», «ну я завтра мабуть не прийду») беремо
з темою 'when': це робить _loose(). Питання, «якщо», чужі плани, погоду й минуле не записуємо, та коли там
є «завтра» чи «сьогодні», бот показує, що бачив (seen()). Серйозні теми (лікарні, війна, смерть) не чіпаємо зовсім.
"""
import re
from datetime import datetime, timedelta

MAX_LEN = 400            # довші повідомлення це вже розповідь
HORIZON = 60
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
    ('sleep', _rx(r"ляжу", r"лягаю", r"лягу", r"висплюс\w", r"высплюсь", r"встану", r"встаю", r"вставати", r"вставать", r"прокинус\w", r"проснусь",
                  r"wake up", r"get up", r"go to bed", r"go to sleep")),
    ('clean', _rx(r"прибер\w+", r"поприбираю", r"прибиратиму", r"прибирати", r"приберус\w", r"помию", r"вимию", r"посуд\w*",
                  r"пропилосошу", r"уберу\w*", r"уборк\w+", r"помою", r"пропылесошу", r"clean\w*", r"dishes")),
    ('debt', _rx(r"борг\w*", r"долг\w*", r"поверну (?:гроші|бабки|бабло)", r"віддам (?:гроші|бабки|бабло)",
                 r"верну (?:деньги|бабки|бабло)", r"отдам (?:деньги|бабки|бабло)", r"pay (?:you )?back")),
    ('work', _rx(r"звіт\w*", r"про[єе]кт\w*", r"дороблю", r"доробляю", r"допишу", r"доделаю", r"отч[её]т\w*", r"презентац\w+",
                 r"report", r"project", r"finish")),
)
EVENTS = _rx(r"іспит\w*", r"екзамен\w*", r"экзамен\w*", r"контрольн\w+", r"залік\w*", r"сесі[яюї]", r"співбесід\w+", r"собеседован\w+",
             r"концерт\w*", r"матч\w*", r"побаченн\w+", r"свидани\w+", r"зустріч\w*", r"встреч\w+", r"збори", r"нарад\w+", r"мітинг\w*",
             r"созвон\w*", r"виступ\w*", r"выступлени\w+", r"змаганн\w+", r"соревновани\w+", r"турнір\w*", r"турнир\w*", r"переїзд\w*",
             r"переезд\w*", r"виліт", r"рейс", r"потяг", r"поїзд", r"поезд", r"вечірк\w+", r"вечеринк\w+", r"туса", r"тусовк\w+",
             r"днюх\w+", r"др", r"день народження", r"день рождения", r"весілл\w+", r"свадьб\w+", r"корпоратив\w*", r"захист", r"защита",
             r"стрім\w*", r"стрим\w*", r"стрижк\w+", r"ремонт\w*", r"похід", r"поход", r"екскурсі\w+", r"экскурси\w+", r"кіно", r"кино",
             r"exam", r"interview", r"concert", r"party", r"meeting", r"flight", r"birthday", r"wedding", r"trip")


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
# Ширше: перша особа впізнається за закінченням або коренем, щоб не перелічувати всі дієслова світу
_STATE = {"знаю", "маю", "думаю", "вважаю", "пам'ятаю", "чекаю", "бажаю", "питаю", "гадаю", "кохаю", "люблю", "відчуваю", "обіцяю", "желаю",
          "считаю", "понимаю", "помню", "обещаю", "ожидаю", "клянусь", "клянуся", "присягаюсь", "присягаюся", "боюсь", "боюся", "сподіваюсь",
          "сподіваюся", "надеюсь", "вибачаюсь", "извиняюсь", "сміюсь", "сміюся", "жартую", "раджу",
          # іменники й займенники з такими самими закінченнями
          "краю", "урожаю", "врожаю", "трамваю", "звичаю", "випадаю", "землю", "краплю", "греблю", "шаблю", "комусь", "чомусь", "якусь", "гуся",
          "урожаем", "трамваем", "случаем", "синюю", "дідусь", "бабуся", "матуся", "маруся", "татусь", "дідуся", "татуся"}
_SELF_END = re.compile(r"[\w']{2,}(?:аю|яю|юю|[бпвмф]лю|юсь|юся|усь|уся)")
_SELF_END_UA = re.compile(r"[\w']{2,}ую")
_WE_END = re.compile(r"[\w']{2,}(?:емо|имо|ємо|їмо)(?:ся|сь)?|\w{3,}аем(?:ся)?")
_SELF_ROOT = re.compile(
    r"піду|\w{0,5}йду|[\w']{0,4}їду|приду|іду|"
    r"\w{0,4}(?:пишу|кажу|ляжу|біжу|сиджу|сижу|ходжу|хожу|беру|несу|везу|веду|кину|гляну|верну|лечу|шлю|дзвоню|звоню|смотрю|"
    r"кінчу|кончу|чищу|пущу|мию|мою|печу|вчу|учу|ставлю|берусь|рішу|решу|лью|ллю|граю|їм)|"
    r"(?:від|з|про|пере|до|по|от|с|за)дам|(?:роз)?почну|начну|візьму|возьму|(?:в|у)?стану|за?сну|за?сяду|присяду|сяду|"
    r"готую|ночую|купую|зустріну|встречу|зможу|смогу|допоможу|помогу|(?:ви|по|до)?п'ю|вип'ю|выпью|з'їжджу|съезжу|(?:по|при|за|у|вы|до)?еду|съем|"
    r"лягу|(?:по)?чекну|хавну|запушу|задеплою|оплачу|заплачу|починю|почну|брошу|сброшу|спрошу|(?:за)?ріжу|вилізу|залізу|"
    r"пойдем|поедем|сделаем|купим|соберемся|встретимся|увидимся|сходим|підем|поїдем|зробим|погнали|рвану|полечу")
_MUST = _rx(r"(?:треба|тре|надо|нужно|маю|маємо|мушу|повинен|повинна|хочу|хочемо|планую|плануємо|збираюс[ья]|думаю|спробую|постараюс\w|"
            r"планирую|собираюсь|должен|должна|попробую|need to|have to|gotta|want to|plan to|gonna|going to) (?:[\w'-]+ ){0,2}?"
            r"(?!п'ять|шість|десять|дев'ять|пять|шесть|девять)(?:[\w']+(?:ти|тися|тись|ть|ться|чь)|[a-z]+)")
_INF = _rx(r"вставати", r"їхати", r"йти", r"іти", r"здавати", r"робити", r"писати", r"вчити", r"вчитись", r"готувати", r"прибирати", r"працювати",
           r"летіти", r"ехать", r"вставать", r"идти", r"делать", r"сдавать", r"работать", r"учить", r"готовить", r"лететь")
_WHERE = re.compile(r"(?:(?:я|ми|мы|точно|знову|опять|нарешті|вже|уже) )*(?:в|у|на|до|к|по|за) [\w'-]{3,}(?: (?:точно|знову|опять))?")
_NO_PLAN = _rx(r"погод\w+", r"дощ\w*", r"дожд\w+", r"сніг\w*", r"снег\w*", r"мороз\w*", r"градус\w*", r"вітер", r"ветер", r"тепло", r"холодно",
               r"мене", r"нас", r"вас", r"тебе", r"неї", r"нього", r"них", r"меня", r"тебя", r"нее", r"него")


def _does(clause):
    """Чи є в шматку дія від «я» або «ми»."""
    if _VERBS.search(clause) or _MUST.search(clause) or _INF.search(clause):
        return True
    ua = re.search(r"[іїєґ']", clause)
    for w in re.findall(r"[\w']+", clause):
        if w not in _STATE and (_SELF_ROOT.fullmatch(w) or _SELF_END.fullmatch(w) or _WE_END.fullmatch(w)
                                or (ua and _SELF_END_UA.fullmatch(w))):
            return True
    return False


_GYM_NO_VERB = _rx(r"(?:в|у|до|на) (?:спорт)?зал(?:у)?", r"(?:в|у|до|на) качалк\w", r"на тренуванн\w", r"на тренировку",
                   r"на пробіжку", r"на пробежку", r"to the gym")
_SURE = _rx(r"точно", r"стопудово", r"сто пудів", r"сто пудов", r"по-?любому", r"обов'язково", r"обязательно", r"нарешті",
            r"наконец(?:-то)?", r"залізно", r"железно", r"definitely", r"for sure", r"finally")
_VOW = _rx(r"обіцяю", r"клянус[ья]?", r"присягаюс[ья]", r"зуб даю", r"даю зуб", r"даю слово", r"слово даю", r"слово честі",
           r"бля буду", r"обещаю", r"i promise", r"i swear")
_VOW_INF = _rx(r"(?:обіцяю|присягаюс[ья]|обещаю|клянус[ья]?) (?:\w+ ){0,2}?\w{2,}(?:ти|тися|тись|ть|ться)", r"i promise (?:not )?to \w+")
_NOT = _rx(r"не (?:\w+ )?\w+", r"ні(?:коли|чого)", r"никогда", r"won't", r"will not", r"not", r"never")

# Одне з цього в реченні, і бот мовчить
_HEDGE = _rx(r"якщо", r"якби", r"хіба", r"навряд", r"наче", r"ніби", r"би", r"б", r"жартую", r"коли-небудь", r"колись",
             r"если", r"вряд", r"бы", r"шучу", r"if", r"might", r"would", r"kidding")
_OTHERS = _rx(r"ти", r"він", r"вона", r"воно", r"вони", r"ви", r"хто", r"хтось", r"ты", r"он", r"она", r"они", r"вы", r"кто",
              r"he", r"she", r"they", r"who")
_REPORTED = _rx(r"сказа\w+", r"каза\w+", r"каже", r"кажуть", r"каже?ш", r"говор\w+", r"пише",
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
    (r"понеділ(?:ок|ка)", r"пн", r"понедельник\w?", r"monday"), (r"вівтор(?:ок|ка)", r"вт", r"вторник\w?", r"tuesday"),
    (r"серед[уи]", r"ср", r"сред[уы]", r"wednesday"), (r"четвер(?:га)?", r"чт", r"четверга?", r"thursday"),
    (r"п'?ятниц[юі]", r"пт", r"пятниц[уы]", r"friday"), (r"субот[уи]", r"сб", r"суббот[уы]", r"saturday"),
    (r"неділ[юі]", r"нд|вс", r"воскресень[еяю]", r"sunday"),
)
_WEEKDAYS = [_rx(r"(?:(?:в|у|з|із|с|со|во|до|к|під|on|from|next|this|by|until|till) (?:цей |цю |эту |этот |наступн\w+ |следующ\w+ )?|(?:наступн|следующ)\w+ )(?:" + '|'.join(d) + ')')
             for d in _DAYS]
_AFTER_TOMORROW = _rx(r"післязавтра", r"після завтра", r"послезавтра", r"after tomorrow")
_TOMORROW = _rx(r"за[вф]тр[аоя]+", r"зав?тар", r"звтра", r"завра", r"за[вф]трашн\w+", r"tomorrow", r"tmrw?")
_TODAY = _rx(r"сьогодн[іияь]+", r"сьогодні?шн\w+", r"сьо?дн[іияь]+", r"сьогонд[іи]", r"с[еи][гв]одн[яеиі]+", r"седн[яі]", r"today", r"tonight")
_WEEKEND = _rx(r"на вихідних", r"на (?:ці )?вихідні", r"на выходных", r"на выходные", r"(?:this|on the) weekend", r"до кінця тижня", r"цього тижня",
               r"на цьому тижні", r"до конца недели", r"на этой неделе", r"this week")
_NEXT_WEEK = _rx(r"наступного тижня", r"на (?:наступному|наступний|тому|следующей|той) (?:тижні|тиждень|неделе)", r"next week")
_NEW_YEAR = _rx(r"на новий рік", r"на новый год", r"на нг", r"після нг", r"после нг", r"(?:з|із|після|с|со|после) нового року", r"(?:с|после) нового года", r"(?:in|from|after) (?:the )?new year")
_IN_DAYS = _rx(r"(?:через|за|in) (\d{1,2}|два|три|две|two|three) (?:дні|днів|дня|дней|days)")
_IN_WEEK = _rx(r"через тиждень", r"за тиждень", r"через неделю", r"in a week", r"після (?:свят|вихідних)", r"после (?:праздников|выходных)",
               r"на свята", r"на праздники", r"на канікулах", r"на каникулах")
_IN_WEEKS = _rx(r"(?:через|за|in) (\d|два|три|две|two|three) (?:тижні|тижнів|недели|недель|weeks)")
_IN_MONTH = _rx(r"через місяць", r"через месяц", r"наступного місяця", r"в следующем месяце", r"next month", r"in a month")
_SOME_DAY = _rx(r"на днях", r"днями", r"цими днями", r"in a few days", r"через (?:пару|кілька|декілька|несколько) (?:днів|дней)")
_MONTHS = ('січн', 'лют', 'берез', 'квіт', 'трав', 'черв', 'лип', 'серп', 'верес', 'жовт', 'листопад', 'груд')
_MONTHS_RU = ('январ', 'феврал', 'март', 'апрел', 'ма[йя]', 'июн', 'июл', 'август', 'сентябр', 'октябр', 'ноябр', 'декабр')
_DATE = re.compile(r"(?<!\w)(\d{1,2})(?:-?го)? (?:(" + ')|('.join(f'{a}|{b}' for a, b in zip(_MONTHS, _MONTHS_RU)) + r"))\w*")
_OF_MONTH = _rx(r"(\d{1,2})(?:-?го)? числа")
_NUM = {'два': 2, 'две': 2, 'two': 2, 'три': 3, 'three': 3}

_MORNING = _rx(r"вранці", r"зранку", r"рано", r"утром", r"с утра", r"morning", r"early")
_EVENING = _rx(r"ввечері", r"увечері", r"вечором", r"вечером", r"evening", r"tonight", r"ніч", r"вночі", r"ночью", r"night")
_BEDTIME = _rx(r"ляжу", r"лягаю", r"лягу", r"висплюс\w", r"высплюсь", r"go to bed", r"go to sleep")
_AFTER_WORK = _rx(r"після (?:роботи|уроків|пар|школи|навчання|зміни|тренування|обіду|вечері)", r"после (?:работы|уроков|пар|школы|учебы|смены|тренировки|обеда|ужина)",
                  r"after (?:work|school|lunch|dinner|class)")
# «через годину», «за пів години», «in 20 minutes»
_IN_HOURS = re.compile(r"(?<!\w)(?:через|за|in) (?:(пів|пол|півтори|полтора|\d{1,3}|одну|дві|две|три|пару|кілька|декілька|несколько|an?|a few) ?)?"
                       r"(годин\w*|год|часа|часов|час|полчаса|хвилин\w*|хв|минут\w*|мин|hours?|minutes?|mins?)(?!\w)")
_HOURS_N = {'пів': .5, 'пол': .5, 'півтори': 1.5, 'полтора': 1.5, 'одну': 1, 'дві': 2, 'две': 2, 'три': 3, 'пару': 2, 'кілька': 3, 'декілька': 3,
            'несколько': 3, 'a': 1, 'an': 1, 'a few': 3}
# «коли приїду», «як буду вдома», «as soon as I get home»
_WHEN_I = _rx(r"(?:як )?тільки", r"коли", r"як", r"щойно", r"після того як", r"поки", r"когда", r"как(?: только)?", r"when i(?:'m)?", r"once i(?:'m)?",
              r"after i", r"as soon as i(?:'m)?")
_WHEN_BE = _rx(r"(?:буду|буде|будемо|будет|будем|матиму) (?:\w+ ?){1,3}", r"(?:get|come|am|'m|finish|wake|arrive|have)\b.*")
_SOON = _rx(r"зараз", r"щас", r"ща", r"скоро", r"незабаром", r"потім", r"пізніше", r"згодом", r"сейчас", r"потом", r"позже", r"попозже", r"soon", r"later",
            r"в(?:же)? ?йду", r"за раз")
_PERFECT = re.compile(r"(?!сиджу|сижу|сплю|слух|сніда|збираю|пишу|пливу|прошу|сміюс|спішу|спеш|поспіша|прибираю|примір|працю|нап|над|наб|стою|втік)(?:по|за|при|ви|з|с|на|до|від|пере|роз|у|об|під|от|вы|пр|раз|куп|кину|візьм|возьм|сяд|пі|дам|гляну|почн|начн|встан|верн|бр|лягу|ляжу)\w+|дам")
_DAYTIME = _rx(r"вдень", r"в обід", r"днем", r"в обед", r"afternoon")
_HOUR = re.compile(r"(?<!\w)(?:о|об|в|у|к|at|до) (\d{1,2})(?::(\d\d))?(?![\w:])(?! ?(?:год|час|хв|мин|кг|грн|раз|min|hour|%|₴))")


def normalize(text):
    t = text.lower().replace('ё', 'е')
    t = re.sub(r"[’ʼ`´‘]", "'", t).replace('…', '.')       # «…» нижче означає вирізану цитату
    t = re.sub(r"(?:https?://|www\.|t\.me/)\S+", ' ', t)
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
    m = _DATE.search(s)
    if m and 1 <= int(m.group(1)) <= 31:
        month = next(k for k, g in enumerate(m.groups()[1:], 1) if g)
        return _date(now.year, month, int(m.group(1)), today)
    m = _OF_MONTH.search(s)
    if m and 1 <= int(m.group(1)) <= 31:
        month = today.month if int(m.group(1)) >= today.day else today.month % 12 + 1
        return _date(now.year, month, int(m.group(1)), today)
    if _WEEKEND.search(s):
        ahead = (6 - today.weekday()) % 7
        return today + timedelta(days=ahead or (0 if now.hour < 15 else 7)), 'span'
    if _NEXT_WEEK.search(s):
        return today + timedelta(days=(6 - today.weekday()) + 7), 'span'
    if _IN_WEEK.search(s):
        return today + timedelta(days=7), 'span'
    m = _IN_WEEKS.search(s)
    if m:
        return today + timedelta(days=7 * (_NUM.get(m.group(1)) or int(m.group(1)))), 'span'
    if _IN_MONTH.search(s):
        return today + timedelta(days=30), 'span'
    if _SOME_DAY.search(s):
        return today + timedelta(days=3), 'span'
    return None


def _date(year, month, day, today):
    """Найближче таке число, не далі ніж за HORIZON днів."""
    for y in (year, year + 1):
        try:
            d = datetime(y, month, day).date()
        except ValueError:
            return None
        if d >= today:
            return (d, 'day') if (d - today).days <= HORIZON else None
    return None


def _moment(s, now):
    """Коли питати, якщо дня не названо: «через годину», «ввечері», «після роботи», «о 7», «коли приїду», «зараз». Інакше None."""
    m = _IN_HOURS.search(s)
    if m:
        n = float(_HOURS_N.get(m.group(1) or 'a') or (m.group(1) if (m.group(1) or '').isdigit() else 1))
        unit = m.group(2)
        hours = .5 if unit == 'полчаса' else n / 60 if unit.startswith(('хв', 'мин', 'min')) else n
        return now + timedelta(hours=hours + 1) if hours <= 24 else None
    today = now.date()
    if _AFTER_WORK.search(s):
        return _ask_at(today, 'day', '', now, 0)
    if _EVENING.search(s):
        return _ask_at(today, 'day', 'ввечері', now, 0)
    if _MORNING.search(s) or _DAYTIME.search(s):
        past = now.hour >= (10 if _MORNING.search(s) else 14)
        return _ask_at(today + timedelta(days=past), 'day', s, now, 0)
    if _HOUR.search(s):
        due = _ask_at(today, 'day', s, now, 0)
        if due.date() == today:
            return due
        h = int(_HOUR.search(s).group(1))
        if h < 12 and h + 12 > now.hour and not _MORNING.search(s) and topic_of(s) != 'sleep':   # «буду о 8» сказано вдень
            return datetime(today.year, today.month, today.day, h + 12, 0, tzinfo=now.tzinfo) + timedelta(hours=1)
        return _ask_at(today + timedelta(days=1), 'day', s, now, 0)
    m = _WHEN_I.search(s)
    if m and (_does(s[m.end():]) or _WHEN_BE.search(s[m.end():])):
        return now + timedelta(hours=6)
    if _SOON.search(s) and any(_PERFECT.fullmatch(w) for w in re.findall(r"[\w']+", s) if _does(w)):
        return now + timedelta(hours=2)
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


_ALL_TIMES = (_AFTER_TOMORROW, _TOMORROW, _TODAY, _DATE, _OF_MONTH, _WEEKEND, _NEXT_WEEK, _NEW_YEAR, _IN_DAYS, _IN_WEEK, _IN_WEEKS, _IN_MONTH, _SOME_DAY,
              *_WEEKDAYS, _IN_HOURS, _AFTER_WORK, _MORNING, _EVENING, _DAYTIME, _HOUR)


def _bare(clause):
    """Шматок без слів про час."""
    for rx in _ALL_TIMES:
        clause = rx.sub(' ', clause)
    return ' '.join(clause.split())


def _act(c, vow, sentence):
    """Що обіцяно в шматку: тема, 'hold' («обіцяю не...») або None."""
    neg = _NOT.search(c)
    if _OTHERS.search(c):
        return None
    if _does(c) or (vow and _VOW_INF.search(c)):
        return None if neg and not vow else 'hold' if neg else topic_of(c)
    if neg:
        return None
    if _GYM_NO_VERB.search(c) and (vow or _SURE.search(sentence) or len(sentence.split()) <= 5):
        return topic_of(c)
    if EVENTS.search(c):
        return 'event'
    rest = _bare(c)
    return topic_of(c) if rest != c and _WHERE.fullmatch(rest) and not _NO_PLAN.search(rest) else None


def _parse_sentence(s, now, jitter):
    if '?' in s or '…' in s or _HEDGE.search(s) or _REPORTED.search(s):
        return None
    vow = bool(_VOW.search(s))
    clauses = [c.strip() for c in re.split(r'[,()]|:(?!\d)| - | – | — ', s) if c.strip()]
    acts = [(i, a) for i, a in ((i, _act(c, vow, s)) for i, c in enumerate(clauses)) if a]
    if not acts:
        return None
    # спершу названий день, потім «ввечері», «через годину», «коли приїду»
    for find in (_day_and_kind, _moment):
        whens = [(j, w) for j, w in ((j, find(c, now)) for j, c in enumerate(clauses)) if w]
        for i, topic in acts:
            for j, w in whens:
                near = abs(i - j) <= 2
                alone = len(clauses[j].split()) <= (5 if i > j else 3) and not _NO_PLAN.search(clauses[j])
                if i == j or (near and (vow or alone or _WHEN_I.match(clauses[j]))):
                    if find is _moment:
                        return topic, fit(w + timedelta(minutes=jitter), now)
                    return topic, _ask_at(*w, clauses[j] + ' ' + clauses[i], now, jitter)
    if vow and not any(_day_and_kind(c, now) for c in clauses):   # «обіцяю кинути курити»: дати нема, спитаємо за два дні
        return acts[0][1], _ask_at(now.date() + timedelta(days=2), 'span', '', now, jitter)
    return None


# ---------------------------------------------------------------- просто «завтра»

_FILLER = _rx(r"ок", r"окей", r"окк?", r"добре", r"гаразд", r"ладно", r"давай(?:те)?", r"го", r"ну", r"та", r"так", r"да", r"ага", r"угу", r"є", r"тоді", r"тогда",
              r"може", r"может", r"мабуть", r"наверное", r"напевно", r"я", r"ми", r"мы", r"тоже", r"теж", r"точно", r"тільки", r"только", r"лише", r"вже", r"уже",
              r"все", r"всьо", r"буду", r"будем(?:о)?", r"або", r"или", r"чи", r"і", r"й", r"и", r"а", r"але", r"но", r"о", r"бро", r"друже", r"пацани", r"народ",
              r"бот\w*", r"трешбот\w*", r"плиз", r"десь", r"где-то", r"приблизно", r"ось", r"вот", r"ще", r"еще", r"знову", r"опять", r"рівно", r"аж", r"короче",
              r"ok", r"okay", r"so", r"maybe", r"yes", r"just", r"then", r"well", r"let's")
_NAMED = tuple((_rx(a), b) for a, b in (
    (r"понеділок|понедельник|monday", 'в понеділок'), (r"вівторок|вторник|tuesday", 'у вівторок'), (r"середа|среда|wednesday", 'в середу'),
    (r"четвер|четверг|thursday", 'в четвер'), (r"п'?ятниця|пятница|friday", "в п'ятницю"), (r"субота|суббота|saturday", 'в суботу'),
    (r"неділя|воскресенье|sunday", 'в неділю'), (r"вихідні|выходные|weekend", 'на вихідних')))
_ONLY_SOON = _rx(r"скоро", r"незабаром", r"потім", r"пізніше", r"згодом", r"щас", r"ща", r"зараз", r"сейчас", r"потом", r"позже", r"попозже", r"soon", r"later")
_BYE = re.compile(r"(?<!\w)(?:до (?:завтра|понеділка|вівторка|середи|четверга|п'ятниці|суботи|неділі)|(?:після|від|з|вже після) завтра)(?!\w)"
                  r"|^(?:\w+ ){0,2}до (?:вечора|зустрічі)\W*$")
_PASSED = _rx(r"вчора", r"вчера", r"позавчора", r"минул\w+", r"прошл\w+", r"був", r"була", r"було", r"були", r"был", r"была", r"было", r"были",
              r"\w{2,}(?:али|или|іли|ав|ив|ів|ала|ила|іла|ався|ився|івся|алась|илась|алося|илося)", r"was", r"were", r"yesterday")
_WEATHER = _rx(r"погод\w+", r"дощ\w*", r"дожд\w+", r"сніг\w*", r"снег\w*", r"снігопад", r"мороз\w*", r"градус\w*", r"вітер", r"ветер", r"тепло", r"холодно", r"спекотно",
               r"жарко", r"сонц\w*", r"солнц\w*", r"сонячно", r"хмарно", r"туман\w*", r"злива", r"ожеледь", r"weather", r"rain\w*", r"snow\w*")
_WHATEVER = _rx(r"байдуже", r"пофіг", r"пофиг", r"похуй", r"не (?:за[вф]тра|сьогодні|сегодня|знаю|в|у|на|факт)", r"not (?:tomorrow|today)")
_MINE = _rx(r"я", r"ми", r"мы", r"мене", r"меня", r"мені", r"мне", r"нас", r"нам", r"i", r"we", r"me", r"us")


def _blocked(s):
    """Чому це речення не чийсь власний план, або None."""
    for why, rx in (('умова', _HEDGE), ('чужі слова', _REPORTED), ('прощання', _BYE), ('погода', _WEATHER), ('відмахнулись', _WHATEVER)):
        if rx.search(s):
            return why
    if '?' in s:
        return 'питання'
    if '…' in s:
        return 'цитата'
    return 'чужий план' if _OTHERS.search(s) and not _MINE.search(s) and not _does(s) else None


def _loose(s, now, jitter):
    """Будь-яке речення зі словом про час, якщо нічого не заважає."""
    if _blocked(s):
        return None
    left = ' '.join(re.sub(r"[^\w\s':-]", ' ', _FILLER.sub(' ', _bare(s))).split())
    for rx, day in _NAMED:       # «субота», «ну вихідні»: день названо без «в»
        if rx.fullmatch(left):
            s = day
    day = _day_and_kind(s, now)
    if _PASSED.search(s) and not (_TOMORROW.search(s) or _AFTER_TOMORROW.search(s)):
        return None              # «в п'ятницю було класно», «сьогодні бачив»
    if day:
        return 'when', _ask_at(*day, s, now, jitter)
    if _ONLY_SOON.fullmatch(left):
        return 'when', fit(now + timedelta(hours=2, minutes=jitter), now)
    if not left or _EVENING.search(s) or _AFTER_WORK.search(s) or _IN_HOURS.search(s) or (_WHEN_I.match(s) and len(s.split()) <= 5):
        due = _moment(s, now)
        return ('when', fit(due + timedelta(minutes=jitter), now)) if due else None
    return None


def _sentences(t):
    return [s.rstrip('.!;, ') for s in re.split(r'(?<=[.!?;\n])\s*|\n+', _strip_quotes(t)) if s.strip()]


def seen(text):
    """(чому не записали, чи показати, що бачили) або None, якщо «завтра» й «сьогодні» в тексті нема."""
    t = normalize(text or '')
    if not any(rx.search(t) for rx in (_AFTER_TOMORROW, _TOMORROW, _TODAY)):
        return None
    if SERIOUS.search(t):
        return 'серйозна тема', False
    if len(t) > MAX_LEN:
        return 'задовге', True
    return next((why for why in map(_blocked, _sentences(t)) if why), 'минуле'), True


def parse(text, now, jitter=0):
    """(тема, datetime коли спитати) або None. now з часовим поясом чату."""
    if not text or len(text) > MAX_LEN:
        return None
    t = normalize(text)
    if SERIOUS.search(t):
        return None
    parts = _sentences(t)
    for read in (_parse_sentence, _loose):       # спершу справжні обіцянки, потім просто «завтра»
        for s in parts:
            found = read(s, now, jitter)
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
