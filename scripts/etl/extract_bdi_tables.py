"""Banca d'Italia, Economie regionali: Emilia-Romagna. All appendix tables 'Tavola aX.Y' of the 5 annual reports
-> data/interim/bdi_er_tables.csv (long, lossless: every numeric token of every data row, raw text kept; `row` = порядковый номер строки данных в таблице, ключ edition+table+row+col).
Needs pdftotext. Row label = text left of the trailing numeric tokens; context = text lines since previous data row
(section headers or wrapped labels), header = column header lines of the table (kept raw, columns by ordinal)."""
import re, subprocess, glob, os, csv, sys

RAW = "data/raw/bancaditalia"
OUT = "data/interim/bdi_er_tables.csv"
NUM = re.compile(r"^[-–−]?(\d{1,3}(\.\d{3})+|\d+)(,\d+)?$")
MISS = {"….", "…", "...", "..", "-", "–", "n.d.", "n.s.", "*", "….."}
FN = re.compile(r"^\(\d+(,\s?\d+)*\)$")
YEAR = re.compile(r"^(19|20)\d\d$")
NOISE = re.compile(r"^(Economie regionali|BANCA D.ITALIA|Economie regionali\s+BANCA D.ITALIA|BANCA D.ITALIA\s+Economie regionali|\d{1,3}\s+20\d\d|20\d\d|\d{1,3})$")
TAV = re.compile(r"Tavola (a\d+\.\d+)")

def tok_num(t):
    if t in MISS: return True
    return bool(NUM.match(t))

def val(t):
    if t in MISS: return None
    return float(t.replace("−", "-").replace("–", "-").replace(".", "").replace(",", "."))

rows, problems, tables = [], [], []
for path in sorted(glob.glob(f"{RAW}/economia_ER_20??-0008*.pdf")):
    ed = re.search(r"economia_ER_(\d{4})", path).group(1)
    txt = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True).stdout
    lines = [l.replace("\f", "") for l in txt.split("\n")]
    starts = [(i, TAV.search(l).group(1)) for i, l in enumerate(lines) if TAV.search(l) and re.match(r"^\s*Tavola a\d+\.\d+\s*$", l)]
    for k, (i, tid) in enumerate(starts):
        j = starts[k + 1][0] if k + 1 < len(starts) else len(lines)
        title, unit, header, ctx = [], "", [], []
        seen_data = False; ended = False; n = 0; hy = False
        for l in lines[i + 1:j]:
            s = re.sub(r"\s+", " ", l).strip()
            if not s or NOISE.match(s): continue
            if s.startswith("Fonte") or s.startswith("(1)") and seen_data:
                ended = True
            if ended: continue
            toks = s.split(" ")
            k2 = len(toks)
            nums = []
            while k2 > 0:
                t = toks[k2 - 1]
                if tok_num(t): nums.insert(0, t); k2 -= 1
                elif FN.match(t) and k2 >= 2 and (tok_num(toks[k2 - 2]) or FN.match(toks[k2 - 2])): k2 -= 1  # footnote mark after a number
                else: break
            label = " ".join(toks[:k2])
            if nums and all(YEAR.match(t) for t in nums) and not seen_data:
                if not unit and title: unit = unit  # header line made of years (possibly after a text label)
                header.append(s); hy = True; continue
            if k2 == 0 and len(nums) >= 2 and YEAR.match(nums[0]) and seen_data:
                label, nums = nums[0], nums[1:]  # row labelled by a bare year
            if not nums or label == "" and not nums:
                if seen_data or hy: ctx.append(s)  # after the year header line: section titles / wrapped labels
                elif not unit and not title: title.append(s)
                elif not unit and not s.startswith("("): title.append(s)
                elif not unit: unit = s
                else: header.append(s)
                continue
            if not unit and title and s.startswith("("):
                unit = s; continue
            seen_data = True; n += 1
            for c, t in enumerate(nums, 1):
                rows.append(dict(edition=ed, table=tid, title=" ".join(title), unit=unit, header=" | ".join(header),
                                 context=" | ".join(ctx), row=n, row_label=label, col=c, ncols=len(nums), raw=t, value=val(t)))
            ctx = []
        tables.append((ed, tid, n))
        if n == 0: problems.append((ed, tid, "no data rows"))

os.makedirs("data/interim", exist_ok=True)
with open(OUT, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
print("tables", len(tables), "rows", len(rows), "editions", sorted({t[0] for t in tables}))
for p in problems: print("PROBLEM", p)
sys.exit(1 if problems else 0)
