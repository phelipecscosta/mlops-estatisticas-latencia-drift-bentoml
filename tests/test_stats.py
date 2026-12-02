"""Testes das funções de estatística da Parte 2 (rápidos: não sobem o serviço)."""

import numpy as np
import pandas as pd
import pytest

from analysis.stats import (
    SETS, bootstrap_ci, drift_table, holm_adjust, join_with_log, ks_compare, percentile_table, psi_band, psi_categorical,
    psi_permutation_p,
)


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



# ------------------------------- KS e PSI -------------------------------
def test_ks_amostras_iguais_e_deslocadas():
    x = np.arange(300, dtype=float)
    same = ks_compare(x, x)
    assert same["D"] == 0 and not same["alarme"]
    shifted = ks_compare(x, x + 150)  # metade da amostra deslocada para fora
    assert shifted["D"] == pytest.approx(0.5) and shifted["alarme"]
    assert same["D_crit"] == pytest.approx(0.111, abs=0.001)  # 300 x 300, alfa = 5%


def test_psi_iguais_e_categoria_nova():
    ref = pd.Series(["a"] * 50 + ["b"] * 50)
    psi_same, _ = psi_categorical(ref, ref.copy())
    assert psi_same == pytest.approx(0.0)
    cur = pd.Series(["a"] * 50 + ["z"] * 50)  # "z" não existe na referência: vai para "outras"
    psi_new, table = psi_categorical(ref, cur)
    assert table.loc["outras", "atual"] == pytest.approx(0.5)
    assert psi_new > 0.25 and psi_band(psi_new) == "mudança"


def test_faixas_do_psi():
    assert [psi_band(v) for v in (0.05, 0.10, 0.25, 0.30)] == ["estável", "investigar", "investigar", "mudança"]



def test_psi_permutacao():
    ref = pd.Series(["a"] * 50 + ["b"] * 50)
    assert psi_permutation_p(ref, ref.copy(), n_perm=200) == pytest.approx(1.0)  # sem diferença: p = 1
    cur = pd.Series(["a"] * 90 + ["b"] * 10)  # composição bem diferente
    assert psi_permutation_p(ref, cur, n_perm=200) < 0.01


# ------------------------------- Holm e bootstrap -------------------------------
def test_holm():
    assert holm_adjust([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert holm_adjust([0.5, 0.9]) == pytest.approx([1.0, 1.0])  # nunca passa de 1


def test_bootstrap_ci_do_p95():
    values = np.arange(1, 101, dtype=float)
    low, high = bootstrap_ci(values, 95)
    assert low < np.percentile(values, 95) < high
    assert bootstrap_ci(values, 95) == (low, high)  # semente fixa: reproduzível


def test_drift_table_sem_diferenca_nao_acusa():
    rng = np.random.default_rng(1)
    base = pd.DataFrame({"mean_L": rng.normal(100, 20, 100), "top1_score": rng.uniform(0, 1, 100),
                         "top1_label": rng.choice(list("abcde"), 100)})
    df = pd.concat([base.assign(conjunto=s) for s in SETS], ignore_index=True)  # 3 conjuntos idênticos
    result, _ = drift_table(df, n_perm=50)
    assert len(result) == 6
    assert (result["veredito"] == "sem evidência de mudança").all()
    assert (result["p_holm"] >= result["p"]).all()  # o ajuste nunca diminui o p-valor
