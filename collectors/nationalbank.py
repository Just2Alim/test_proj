from datetime import datetime
import xml.etree.ElementTree as ET
from math import isfinite

URL = 'https://nationalbank.kz/rss/rates_all.xml'


def parse(page):
    rows = []
    for item in ET.fromstring(page).findall('./channel/item'):
        code = item.findtext('title')
        if code not in ('USD', 'EUR', 'RUB', 'CNY'):
            continue
        date = datetime.strptime(item.findtext('pubDate', ''), '%d.%m.%Y').date()
        value = float(item.findtext('description', '')) / int(item.findtext('quant', ''))
        if not isfinite(value) or value <= 0:
            raise ValueError('неверный курс')
        rows.append(dict(name=code, period=str(date), value=value, unit='₸ за 1', url=URL))
    if len({r['name'] for r in rows}) != 4 or len(rows) != 4:
        raise ValueError('неполный набор валют')
    return rows
