import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import timezone, timedelta
from analytics.validation import safe, plain


def parse(page):
    articles = {}
    for item in ET.fromstring(page).findall('./channel/item'):
        link = item.findtext('link', '')
        title = plain(item.findtext('title', ''))
        if safe(link, 'www.gov.kz') and title:
            row = dict(name=title[:220], url=link)
            try:
                stamp = parsedate_to_datetime(item.findtext('pubDate', ''))
                if stamp.tzinfo:
                    row['period'] = str(stamp.astimezone(timezone(timedelta(hours=5))).date())
            except (TypeError, ValueError, OverflowError):
                pass
            articles[link] = row
    return list(articles.values())[:12]
