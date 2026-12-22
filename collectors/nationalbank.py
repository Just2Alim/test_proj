from datetime import datetime, date
import xml.etree.ElementTree as ET
from math import isfinite
import re
from analytics.validation import plain

URL = 'https://nationalbank.kz/rss/rates_all.xml'
TABLE = 'https://nationalbank.kz/ru/exchangerates/ezhednevnye-oficialnye-rynochnye-kursy-valyut'
CODES = ('USD', 'EUR', 'RUB', 'CNY')


def rates(items, url):
    rows = []
    for code, period, amount, quant in items:
        if code not in CODES:
            continue
        value = float(amount.replace(',', '.')) / int(quant)
        if not isfinite(value) or value <= 0 or int(quant) <= 0:
            raise ValueError('неверный курс')
        rows.append(dict(name=code, period=period, value=value, unit='₸ за 1', url=url))
    if (len(rows) != len(CODES) or {r['name'] for r in rows} != set(CODES)
            or len({r['period'] for r in rows}) != 1):
        raise ValueError('неполный набор валют или разные даты')
    return rows


def parse(page):
    items = []
    for item in ET.fromstring(page).findall('./channel/item'):
        code = item.findtext('title', '').strip().upper()
        if code in CODES:
            day = datetime.strptime(item.findtext('pubDate', '').strip(), '%d.%m.%Y').date()
            items.append((code, str(day), item.findtext('description', ''), item.findtext('quant', '')))
    return rates(items, URL)


def parse_table(page):
    text = plain(page)
    match = re.search(r'курсы валют на\s*:?\s*(\d{4}-\d\d-\d\d)', text, re.I)
    if not match:
        raise ValueError('не найдена дата курса')
    period = str(date.fromisoformat(match[1]))
    fields = re.findall(r'\b(\d+)\s+[А-ЯЁ -]{2,60}\s+([A-Z]{3})\s*/\s*KZT\s+(\d+[.,]\d+)', text)
    return rates(((code, period, amount, quant) for quant, code, amount in fields), TABLE)
