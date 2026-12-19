# -*- coding: utf-8 -*-
"""
Best-Effort-Schaetzung der Betraege zu Buchungen, die 'Hille' enthalten,
je Jahr. Da das PDF-Layout (pdftotext -layout) die rechte Betrags-Spalte
nicht immer zeilengenau zum linken Buchungstext ausrichtet, wird fuer jede
Zeile mit 'Hille' der naechstgelegene Betrag in einem engen Fenster (+/- 2
Zeilen) gesucht. Das Ergebnis ist eine Naeherung, keine exakte Auswertung.
"""
import glob
import os
import re
from collections import defaultdict

AMOUNT_RE = re.compile(r'([+-]\d{1,3}(?:\.\d{3})*,\d{2})')
DATE_RE = re.compile(r'(\d{2})\.(\d{2})\.(\d{4})')


def to_float(s):
    return float(s.replace('.', '').replace(',', '.'))


def read_lines(path):
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        return [l.rstrip('\n').rstrip('\r') for l in f]


def find_nearest_amount(lines, idx, window=2):
    """Gibt (betrag, distanz, zeilenindex) des naechstgelegenen Betrags zurueck."""
    best = None
    for d in range(0, window + 1):
        for cand in (idx - d, idx + d):
            if 0 <= cand < len(lines):
                m = AMOUNT_RE.findall(lines[cand])
                if m:
                    return m[-1], d, cand
    return None, None, None


def find_year_near(lines, idx, window=5):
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

    for path in files:
        lines = read_lines(path)
        for i, l in enumerate(lines):
            if 'Hille' not in l and 'HILLE' not in l:
                continue
            year = find_year_near(lines, i, window=6)
            amt_str, dist, cand = find_nearest_amount(lines, i, window=2)
            if not year or not amt_str:
                details.append((os.path.basename(path), i, year, None, l.strip()[:80]))
                continue
            val = to_float(amt_str)
            cnt[year] += 1
            if val >= 0:
                sum_pos[year] += val
            else:
                sum_neg[year] += val
            details.append((os.path.basename(path), i, year, val, l.strip()[:80]))

    years = sorted(set(list(sum_pos.keys()) + list(sum_neg.keys())))
    print(f"{'Jahr':6} {'Anzahl':>7} {'Eingaenge (+)':>15} {'Ausgaenge (-)':>15} {'Saldo':>12}")
    tp = tn = tc = 0.0
    for y in years:
        p, ng, c = sum_pos.get(y, 0.0), sum_neg.get(y, 0.0), cnt.get(y, 0)
        tp += p; tn += ng; tc += c
        print(f"{y:6} {c:7d} {p:15,.2f} {ng:15,.2f} {p+ng:12,.2f}")
    print(f"{'Summe':6} {int(tc):7d} {tp:15,.2f} {tn:15,.2f} {tp+tn:12,.2f}")

    print()
    print("Details (Datei, Zeile, Jahr, Betrag, Text):")
    for d in details:
        print(d)


if __name__ == '__main__':
    main()
