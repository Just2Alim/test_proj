import re
from analytics.validation import plain

URL = 'https://stat.gov.kz/ru/'
FIELDS = {
    'Население': (r'([\d ]+) чел\. Данные на (\d+ [а-я]+ \d{4}) года', 'чел.'),
    'ИПЦ годовой': (r'Индекс потребительских цен (\d+(?:[.,]\d+)?)% Данные за ([а-я]+ \d{4}) года \(годовые\)', '%'),
    'Безработица': (r'Уровень безработицы (\d+(?:[.,]\d+)?)% Данные за ([IV]+ квартал \d{4}) года по Республике Казахстан', '%'),
}


def parse(page):
    text = plain(page).replace('ё', 'е')
    text = re.sub(r'(?<=\d)\s*([.,])\s*(?=\d)', r'\1', text)
    text = re.sub(r'\s+%', '%', text)
    text = re.sub(r'Данные\s*:\s*', 'Данные ', text, flags=re.I)
    rows = []
    for name, (pattern, unit) in FIELDS.items():
        m = re.search(pattern, text, re.I)
        if not m:
            raise ValueError('не найден показатель ' + name)
        value = float(m[1].replace(' ', '').replace(',', '.'))
        if not 0 <= value <= {'Население': 100_000_000, 'Безработица': 100, 'ИПЦ годовой': 500}[name] or (value == 0 and name != 'Безработица'):
            raise ValueError('вне диапазона ' + name)
        rows.append(dict(name=name, period=m[2], value=value, unit=unit, url=URL))
    return rows
