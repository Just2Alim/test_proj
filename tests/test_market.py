import unittest
from collectors.market import directory, extract, inspect_bank, terms

BANK = {'name':'Банк', 'url':'https://example.org/ru'}
PAGE = '<a href="/deposits">Депозиты</a>' + 'описание ' * 20


class MarketTests(unittest.TestCase):
    def test_rate_context(self):
        self.assertEqual(terms('Сумма 0 ₸ ГЭСВ 0 %', 'Ипотека'), [])
        self.assertEqual(terms('Банк депозиттері. ЖТСМ 18,17%', 'Кредиты МСБ'), [])

    def test_register(self):
        html = 'Всего: 24 ' + ''.join(f'<span class="collapse__header__title">{i}. Банк {i}</span>' for i in range(24))
        self.assertEqual(len(directory(html)),24)
        with self.assertRaises(ValueError):
            directory(html.replace('Всего: 24','Всего: 25'))

    def test_scope(self):
        html = PAGE + '<a href="https://other.example/cards">Карты</a><a href="/deposit/guarantee">Гарантии по вкладам</a>'
        self.assertEqual(list(extract(html, BANK['url'])), ['Депозиты'])

    def test_changes_and_failure(self):
        def get(url):
            return PAGE if url == BANK['url'] else 'ГЭСВ от 10% до 15%'
        old, events = inspect_bank(BANK, {}, '2026-12-21', get)
        self.assertFalse(events)
        new, events = inspect_bank(BANK, old, '2026-12-22', lambda u:get(u).replace('15%', '16%'))
        self.assertEqual(len(events),1)
        self.assertEqual(events[0]['before'], ['ГЭСВ от 10% до 15%'])
        failed, events = inspect_bank(BANK, new, '2026-12-23', lambda u:'')
        self.assertEqual(failed['checked'],'2026-12-22')
        self.assertEqual(failed['status'],'Нет обновления')
        self.assertFalse(events)
