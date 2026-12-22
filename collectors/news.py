from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
import re
from analytics.validation import safe

URL = 'https://stat.gov.kz/ru/news/'
HOME = 'https://stat.gov.kz/ru/'


class Headlines(HTMLParser):
    def __init__(self, base, pattern):
        super().__init__()
        self.base, self.pattern = base, pattern
        self.articles = {}
        self.link = self.last = self.date_tag = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'a':
            url = urljoin(self.base, attrs.get('href') or '')
            self.last = self.link = None
            self.parts = []
            if safe(url, urlsplit(self.base).netloc) and re.fullmatch(self.pattern, urlsplit(url).path):
                self.link = url.split('#')[0]
        if 'news-item__date' in (attrs.get('class') or '').split():
            self.date_tag = tag

    def handle_data(self, data):
        if self.link:
            self.parts.append(data)
        if self.date_tag and self.last and re.fullmatch(r'\d\d\.\d\d\.\d{4}', data.strip()):
            self.articles[self.last]['period'] = str(datetime.strptime(data.strip(), '%d.%m.%Y').date())

    def handle_endtag(self, tag):
        if tag == self.date_tag:
            self.date_tag = None
        if tag == 'a' and self.link:
            title = ' '.join(' '.join(self.parts).split())
            if len(title) >= 10:
                self.articles[self.link] = dict(name=title[:220], url=self.link)
                self.last = self.link
            self.link = None


def parse(page, base=URL, pattern=r'/ru/news/[\w-]+/?'):
    parser = Headlines(base, pattern)
    parser.feed(page)
    parser.close()
    return list(parser.articles.values())[:12]
