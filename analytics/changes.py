from analytics.calculations import delta


def update(state, source, rows, day):
    if not rows:
        raise ValueError('нет распознанных записей')
    previous = state['sources'].get(source, {}).get('rows', [])
    def key(r):
        if source == 'Акимат':
            return r['url'].split('/details/')[-1].split('?')[0]
        return r['url'] if source == 'Новости БНС' else r['name']

    def same(old, row):
        return old and all(old.get(k) == row.get(k) for k in ('name', 'period', 'unit', 'value'))

    before = {key(r): r for r in previous}
    for row in rows:
        old = before.get(key(row))
        if old and source in ('Новости БНС', 'Акимат') and old.get('period') and not row.get('period'):
            row['period'] = old['period']
        if same(old, row):
            continue
        if old and source == 'НБРК' and row['period'] < old['period']:
            raise ValueError('получен более ранний курс')
    for row in rows:
        old = before.get(key(row))
        if same(old, row):
            continue
        event = dict(day=day, source=source, row=row, previous=old, delta=delta(old, row))
        if event not in state['changes']:
            state['changes'].append(event)
    state['sources'][source] = dict(checked=day, rows=rows)
