import re
from analytics.validation import plain

PRODUCTS = {
    'Halyk': 'https://halykbank.kz/business/credit/onlainkredit-ip',
    'BCC': 'https://www.bcc.kz/business/loans/ip-online-credit/',
}


def parse(page, bank):
    text = plain(page)
    matches = re.findall(r'ГЭСВ\s*:?\s*от\s*([\d,.]+)\s*%\s*до\s*([\d,.]+)\s*%', text, re.I)
    if len(set(matches)) != 1:
        raise ValueError('нет однозначного диапазона ГЭСВ')
    low, high = [float(x.replace(',', '.')) for x in matches[0]]
    if not 0 <= low <= high <= 100:
        raise ValueError('ошибка диапазона ГЭСВ')
    return [dict(name=bank + ' · онлайн-кредит ИП · ГЭСВ', value=f'{low:g}–{high:g}', unit='%', url=PRODUCTS[bank])]
