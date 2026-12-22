import re
from decimal import Decimal
from analytics.validation import plain

PRODUCTS = {
    'Halyk': 'https://halykbank.kz/business/credit/onlainkredit-ip',
    'BCC': 'https://www.bcc.kz/business/loans/ip-online-credit/',
}
KAZAKH = {key: url.replace('/business/', '/kz/business/') for key, url in PRODUCTS.items()}
NUMBER = r'(\d{1,3}(?:[.,]\d{1,4})?)\s*%?'
RATE = re.compile(
    r'\b(?:ГЭСВ|ЖТСМ|годовая эффективная ставка вознаграждения)\b'
    r'[\s:–—()=-]*(?:(?:годовых|жылдығы|от)\s+){0,2}' + NUMBER +
    r'\s*(?:до|[-–—]|[-–]?(?:дан|ден|тан|тен)\s+)\s*' + NUMBER +
    r'(?![\d.,]\d)', re.I)


def parse(page, bank, url=None):
    text = plain(page)
    if '<html' in page.lower() and not re.search(r'\b(?:ИП|ЖК|кәсіпкерлерге)\b', text, re.I):
        raise ValueError('не подтверждён продукт для ИП')
    ranges = {(Decimal(a.replace(',', '.')), Decimal(b.replace(',', '.')))
              for a, b in RATE.findall(text)}
    if len(ranges) != 1:
        raise ValueError('нет однозначного диапазона ГЭСВ')
    low, high = ranges.pop()
    if not 0 <= low <= high <= 100:
        raise ValueError('ошибка диапазона ГЭСВ')
    value = '–'.join(format(v.normalize(), 'f') for v in (low, high))
    return [dict(name=bank + ' · онлайн-кредит ИП · ГЭСВ', value=value, unit='%',
                 url=url or PRODUCTS[bank])]
