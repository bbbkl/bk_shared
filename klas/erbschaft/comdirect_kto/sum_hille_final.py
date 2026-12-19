# -*- coding: utf-8 -*-
"""
Summiert die Betraege von Buchungszeilen, in denen das Wort 'Hille' bzw.
'HILLE' vorkommt, gruppiert nach Jahr.

Methodik (Best Effort):
  - Nur Zeilen, in denen sowohl 'Hille'/'HILLE' als auch ein Geldbetrag
    GENAU IN DERSELBEN ZEILE am rechten Zeilenende stehen, werden gezaehlt.
    Das vermeidet Fehlzuordnungen durch das pdftotext-Layout, bei dem die
    rechte Betrags-Spalte bei mehrzeiligen Buchungen haeufig nicht
    zeilengenau zum linken Buchungstext ausgerichtet ist.
  - 'Alter Saldo' / 'Neuer Saldo'-Zeilen werden ausgeschlossen (das sind
    Kontostaende, keine Einzelbuchungen).
  - Das Jahr wird aus einem Datum in der Treffer-Zeile selbst oder den
    bis zu 4 Zeilen davor/danach ermittelt.

Einschraenkung: Diese Methode erfasst nur einen Teil (ca. 2/3) der 109
Textzeilen, die 'Hille' enthalten, da bei vielen aelteren Reports (v.a.
2012-2017) der Betrag der zugehoerigen Buchung in einer anderen Zeile als
der Name steht und keine zuverlaessige automatische Zuordnung moeglich ist.
"""
import glob
import io
import os
import re
import sys
from collections import defaultdict

AMOUNT_END_RE = re.compile(r'([+-]\d{1,3}(?:\.\d{3})*,\d{2})\s*$')
DATE_RE = re.compile(r'(\d{2})\.(\d{2})\.(\d{4})')


def to_float(s):
    return float(s.replace('.', '').replace(',', '.'))


def read_lines(path):
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        return [l.rstrip('\n').rstrip('\r') for l in f]


def find_year_near(lines, idx, window=4):
    for d in range(0, window + 1):
        for cand in (idx, idx - d, idx + d):
            if 0 <= cand < len(lines):
                m = DATE_RE.search(lines[cand])
                if m:
                    return m.group(3)
    return None


def main():
    files = sorted(glob.glob('*.txt'))
    sum_pos = defaultdict(float)
    sum_neg = defaultdict(float)
    cnt = defaultdict(int)
    details = []
    unmatched = 0

    for path in files:
        lines = read_lines(path)
        for i, l in enumerate(lines):
            if 'Hille' not in l and 'HILLE' not in l:
                continue
            if 'Alter Saldo' in l or 'Neuer Saldo' in l:
                continue
            m = AMOUNT_END_RE.search(l)
            if not m:
                unmatched += 1
                continue
            year = find_year_near(lines, i)
            if not year:
                unmatched += 1
                continue
            val = to_float(m.group(1))
            cnt[year] += 1
            if val >= 0:
                sum_pos[year] += val
            else:
                sum_neg[year] += val
            details.append((os.path.basename(path), year, val, l.strip()[:95]))

    years = sorted(set(list(sum_pos.keys()) + list(sum_neg.keys())))
    print(f"{'Jahr':6} {'Anzahl':>7} {'Eingaenge (+)':>15} {'Ausgaenge (-)':>15} {'Saldo':>12}")
    tp = tn = tc = 0.0
    for y in years:
        p, ng, c = sum_pos.get(y, 0.0), sum_neg.get(y, 0.0), cnt.get(y, 0)
        tp += p; tn += ng; tc += c
        print(f"{y:6} {c:7d} {p:15,.2f} {ng:15,.2f} {p+ng:12,.2f}")
    print(f"{'Summe':6} {int(tc):7d} {tp:15,.2f} {tn:15,.2f} {tp+tn:12,.2f}")
    print(f"\nNicht zuordenbare 'Hille'-Zeilen (kein Betrag/Jahr in derselben Zeile): {unmatched}")

    print()
    print("Details (Datei, Jahr, Betrag, Text):")
    for d in details:
        print(d)


if __name__ == '__main__':
    out_path = sys.argv[1] if len(sys.argv) > 1 else None
    if out_path:
        sys.stdout = io.open(out_path, 'w', encoding='utf-8')
    main()
