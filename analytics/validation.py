import re
from urllib.parse import urlsplit
from urllib.request import urlopen
from urllib.error import HTTPError
from http.client import HTTPException
from time import sleep


def safe(url, host):
    parts = urlsplit(url)
    return parts.scheme == 'https' and parts.netloc == host and not re.search(r'[\s<>\\]', url)


def fetch(url):
    for attempt in range(2):
        try:
            with urlopen(url, timeout=18) as response:
                if not safe(response.url, urlsplit(url).netloc):
                    raise ValueError('неожиданное перенаправление')
                raw = response.read(3_000_001)
            if len(raw) > 3_000_000:
                raise ValueError('слишком большой ответ')
            page = raw.decode(response.headers.get_content_charset() or 'utf-8-sig')
            if re.search(r'<title>\s*(Request Rejected|Access Denied|Just a moment)', page, re.I):
                raise ValueError('доступ отклонён')
            return page
        except HTTPError as exc:
            if exc.code < 500 or attempt:
                raise
            sleep(2)
        except LookupError as exc:
            raise ValueError('неизвестная кодировка') from exc
        except (OSError, HTTPException):
            if attempt:
                raise
            sleep(2)


def plain(html):
    from html import unescape
    visible = re.sub(r'<!--.*?-->|<(script|style)\b[^>]*>.*?</\1>', ' ', html, flags=re.S | re.I)
    return ' '.join(unescape(re.sub('<[^>]+>', ' ', visible)).split())
