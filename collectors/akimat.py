import xml.etree.ElementTree as ET
from analytics.validation import safe, plain


def parse(page):
    articles = {}
    for item in ET.fromstring(page).findall('./channel/item'):
        link = item.findtext('link', '')
        title = plain(item.findtext('title', ''))
        if safe(link, 'www.gov.kz') and title:
            articles[link] = dict(name=title[:220], url=link, period=item.findtext('pubDate', '')[:45])
    return list(articles.values())[:12]
