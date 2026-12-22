def delta(old, new):
    if not old or old.get('unit') != new.get('unit'):
        return ''
    a, b = old.get('value'), new.get('value')
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        return ''
    if new['unit'] == '%':
        return f'{b-a:+.2f} п.п.'
    return f'{(b/a-1)*100:+.2f}%' if a else ''
