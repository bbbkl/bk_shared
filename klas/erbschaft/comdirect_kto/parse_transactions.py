import re
import glob
import os
import csv

folder = r"D:\bk\bk_shared\klas\erbschaft\nachlass\comdirect_kto"
txt_files = sorted(glob.glob(os.path.join(folder, "finanzreport.*.txt")))

date_re = re.compile(r'^\d{2}\.\d{2}\.\d{4}$')
amount_re = re.compile(r'^[+-][\d.]+,\d{2}$')
alter_saldo_re = re.compile(r'^Alter Saldo\s+(\d{2}\.\d{2}\.\d{4})\s+([+-][\d.]+,\d{2})$')
neuer_saldo_re = re.compile(r'^Neuer Saldo\s+(\d{2}\.\d{2}\.\d{4})\s+([+-][\d.]+,\d{2})$')

account_headers = ["Girokonto", "Tagesgeld PLUS-Konto", "Verrechnungskonto", "Visa-Karte 7902"]

BOILERPLATE_EXACT = {
    "Buchungstag", "Valuta", "Vorgang", "Referenz",
    "Auftraggeber/Empfänger", "IBAN/BIC", "IBAN/BIC2",
    "Buchungstext Ausgang", "Eingang", "25449 Quickborn",
}
BOILERPLATE_PREFIX = (
    "Finanzreport Nr.", "Kundennummer", "comdirect – eine Marke",
)

def is_boilerplate(line):
    s = line.strip()
    if s in BOILERPLATE_EXACT:
        return True
    if any(s.startswith(p) for p in BOILERPLATE_PREFIX):
        return True
    return False

def read_lines(path):
    with open(path, encoding="utf-8") as f:
        lines = [l.rstrip("\n") for l in f]
    # strip "--- PAGE n ---" markers and repeated page header/footer boilerplate
    return [l for l in lines if not l.startswith("--- PAGE") and not is_boilerplate(l)]

all_rows = []
account_order = ["Girokonto", "Tagesgeld PLUS-Konto", "Verrechnungskonto", "Visa-Karte 7902"]

for txt_path in txt_files:
    monthtag = os.path.basename(txt_path).split(".")[1]  # e.g. 202412
    lines = read_lines(txt_path)

    # Find all Alter Saldo / Neuer Saldo line indices in document order.
    alter_indices = [i for i, l in enumerate(lines) if alter_saldo_re.match(l.strip())]
    neuer_indices = [i for i, l in enumerate(lines) if neuer_saldo_re.match(l.strip())]

    # Pair them up in order: for each Alter Saldo, the next Neuer Saldo after it.
    pairs = []
    ni = 0
    for ai in alter_indices:
        while ni < len(neuer_indices) and neuer_indices[ni] <= ai:
            ni += 1
        if ni < len(neuer_indices):
            pairs.append((ai, neuer_indices[ni]))
            ni += 1

    for idx, (alter_idx, neuer_idx) in enumerate(pairs):
        acc = account_order[idx] if idx < len(account_order) else f"Konto_{idx}"
        entry_lines = lines[alter_idx + 1:neuer_idx]

        # find transaction start indices: two consecutive date lines
        starts = []
        i = 0
        while i < len(entry_lines) - 1:
            if date_re.match(entry_lines[i].strip()) and date_re.match(entry_lines[i+1].strip()):
                starts.append(i)
                i += 2
            else:
                i += 1

        for k, s in enumerate(starts):
            e = starts[k + 1] if k + 1 < len(starts) else len(entry_lines)
            seg = entry_lines[s:e]
            buchungstag = seg[0].strip()
            valuta = seg[1].strip()
            rest = [l.strip() for l in seg[2:] if l.strip() != ""]
            amount = None
            if rest and amount_re.match(rest[-1]):
                amount = rest[-1]
                desc_lines = rest[:-1]
            else:
                desc_lines = rest
            desc = " | ".join(desc_lines)
            all_rows.append({
                "Monat": monthtag,
                "Konto": acc,
                "Buchungstag": buchungstag,
                "Valuta": valuta,
                "Beschreibung": desc,
                "Betrag": amount if amount else "",
            })

# sort chronologically by Buchungstag (parse DD.MM.YYYY) then by month file order as tiebreak
def sort_key(row):
    d, m, y = row["Buchungstag"].split(".")
    return (y, m, d, row["Monat"])

all_rows.sort(key=sort_key)

out_csv = os.path.join(folder, "transaktionen_202412-202512.csv")
with open(out_csv, "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(f, fieldnames=["Monat", "Konto", "Buchungstag", "Valuta", "Beschreibung", "Betrag"], delimiter=";")
    writer.writeheader()
    writer.writerows(all_rows)

print(f"Total transactions: {len(all_rows)}")
print(f"CSV written to: {out_csv}")
