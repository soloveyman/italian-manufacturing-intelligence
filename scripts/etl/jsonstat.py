"""Чтение JSON-stat (Eurostat) в плоскую таблицу без потерь."""
import itertools
import json
from pathlib import Path

import pandas as pd


def read_jsonstat(path: Path) -> tuple[pd.DataFrame, dict]:
    """Возвращает (таблица наблюдений, метаданные).

    В таблице остаются все ячейки, где есть значение или флаг статуса.
    Ячейки без значения и без флага (в источнике это просто пустота) считаются в метаданных.
    """
    d = json.loads(Path(path).read_text())
    dims = d["id"]
    sizes = d["size"]
    codes = {k: list(d["dimension"][k]["category"]["index"]) for k in dims}
    labels = {k: d["dimension"][k]["category"].get("label", {}) for k in dims}
    values = d["value"]
    status = d.get("status", {}) or {}
    if isinstance(values, list):
        values = {str(i): v for i, v in enumerate(values) if v is not None}
    keys = set(map(int, values)) | set(map(int, status))
    rows = []
    for pos in sorted(keys):
        idx, rem = [], pos
        for s in reversed(sizes):
            idx.append(rem % s)
            rem //= s
        idx.reverse()
        rec = {k: codes[k][i] for k, i in zip(dims, idx)}
        rec["value"] = values.get(str(pos))
        rec["status"] = status.get(str(pos))
        rows.append(rec)
    df = pd.DataFrame(rows)
    total_cells = 1
    for s in sizes:
        total_cells *= s
    meta = {
        "dims": dims,
        "sizes": sizes,
        "total_cells": total_cells,
        "n_rows": len(df),
        "n_values": int(df["value"].notna().sum()),
        "n_status_only": int(df["value"].isna().sum()),
        "empty_cells": total_cells - len(df),
        "value_sum": float(df["value"].sum()),
        "updated": d.get("updated"),
        "label": d.get("label"),
        "labels": labels,
        "status_labels": d.get("extension", {}).get("status", {}).get("label", {}),
    }
    return df, meta
