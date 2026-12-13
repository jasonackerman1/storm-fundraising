#!/usr/bin/env python3
"""Keep the "Ripken Experience" section of the dashboard up to date.

Run daily by .github/workflows/check-ripken.yml. It:

1. Reads the key facts straight from Ripken's pages and saves them to
   data/ripken.json, which the dashboard shows: the 10U-12U price and when it
   expires, the 13U+ price, the team deposit, the roster minimum, and the Hang
   Ten dates.
2. Lists every week-long tournament on Ripken's 2027 schedule that includes
   12U, and for each one reads its live hotel block on EventConnect: how many
   hotels, the cheapest 5 nights with taxes and fees, which are sold out, and
   the booking cutoffs. New or dropped weeks show up on the dashboard by
   themselves.
3. Keeps a plain-text copy of each Ripken page in data/ripken/ and compares it
   with yesterday's. Any wording change (the parts typed into the section by
   hand, like what's included) goes into an alert.

When anything changes, or a page can't be read, it writes ripken_alert.txt so
the workflow opens a GitHub issue, which emails Jason. If a fact can't be read
it keeps the last good value rather than blanking the dashboard.

Uses only the Python standard library.
"""
import datetime
import difflib
import html
import json
import os
import re
import statistics
import urllib.request

ROOT = os.path.join(os.path.dirname(__file__), '..')
SNAP_DIR = os.path.join(ROOT, 'data', 'ripken')
OUT = os.path.join(ROOT, 'data', 'ripken.json')
ALERT = os.path.join(ROOT, 'ripken_alert.txt')

AGE = '12U'      # only list weeks that include this age group
MONTHS = {m: i + 1 for i, m in enumerate(['january', 'february', 'march', 'april', 'may', 'june', 'july',
                                          'august', 'september', 'october', 'november', 'december'])}

PAGES = {
    'week-long': ('Week-Long Experiences page (price, dates, what\'s included)',
                  'https://ripkenbaseball.com/week-long-experiences/myrtle-beach/'),
    'lodging': ('Lodging page (hotel rules, $500 room-night discount)',
                'https://ripkenbaseball.com/locations/myrtle-beach/lodging/'),
    'tournaments': ('Registration listing on LeagueApps',
                    'https://ripkenmyrtlebeach.leagueapps.com/tournaments?ngmp_2023_iframe_transition=1'),
}
HOTELS_API = ('https://app.eventconnect.io/api/v2/events/{e}/procured-hotels?type=procured'
              '&ignore_private_rooms=true&show_unavailable_hotels=true&filter_by_rate_type=true'
              '&check_in={ci}&check_out={co}&event={e}&withRates=true&userLoggedIn=0&memberOnly=0'
              '&max_range=50')
UA = {'User-Agent': 'Mozilla/5.0 (storm-fundraising page check)'}
NOISE = re.compile(r'^(Loading\.\.\.|©.*|﻿)$')


def fetch(url, accept=None):
    headers = dict(UA)
    if accept:
        headers['Accept'] = accept
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as res:
        return res.read().decode('utf-8', 'replace')


def page_text(raw):
    s = re.sub(r'<(script|style|noscript)\b.*?</\1>', '', raw, flags=re.S | re.I)
    s = html.unescape(re.sub(r'<[^>]+>', '\n', s)).replace('\xa0', ' ')
    lines = [re.sub(r'\s+', ' ', l).strip() for l in s.splitlines()]
    return [l for l in lines if l and not NOISE.match(l)]


def money(s):
    return int(s.replace(',', ''))


def read_facts(week):
    """Pull the facts out of the Week-Long page's text. Missing ones are left out."""
    facts = {}
    for i, line in enumerate(week):
        low = line.lower()
        m = re.search(r'register with a \$([\d,]+) deposit', low)
        if m:
            facts['deposit'] = money(m.group(1))
        m = re.search(r'(\d+) participant minimum', low)
        if m:
            facts['rosterMinimum'] = int(m.group(1))
        # "10u - 12u" then the price lines under it, up to the next age group.
        for key, label in (('price12U', '10u - 12u'), ('price13U', '13u - 16u')):
            if low == label and key not in facts:
                for nxt in week[i + 1:i + 4]:
                    m = re.search(r'\$([\d,]+) per participant(?: \(expires ([\d/]+)\))?', nxt.lower())
                    if m:
                        facts.setdefault(key, money(m.group(1)))
                        if m.group(2):
                            facts[key + 'Expires'] = m.group(2)
    exp = facts.get('price12UExpires')
    if exp:
        facts['price12UExpiresISO'] = expiry_iso(exp)
    return facts


def expiry_iso(md):
    """'1/31' -> the next 1/31 on or after today (the page never gives the year)."""
    month, day = (int(x) for x in md.split('/')[:2])
    today = datetime.date.today()
    d = datetime.date(today.year, month, day)
    if d < today - datetime.timedelta(days=60):
        d = datetime.date(today.year + 1, month, day)
    return d.isoformat()


def parse_dates(text):
    """'June 27 - July 2, 2027' or 'August 1-6 , 2027' -> ('2027-06-27', '2027-07-02')."""
    t = re.sub(r'\s+', ' ', text.lower().replace(' ,', ','))
    m = re.match(r'([a-z]+) (\d+) ?- ?(?:([a-z]+) )?(\d+), (\d{4})', t)
    if not m or m.group(1) not in MONTHS:
        return None
    y = int(m.group(5))
    start = datetime.date(y, MONTHS[m.group(1)], int(m.group(2)))
    end = datetime.date(y, MONTHS.get(m.group(3) or m.group(1)), int(m.group(4)))
    return start.isoformat(), end.isoformat()


def read_weeks(week_lines, week_raw, lodging_raw):
    """Every week-long tournament on the schedule that includes AGE, with its hotel list id."""
    reg_ids = re.findall(r'leagueapps\.com/app/tournaments/(\d+)', week_raw)
    hotel_ids = {}
    for m in re.finditer(r'href="https://app\.eventconnect\.io/events/(\d+)/hotels', lodging_raw):
        before = html.unescape(re.sub(r'<[^>]+>', '|', lodging_raw[max(0, m.start() - 600):m.start()]))
        parts = [p.strip() for p in before.split('|') if p.strip()]
        d = next((parse_dates(x) for x in reversed(parts) if parse_dates(x)), None)
        if d:
            hotel_ids[d[0]] = int(m.group(1))
    weeks, n = [], 0
    for i in range(len(week_lines) - 3):
        if week_lines[i + 3].lower() != 'register now':
            continue
        d = parse_dates(week_lines[i + 1])
        reg = reg_ids[n] if n < len(reg_ids) else None
        n += 1
        if not d:
            continue
        ages = re.sub(r'\s*\(\d+/\d+\)', '', week_lines[i + 2]).upper()
        if AGE not in [a.strip() for a in ages.split(',')]:
            continue
        weeks.append({'name': week_lines[i].title().replace("'S", "'s"), 'dates': week_lines[i + 1],
                      'start': d[0], 'end': d[1], 'ages': ages,
                      'registerUrl': 'https://ripkenmyrtlebeach.leagueapps.com/app/tournaments/' + reg if reg else None,
                      'hotelEventId': hotel_ids.get(d[0])})
    return weeks


def read_hotels(event_id, check_in, check_out):
    data = json.loads(fetch(HOTELS_API.format(e=event_id, ci=check_in, co=check_out), 'application/json'))
    nights = (datetime.date.fromisoformat(check_out) - datetime.date.fromisoformat(check_in)).days
    rooms, hotels = [], []
    for h in data['data']['hotelContracts']:
        pct = sum(f['amount'] for f in h.get('fees', []) if f['amount_type'] == 'percent')
        nightly = sum(f['amount'] for f in h.get('fees', []) if f['type'] == 'per_night' and f['amount_type'] == 'dollar')
        stay = sum(f['amount'] for f in h.get('fees', []) if f['type'] == 'per_stay' and f['amount_type'] == 'dollar')
        cut = (h.get('cutOff') or '')[:10]
        best = None
        for r in h['roomContracts']:
            if h.get('isSoldOut') or r.get('soldOut'):
                continue
            rate = float(r['averageRateWithMarkup'])
            total = round(rate * nights * (1 + pct / 100) + nightly * nights + stay)
            rooms.append(total)
            if best is None or total < best['total']:
                best = {'room': r['name'].strip(), 'total': total}
        hotels.append({'name': h['name'].strip(), 'cutoff': cut, 'soldOut': bool(h.get('isSoldOut')),
                       'miles': h.get('distanceFromPrimaryVenue'), 'from': best['total'] if best else None,
                       'fromRoom': best['room'] if best else None})
    hotels.sort(key=lambda x: (x['from'] is None, x['from'] or 0))
    cutoffs = sorted({x['cutoff'] for x in hotels if x['cutoff']})
    return {
        'nights': nights,
        'count': len(hotels), 'soldOut': sum(1 for x in hotels if x['soldOut']),
        'cheapest': min(rooms) if rooms else None,
        'median': round(statistics.median(rooms)) if rooms else None,
        'firstCutoff': cutoffs[0] if cutoffs else None,
        'lastCutoff': cutoffs[-1] if cutoffs else None,
        'hotels': hotels,
        'bookingUrl': 'https://app.eventconnect.io/events/%d/hotels' % event_id,
    }


def read_lines(path):
    if not os.path.exists(path):
        return None
    with open(path) as f:
        return f.read().splitlines()


def main():
    os.makedirs(SNAP_DIR, exist_ok=True)
    notes = []
    old = {}
    if os.path.exists(OUT):
        with open(OUT) as f:
            old = json.load(f)
    new = dict(old)
    week = None
    raw_pages = {}

    # 1 and 3: Ripken pages (facts + wording).
    for key, (name, url) in PAGES.items():
        try:
            raw_pages[key] = fetch(url)
            lines = page_text(raw_pages[key])
        except Exception as e:
            notes.append('## %s\n%s\nCould not open this page (%s). Nothing on the dashboard was changed.' % (name, url, e))
            continue
        if len(lines) < 20:
            notes.append('## %s\n%s\nCould only read %d lines. The page may have moved, so the check needs a look.'
                         % (name, url, len(lines)))
            continue
        if key == 'week-long':
            week = lines
        path = os.path.join(SNAP_DIR, key + '.txt')
        before = read_lines(path)
        if before is not None and before != lines:
            diff = list(difflib.unified_diff(before, lines, 'before', 'now', n=1, lineterm=''))
            notes.append('## %s changed\n%s\n\n```diff\n%s\n```' % (name, url, '\n'.join(diff[2:])))
        with open(path, 'w') as f:
            f.write('\n'.join(lines) + '\n')

    if week:
        facts = read_facts(week)
        need = ('deposit', 'price12U', 'rosterMinimum')
        missing = [k for k in need if k not in facts]
        if missing:
            notes.append('## Could not read: %s\nRipken may have reworded the Week-Long page. The dashboard keeps the '
                         'last values it had until someone checks.' % ', '.join(missing))
        old_facts = old.get('facts', {})
        merged = {k: v for k, v in old_facts.items() if k not in ('dates', 'ageGroups')}
        merged.update(facts)
        changed = ['- %s: %s -> %s' % (k, old_facts.get(k), v) for k, v in facts.items()
                   if old_facts and old_facts.get(k) != v]
        if changed:
            notes.append('## Key facts changed (the dashboard already shows the new values)\n' + '\n'.join(changed))
        new['facts'] = merged

    # 2: every week that includes 12U, each with its own hotel block.
    if week and 'lodging' in raw_pages:
        weeks = read_weeks(week, raw_pages['week-long'], raw_pages['lodging'])
        old_weeks = {w['start']: w for w in old.get('weeks', [])}
        if not weeks:
            notes.append('## Could not read the week schedule\nThe dashboard keeps the last list of weeks.')
            weeks = old.get('weeks', [])
        else:
            if old_weeks:
                now_keys = {w['start'] for w in weeks}
                for w in weeks:
                    if w['start'] not in old_weeks:
                        notes.append('## New %s week on the schedule: %s, %s (already on the dashboard)' % (AGE, w['name'], w['dates']))
                for k, w in old_weeks.items():
                    if k not in now_keys:
                        notes.append('## A week left the schedule: %s, %s (taken off the dashboard)' % (w['name'], w['dates']))
            for w in weeks:
                prev = (old_weeks.get(w['start']) or {}).get('hotels') or {}
                if not w.get('hotelEventId'):
                    w['hotels'] = prev or None
                    continue
                try:
                    h = read_hotels(w['hotelEventId'], w['start'], w['end'])
                except Exception as e:
                    notes.append('## %s hotels\nCould not read the hotel list (%s). Keeping the last numbers.' % (w['name'], e))
                    w['hotels'] = prev or None
                    continue
                if prev:
                    moves = []
                    if prev.get('count') != h['count']:
                        moves.append('- Hotels in the block: %s -> %s' % (prev.get('count'), h['count']))
                    if prev.get('soldOut') != h['soldOut']:
                        moves.append('- Sold out: %s -> %s' % (prev.get('soldOut'), h['soldOut']))
                    # Prices drift a little all the time; only mention a move over $100.
                    if abs((prev.get('cheapest') or 0) - (h.get('cheapest') or 0)) > 100:
                        moves.append('- Cheapest 5 nights: $%s -> $%s' % (prev.get('cheapest'), h.get('cheapest')))
                    if moves:
                        notes.append('## %s (%s) hotel block changed (the dashboard already shows it)\n%s\n%s'
                                     % (w['name'], w['dates'], '\n'.join(moves), h['bookingUrl']))
                w['hotels'] = h
        new['weeks'] = weeks
    new.pop('hotels', None)

    today = datetime.date.today().isoformat()
    new['lastChecked'] = today
    if notes:
        new['lastChanged'] = today
    with open(OUT, 'w') as f:
        json.dump(new, f, indent=2)
        f.write('\n')

    if notes:
        body = ('Something changed on the Ripken Experience pages the dashboard\'s Ripken section is based on. '
                'Price, deposit, weeks and hotel numbers update on the dashboard by themselves; anything else '
                '(lines starting with - are the old wording and + the new) needs a person to decide whether the '
                'section should change.\n\n' + '\n\n'.join(notes))
        with open(ALERT, 'w') as f:
            f.write(body[:60000])
        print(body)
    else:
        print('No changes.')


if __name__ == '__main__':
    main()
