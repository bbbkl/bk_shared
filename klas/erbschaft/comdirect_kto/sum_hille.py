# -*- coding: utf-8 -*-
"""
Summiert die Betraege aller Buchungen (Girokonto/Tagesgeld/Verrechnungskonto),
in deren Textblock das Wort 'Hille' vorkommt, gruppiert nach Jahr.

Nutzt dieselbe Block-Erkennung wie sum_dividenden_zinsen.py: eine Transaktion
beginnt an einer Zeile, die mit einem Datum beginnt (ggf. gefolgt von der
Valuta-Zeile, die ebenfalls mit einem Datum beginnt).
"""
import glob
import os
import re
from collections import defaultdict

AMOUNT_RE = re.compile(r'([+-]\d{1,3}(?:\.\d{3})*,\d{2})')
DATE_RE = re.compile(r'(\d{2})\.(\d{2})\.(\d{4})')
DATE_START_RE = re.compile(r'^\s*(\d{2}\.\d{2}\.\d{4})\b')


def to_float(s):
    return float(s.replace('.', '').replace(',', '.'))


def read_lines(path):
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        return [l.rstrip('\n').rstrip('\r') for l in f]


def main():
    files = sorted(glob.glob('*.txt'))
    sum_pos = defaultdict(float)   # Jahr -> Summe positiver Betraege (Eingaenge)
    sum_neg = defaultdict(float)   # Jahr -> Summe negativer Betraege (Ausgaenge)
    count = defaultdict(int)
    details = []

    for path in files:
        lines = read_lines(path)
        n = len(lines)
        tx_starts = []
        i = 0
        while i < n:
            if DATE_START_RE.match(lines[i]):
                tx_starts.append(i)
                if i + 1 < n and DATE_START_RE.match(lines[i + 1]):
                    i += 2
                    continue
                i += 1
                continue
            i += 1

        for k, start in enumerate(tx_starts):
            end = tx_starts[k + 1] if k + 1 < len(tx_starts) else n
            block = lines[start:end]
            block_text = ' '.join(block)
            if 'Hille' not in block_text and 'HILLE' not in block_text:
                continue
            dm = DATE_RE.search(block_text)
            year = dm.group(3) if dm else None
            if not year:
                continue
            amounts = AMOUNT_RE.findall(block_text)
            # Der tatsaechliche Buchungsbetrag ist i.d.R. der letzte in der
            # Zeile/Block gefundene Betrag (Ausgang/Eingang-Spalte steht
            # rechts aussen); vorangehende Zahlen koennen Zwischen-/Alt-
            # Saldi aus Nachbarzeilen sein, die beim Zusammenfuegen mit
            # hineingerutscht sind.
            if not amounts:
                details.append((os.path.basename(path), year, None, block_text[:100]))
                continue
            val = to_float(amounts[-1])
            count[year] += 1
            if val >= 0:
                sum_pos[year] += val
            else:
                sum_neg[year] += val
            details.append((os.path.basename(path), year, val, block_text[:100]))

    years = sorted(set(list(sum_pos.keys()) + list(sum_neg.keys())))
    print(f"{'Jahr':6} {'Anzahl':>7} {'Eingaenge (+)':>15} {'Ausgaenge (-)':>15} {'Saldo':>12}")
    tot_pos = tot_neg = tot_cnt = 0.0
    for y in years:
        p = sum_pos.get(y, 0.0)
        ng = sum_neg.get(y, 0.0)
        c = count.get(y, 0)
        tot_pos += p
        tot_neg += ng
        tot_cnt += c
        print(f"{y:6} {c:7d} {p:15,.2f} {ng:15,.2f} {p+ng:12,.2f}")
    print(f"{'Summe':6} {int(tot_cnt):7d} {tot_pos:15,.2f} {tot_neg:15,.2f} {tot_pos+tot_neg:12,.2f}")

    print()
    print("Details (Datei, Jahr, Betrag, Textausschnitt):")
    for d in details:
        print(d)


if __name__ == '__main__':
    main()
