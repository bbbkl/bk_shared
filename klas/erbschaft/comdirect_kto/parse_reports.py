# -*- coding: utf-8 -*-
"""
Parst comdirect Finanzreport-TXT-Dateien (aus pdftotext -layout -enc UTF-8)
und erzeugt eine einzige, gut parsbare CSV-Datei mit allen gefundenen Daten.

Reports bis 12/2009 (altes Layout, ohne Spalte "Buchungstag Vorgang") werden
stattdessen mit pdfplumber direkt aus der gleichnamigen PDF gelesen, siehe
Abschnitt "ALTES LAYOUT". Benoetigt dafuer: pip install pdfplumber.

Da sich das PDF-Layout ueber die Jahre mehrfach geaendert hat und pdftotext
-layout bei umbrochenem Text Spalten verrutschen laesst, wird ein "best
effort"-Ansatz verfolgt: Fuer jeden Datensatz werden so viele Felder wie
moeglich extrahiert; der komplette Rohtext-Block wird zusaetzlich in der
Spalte RohText mitgefuehrt, damit keine Information verloren geht und eine
manuelle Nachbearbeitung moeglich bleibt.

Ausgabe-Schema (eine Zeile je Datensatz, CSV mit ; als Trenner):
    Datei;Berichtsdatum;RecordType;Konto;WKN;Bezeichnung;Datum;Valuta;
    Betrag;BetraegeAlle;Beschreibung;RohText

RecordType-Werte:
    KontoSaldoAktuell  - Zeilen aus der "Kontouebersicht" (aktuelle Salden)
    KontoSaldoAlt      - "Alter Saldo" je Konto-Abschnitt
    KontoSaldoNeu      - "Neuer Saldo" je Konto-Abschnitt
    Buchung            - einzelne Buchungszeile/-block je Konto-Abschnitt
    Depotposition      - eine Wertpapierposition im Depot
    DepotGesamt        - Gesamtkurswert / Gesamtwert des Depots
    Steuer             - Zeile aus der Steueruebersicht
"""
import csv
import glob
import os
import re
import sys

AMOUNT_RE = re.compile(r'[+-]?\d{1,3}(?:\.\d{3})*,\d{2}')
DATE_RE = re.compile(r'\d{2}\.\d{2}\.\d{4}')
DATE_START_RE = re.compile(r'^\s*(\d{2}\.\d{2}\.\d{4})\b')

ACCOUNT_HEADERS = [
    ("Girokonto", re.compile(r'^\s*Girokonto\b')),
    ("Tagesgeld PLUS-Konto", re.compile(r'^\s*Tagesgeld\s*PLUS[- ]Konto\b')),
    ("Tagesgeld PLUS", re.compile(r'^\s*Tagesgeld\s*PLUS\s*$')),
    ("Verrechnungskonto", re.compile(r'^\s*Verrechnungskonto\s*$')),
    ("Visa-Karte", re.compile(r'^\s*Visa-Karte\b')),
]

WKN_LINE_RE = re.compile(r'^\s*([A-Z0-9]{6})(?:\s*/\s*\S.*|\s{2,}.*|\s*)$')

# Zeilen, die auf jeder Seite wiederkehrende Kopf-/Fusszeilen bzw. Tabellen-
# Spaltenueberschriften sind. Diese werden vor der eigentlichen Block-
# Gruppierung entfernt, damit sie nicht faelschlich in Buchungs-/Depot-
# Datensaetze hineingemischt werden (z.B. bei Seitenumbruechen).
BOILERPLATE_PATTERNS = [
    re.compile(r'comdirect\s*(bank AG|-\s*eine Marke der Commerzbank AG)', re.IGNORECASE),
    re.compile(r'^\s*25449 Quickborn'),
    re.compile(r'USt-ID:'),
    re.compile(r'Finanzreport\s+Nr\.\s*\d+\s*per\s*\d{2}\.\d{2}\.\d{4}'),
    re.compile(r'^\s*Kontonummer\s+\d+\s*/\s*BLZ'),
    re.compile(r'^\s*Kundennummer\b'),
    re.compile(r'^\s*Buchungstag\b'),
    re.compile(r'^\s*Valuta\b.*Referenz'),
    re.compile(r'Kto\.\s*/\s*IBAN'),
    re.compile(r'^\s*IBAN/BIC\b'),
    re.compile(r'^\s*Depotbestand\b'),
    re.compile(r'^\s*Bezeichnung\b.*(Anzahl|Nominal|Kurs)'),
    re.compile(r'^\s*WKN\s*/\s*Verwahrart\b'),
    re.compile(r'^\s*Anzahl/Nominal\b'),
    re.compile(r'^\s*St.ckzinsen\s*$'),
    re.compile(r'Gewinn/Verlust-Rechnung dar\.'),
    re.compile(r'^\s*Die Kaufwerte und damit'),
]


def is_boilerplate(line):
    return any(p.search(line) for p in BOILERPLATE_PATTERNS)


def read_lines(path):
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        return [l.rstrip('\n').rstrip('\r') for l in f]


def get_berichtsdatum(lines):
    for l in lines:
        m = re.search(r'Finanzreport\s+Nr\.\s*\d+\s*per\s*(\d{2}\.\d{2}\.\d{4})', l)
        if m:
            return m.group(1)
    return ''


def find_amount_near(lines, idx, window=2):
    """Suche ein Geldbetrag-Token in der Zeile idx oder den window Zeilen davor/danach."""
    for offset in range(0, window + 1):
        for cand in (idx + offset, idx - offset):
            if 0 <= cand < len(lines):
                m = AMOUNT_RE.findall(lines[cand])
                if m:
                    return m[-1]
    return ''


def parse_konto_uebersicht(lines, berichtsdatum, dateiname, rows):
    """Abschnitt 'Kontouebersicht' / 'Ihre aktuellen Salden'."""
    start = None
    for i, l in enumerate(lines):
        if re.search(r'aktuellen Salden', l):
            start = i
            break
    if start is None:
        return
    # Konten-Labels, die in diesem Abschnitt typischerweise vorkommen
    labels = ['Girokonto', 'Tagesgeld PLUS-Konto', 'Tagesgeld PLUS', 'Verrechnungskonto',
              'Depot', 'Visa-Karte', 'Gesamtsaldo']
    end = start
    for i in range(start, min(start + 20, len(lines))):
        end = i
        if 'Dispositionskredit' in lines[i] or 'Girokonto' in lines[i] and i > start + 1 and re.search(r'Buchungstag', lines[i + 1] if i + 1 < len(lines) else ''):
            break
    block = lines[start:start + 15]
    for l in block:
        for label in labels:
            if l.strip().startswith(label):
                amt_matches = AMOUNT_RE.findall(l)
                amt = amt_matches[-1] if amt_matches else ''
                rows.append({
                    'Datei': dateiname, 'Berichtsdatum': berichtsdatum,
                    'RecordType': 'KontoSaldoAktuell', 'Konto': label.strip(),
                    'WKN': '', 'Bezeichnung': '', 'Datum': berichtsdatum, 'Valuta': '',
                    'Betrag': amt, 'BetraegeAlle': ';'.join(amt_matches),
                    'Beschreibung': '', 'RohText': l.strip(),
                })
                break


def detect_account_sections(lines):
    """Findet Start-/Ende-Zeilenindizes jeder Konto-Buchungssektion.
    Gibt Liste von (kontoname, start_idx, end_idx) zurueck."""
    sections = []
    i = 0
    n = len(lines)
    while i < n:
        matched_name = None
        for name, pat in ACCOUNT_HEADERS:
            if pat.match(lines[i]):
                matched_name = name
                break
        if matched_name:
            # Pruefen, ob in den naechsten ~5 Zeilen eine "Buchungstag"-Spaltenueberschrift
            # oder "Alter Saldo" vorkommt (sonst ist es nur eine Erwaehnung, kein Abschnitt)
            lookahead = lines[i:i + 6]
            if any(re.search(r'Buchungstag', ll) for ll in lookahead) or \
               any(re.search(r'Alter Saldo', ll) for ll in lookahead):
                start = i
                end = None
                for j in range(i + 1, n):
                    if re.search(r'Neuer Saldo', lines[j]):
                        end = j
                        break
                    # Abschnittsende auch falls naechster Konto-Header beginnt
                    nxt_match = any(pat.match(lines[j]) for _, pat in ACCOUNT_HEADERS)
                    if nxt_match:
                        end = j - 1
                        break
                if end is None:
                    end = min(i + 60, n - 1)
                sections.append((matched_name, start, end))
                i = end + 1
                continue
        i += 1
    return sections


def parse_buchungen(lines, berichtsdatum, dateiname, rows):
    sections = detect_account_sections(lines)
    for konto, start, end in sections:
        sub = lines[start:end + 1]
        # Alter Saldo
        for i, l in enumerate(sub):
            if re.search(r'Alter Saldo', l):
                amt = find_amount_near(sub, i, window=3)
                dm = DATE_RE.search(l)
                rows.append({
                    'Datei': dateiname, 'Berichtsdatum': berichtsdatum,
                    'RecordType': 'KontoSaldoAlt', 'Konto': konto,
                    'WKN': '', 'Bezeichnung': '', 'Datum': dm.group(0) if dm else '',
                    'Valuta': '', 'Betrag': amt, 'BetraegeAlle': amt,
                    'Beschreibung': '', 'RohText': l.strip(),
                })
                break
        # Neuer Saldo (liegt meist in der globalen lines-Liste an Index end)
        nl = lines[end]
        dm = DATE_RE.search(nl)
        amt = find_amount_near(lines, end, window=3)
        rows.append({
            'Datei': dateiname, 'Berichtsdatum': berichtsdatum,
            'RecordType': 'KontoSaldoNeu', 'Konto': konto,
            'WKN': '', 'Bezeichnung': '', 'Datum': dm.group(0) if dm else berichtsdatum,
            'Valuta': '', 'Betrag': amt, 'BetraegeAlle': amt,
            'Beschreibung': '', 'RohText': nl.strip(),
        })

        # Boilerplate-Zeilen (Seitenkopf/-fuss, Spaltenueberschriften) heraus-
        # filtern, damit sie keine Buchungsbloecke verschmutzen. Die Zeilen
        # 'Alter Saldo' / 'Neuer Saldo' wurden oben bereits separat erfasst
        # und werden hier ebenfalls entfernt.
        clean_sub = [l for l in sub
                     if not is_boilerplate(l)
                     and not re.search(r'Alter Saldo|Neuer Saldo', l)]

        # Jede Buchung beginnt mit einem Zeilenpaar, das jeweils mit einem
        # Datum beginnt: Zeile 1 = Buchungstag, Zeile 2 = Valuta (direkt
        # untereinander). Nachfolgende Zeilen ohne führendes Datum gehoeren
        # noch zur selben Buchung, bis das naechste solche Zeilenpaar beginnt.
        date_start_idx = [i for i, l in enumerate(clean_sub) if DATE_START_RE.match(l)]

        tx_starts = []
        k = 0
        while k < len(date_start_idx):
            i = date_start_idx[k]
            if k + 1 < len(date_start_idx) and date_start_idx[k + 1] == i + 1:
                tx_starts.append(i)
                k += 2
            else:
                tx_starts.append(i)
                k += 1

        for k, i in enumerate(tx_starts):
            j_end = tx_starts[k + 1] if k + 1 < len(tx_starts) else len(clean_sub)
            block_lines = clean_sub[i:j_end]
            block_text = ' | '.join(x.strip() for x in block_lines if x.strip())
            dates_in_block = DATE_RE.findall(block_text)
            datum = dates_in_block[0] if dates_in_block else ''
            valuta = dates_in_block[1] if len(dates_in_block) > 1 else datum
            amounts = AMOUNT_RE.findall(block_text)
            betrag = amounts[-1] if amounts else ''
            # Beschreibung: Text ohne Datums- und Betragstoken
            desc = block_text
            for d in dates_in_block:
                desc = desc.replace(d, '')
            for a in amounts:
                desc = desc.replace(a, '')
            desc = re.sub(r'\s*\|\s*', ' | ', desc)
            desc = re.sub(r'\s{2,}', ' ', desc).strip(' |').strip()
            rows.append({
                'Datei': dateiname, 'Berichtsdatum': berichtsdatum,
                'RecordType': 'Buchung', 'Konto': konto,
                'WKN': '', 'Bezeichnung': '', 'Datum': datum, 'Valuta': valuta,
                'Betrag': betrag, 'BetraegeAlle': ';'.join(amounts),
                'Beschreibung': desc, 'RohText': block_text,
            })


def parse_depot(lines, berichtsdatum, dateiname, rows):
    start = None
    for i, l in enumerate(lines):
        if re.match(r'^\s*Depot\s*$', l) or re.match(r'^\s*Depotbestand\b', l):
            start = i
            break
    if start is None:
        return
    end = None
    for j in range(start, len(lines)):
        if re.search(r'Gesamtkurswert', lines[j]):
            end = j
            break
    if end is None:
        return
    # Depot kann sich ueber mehrere Seiten (und damit mehrfach 'Depotbestand'-Header) erstrecken.
    # Wir sammeln ALLE Bloecke zwischen (erstem) 'Depot' Header und dem (letzten) 'Gesamtkurswert'.
    last_end = end
    for j in range(end + 1, len(lines)):
        if re.search(r'Gesamtkurswert', lines[j]):
            last_end = j
    end = last_end
    sub = lines[start:end + 1]
    # Seiten-Boilerplate (Kopf/Fuss, wiederholte Spaltenueberschriften bei
    # Seitenumbruechen innerhalb des Depot-Abschnitts) entfernen.
    sub = [l for l in sub if not is_boilerplate(l)]

    wkn_idx = []
    for i, l in enumerate(sub):
        m = WKN_LINE_RE.match(l)
        if m and not re.search(r'Depotbestand|Bezeichnung|Anzahl|Nominal|Verwahrart', l):
            # Heuristik: WKN-Zeile enthaelt meist auch eine Zahl mit Komma oder '/' Verwahrart-Angabe
            if re.search(r'\d,\d|/', l):
                wkn_idx.append(i)

    for k, i in enumerate(wkn_idx):
        j_end = wkn_idx[k + 1] if k + 1 < len(wkn_idx) else len(sub)
        block_lines = sub[i:j_end]
        # Fuer die letzte Position: Block an der 'Gesamtkurswert'-Zeile abschneiden,
        # damit die Depot-Gesamtsumme nicht als Teil der letzten Position landet.
        for bi, bl in enumerate(block_lines):
            if re.search(r'Gesamtkurswert', bl):
                block_lines = block_lines[:bi]
                break
        block_text = ' | '.join(x.strip() for x in block_lines if x.strip())
        wkn = WKN_LINE_RE.match(sub[i]).group(1)
        amounts = AMOUNT_RE.findall(block_text)
        # Bezeichnung: aus den Zeilen nach der WKN-Zeile den Freitext (Wertpapiername)
        # extrahieren. Zahlen/Betraege werden entfernt; es bleibt i.d.R. der Name
        # (ggf. mit Zusatz wie "SF-,10" / "DL -,25") uebrig.
        bezeichnung_parts = []
        for bl in block_lines[1:]:
            t = bl.strip()
            if not t:
                continue
            t_wo_amt = AMOUNT_RE.sub('', t).strip()
            t_wo_amt = re.sub(r'\s{2,}', ' ', t_wo_amt).strip()
            if t_wo_amt and re.search(r'[A-Za-zÄÖÜäöü]', t_wo_amt):
                bezeichnung_parts.append(t_wo_amt)
            if len(bezeichnung_parts) >= 2:
                break
        bezeichnung = ' '.join(bezeichnung_parts)
        rows.append({
            'Datei': dateiname, 'Berichtsdatum': berichtsdatum,
            'RecordType': 'Depotposition', 'Konto': 'Depot',
            'WKN': wkn, 'Bezeichnung': bezeichnung, 'Datum': berichtsdatum, 'Valuta': '',
            'Betrag': amounts[-1] if amounts else '', 'BetraegeAlle': ';'.join(amounts),
            'Beschreibung': '', 'RohText': block_text,
        })

    # Gesamtkurswert / Gesamtwert
    for i, l in enumerate(sub):
        if re.search(r'Gesamtkurswert|Gesamtwert|St.ckzinsen gesamt', l):
            amounts = AMOUNT_RE.findall(l)
            rows.append({
                'Datei': dateiname, 'Berichtsdatum': berichtsdatum,
                'RecordType': 'DepotGesamt', 'Konto': 'Depot',
                'WKN': '', 'Bezeichnung': l.strip(), 'Datum': berichtsdatum, 'Valuta': '',
                'Betrag': amounts[-1] if amounts else '', 'BetraegeAlle': ';'.join(amounts),
                'Beschreibung': '', 'RohText': l.strip(),
            })


STEUER_LABELS = [
    'Gewinne/Verluste aus Aktien', 'Gewinne/Verluste Aktien',
    'Verlustverrechnungstopf Aktien',
    'Gewinne/Verluste Sonstige', 'Verlustverrechnungstopf Sonstige',
    'Eingereichter Freibetrag', 'In Anspruch genommener Freibetrag',
    'Verbleibender Freibetrag', 'Anrechenbare ausl', 'Abgef',
    'Angerechnete ausl',
]


def parse_steuer(lines, berichtsdatum, dateiname, rows):
    start = None
    for i, l in enumerate(lines):
        if re.match(r'^\s*Steuer.bersicht', l):
            start = i
            break
    if start is None:
        return
    end = None
    for j in range(start + 1, min(start + 40, len(lines))):
        if re.search(r'Dies(es)? ist keine Steuerbescheinigung', lines[j]):
            end = j
            break
    if end is None:
        end = min(start + 25, len(lines) - 1)
    sub = lines[start:end + 1]
    sub = [l for l in sub if not is_boilerplate(l)]
    full_text = ' | '.join(x.strip() for x in sub if x.strip())
    for i, l in enumerate(sub):
        for label in STEUER_LABELS:
            if label in l:
                amt = find_amount_near(sub, i, window=2)
                rows.append({
                    'Datei': dateiname, 'Berichtsdatum': berichtsdatum,
                    'RecordType': 'Steuer', 'Konto': '',
                    'WKN': '', 'Bezeichnung': l.strip(), 'Datum': berichtsdatum, 'Valuta': '',
                    'Betrag': amt, 'BetraegeAlle': amt,
                    'Beschreibung': label, 'RohText': full_text,
                })
                break


# ---------------------------------------------------------------------------
# ALTES LAYOUT (Reports bis 12/2009)
# ---------------------------------------------------------------------------
# Bis Ende 2009 hatten die Reports eine Buchungstabelle mit den Spalten
# "Buchungstag Valuta Soll / Haben" (2001: zusaetzlich EUR- und DEM-Spalte).
# pdftotext -layout zerreisst diese Tabellen (Betraege landen Zeilen entfernt
# von ihrer Buchung). Fuer diese Reports wird der Text deshalb mit pdfplumber
# direkt aus der PDF gelesen; dort bleibt jede Buchung in einer Zeile:
#     Kupon 11.12.2001 12.12.2001 +61,05 +119,40
# Erkennung: Die TXT-Datei enthaelt NICHT die ab 2010 verwendete
# Spaltenueberschrift "Buchungstag Vorgang".
#
# Betraege: Bei zwei Betragsspalten (2001, EUR + DEM) wird in 'Betrag' immer
# der EUR-Wert geschrieben, 'BetraegeAlle' enthaelt beide (EUR;DEM).

OLD_ACCOUNT_RE = re.compile(
    r'^(Tagesgeldkonto(?: \((?:EUR|DEM)\))?|Tagesgeld PLUS|Verrechnungskonto)\s*$')
OLD_TX_RE = re.compile(
    r'^(?P<vorgang>.*?)\s*(?P<datum>\d{2}\.\d{2}\.\d{4})\s+(?P<valuta>\d{2}\.\d{2}\.\d{4})'
    r'\s+(?P<b1>[+-][\d.]*\d,\d\d)(?:\s+(?P<b2>[+-][\d.]*\d,\d\d))?\s*$')
OLD_SALDO_RE = re.compile(
    r'^(?P<art>Alter|Neuer) Saldo(?:\s+(?P<datum>\d{2}\.\d{2}\.\d{4}))?'
    r'\s+(?P<b1>[+-]?[\d.]*\d,\d\d)(?:\s+(?P<b2>[+-]?[\d.]*\d,\d\d))?\s*$')
OLD_POS_RE = re.compile(
    r'^(?P<wkn>[A-Z0-9]{6})\s+(?P<anzahl>[\d.]+,\d+)\s*(?:STK|EUR)?\s+(?P<kurs>[\d.]+,\d+)'
    r'(?:\s+(?P<waehrung>[A-Z]{3}))?\s+(?P<kurswert>[\d.]+,\d\d)\s+(?P<kaufwert>\S+)\s+(?P<guv>\S+)\s*$')
OLD_UEBERSICHT_LABELS = ['Tagesgeldkonto', 'Tagesgeld PLUS', 'Laufzeitkonto', 'Anlagekonten',
                         'Depot', 'Wertpapierkredit', 'Saldo DEM Konten', 'Saldo EUR Konten',
                         'Gesamtsaldo umgerechnet / gerundet', 'Gesamtsaldo']
OLD_STEUER_RE = re.compile(
    r'^(Eingereichter Freistellungsauftrag|Eingereichter Freibetrag|Gebuchte Zinsen/Ertr.ge|'
    r'Verbleibender Freibetrag|Abgef.hrte Zinsabschlagsteuer|Abgef.hrter Solidarit.tszuschlag|'
    r'Abgef.hrte Kapitalertrags?steuer)\b')
OLD_BOILERPLATE = [
    re.compile(r'^comdirect bank AG'),
    re.compile(r'^Telefon: 01803'),
    re.compile(r'^\*0,09 Euro/Min'),
    re.compile(r'^Finanzreport Nr\.\s*\d+\s*per'),
    re.compile(r'^Kontonummer 7285638'),
    re.compile(r'^Ums.tze'),
    re.compile(r'^Buchungstag Valuta'),
    re.compile(r'^Depotbestand\b'),
    re.compile(r'^(Wertpapier)?[Bb]ezeichnung Anzahl'),
    re.compile(r'^Kenn-Nr\. / Verwahrungsart'),
    re.compile(r'^St.ckzinsen\s*$'),
]

_PDF_TEXT_CACHE = {}


def is_old_layout(lines):
    return not any(re.search(r'Buchungstag\s+Vorgang', l) for l in lines)


def read_pdf_lines(pdf_path):
    if pdf_path not in _PDF_TEXT_CACHE:
        import pdfplumber  # nur fuer alte Reports benoetigt
        with pdfplumber.open(pdf_path) as pdf:
            text = '\n'.join((p.extract_text(x_tolerance=1.5, y_tolerance=3) or '')
                             for p in pdf.pages)
        _PDF_TEXT_CACHE[pdf_path] = [l.strip() for l in text.splitlines()]
    return _PDF_TEXT_CACHE[pdf_path]


def _row(dateiname, berichtsdatum, record_type, **kw):
    r = {'Datei': dateiname, 'Berichtsdatum': berichtsdatum, 'RecordType': record_type,
         'Konto': '', 'WKN': '', 'Bezeichnung': '', 'Datum': '', 'Valuta': '',
         'Betrag': '', 'BetraegeAlle': '', 'Beschreibung': '', 'RohText': ''}
    r.update(kw)
    return r


def _eur_betrag(b1, b2):
    """Bei EUR+DEM-Spalten (2001) steht EUR immer zuerst. Gebucht wurde bei
    DEM-Konten in DEM; die EUR-Werte sind je Buchung gerundet umgerechnet,
    daher kann die EUR-Summe um wenige Cent vom EUR-Saldo abweichen."""
    return b1, ';'.join(x for x in (b1, b2) if x)


def parse_old_uebersicht(L, berichtsdatum, dateiname, rows):
    start = next((i for i, l in enumerate(L) if re.search(r'Aktuelle Salden|aktuellen Salden', l)), None)
    if start is None:
        return
    for l in L[start + 1:start + 16]:
        for label in OLD_UEBERSICHT_LABELS:
            m = re.match(re.escape(label) + r'(?: \((?:EUR|DEM)\))?\s+(.*)$', l)
            if m:
                amts = AMOUNT_RE.findall(m.group(1))
                if not amts and not re.search(r'[+-]?0,00', m.group(1)):
                    break
                rows.append(_row(dateiname, berichtsdatum, 'KontoSaldoAktuell',
                                 Konto=label, Datum=berichtsdatum,
                                 Betrag=amts[0] if amts else '',
                                 BetraegeAlle=';'.join(amts), RohText=l))
                break
        if l.startswith('Gesamtsaldo'):
            break


def parse_old_buchungen(L, berichtsdatum, dateiname, rows):
    konto = None
    cur = None          # aktuelle Buchung (dict) zum Anhaengen von Folgezeilen
    in_section = False

    def flush():
        nonlocal cur
        if cur is not None:
            extra = ' | '.join(cur.pop('_extra'))
            cur['Beschreibung'] = (cur['Beschreibung'] + (' | ' + extra if extra else '')).strip(' |')
            cur['RohText'] = cur['RohText'] + (' | ' + extra if extra else '')
            rows.append(cur)
            cur = None

    for i, l in enumerate(L):
        m_acc = OLD_ACCOUNT_RE.match(l)
        if m_acc and i + 1 < len(L) and re.match(r'^Ums.tze', L[i + 1]):
            flush()
            konto = re.sub(r' \((EUR|DEM)\)', '', m_acc.group(1))
            in_section = True
            continue
        if not in_section:
            continue
        m_s = OLD_SALDO_RE.match(l)
        if m_s:
            flush()
            rt = 'KontoSaldoAlt' if m_s.group('art') == 'Alter' else 'KontoSaldoNeu'
            b, alle = _eur_betrag(m_s.group('b1'), m_s.group('b2'))
            rows.append(_row(dateiname, berichtsdatum, rt, Konto=konto,
                             Datum=m_s.group('datum') or ('' if rt == 'KontoSaldoAlt' else berichtsdatum),
                             Betrag=b, BetraegeAlle=alle, RohText=l))
            if rt == 'KontoSaldoNeu':
                in_section = False
            continue
        m_t = OLD_TX_RE.match(l)
        if m_t and not l.startswith('Festgeld'):
            flush()
            b, alle = _eur_betrag(m_t.group('b1'), m_t.group('b2'))
            cur = _row(dateiname, berichtsdatum, 'Buchung', Konto=konto,
                       Datum=m_t.group('datum'), Valuta=m_t.group('valuta'),
                       Betrag=b, BetraegeAlle=alle,
                       Beschreibung=m_t.group('vorgang').strip(), RohText=l)
            cur['_extra'] = []
            continue
        if cur is not None and l and not any(p.search(l) for p in OLD_BOILERPLATE):
            cur['_extra'].append(l)
    flush()


def parse_old_depot(L, berichtsdatum, dateiname, rows):
    # 2001/2002 wurde das Depot teils in DEM gefuehrt ("Direct Brokerage (DEM)").
    # Dann sind Kurswert/Kaufwert der Positionen DEM-Betraege.
    depot_whg = 'EUR'
    for l in L:
        m = re.match(r'^Direct Brokerage \((EUR|DEM)\)', l)
        if m:
            depot_whg = m.group(1)
            break
    for i, l in enumerate(L):
        m = OLD_POS_RE.match(l)
        if m:
            # Bezeichnung: naechste Zeile(n) bis zur naechsten Position / Strukturzeile
            bez = []
            for x in L[i + 1:i + 4]:
                if OLD_POS_RE.match(x) or re.match(r'^(Gesamt|Kontonummer|comdirect|Telefon|Finanzreport|\*0,09)', x) \
                        or re.match(r'^[A-Z0-9]{6} / ', x):
                    break
                bez.append(x)
            waehrung = m.group('waehrung') or ''
            beschr = 'Kurswert in ' + depot_whg + (', Kurswaehrung ' + waehrung if waehrung else '')
            rows.append(_row(dateiname, berichtsdatum, 'Depotposition', Konto='Depot',
                             WKN=m.group('wkn'), Bezeichnung=' '.join(bez), Datum=berichtsdatum,
                             Betrag=m.group('kurswert'),
                             BetraegeAlle=';'.join([m.group('anzahl'), m.group('kurs'), m.group('kurswert'),
                                                    m.group('kaufwert'), m.group('guv')]),
                             Beschreibung=beschr,
                             RohText=' | '.join([l] + bez)))
        elif re.match(r'^(Gesamtkurswert|Gesamtbestand in EUR|Gesamtbestand in DEM|Gesamtbestand|'
                      r'St.ckzinsen gesamt|Gesamtwert)\b', l):
            amts = AMOUNT_RE.findall(l)
            if amts:
                rows.append(_row(dateiname, berichtsdatum, 'DepotGesamt', Konto='Depot',
                                 Bezeichnung=l, Datum=berichtsdatum, Betrag=amts[0],
                                 BetraegeAlle=';'.join(amts), RohText=l))


def parse_old_steuer(L, berichtsdatum, dateiname, rows):
    for l in L:
        m = OLD_STEUER_RE.match(l)
        if m:
            amts = AMOUNT_RE.findall(l)
            rows.append(_row(dateiname, berichtsdatum, 'Steuer', Bezeichnung=l, Datum=berichtsdatum,
                             Betrag=amts[-1] if amts else '', BetraegeAlle=';'.join(amts),
                             Beschreibung=m.group(1), RohText=l))


def parse_old_file(pdf_path, dateiname, rows):
    L = read_pdf_lines(pdf_path)
    berichtsdatum = get_berichtsdatum(L)
    parse_old_uebersicht(L, berichtsdatum, dateiname, rows)
    parse_old_buchungen(L, berichtsdatum, dateiname, rows)
    parse_old_depot(L, berichtsdatum, dateiname, rows)
    parse_old_steuer(L, berichtsdatum, dateiname, rows)


def parse_file(path, rows):
    lines = read_lines(path)
    dateiname = os.path.basename(path)
    pdf_path = os.path.splitext(path)[0] + '.pdf'
    if is_old_layout(lines) and os.path.exists(pdf_path):
        parse_old_file(pdf_path, dateiname, rows)
        return
    berichtsdatum = get_berichtsdatum(lines)
    parse_konto_uebersicht(lines, berichtsdatum, dateiname, rows)
    parse_buchungen(lines, berichtsdatum, dateiname, rows)
    parse_depot(lines, berichtsdatum, dateiname, rows)
    parse_steuer(lines, berichtsdatum, dateiname, rows)


def main():
    folder = sys.argv[1] if len(sys.argv) > 1 else '.'
    out_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(folder, 'finanzreporte.csv')
    files = sorted(glob.glob(os.path.join(folder, '*.txt')))
    files = [f for f in files if os.path.basename(f) != os.path.basename(out_path)]
    rows = []
    for f in files:
        try:
            parse_file(f, rows)
        except Exception as e:
            print(f'Fehler bei {f}: {e}', file=sys.stderr)

    fieldnames = ['Datei', 'Berichtsdatum', 'RecordType', 'Konto', 'WKN', 'Bezeichnung',
                  'Datum', 'Valuta', 'Betrag', 'BetraegeAlle', 'Beschreibung', 'RohText']
    with open(out_path, 'w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=';', quoting=csv.QUOTE_MINIMAL)
        writer.writeheader()
        for r in rows:
            writer.writerow(r)
    print(f'{len(rows)} Zeilen aus {len(files)} Dateien nach {out_path} geschrieben.')


if __name__ == '__main__':
    main()
