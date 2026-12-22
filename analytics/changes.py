from analytics.calculations import delta


def update(state, source, rows, day):
    if not rows:
        raise ValueError('нет распознанных записей')
    previous = state['sources'].get(source, {}).get('rows', [])
    before = {(r['name'], r['url']): r for r in previous}
    for row in rows:
        old = before.get((row['name'], row['url']))
        if old == row:
            continue
        if old and source == 'НБРК' and row['period'] < old['period']:
            raise ValueError('получен более ранний курс')
    for row in rows:
        old = before.get((row['name'], row['url']))
        if old == row:
            continue
        event = dict(day=day, source=source, row=row, previous=old, delta=delta(old, row))
        if event not in state['changes']:
            state['changes'].append(event)
    state['sources'][source] = dict(checked=day, rows=rows)
