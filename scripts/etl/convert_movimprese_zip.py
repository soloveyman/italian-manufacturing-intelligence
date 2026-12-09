"""Конвертация архивных файлов Movimprese (artiXX20YY.txt в zip с сайта) в формат выгрузки с сайта (CSV через `;`).

Использование: python convert_movimprese_zip.py <zip> <год> <квартал> <выход.csv> [<эталонный CSV того же типа для подписей>]
Проверено: на 2025-Q4 и 2026-Q3 результат совпадает с выгрузкой с сайта до единицы (0 расхождений по ключам и значениям).
Итоговые строки (регионы, разделы, TOT) пропускаются, нулевые строки не пишутся (как на сайте).
"""
import csv
import io
import re
import sys
import zipfile

REG = {"ABR": "ABRUZZO", "BAS": "BASILICATA", "CAL": "CALABRIA", "CAM": "CAMPANIA", "EMI": "EMILIA ROMAGNA", "FVG": "FRIULI-VENEZIA GIULIA", "LAZ": "LAZIO", "LIG": "LIGURIA", "LOM": "LOMBARDIA", "MAR": "MARCHE", "MOL": "MOLISE", "PIE": "PIEMONTE", "PUG": "PUGLIA", "SAR": "SARDEGNA", "SIC": "SICILIA", "TAA": "TRENTINO - ALTO ADIGE", "TOS": "TOSCANA", "UMB": "UMBRIA", "VAO": "VALLE D'AOSTA", "VEN": "VENETO"}
PRV = dict(
    p.split("=")
    for p in (
        "AG=AGRIGENTO|AL=ALESSANDRIA|AN=ANCONA|AO=AOSTA|AP=ASCOLI PICENO|AQ=L'AQUILA|AR=AREZZO|AT=ASTI|AV=AVELLINO|BA=BARI|BG=BERGAMO|BI=BIELLA|BL=BELLUNO|BN=BENEVENTO|BO=BOLOGNA|BR=BRINDISI|BS=BRESCIA|BZ=BOLZANO|CA=CAGLIARI|CB=CAMPOBASSO|CE=CASERTA|CH=CHIETI|CL=CALTANISSETTA|CN=CUNEO|CO=COMO|CR=CREMONA|CS=COSENZA|CT=CATANIA|CZ=CATANZARO|EN=ENNA|FE=FERRARA|FG=FOGGIA|FI=FIRENZE|FM=FERMO|FO=FORLI' - CESENA|FR=FROSINONE|GE=GENOVA|GO=GORIZIA|GR=GROSSETO|IM=IMPERIA|IS=ISERNIA|KR=CROTONE|LC=LECCO|LE=LECCE|LI=LIVORNO|LO=LODI|LT=LATINA|LU=LUCCA|MB=MONZA E BRIANZA|MC=MACERATA|ME=MESSINA|MI=MILANO|MN=MANTOVA|MO=MODENA|MS=MASSA CARRARA|MT=MATERA|NA=NAPOLI|NO=NOVARA|NU=NUORO|OR=ORISTANO|PA=PALERMO|PC=PIACENZA|PD=PADOVA|PE=PESCARA|PG=PERUGIA|PI=PISA|PN=PORDENONE|PO=PRATO|PR=PARMA|PS=PESARO E URBINO|PT=PISTOIA|PV=PAVIA|PZ=POTENZA|RA=RAVENNA|RC=REGGIO DI CALABRIA|RE=REGGIO EMILIA|RG=RAGUSA|RI=RIETI|RM=ROMA|RN=RIMINI|RO=ROVIGO|SA=SALERNO|SI=SIENA|SO=SONDRIO|SP=LA SPEZIA|SR=SIRACUSA|SS=SASSARI|SV=SAVONA|TA=TARANTO|TE=TERAMO|TN=TRENTO|TO=TORINO|TP=TRAPANI|TR=TERNI|TS=TRIESTE|TV=TREVISO|UD=UDINE|VA=VARESE|VB=VERBANIA|VC=VERCELLI|VE=VENEZIA|VI=VICENZA|VR=VERONA|VT=VITERBO|VV=VIBO VALENTIA"
    ).split("|")
)
FORM = {"SC": "SOCIETA' DI CAPITALE", "SP": "SOCIETA' DI PERSONE", "DI": "IMPRESE INDIVIDUALI", "AF": "ALTRE FORME"}
HEAD = ["Anno", "Trimestre", "Settore", "Divisione", "Regione", "Provincia", "Forma giuridica", "Tipo ricerca", "Registrate", "Attive", "Iscrizioni", "Cessazioni non d ufficio", "Saldo"]


def convert(zip_path, year, q, ref=None):
    lab_s, lab_d = {}, {}
    if ref:  # подписи секций и дивизионов в точности как на сайте (там описания обрезаны до 60 знаков)
        for r in csv.DictReader(open(ref, encoding="utf-8-sig"), delimiter=";"):
            lab_s.setdefault(r["Settore"].split(" ", 1)[0], r["Settore"])
            lab_d.setdefault(" ".join(r["Divisione"].split(" ", 2)[:2]) if r["Divisione"][0] != "X" else "X", r["Divisione"])
    z = zipfile.ZipFile(zip_path)
    name = [n for n in z.namelist() if re.match(r"arti.*\.txt$", n, re.I)][0]
    rd = csv.reader(io.TextIOWrapper(z.open(name), encoding="latin1"), delimiter="\t", quotechar='"')
    hdr = [h.strip() for h in next(rd)]
    ix = {h: i for i, h in enumerate(hdr)}
    rows = [r for r in rd if len(r) >= len(hdr)]
    sect = {r[ix["CODAT"]].strip(): r[ix["DESC"]].strip() for r in rows if len(r[ix["CODAT"]].strip()) == 1}
    out = []
    for r in rows:
        cod = r[ix["CODAT"]].strip()
        prov = r[ix["PROV"]].strip()
        if cod.startswith("TOT") or len(cod) == 1 or prov == "0":  # итоговые строки: разделы, регионы
            continue
        if cod == "NC":
            sector = div = "X Imprese non classificate"
        else:
            sec = cod[0]
            sector = lab_s.get(sec) or f"{sec} {sect[sec]}"
            div = lab_d.get(cod) or f"{cod} {r[ix['DESC']].strip()}"
        for f, fname in FORM.items():
            reg, att, isc, ces = (int(r[ix[k + f]].strip() or 0) for k in ("REG", "ATT", "ISC", "CES"))
            cesn = int(r[ix["CES" + f + "NOUFF"]].strip() or 0)
            if reg == att == isc == ces == cesn == 0:
                continue
            out.append([str(year), str(q), sector, div, REG[r[ix["REG"]].strip()], PRV[prov], fname, "Artigiane", str(reg), str(att), str(isc), str(cesn), str(isc - cesn)])
    return out


if __name__ == "__main__":
    zp, year, q, dest = sys.argv[1:5]
    out_rows = convert(zp, year, q, sys.argv[5] if len(sys.argv) > 5 else None)
    with open(dest, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, delimiter=";", quoting=csv.QUOTE_ALL)
        w.writerow(HEAD)
        w.writerows(out_rows)
    print(len(out_rows), "строк ->", dest)
