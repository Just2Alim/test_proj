import re
from analytics.validation import plain

URL = 'https://stat.gov.kz/ru/'
FIELDS = {
    'Население': (r'([\d ]+) чел\. Данные на (\d+ [а-я]+ \d{4}) года', 'чел.'),
    'ИПЦ годовой': (r'Индекс потребительских цен ([\d,]+)% Данные за ([а-я]+ \d{4}) года \(годовые\)', '%'),
    'Безработица': (r'Уровень безработицы ([\d,]+)% Данные за ([IV]+ квартал \d{4}) года по Республике Казахстан', '%'),
}


def parse(page):
    text = plain(page)
    rows = []
    for name, (pattern, unit) in FIELDS.items():
        m = re.search(pattern, text)
        if not m:
            raise ValueError('не найден показатель ' + name)
        value = float(m[1].replace(' ', '').replace(',', '.'))
        if not 0 <= value <= (100_000_000 if unit == 'чел.' else 500):
            raise ValueError('вне диапазона ' + name)
        rows.append(dict(name=name, period=m[2], value=value, unit=unit, url=URL))
    return rows
