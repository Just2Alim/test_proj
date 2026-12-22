import unittest
from analytics.calculations import delta
from collectors import banks, news, stat_gov, akimat, nationalbank
from collectors.daily import collect, render


class Daily(unittest.TestCase):
    def setUp(self):
        self.s = dict(region='РК', sources={}, changes=[])
        self.url = 'https://stat.gov.kz/ru/'
        self.inputs = [('БНС', self.url, news.parse)]
        self.html = '<a href="/ru/news/one/">Заголовок новости &lt;script&gt;</a>'

    def test_repeat_and_escape(self):
        for _ in range(2):
            collect(self.s, self.inputs, '2026-01-01', lambda _: self.html * 2)
        self.assertEqual(len(self.s['changes']), 1)
        self.assertNotIn('<script>', render(self.s))

    def test_error_and_expiry(self):
        collect(self.s, self.inputs, '2026-01-01', lambda _: self.html)
        collect(self.s, self.inputs, '2026-01-08', lambda _: '')
        self.assertEqual(self.s['changes'], [])
        self.assertEqual(self.s['sources']['БНС']['checked'], '2026-01-01')
        self.assertIn('БНС', self.s['errors'])

    def test_bank(self):
        self.assertEqual(banks.parse('ГЭСВ от 27,50% до 46%','Halyk')[0]['value'], '27.5–46')
        with self.assertRaises(ValueError):
            banks.parse('Request Rejected', 'BCC')

    def test_akimat(self):
        self.assertEqual(akimat.parse('<rss><channel><item><title>x</title><link>https://bad.example</link></item></channel></rss>'), [])

    def test_stat(self):
        page = ('20 000 000 чел. Данные на 1 мая 2026 года Индекс потребительских цен 105,5% '
                'Данные за май 2026 года (годовые) Уровень безработицы 4,5% Данные за I квартал 2026 года по Республике Казахстан')
        self.assertEqual([r['value'] for r in stat_gov.parse(page)], [20000000,105.5,4.5])
        with self.assertRaises(ValueError):
            stat_gov.parse('<script>' + page + '</script>')

    def test_rates(self):
        body = ''.join(f'<item><title>{code}</title><pubDate>02.01.2026</pubDate><description>500</description><quant>10</quant></item>' for code in ('USD','RUB','EUR','CNY'))
        xml = '<rss><channel>' + body + '</channel></rss>'
        self.assertEqual(nationalbank.parse(xml)[0]['value'], 50)
        inputs = [('НБРК', nationalbank.URL, nationalbank.parse)]
        for day, page in [('01',xml),('02',xml.replace('500','510').replace('02.01','03.01')),('03',xml)]:
            collect(self.s, inputs, '2026-01-' + day, lambda _: page)
        self.assertIn('НБРК', self.s['errors'])
        self.assertIn('<polyline', render(self.s))
        self.assertEqual(len(self.s['changes']), 8)

    def test_math(self):
        self.assertEqual(delta(dict(value=0,unit='₸'),dict(value=1,unit='₸')), '')
        self.assertEqual(delta(dict(value=2,unit='%'),dict(value=3,unit='%')), '+1.00 п.п.')
