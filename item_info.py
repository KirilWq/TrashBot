"""
Що реально дає кожен скін і кожен предмет магазину (тексти для гравців).

Числа тут мають збігатися з тим, як бонуси рахує гра:
- монети: db.add_coins (coin_bonus + all_bonus);
- XP: db.add_xp (xp_bonus + all_bonus);
- вага в /feed: bot.feed_full (weight_bonus + all_bonus);
- шкода босу: bot.boss_damage (weight_bonus);
- крит у дуелях: bot.calculate_duel_result і /duelteambattle (luck_bonus + all_bonus, 1% удачі = 0.5% криту);
- приватні казино: /casino_play (luck_bonus + all_bonus, 1% удачі = 0.5% шансу).
get_skin_bonus(тип) уже додає all_bonus, тож бонус «на все» входить у кожен ефект один раз.
Якщо міняєш формулу в грі, зміни й тут.
"""

# Скільки разів all_bonus входить у кожен ефект
ALL_STACK = {'coins': 1, 'xp': 1, 'feed': 1, 'boss': 1, 'crit': 1, 'casino': 1}

_DIRECT = {'coin_bonus': 'coins', 'xp_bonus': 'xp', 'weight_bonus': 'feed', 'luck_bonus': 'crit'}


def _num(x):
    x = round(float(x), 1)
    return str(int(x)) if x == int(x) else str(x)


def skin_percents(bonus_type, value):
    """Відсотки, які скін реально додає: {'coins', 'xp', 'feed', 'boss', 'crit', 'casino'}."""
    v = int(value or 0)
    p = {k: 0.0 for k in ALL_STACK}
    if not bonus_type or v <= 0:
        return p
    if bonus_type == 'all_bonus':
        for k, n in ALL_STACK.items():
            p[k] = v * n
    elif bonus_type in _DIRECT:
        p[_DIRECT[bonus_type]] = v
        if bonus_type == 'weight_bonus':
            p['boss'] = v
        if bonus_type == 'luck_bonus':
            p['casino'] = v
    # удача → шанс криту / виграшу: кожен 1% = 0.5%
    p['crit'] = p['crit'] * 0.5
    p['casino'] = min(p['casino'] * 0.5, 90)
    return p


def skin_effect_lines(skin):
    """Рядки «що дає скін» для гравця."""
    p = skin_percents(skin.get('bonus_type'), skin.get('bonus_value'))
    lines = []
    if p['coins']:
        lines.append(f"💰 +{_num(p['coins'])}% монет з нагород: квести, /daily, квізи, боси, турніри")
    if p['xp']:
        lines.append(f"⭐ +{_num(p['xp'])}% XP з нагород")
    if p['feed']:
        lines.append(f"🍖 /feed: набір ваги +{_num(p['feed'])}%, втрата ваги −{_num(min(p['feed'], 100))}%")
    if p['boss']:
        lines.append(f"🐲 +{_num(p['boss'])}% шкоди босу")
    if p['crit']:
        lines.append(f"🎯 +{_num(p['crit'])}% шансу критичного удару в дуелях, база 10%")
    if p['casino']:
        lines.append(f"🎰 +{_num(p['casino'])}% шансу виграшу в приватних казино")
    if not lines:
        lines.append("👀 Лише вигляд, без бонусів")
    return lines


# Предмети магазину: що робить /use (bot.use_cmd, BUFF_ITEMS, /api/webapp/use-item)
ITEM_EFFECTS = {
    'vitamins': "🍎 +{v} кг ваги хряку одразу після /use",
    'trainer': "💪 +10% до проворності в /duel на 24 год",
    'shield': "🛡️ У наступній програній /duel втратиш на 10% ваги менше, щит чекає до 30 днів",
    'energy': "⚡ Одразу годує хряка ще раз (знімає кулдаун /feed). Кілька за раз: /use energy 10",
    'spermobak': "🧪 Знімає кулдаун /trachen і /breed",
    'pastors_milk': "🥛 Знімає кулдаун тренування дітей",
    'lucky_charm': "🍀 +5% шансу критичного удару в /duel на 24 год",
}


def item_effect_line(item):
    """Рядок «що дає предмет» для гравця."""
    item_id = item.get('item_id')
    tpl = ITEM_EFFECTS.get(item_id)
    if tpl:
        return tpl.format(v=item.get('effect_value') or 5)
    return item.get('description') or ''


def skin_short(skin):
    """Один рядок для списків (інвентар, мої скіни)."""
    return "; ".join(skin_effect_lines(skin))
