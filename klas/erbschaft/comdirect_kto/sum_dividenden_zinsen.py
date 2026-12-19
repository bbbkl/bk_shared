# -*- coding: utf-8 -*-
"""
Berechnet die Summe aus Dividenden/Zinsen (Wertpapier-Kupons, erfasst als
'Abr.Betrag Brutto ... EUR' Zeilen innerhalb eines 'Kupon'-Buchungsblocks)
sowie Bankzinsen (Konto-Zinsabschluesse, erfasst als 'Abschlussrechnung ...
EUR') je Jahr. Datenbasis: TXT-Dateien (pdftotext -layout -enc UTF-8) im
aktuellen Verzeichnis.

WICHTIG: 'Abr.Betrag Brutto' erscheint auch bei Wertpapier-Kaeufen/-Verkaeufen
(Buchungsart 'Wertpapiere' statt 'Kupon'). Solche Zeilen sind KEINE
Dividenden-/Zinsertraege und werden daher explizit ausgeschlossen, indem nur
Zeilen innerhalb eines per 'Kupon'-Zeile eroeffneten Blocks gezaehlt werden
(Block endet an der naechsten Buchungszeile, die mit einem Datum beginnt).
"""
import glob
import os
import re
from collections import defaultdict

AMOUNT_RE = re.compile(r'(\d{1,3}(?:\.\d{3})*,\d{2})-?\s*EUR')
DATE_RE = re.compile(r'(\d{2})\.(\d{2})\.(\d{4})')
DATE_START_RE = re.compile(r'^\s*(\d{2}\.\d{2}\.\d{4})\b')


def to_float(s):
    return float(s.replace('.', '').replace(',', '.'))


def read_lines(path):
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        return [l.rstrip('\n').rstrip('\r') for l in f]


def main():
    files = sorted(glob.glob('*.txt'))
    files = [f for f in files if f[:4] in ('2024', '2025')]
    brutto_sum = defaultdict(float)   # Jahr -> Summe Brutto-Ertraege (Kupon)
    steuer_sum = defaultdict(float)   # Jahr -> Summe Steuerabzug (Kupon)
    zins_netto_sum = defaultdict(float)  # Jahr -> Summe Konto-Zinsabschluesse (NETTO, aus Abschlussrechnung)
    details = []

    for path in files:
        lines = read_lines(path)
        n = len(lines)

        # Schritt 1: Transaktionsbloecke identifizieren. Eine Transaktion
        # beginnt an einer Zeile, die mit einem Datum beginnt. Falls die
        # direkt folgende Zeile ebenfalls mit einem Datum beginnt (Buchungs-
        # tag/Valuta-Zeilenpaar), gehoert sie noch zum selben Block-Start.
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
            dm = DATE_RE.search(block_text)
            year = dm.group(3) if dm else None
            if not year:
                continue
            is_kupon = bool(re.search(r'\bKupon\b', block_text))

            if is_kupon:
                for l in block:
                    if 'Abr.Betrag Brutto' in l:
                        m = AMOUNT_RE.search(l)
                        if m:
                            val = to_float(m.group(1))
                            brutto_sum[year] += val
                            details.append((os.path.basename(path), year, 'Kupon-Brutto', val))
                    if l.strip().startswith('Steuerabzug'):
                        m = AMOUNT_RE.search(l)
                        if m:
                            val = to_float(m.group(1))
                            steuer_sum[year] += val
                            details.append((os.path.basename(path), year, 'Kupon-Steuerabzug', -val))

            # 'Abschlussrechnung' zeigt den Zinsbetrag NACH Abzug von Kapital-
            # ertragsteuer/Soli/Kirchensteuer (siehe vorangehende Zeilen) -> netto.
            for l in block:
                if l.strip().startswith('Abschlussrechnung'):
                    m = AMOUNT_RE.search(l)
                    if m:
                        val = to_float(m.group(1))
                        zins_netto_sum[year] += val
                        details.append((os.path.basename(path), year, 'Kontozins-Netto', val))

    years = sorted(set(list(brutto_sum.keys()) + list(zins_netto_sum.keys())))
    print(f"{'Jahr':6} {'Kupon brutto':>14} {'Steuerabzug':>14} {'Kupon netto':>14} "
          f"{'Kontozinsen netto':>18} {'Summe netto':>14}")
    for y in years:
        div_b = brutto_sum.get(y, 0.0)
        steuer = steuer_sum.get(y, 0.0)
        div_n = div_b - steuer
        zins_n = zins_netto_sum.get(y, 0.0)
        print(f"{y:6} {div_b:14,.2f} {steuer:14,.2f} {div_n:14,.2f} {zins_n:18,.2f} {div_n+zins_n:14,.2f}")

    print()
    print("Details (Datei, Jahr, Typ, Betrag):")
    for d in details:
        print(d)


if __name__ == '__main__':
    main()
