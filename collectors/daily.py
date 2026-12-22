"""Daily observations are candidates only. Never write verified weekly data here."""
from datetime import date, datetime, timedelta, timezone
from functools import partial
from html import escape
import json
from pathlib import Path
import re
from xml.etree.ElementTree import ParseError

from analytics.changes import update
from analytics.validation import fetch
from collectors import akimat, banks, nationalbank, news, stat_gov


def sources(root, region):
    yield 'НБРК', nationalbank.URL, nationalbank.parse
    yield 'БНС', stat_gov.URL, stat_gov.parse
    yield 'Новости БНС', news.URL, news.parse
    for bank, url in banks.PRODUCTS.items():
        yield bank, url, partial(banks.parse, bank=bank)
    if region != 'Республика Казахстан':
        mapping = json.loads((root / 'config/akimats.json').read_text(encoding='utf-8-sig'))
        slug = mapping.get(region, '')
        url = f'https://www.gov.kz/api/v1/public/rss/{slug}/news/ru' if re.fullmatch('[a-z0-9-]+', slug) else ''
        yield 'Акимат', url, akimat.parse


def collect(state, inputs, day, download=fetch):
    state['errors'] = {}
    pages = {}
    for name, url, parse in inputs:
        try:
            if not url:
                raise ValueError('не настроен источник региона')
            if url not in pages:
                pages[url] = download(url)
            update(state, name, parse(pages[url]), day)
        except (ValueError, OSError, ParseError, ArithmeticError) as exc:
            state['errors'][name] = str(exc)[:130]
    state['day'] = day
    cutoff = str(date.fromisoformat(day) - timedelta(days=6))
    state['changes'] = [e for e in state['changes'] if e['day'] >= cutoff]


def label(row):
    return ' '.join(str(row.get(k, '')) for k in ('name', 'value', 'unit', 'period')).strip()


def render(state):
    lines = ['<!doctype html><html lang="ru"><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<title>RBI KZ · Ежедневный обзор</title><style>body{max-width:900px;margin:auto;padding:24px;font:17px/1.5 system-ui;color:#173346;background:#f5f8fa}section{background:white;padding:16px;margin:14px 0;border-radius:12px}a{color:#08665c}h2{margin:0}strong{color:#983810}svg{display:block;max-width:100%}</style>',
             '<h1>Ежедневный обзор · ' + escape(state['region']) + '</h1>',
             state['day'] + ' · Предварительные данные для проверки. Показатели относятся к РК. Дата курса — дата действия.']
    for name, error in state['errors'].items():
        lines.append('<p><strong>' + escape(name + ' · нет обновления · ' + error) + '</strong></p>')
    for name, source in state['sources'].items():
        lines.append('<section><h2>' + escape(name) + '</h2>Последний успешный сбор ' + source['checked'])
        for row in source['rows']:
            lines.append(f'<p><a href="{escape(row["url"])}">{escape(label(row))}</a></p>')
            if name == 'НБРК':
                series = {e['row']['period']: e['row']['value'] for e in state['changes']
                          if e['source'] == name and e['row']['name'] == row['name']}
                if len(series) >= 2:
                    values = list(series.values())
                    span = max(values) - min(values) or 1
                    points = ' '.join(f'{5+i*310/(len(values)-1):.1f},{65-(v-min(values))*60/span:.1f}' for i,v in enumerate(values))
                    lines.append(f'<svg width="320" viewBox="0 0 320 70"><polyline points="{points}" stroke="#08796b" stroke-width="3" fill="none"/></svg>')
                    lines.append(f'{min(series)} — {max(series)} · мин. {min(values):g}, макс. {max(values):g} ₸')
        lines.append('</section>')
    return '\n'.join(lines) + '</html>\n'


def run(root, region, day):
    if not region:
        raise ValueError('регион не задан')
    root = Path(root)
    folder = root / 'data/daily'
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / 'observations.json'
    state = json.loads(path.read_text(encoding='utf8')) if path.exists() else {}
    if state.get('region') != region:
        state = dict(region=region, sources={}, changes=[])
    inputs = list(sources(root, region))
    collect(state, inputs, day)
    state['checked_at'] = datetime.now(timezone(timedelta(hours=5))).isoformat(timespec='minutes')
    brief = dict(region=region, through=day, scope='РК, кроме ленты акимата',
                 status='Кандидаты для проверки, не инструкции', errors=state['errors'],
                 changes=state['changes'])
    outputs = {'observations.json': state, 'weekly.json': brief, 'index.html': render(state)}
    for filename, obj in outputs.items():
        tmp = folder / (filename + '.tmp')
        content = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=1) + '\n'
        tmp.write_text(content, encoding='utf8')
        tmp.replace(folder / filename)
    print(day, 'Источников:', len(inputs), 'Ошибки:', state['errors'], 'Изменений за 7 дней:', len(state['changes']))
    return int(len(state['errors']) == len(inputs))
