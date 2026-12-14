"""Перевірка перекладів: файли — правильний JSON, усі значення — непорожні рядки."""
import json
import sys

ok = True
for name in ('en', 'ru', 'webapp'):
    path = f'locales/{name}.json'
    try:
        data = json.load(open(path, encoding='utf-8'))
    except Exception as e:
        print(f'{path}: не JSON: {e}')
        ok = False
        continue
    tables = data.values() if name == 'webapp' else [data]
    for table in tables:
        for k, v in table.items():
            if not isinstance(v, str) or not v.strip():
                print(f'{path}: порожній переклад для {k!r}')
                ok = False
print('locales OK' if ok else 'locales FAILED')
sys.exit(0 if ok else 1)
