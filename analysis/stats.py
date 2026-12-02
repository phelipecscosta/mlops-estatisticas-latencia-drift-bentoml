"""Estatísticas de monitoramento da Parte 2: leitura dos dados, percentis, KS e PSI.

Funções puras (sem gráficos), usadas pelo relatório (scripts/report_stats.py), pelos testes
e pelo dashboard do extra.
"""

from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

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



# ------------------------------- Drift: KS e PSI -------------------------------
ALPHA = 0.05                      # nível de significância dos alarmes (KS e PSI): alarme se p < ALPHA
PSI_STABLE, PSI_SHIFT = 0.10, 0.25  # faixas clássicas do PSI (as mesmas da Parte 1)
PSI_EPS = 1e-4                    # piso da proporção: evita log(0) quando uma categoria some
PSI_TOP = 10                      # categorias: as 10 mais frequentes na referência + "outras"


def ks_compare(ref, cur, alpha: float = ALPHA) -> dict:
    """KS de duas amostras: D = maior distância vertical entre as distribuições acumuladas."""
    ref, cur = np.asarray(ref, dtype=float), np.asarray(cur, dtype=float)
    result = stats.ks_2samp(ref, cur)
    n, m = len(ref), len(cur)
    # D crítico (aproximação assintótica): acima dele, p < alpha
    d_crit = np.sqrt(-np.log(alpha / 2) / 2) * np.sqrt((n + m) / (n * m))
    return {"D": float(result.statistic), "p": float(result.pvalue), "D_crit": float(d_crit),
            "alarme": bool(result.pvalue < alpha)}


def psi_categorical(ref: pd.Series, cur: pd.Series, top: int = PSI_TOP, eps: float = PSI_EPS) -> tuple[float, pd.DataFrame]:
    """PSI de uma variável categórica: Σ (q − p) · ln(q / p) sobre as categorias.

    Categorias = as `top` mais frequentes da REFERÊNCIA; o resto vira "outras" (classes raras ou novas).
    Devolve o PSI e a tabela por categoria (proporções p e q e a parcela de cada uma no PSI).
    """
    keep = list(ref.value_counts().index[:top])
    ref = ref.where(ref.isin(keep), "outras")
    cur = cur.where(cur.isin(keep), "outras")
    cats = keep + ["outras"]
    p = ref.value_counts(normalize=True).reindex(cats, fill_value=0.0)
    q = cur.value_counts(normalize=True).reindex(cats, fill_value=0.0)
    pc, qc = p.clip(lower=eps), q.clip(lower=eps)
    table = pd.DataFrame({"referência": p, "atual": q, "parcela_psi": (qc - pc) * np.log(qc / pc)})
    return float(table["parcela_psi"].sum()), table


def psi_band(psi: float) -> str:
    """Faixa de leitura do PSI."""
    if psi < PSI_STABLE:
        return "estável"
    return "investigar" if psi <= PSI_SHIFT else "mudança"



PSI_PERMUTATIONS = 1000  # sorteios do teste de permutação do PSI


def psi_permutation_p(ref: pd.Series, cur: pd.Series, n_perm: int = PSI_PERMUTATIONS, seed: int = 0) -> float:
    """p-valor do PSI por permutação: chance de o acaso, sem drift, dar um PSI >= o observado.

    Mistura os rótulos dos dois conjuntos, sorteia de novo quem é "referência" e quem é "atual"
    `n_perm` vezes e conta quantos sorteios dão PSI >= o observado. Semente fixa: resultado reproduzível.
    """
    observed, _ = psi_categorical(ref, cur)
    pooled = pd.concat([ref, cur], ignore_index=True).to_numpy()
    rng = np.random.default_rng(seed)
    hits = 0
    for _ in range(n_perm):
        perm = rng.permutation(pooled)
        hits += psi_categorical(pd.Series(perm[:len(ref)]), pd.Series(perm[len(ref):]))[0] >= observed
    return (hits + 1) / (n_perm + 1)  # +1: o próprio observado conta como um sorteio (nunca dá p = 0)
