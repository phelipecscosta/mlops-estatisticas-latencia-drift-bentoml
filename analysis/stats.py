"""Estatísticas de monitoramento da Parte 2: leitura dos dados, percentis, KS e PSI.

Funções puras (sem gráficos), usadas pelo relatório (scripts/report_stats.py), pelos testes
e pelo dashboard do extra.
"""

from pathlib import Path

import numpy as np
import pandas as pd

SETS = ["reference", "control", "production"]  # ordem fixa em tabelas e figuras
SET_NAMES_PT = {"reference": "referência", "control": "controle", "production": "produção"}
PERCENTILES = {"mediana": 50, "p90": 90, "p95": 95, "p99": 99}
LOG_COLUMNS = ["request_id", "scenario", "status", "mean_L", "top1_label", "latency_ms"]


def load_collection(results_dir: Path) -> pd.DataFrame:
    """Lê results/<conjunto>.csv (gravados por scripts/collect_sets.py) num só DataFrame."""
    missing = [s for s in SETS if not (results_dir / f"{s}.csv").exists()]
    if missing:
        raise FileNotFoundError(f"Faltam {missing} em {results_dir}. Rode antes: just collect")
    # request_id como texto: um id só com dígitos e "e" poderia virar número
    return pd.concat([pd.read_csv(results_dir / f"{s}.csv", dtype={"request_id": str}) for s in SETS],
                     ignore_index=True)


def load_log(log_path: Path) -> pd.DataFrame:
    """Lê o log JSON Lines do servidor, somando os arquivos rotacionados (inference.jsonl.1, .2 ...)."""
    files = [f for f in sorted(log_path.parent.glob(log_path.name + "*")) if f.stat().st_size > 0]
    if not files:
        raise FileNotFoundError(f"Log vazio ou inexistente: {log_path}. Rode a coleta com o serviço no ar.")
    frames = [pd.read_json(f, lines=True, dtype={"request_id": str}) for f in files]
    return pd.concat(frames, ignore_index=True)[LOG_COLUMNS]


def join_with_log(collection: pd.DataFrame, log: pd.DataFrame) -> pd.DataFrame:
    """Junta cada pedido da coleta à sua linha do log pelo request_id (só os pedidos da coleta).

    Para com erro se algum pedido não estiver no log: a análise nunca roda com dados incompletos.
    """
    log = log.rename(columns={"top1_label": "top1_label_log"})
    merged = collection.merge(log, on="request_id", how="left", validate="one_to_one", indicator=True)
    lost = int((merged["_merge"] != "both").sum())
    if lost:
        raise ValueError(f"{lost} pedido(s) da coleta não estão no log. O log é o da mesma coleta?")
    return merged.drop(columns="_merge")


def percentile_table(df: pd.DataFrame, column: str) -> pd.DataFrame:
    """Estatísticas não paramétricas de `column` por conjunto e no total (n, mín., percentis, máx.)."""
    groups = [(SET_NAMES_PT[s], df.loc[df["conjunto"] == s, column]) for s in SETS]
    groups.append(("total", df[column]))
    rows = {}
    for name, values in groups:
        v = values.to_numpy(dtype=float)
        rows[name] = {"n": len(v), "mín.": v.min(),
                      **{k: np.percentile(v, q) for k, q in PERCENTILES.items()}, "máx.": v.max()}
    return pd.DataFrame(rows).T.astype({"n": int})
