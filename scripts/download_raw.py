"""Загрузка сырых данных: шаг 1 Eurostat (Италия и ЭР ITH5), шаг 2 ISTAT индексы, с 2022 года.

    uv run python scripts/download_raw.py

Файлы не перезаписываются (дата выгрузки в имени). Каждая попытка пишется в
data/raw/download_log.jsonl, по журналу пересобирается data/raw/MANIFEST.md.
ISTAT SDMX: лимит 5 запросов в минуту, пауза между запросами 15 с.
Следующие источники добавляются отдельными шагами.
"""

import datetime as dt
import hashlib
import csv
import json
import time
from pathlib import Path

import requests

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"
LOG = RAW / "download_log.jsonl"
API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data"
ER = ["ITH5"] + [f"ITH5{i}" for i in range(1, 10)]  # регион и 9 провинций, NUTS 2021

# (набор, описание, фильтры, начало периода)
EUROSTAT = [
    ("sts_inpr_m", "индекс производства, 2021=100, все NACE и поправки", {"geo": ["IT"], "unit": ["I21"]}, "2022-01"),
    ("sts_intv_m", "индекс оборота, 2021=100, все NACE и поправки", {"geo": ["IT"], "unit": ["I21"]}, "2022-01"),
    ("sts_inlb_q", "занятость, часы, зарплата в промышленности, 2021=100", {"geo": ["IT"], "unit": ["I21"]}, "2022-Q1"),
    ("sbs_r_nuts2021", "региональная SBS по NACE (C10…C33)", {"geo": ["IT", "ITH5"]}, "2022"),
    ("lfst_r_lfe2en2", "занятые (LFS) по разделам NACE, только B-E вместе", {"geo": ["IT", "ITH5"]}, "2022"),
    ("nama_10r_3gva", "ВДС по NUTS 3, A*10 (C отдельно)", {"geo": ["IT"] + ER}, "2022"),
    ("nama_10r_3empers", "занятые по NUTS 3, A*10 (C отдельно)", {"geo": ["IT"] + ER}, "2022"),
    # цены (дефляторы), с 2020 года
    ("sts_inpp_m", "цены производителей в промышленности (всего рынки), 2021=100, все NACE", {"geo": ["IT"], "unit": ["I21"]}, "2020-01"),
    ("prc_hicp_midx", "HICP Италия, общий индекс, 2015=100 (до 2025-12, ECOICOP 1)", {"geo": ["IT"], "unit": ["I15"], "coicop": ["CP00"]}, "2020-01"),
    ("prc_hicp_minr", "HICP Италия, общий индекс, 2015=100 (с 2026-01, ECOICOP 2)", {"geo": ["IT"], "unit": ["I15"], "coicop18": ["TOTAL"]}, "2026-01"),
]

ISTAT = "https://esploradati.istat.it/SDMXWS/rest/data"
ISTAT_FLOWS = [
    ("167_744_DF_DCSP_NIC1B2015_1", "NIC (потребит. цены), Италия и Эмилия-Романья, общий индекс и годовое изменение, база 2015, до 2025-12", "M.IT+ITD5.39.4+7.00", "none", "2020"),
    ("167_745_DF_DCSP_NIC1B2025_1", "NIC (потребит. цены), Италия и Эмилия-Романья, общий индекс и годовое изменение, база 2025, с 2026-01", "M.IT+ITD5.85.4+7.00", "none", "2026"),
    ("115_333_DF_DCSC_INDXPRODIND_1_6", "индекс промышленного производства, база 2021 (Италия, ATECO, все поправки)"),
    ("114_191_DF_DCSC_ORDFATT_9", "индекс оборота промышленности, стоимость, база 2021 (внутр./внешний рынок)"),
    ("114_191_DF_DCSC_ORDFATT_10", "индекс оборота промышленности, объём, база 2021"),
    # шаг 3: региональные счета и занятость (регионы, провинции)
    ("93_1227_DF_DCCN_TNA1_1", "терр. счета: добавленная стоимость по отраслям (регионы, провинции)"),
    ("93_1227_DF_DCCN_TNA1_2", "терр. счета: оплата труда по отраслям"),
    ("93_1227_DF_DCCN_TNA1_5", "терр. счета: валовые инвестиции по отраслям"),
    ("93_379_DF_DCCN_OCCTSEC2010_1", "занятость по отраслям, регионы"),
    ("93_379_DF_DCCN_OCCTSEC2010_2", "занятость по отраслям, провинции"),
    # шаг 4: прочее
    ("161_268_DF_DCSP_SBSREG_1", "показатели предприятий (SBS), регионы"),
    (
        "DF_DCSE_CPA_ATECO2007_COE_A_Q_CONJ_REG",
        "экспорт и импорт регионов к миру по разделам CPA, квартал и год",
        "..EV+IV.N..WORLD",
    ),
    # реестр ASIA: только Эмилия-Романья и 9 провинций (полный файл ~300 МБ), коды ISTAT ITD5x
    (
        "183_285_DF_DICA_ASIAULP_6",
        "локальные единицы и занятые, ATECO 3 знака × классы размера, провинции ЭР",
        ".ITD5+ITD51+ITD52+ITD53+ITD54+ITD55+ITD56+ITD57+ITD58+ITD59...",
        "ER",
    ),
    (
        "183_277_DF_DICA_ASIAUE1P_4",
        "предприятия и занятые, форма собств. × ATECO 3 знака, провинции ЭР",
        ".ITD5+ITD51+ITD52+ITD53+ITD54+ITD55+ITD56+ITD57+ITD58+ITD59......",
        "ER",
    ),
]

UCER = (
    "https://www.ucer.camcom.it/studi-e-statistica/analisi/congiuntura-industriale/"
    "pdf/{y}-{q}-congiuntura-industria.pdf/@@download/file_principale"
)
BDI_ROOT = "https://www.bancaditalia.it/pubblicazioni/economie-regionali"
BDI = f"{BDI_ROOT}/2026"
PDFS = [  # (папка, имя, URL, описание)
    *[
        ("unioncamere_er", f"congiuntura_industria_{y}-Q{q}", UCER.format(y=y, q=q), f"Unioncamere ER, конъюнктура {y} Q{q}")
        for y in range(2022, 2027)
        for q in range(1, 5)
    ],
    *[
        ("bancaditalia", f"economia_ER_{y}-{n:04d}", f"{BDI_ROOT}/{y}/{y}-{n:04d}/{f}", f"Banca d'Italia, L'economia dell'Emilia-Romagna, {y} N. {n}")
        for y, n, f in [
            (2022, 8, "2208-emiliaromagna.pdf"), (2022, 30, "2230-emilia-romagna.pdf"),
            (2023, 8, "2308-emiliaromagna.pdf"), (2023, 30, "2330-emiliaromagna.pdf"),
            (2024, 8, "2408-emiliaromagna.pdf"), (2024, 30, "2430-emiliaromagna.pdf"),
            (2025, 8, "2508-Emilia-Romagna.pdf"), (2025, 29, "2529-emiliaromagna.pdf"),
        ]
    ],
    ("bancaditalia", "economia_ER_2026-0008_rapporto_annuale", f"{BDI}/2026-0008/2608-emilia-romagna.pdf",
     "Banca d'Italia, L'economia dell'Emilia-Romagna, годовой доклад 2026"),
    ("bancaditalia", "economia_ER_2026-0029_aggiornamento_novembre", f"{BDI}/2026-0029/2629-emiliaromagna.pdf",
     "Banca d'Italia, L'economia dell'Emilia-Romagna, обновление ноября 2026"),
]

# Файлы, скачанные вручную до скрипта.
LEGACY = {
    "eurostat/sts_inpr_m_IT_C_CA_I21_202101_202609.json": (
        "Eurostat sts_inpr_m: IT, C, CA, 2021=100 (вручную)",
        f"{API}/sts_inpr_m?geo=IT&nace_r2=C&s_adj=CA&unit=I21 (URL восстановлен по содержимому)",
    ),
    "eurostat/sts_intv_m_IT_C_CA_I21_202101_202609.json": (
        "Eurostat sts_intv_m: IT, C, CA, 2021=100 (вручную)",
        f"{API}/sts_intv_m?geo=IT&nace_r2=C&s_adj=CA&unit=I21 (URL восстановлен по содержимому)",
    ),
    "istat/Fatturato_202609.xlsx": (
        "ISTAT, таблицы к релизу Fatturato, сентябрь 2026 (вручную; B-C вместе, 2023…2026-09)",
        "не записан; страница релиза https://www.istat.it/?p=140248",
    ),
}

DEFERRED = [
    (
        "ISTAT внешняя торговля: экспорт по провинциям (платформа ex-Coeweb)",
        "не скачано: API платформы 08.12.2026 отвечает HTTP 500 на любой запрос данных; в публичном SDMX провинций нет",
    ),
    ("Movimprese (InfoCamere)", "не скачано: нужно принять условия использования InfoCamere, решение владельца проекта"),
    (
        "Unioncamere ER: провинциальная база, Addetti e localizzazioni; ISTAT Frame territoriale; INPS CIG",
        "не скачано: машиночитаемая выгрузка не найдена",
    ),
    ("Banca d'Italia BDS, статистика региона ЭР", "не скачано: вторичные источники для темы"),
]


def download() -> None:
    stamp = dt.date.today().strftime("%Y%m%d")
    for code, title, filters, since in EUROSTAT:
        geo = "-".join(filters["geo"]) if len(filters["geo"]) < 3 else f"{filters['geo'][0]}-ITH5-prov"
        path = RAW / "eurostat" / f"{code}__{geo}__from{since.replace('-', '')}__dl{stamp}.json"
        if path.exists():
            print(f"= {path.name}")
            continue
        params = [(k, v) for k, vs in filters.items() for v in vs]
        params += [("sinceTimePeriod", since), ("lang", "EN")]
        r = requests.get(f"{API}/{code}", params=params, timeout=300)
        entry = {
            "time": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "title": f"Eurostat {code}: {title}",
            "url": r.url,
            "http_status": r.status_code,
        }
        is_json = r.headers.get("content-type", "").startswith("application/json")
        data = r.json() if is_json else {}
        if r.status_code != 200 or not data.get("value"):
            entry.update(status="error", error=r.text[:300])
            print(f"! {code}: HTTP {r.status_code} {r.text[:150]}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(r.content)
            entry.update(status="ok", file=str(path.relative_to(RAW)), eurostat_updated=data.get("updated"))
            print(f"ok {path.name} ({len(r.content):,} байт)")
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def download_istat() -> None:
    stamp = dt.date.today().strftime("%Y%m%d")
    for flow, title, *key in ISTAT_FLOWS:
        scope = key[1] if len(key) > 1 else "all"
        since = key[2] if len(key) > 2 else "2022"
        path = RAW / "istat" / f"{flow}__{scope}__from{since}__dl{stamp}.csv"
        if path.exists():
            print(f"= {path.name}")
            continue
        time.sleep(15)
        r = requests.get(
            f"{ISTAT}/IT1,{flow},1.0/{key[0] if key else 'all'}",
            params={"startPeriod": since},
            headers={"Accept": "application/vnd.sdmx.data+csv;version=1.0.0"},
            timeout=600,
        )
        entry = {
            "time": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "title": f"ISTAT {flow}: {title}",
            "url": r.url,
            "http_status": r.status_code,
        }
        if r.status_code != 200 or not r.text.startswith("DATAFLOW,") or r.text.count("\n") < 2:
            entry.update(status="error", error=r.text[:300])
            print(f"! {flow}: HTTP {r.status_code} {r.text[:150]}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(r.content)
            entry.update(status="ok", file=str(path.relative_to(RAW)))
            print(f"ok {path.name} ({len(r.content):,} байт)")
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


SPLICE_URL = "https://esploradati.istat.it/databrowser/DWL/Prezzi/DCSP_NIC1B2025/DCSP_Splicing_coefficient_NUTS2_b15_b25.xlsx"


def download_splice() -> None:
    """Официальные коэффициенты ISTAT для склейки NIC базы 2015 с базой 2025 (по регионам)."""
    stamp = dt.date.today().strftime("%Y%m%d")
    path = RAW / "istat" / f"NIC_splicing_coefficient_b15_b25__dl{stamp}.xlsx"
    if path.exists():
        print(f"= {path.name}")
        return
    r = requests.get(SPLICE_URL, timeout=120)
    entry = {"time": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
             "title": "ISTAT NIC: коэффициенты склейки базы 2015 с базой 2025 (регионы)", "url": SPLICE_URL, "http_status": r.status_code}
    if r.status_code == 200 and r.content[:2] == b"PK":
        path.write_bytes(r.content)
        entry.update(status="ok", file=str(path.relative_to(RAW)))
        print(f"ok {path.name}")
    else:
        entry.update(status="error", error=f"HTTP {r.status_code}")
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def download_pdfs() -> None:
    stamp = dt.date.today().strftime("%Y%m%d")
    for folder, name, url, title in PDFS:
        path = RAW / folder / f"{name}__dl{stamp}.pdf"
        if path.exists():
            print(f"= {path.name}")
            continue
        r = requests.get(url, timeout=300)
        entry = {
            "time": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "title": title,
            "url": url,
            "http_status": r.status_code,
        }
        if r.status_code == 200 and r.content[:5] == b"%PDF-":
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(r.content)
            entry.update(status="ok", file=str(path.relative_to(RAW)))
            print(f"ok {path.name} ({len(r.content):,} байт)")
        else:
            entry.update(status="error", error=f"HTTP {r.status_code}, выпуск не опубликован или адрес изменился")
            print(f"! {title}: HTTP {r.status_code}")
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def period(path: Path) -> str:
    if path.suffix == ".csv":
        with path.open(encoding="utf-8") as f:
            try:
                t = sorted({row["TIME_PERIOD"] for row in csv.DictReader(f)})
            except KeyError:  # CSV не SDMX (например, разбор таблицы сайта)
                return ""
        return f"{t[0]} … {t[-1]}" if t else ""
    if path.suffix != ".json":
        return ""
    try:
        t = sorted(json.loads(path.read_bytes())["dimension"]["time"]["category"]["index"])
    except (KeyError, ValueError):  # JSON не в формате JSON-stat (например, выгрузка Coeweb)
        return ""
    return f"{t[0]} … {t[-1]}"


def manifest() -> None:
    log = [json.loads(x) for x in LOG.read_text(encoding="utf-8").splitlines()] if LOG.exists() else []
    ok = {e["file"]: e for e in log if e["status"] == "ok"}
    lines = [
        "# data/raw — манифест",
        "",
        f"Собран {dt.date.today()} скриптом `scripts/download_raw.py`. Журнал попыток: `download_log.jsonl`.",
        "",
        "| Файл | Набор | URL | Выгрузка | Период в файле | Размер, байт | SHA-256 |",
        "|---|---|---|---|---|---:|---|",
    ]
    for p in sorted(RAW.rglob("*")):
        rel = str(p.relative_to(RAW))
        if not p.is_file() or p.name.startswith(".") or p in (LOG, RAW / "MANIFEST.md"):
            continue
        if rel in ok:
            e = ok[rel]
            title, url, when = e["title"], e["url"], e["time"][:16].replace("T", " ")
        else:
            title, url = LEGACY.get(rel, ("", "неизвестен"))
            when = "2026-12-08, вручную"
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        size = p.stat().st_size
        lines.append(f"| `{rel}` | {title} | {url} | {when} | {period(p)} | {size:,} | `{digest}` |")
    done = {e["title"] for e in log if e["status"] == "ok"}
    errors = list({e["title"]: e for e in log if e["status"] == "error" and e["title"] not in done}.values())
    if errors:
        lines += ["", "## Ошибки загрузки", ""] + [f"- {e['title']}: {e['error'][:200]}" for e in errors]
    lines += ["", "## Отложено", ""] + [f"- {a}: {b}." for a, b in DEFERRED] + [""]
    (RAW / "MANIFEST.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    download()
    download_istat()
    download_splice()
    download_pdfs()
    manifest()
