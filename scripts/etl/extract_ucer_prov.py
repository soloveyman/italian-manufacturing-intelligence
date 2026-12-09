"""Unioncamere ER, provincial quarterly survey (xls) -> data/interim/ucer_prov_survey.csv (long).
One row per numeric cell. Every numeric cell of every Tav* sheet must be parsed or listed in PROBLEMS (exit 1)."""
import re, sys, glob, os, csv
import xlrd

RAW = "data/raw/unioncamere_er"
OUT = "data/interim/ucer_prov_survey.csv"
PER = re.compile(r"(\d)\s*°\s*trimestre\s*(\d{4})", re.I)
FN = re.compile(r"ucer_prov__(\d{4})-(\d)-")
clean = lambda x: re.sub(r"\s+", " ", str(x).replace("\n", " ")).strip()
isnum = lambda x: isinstance(x, float)

# Таблицы, где строки провинций идут под заголовком макросектора (строка сектора сама несёт значения ER)
SECTOR_TABLES = re.compile(r"^(26|27|28)(bis)?$")
PROVS = {"Bologna","Ferrara","Forlì","Modena","Parma","Piacenza","Ravenna","Reggio nell'Emilia","Rimini","Piacenza"}
rows, problems, empty, stray = [], [], [], []
for path in sorted(glob.glob(f"{RAW}/ucer_prov__*.xls")):
    fy, fq = FN.search(path).groups()
    wb = xlrd.open_workbook(path)
    for sh in wb.sheets():
        if not sh.name.startswith("Tav"):
            continue
        st = False; table = title = None; scope = "ER"; block = ""; period = None; sector = ""
        hdr, cols, in_hdr, title_lines = [], None, False, []
        numeric_total = parsed = 0
        for r in range(sh.nrows):
            v = sh.row_values(r)
            txt = [clean(x) for x in v]
            c0 = txt[0]
            nums = [(c, x) for c, x in enumerate(v) if isnum(x)]
            numeric_total += len(nums)
            m = re.match(r"Tavola (\S+)$", c0)
            if m and not nums:
                st = False; table = m.group(1); title_lines = []; scope = "ER"; block = ""; cols = None; hdr = []; in_hdr = False; period = None; sector = ""
                continue
            for t in txt:
                mp = PER.search(t)
                if mp and table:
                    period = f"{mp.group(2)}-Q{mp.group(1)}"
            if table is None:
                continue
            if c0.startswith("Fonte"):
                st = True
                continue
            if st:  # scratch area below the published table: kept losslessly in a separate file, not in facts
                lab = next((t for t in txt if t), "")
                for c, x in nums:
                    stray.append(dict(file=os.path.basename(path), sheet=sh.name, table=table, xl_row=r + 1, xl_col=c + 1, label=lab, value=x))
                continue
            if nums and c0:  # data row
                if "di cui" in c0.lower():
                    block = c0
                if cols is None:
                    cols = {}
                    for c in range(1, sh.ncols):
                        parts, last = [], ""
                        for h in hdr:
                            if h[c]: last = h[c]
                            elif c == 1: last = ""
                            parts.append(h[c] if h[c] else "")
                        # horizontal fill for sparse top header rows
                        lab = []
                        for h in hdr:
                            k = c
                            while k >= 1 and not h[k]:
                                k -= 1
                            if k >= 1 and sum(1 for z in h[1:] if z) < sum(1 for z in h[1:] if z) + 1:
                                lab.append(h[k] if (h[c] or sum(1 for z in h[1:] if z) == 1 or True) else "")
                        cols[c] = " / ".join(dict.fromkeys(l for l in lab if l))
                in_hdr = False
                row_sector = ""
                if table and SECTOR_TABLES.match(table):
                    if c0 in PROVS or c0 == "Romagna":
                        row_sector = sector
                    elif c0.upper().startswith("TOTALE"):
                        sector = ""
                    else:  # строка макросектора: значения по ER, под ней идут провинции
                        sector = row_sector = c0
                for c, x in nums:
                    if c == 0:
                        continue
                    rows.append(dict(file=os.path.basename(path), file_period=f"{fy}-Q{fq}", period=period, table=table,
                                     title=" ".join(title_lines), scope=scope, block=block, row_label=c0,
                                     column=cols.get(c, f"col{c}"), value=x, sheet=sh.name, xl_row=r + 1, xl_col=c + 1, sector=row_sector))
                    parsed += 1
                continue
            if nums and not c0:
                problems.append((path, sh.name, r + 1, "numbers without label", nums))
                continue
            if not c0 and not any(txt):
                continue
            # text rows
            if c0.upper() == "ITALIA":
                scope = "ITALIA"; cols = None; hdr = []; in_hdr = True; block = ""; continue
            if c0.upper().startswith("EMILIA-ROMAGNA"):
                scope = "ER"; cols = None; hdr = []; in_hdr = True; block = ""; continue
            if c0.upper() == "PROVINCE" or c0.startswith("(") or c0.startswith("Fonte"):
                continue
            if "di cui" in c0.lower() or "SETTORI" in c0.upper():
                block = c0; continue
            if in_hdr or (cols is None and any(txt[1:])):
                hdr.append([""] + txt[1:]) if any(txt[1:]) else None
                if not any(txt[1:]) and c0 and not hdr and not in_hdr:
                    title_lines.append(c0)
                continue
            if cols is None and c0:
                title_lines.append(c0); continue
            if cols is not None and not any(txt[1:]) and (c0 in PROVS or c0 == "Romagna"):
                empty.append((os.path.basename(path), sh.name, r + 1, scope, c0))  # label row without values (suppressed/blank in source)
                continue
            if c0.startswith("quale non si dispone"):
                continue  # footnote continuation
            problems.append((path, sh.name, r + 1, "text row not classified", c0))
        n_st = sum(1 for z in stray if z["file"] == os.path.basename(path) and z["sheet"] == sh.name)
        if parsed + n_st != numeric_total:
            # numbers outside data rows are header values (year in "4° trimestre 2025" is text); report diff
            problems.append((path, sh.name, 0, "numeric cells vs parsed", numeric_total, parsed, n_st))

os.makedirs("data/interim", exist_ok=True)
with open(OUT, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
print("rows", len(rows), "files", len({r['file'] for r in rows}), "problems", len(problems))
for p in problems[:40]: print("PROBLEM", p)
bad = [r for r in rows if r["period"] != r["file_period"]]
print("label rows without values (kept in interim/ucer_prov_empty.csv):", len(empty))
with open("data/interim/ucer_prov_empty.csv","w",newline="",encoding="utf-8") as f:
    w=csv.writer(f); w.writerow(["file","sheet","xl_row","scope","row_label"]); w.writerows(empty)
with open("data/interim/ucer_prov_stray.csv","w",newline="",encoding="utf-8") as f:
    w=csv.DictWriter(f,fieldnames=["file","sheet","table","xl_row","xl_col","label","value"]); w.writeheader(); w.writerows(stray)
print("stray numeric cells below 'Fonte' (kept in interim/ucer_prov_stray.csv):", len(stray))
print("period != file period:", len(bad))

# ---- processed: add geo_istat (NUTS 2016) for province rows and ER total; aggregates (Romagna, Ferrara + Ravenna, sectors) stay NULL
import pandas as pd
GEO = {"Piacenza": "ITD51", "Parma": "ITD52", "Reggio nell'Emilia": "ITD53", "Modena": "ITD54", "Bologna": "ITD55",
       "Ferrara": "ITD56", "Ravenna": "ITD57", "Forlì": "ITD58", "Rimini": "ITD59"}
df = pd.read_csv(OUT, keep_default_na=False)
df["geo_istat"] = df.row_label.map(GEO)
tot = df.row_label.str.upper().str.startswith("TOTALE") & df.scope.eq("ER")
df.loc[tot, "geo_istat"] = "ITD5"
df.loc[df.sector.ne("") & df.row_label.eq(df.sector) & df.scope.eq("ER"), "geo_istat"] = "ITD5"  # макросектор: итог ER
# пометка выброса (не удаляется): таблица 9 = недели производства; Форли 2023-Q2 = 35,2 (ремесленные 59,7)
# при обычных 11-22; в PDF-сводке итог ЭР 12,5 против 14,4 в Excel. Романья включает Форли, её значения затронуты.
df["quality_flag"] = ""
t9 = df.table.eq("9") & df.period.eq("2023-Q2") & df.column.str.startswith("Totale")
df.loc[t9 & df.row_label.eq("Forlì"), "quality_flag"] = "outlier"
df.loc[t9 & df.row_label.isin(["Romagna"]), "quality_flag"] = "affected_by_outlier"
df.loc[t9 & df.row_label.str.upper().str.startswith("TOTALE") & df.scope.eq("ER"), "quality_flag"] = "affected_by_outlier"
print("quality_flag:", df.quality_flag.value_counts().to_dict())
df["segment"] = df.block.where(df.block.ne(""), "totale")
os.makedirs("data/processed", exist_ok=True)
try:
    df.to_parquet("data/processed/ucer_prov_survey.parquet", index=False)
except ImportError:  # pyarrow missing: CSV fallback
    df.to_csv("data/processed/ucer_prov_survey.csv", index=False)
print("processed rows", len(df), "with geo_istat", df.geo_istat.notna().sum())

KEY = ["file_period", "table", "sheet", "scope", "block", "sector", "row_label", "column"]
dups = int(df.duplicated(KEY).sum())
print("дублей ключа", KEY, ":", dups)
sys.exit(1 if problems or bad or dups else 0)
