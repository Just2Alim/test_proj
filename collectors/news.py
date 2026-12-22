import re
from analytics.validation import plain

URL = 'https://stat.gov.kz/ru/'


def parse(page):
    articles = {}
    for path, body in re.findall(r'<a\b[^>]*href="(/ru/news/[\w-]+/)"[^>]*>(.*?)</a>', page, re.S):
        title = plain(body)
        if len(title) >= 15:
            articles[path] = dict(name=title[:220], url='https://stat.gov.kz' + path)
    return list(articles.values())[:12]
