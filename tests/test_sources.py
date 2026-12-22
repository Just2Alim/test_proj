import unittest
from collectors import banks, news, nationalbank, akimat
from collectors.daily import collect


class SourceTests(unittest.TestCase):
    def test_bilingual_rates(self):
        for sample in ('ГЭСВ 29,91–38,01%', 'ЖТСМ 29,91%-дан 38,01%-ға дейін',
                       'ГЭСВ: <b>от 29.91 %</b> до 38,01 %'):
            self.assertEqual(banks.parse(sample, 'BCC')[0]['value'], '29.91–38.01')

    def test_reject_ambiguous_rates(self):
        for sample in ('Ставка от 25 до 35%', 'ГЭСВ 29–38% ГЭСВ 31–42%', 'ГЭСВ 40–10%'):
            with self.assertRaises(ValueError):
                banks.parse(sample, 'BCC')

    def test_news_links(self):
        html = """<a href='https://stat.gov.kz/ru/news/new/'><strong>Важные</strong> новости региона</a>
        <div class="news-item__date">22.12.2026</div>
        <a href='https://other.example/ru/news/foreign/'>Посторонний источник</a>"""
        rows = news.parse(html)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['period'], '2026-12-22')

    def test_nationalbank_table(self):
        page = 'Курсы валют на: 2026-12-23 ' + ' '.join(
            f'10 ВАЛЮТА {code} / KZT 250,50' for code in nationalbank.CODES)
        self.assertEqual(nationalbank.parse_table(page)[0]['value'], 25.05)
        with self.assertRaises(ValueError):
            nationalbank.parse_table(page.replace('USD', 'EUR'))

    def test_failover_and_recovery(self):
        state = dict(sources={}, changes=[])
        def parser(page):
            return banks.parse(page, 'BCC', 'https://www.bcc.kz/' + page[:2])
        inputs = [('BCC', 'ru', parser, ('kz', parser))]
        def fetch(key):
            if key == 'ru':
                raise TimeoutError('timeout')
            return 'kz ЖТСМ 29%-дан 38%-ға дейін'
        collect(state, inputs, '2026-12-22', fetch)
        self.assertEqual(state['fallbacks'], {'BCC':'kz'})
        collect(state, inputs, '2026-12-23', lambda _: 'Request Rejected')
        self.assertIn('BCC', state['errors'])
        self.assertEqual(state['sources']['BCC']['checked'], '2026-12-22')
        collect(state, inputs, '2026-12-24', lambda _: 'ru ГЭСВ 29–38%')
        self.assertEqual(state['errors'], {})
        self.assertEqual(state['fallbacks'], {})
        self.assertEqual(len(state['changes']), 1)

    def test_local_date(self):
        xml = '<rss><channel><item><title>Проект</title><link>https://www.gov.kz/test</link><pubDate>Tue, 22 Dec 2026 21:00:00 GMT</pubDate></item></channel></rss>'
        self.assertEqual(akimat.parse(xml)[0]['period'], '2026-12-23')
