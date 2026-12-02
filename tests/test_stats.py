"""Testes das funções de estatística da Parte 2 (rápidos: não sobem o serviço)."""

import numpy as np
import pandas as pd
import pytest

from analysis.stats import SETS, join_with_log, percentile_table


def fake_data(n: int = 10) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Coleta falsa (valores 1..n em cada conjunto) e o log correspondente."""
    ids = [f"id{i:04d}" for i in range(len(SETS) * n)]
    collection = pd.DataFrame({
        "conjunto": np.repeat(SETS, n), "request_id": ids,
        "client_ms": np.tile(np.arange(1, n + 1, dtype=float), len(SETS)), "top1_label": "x",
    })
    log = pd.DataFrame({"request_id": ids, "scenario": "s", "status": "ok",
                        "mean_L": 1.0, "top1_label": "x", "latency_ms": 1.0})
    return collection, log


def test_percentis_de_1_a_100():
    collection, _ = fake_data(100)
    table = percentile_table(collection, "client_ms")
    assert table.loc["total", "n"] == 300
    # interpolação linear (padrão do numpy) sobre 1..100
    assert table.loc["referência", "mediana"] == pytest.approx(50.5)
    assert table.loc["referência", "p95"] == pytest.approx(95.05)
    assert table.loc["referência", "p99"] == pytest.approx(99.01)


def test_juncao_ignora_linhas_do_log_fora_da_coleta():
    collection, log = fake_data()
    warmup = log.head(2).assign(request_id=["aquec1", "aquec2"])  # ex.: pedidos de aquecimento
    merged = join_with_log(collection, pd.concat([log, warmup]))
    assert len(merged) == len(collection)
    assert merged["latency_ms"].notna().all()


def test_juncao_para_se_faltar_pedido_no_log():
    collection, log = fake_data()
    with pytest.raises(ValueError, match="não estão no log"):
        join_with_log(collection, log.iloc[1:])
