import csv

with open('transaktionen_202412-202512.csv', encoding='utf-8-sig') as f:
    reader = csv.DictReader(f, delimiter=';')
    rows = list(reader)

div_rows = [r for r in rows if 'ERTRAEGNISGUTSCHRIFT' in r['Beschreibung'] or 'Kupon' in r['Beschreibung'] or 'Storno WP' in r['Beschreibung']]

total_2025 = 0.0
print('Dividenden-/Kuponbuchungen:')
for r in div_rows:
    betrag = float(r['Betrag'].replace('.', '').replace(',', '.'))
    jahr = r['Buchungstag'].split('.')[-1]
    marker = ''
    if jahr == '2025':
        total_2025 += betrag
        marker = ' <-- 2025'
    print(f"{r['Buchungstag']:12} {r['Konto']:20} {betrag:>10.2f}  {r['Beschreibung'][:70]}{marker}")

print()
print('Summe Dividenden/Kupon-Buchungen (netto) in 2025:', round(total_2025, 2), 'EUR')

pos_2025 = sum(
    float(r['Betrag'].replace('.', '').replace(',', '.'))
    for r in div_rows
    if r['Buchungstag'].endswith('2025') and float(r['Betrag'].replace('.', '').replace(',', '.')) > 0
)
print('Summe nur positive Gutschriften 2025:', round(pos_2025, 2), 'EUR')
