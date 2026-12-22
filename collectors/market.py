"""Official directory, product discovery and changes. Observations require review."""
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from http.client import HTTPException

from analytics.validation import fetch, plain, safe
from collectors.news import parse as headlines

REGISTER = 'https://www.gov.kz/org/ardfm/financial-organizations/24?lang=ru'
FIELDS = {
    'Ипотека': r'ипотек|жилищн.*за[её]м|mortgage',
    'Автокредиты': r'авто.?кредит|автонеси|car.loan|autocredit',
    'Лизинг': r'лизинг|leasing',
    'Эквайринг': r'эквайринг|acquiring|pos.терминал|qr.?оплат',
    'Гарантии': r'гаранти[ияйю]|guarantee|кепілдік',
    'Зарплатные проекты': r'зарплат|жалақы|payroll',
    'РКО': r'рко\b|открытие сч[её]та|расч[её]тно.кассов|account.opening|тарифные пакеты',
    'Депозиты': r'депозит|вклад|deposit|салым',
    'Карты': r'карт[аыуео]|карточ|cards?\b',
    'Цифровые сервисы': r'мобильн.*прилож|интернет.банк|онлайн.банк|mobile.bank|digital.bank',
    'Кредиты МСБ': r'кредит.*(?:бизнес|мсб|ип\b)|бизнес.*кредит|business.*(?:loan|credit)|(?:loan|credit).*sme|микрокредит',
    'Потребкредиты': r'потребительск.*(?:кредит|за[её]м)|кредит наличными|consumer.loan|cash.loan|кредит без залога',
}
EXTRA = {'Отделения': r'отделени|филиал|банкомат|branches|бөлімше|/map/atm|банк на карте',
         'Новости': r'новост|пресс.центр|news|жаңалық',
         'Тарифы': r'тариф|tariff|тарифы|\.pdf\b'}
ERRORS = (OSError, HTTPException, ValueError, ArithmeticError, LookupError)


def directory(page):
    titles = re.findall(r'<span[^>]*collapse__header__title[^>]*>(.*?)</span>', page, re.S)
    names = [re.sub(r'^\d+\.\s*', '', plain(t)) for t in titles]
    total = re.search(r'Всего:\s*(\d+)', plain(page))
    if not total or int(total[1]) != len(set(names)) or len(names) < 15 or len(names) > 80:
        raise ValueError('Неполная выгрузка АРРФР')
    return list(dict.fromkeys(names))


class Catalog(HTMLParser):
    def __init__(self, base):
        super().__init__()
        self.base = base
        self.items = {}
        self.href = None

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            attr = dict(attrs)
            self.href = attr.get('href')
            self.label = [attr.get('aria-label') or '']

    def handle_data(self, text):
        if self.href:
            self.label.append(text)

    def handle_endtag(self, tag):
        if tag != 'a' or not self.href:
            return
        href, self.href = self.href, None
        if href.startswith(('#', '?')):
            return
        url = urljoin(self.base, href).split('#')[0]
        if not safe(url, urlsplit(self.base).netloc) or url == self.base or len(url) > 400:
            return
        label = ' '.join(' '.join(self.label).split())[:110]
        if not label:
            return
        path = urlsplit(url).path
        if re.search(r'/news/[^/]|/exchange|zayavka|application|informatsionnye-soobshcheniya|/login|/auth/', path, re.I):
            return
        if re.search('заявк|корпоратив|кешбэк|реструктуризац',label,re.I):
            return
        key = label + ' ' + path
        for field, regex in {**EXTRA, **FIELDS}.items():
            if field == 'Кредиты МСБ' and re.search('аккредитив|garantii|юридическим лицам',key,re.I):
                continue
            if field == 'Гарантии' and re.search('deposit|вклад|салым|гаранти[яр].*депозит', key, re.I):
                continue
            if field not in self.items and re.search(regex, key, re.I):
                self.items[field] = {'title': label, 'url': url}
                break


def extract(page, base):
    parser = Catalog(base)
    parser.feed(page)
    parser.close()
    if len(plain(page)) < 100:
        raise ValueError('нет содержимого')
    return parser.items


def terms(page, field):
    """Extract explicit local rate excerpts only, never infer a product or rate."""
    text = plain(page)
    matches = re.finditer(r'(?:ГЭСВ|ЖТСМ)\s*[:(–-]?\s*(?:от |жылдығы )?\d{1,3}(?:[.,]\d{1,3})?\s*%(?:\s*(?:до|[—–-]|-дан |-ден )\s*\d{1,3}(?:[.,]\d{1,3})?\s*%)?', text, re.I)
    result = []
    for match in matches:
        context = text[max(0, match.start()-45):match.start()]
        if re.search(r'0\s*₸|калькулятор', context, re.I):
            continue
        if field != 'Депозиты' and re.search(r'депозит|вклад|салым', context, re.I):
            continue
        if re.search(r'(?<![\d.,])0(?:[,.]0+)?\s*%', match[0]):
            continue
        result.append(match[0])
    return list(dict.fromkeys(result))[:4]


def inspect_bank(config, previous, day, download):
    row = dict(config)
    events = []
    if not config.get('url'):
        return dict(row, status='Нужна сверка сайта', links={}), events
    old = previous.get('links', {})
    try:
        links = extract(download(row['url']), row['url'])
    except ERRORS:
        return dict(row, status='Нет обновления', checked=previous.get('checked'), links=old), events
    if not links and old:
        return dict(row, status='Нет обновления', checked=previous.get('checked'), links=old), events
    for field, item in links.items():
        prior = old.get(field, {})
        if prior and prior['url'] != item['url']:
            events.append(dict(day=day, bank=row['name'], field=field, kind='Новая ссылка', url=item['url']))
        if field == 'Новости':
            try:
                articles = headlines(download(item['url']), item['url'], r'.*/(?:news(?:-inner)?|articles)/[^/]+/?')
                item['articles'] = [a for a in articles if len(a['name']) >= 30 and a['url'] != item['url']][:3]
            except ERRORS:
                pass
        if field not in FIELDS or '.pdf' in item['url'].lower():
            continue
        if not re.search('кредит|Ипотека|Депозиты|Кредиты',field,re.I):
            continue
        try:
            rates = terms(download(item['url']), field)
        except ERRORS:
            rates = []
        if rates:
            item.update(rates=rates, checked=day)
            if prior.get('rates') and prior['url'] == item['url'] and rates != prior['rates']:
                events.append(dict(day=day, bank=row['name'], field=field, kind='Изменился текст ГЭСВ',
                                   before=prior['rates'], after=rates, url=item['url']))
        elif prior.get('rates') and prior['url'] == item['url']:
            item.update(rates=prior['rates'], checked=prior['checked'], stale=True)
    return dict(row, checked=day, links=links, status='Каталог найден' if links else 'Нет распознанных ссылок'), events


def run(root, day, download=fetch):
    root = Path(root)
    config = json.loads((root/'config/banks.json').read_text(encoding='utf8'))
    path = root/'data/daily/market.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    prev = json.loads(path.read_text(encoding='utf8')) if path.exists() else {}
    # The pilot used different link selection rules. Compare only like-for-like scans.
    if prev.get('schema') != 1:
        prev = {}
    prior = {b['legal']: b for b in prev.get('banks', [])}
    try:
        names = directory(download(REGISTER))
        checked = day
    except ERRORS:
        names = list(prior or config)
        checked = prev.get('registry_checked')
    def scan(name):
        entry = dict(config.get(name, {'name': name}), legal=name)
        return inspect_bank(entry, prior.get(name, {}), day, download)
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(scan, names))
    cutoff = str(date.fromisoformat(day)-timedelta(days=29))
    changes = [e for e in prev.get('changes', []) if e['day'] >= cutoff]
    for _, events in results:
        changes.extend(e for e in events if e not in changes)
    for name in (set(names)^set(prior)) if prior else []:
        event = dict(day=day, bank=name, field='Реестр', url=REGISTER,
                     kind='Добавлена запись' if name in names else 'Запись отсутствует')
        if event not in changes:
            changes.append(event)
    data = dict(schema=1, day=day, registry=REGISTER, registry_checked=checked, categories=list(FIELDS),
                banks=[b for b,_ in results], changes=changes)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=1)+'\n',encoding='utf8')
    tmp.replace(path)
    print('Банки:',len(names),'Каталоги:',sum(bool(b['links']) for b,_ in results))
