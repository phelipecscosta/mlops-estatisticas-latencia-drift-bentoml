"""Dashboard da Parte 2 (extra): as mesmas estatísticas do relatório, numa página interativa.

Lê results/dados_analise.csv (gerado por `just report`) e usa as MESMAS funções testadas de
analysis/stats.py: nenhum cálculo é repetido aqui. Não precisa do serviço nem do log.

Uso:
    just dashboard        # sem just: uv run --group dashboard streamlit run dashboard.py
"""

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts"))  # reaproveita os gráficos de acumuladas do relatório
from analysis.stats import (  # noqa: E402
    SET_NAMES_PT, SETS, ks_compare, percentile_table, psi_band, psi_categorical, psi_permutation_p,
)
from report_stats import plot_ecdfs  # noqa: E402

DATA = ROOT / "results" / "dados_analise.csv"

st.set_page_config(page_title="AV2 Parte 2 — Monitoramento", layout="wide")
st.title("Monitoramento do POST /classify")
st.caption("ResNet-50 + BentoML · referência, controle e produção (300 pedidos válidos cada) · AV2 Parte 2")


@st.cache_data
def load(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype={"request_id": str})


@st.cache_data
def psi_with_p(ref: pd.Series, cur: pd.Series) -> tuple[float, pd.DataFrame, float]:
    """PSI, tabela por categoria e p-valor por permutação (lento: fica em cache)."""
    psi, table = psi_categorical(ref, cur)
    return psi, table, psi_permutation_p(ref, cur)


if not DATA.exists():
    st.error(f"Arquivo não encontrado: {DATA}. Gere-o com `just report` (depois de `just collect`).")
    st.stop()
df = load(DATA)

# ------------------------------- Controles -------------------------------
with st.sidebar:
    st.header("Parâmetros")
    sla_ms = st.slider("Limite do SLA para o p95 (ms)", 50, 1000, 400, step=10)
    alpha = st.select_slider("Nível de significância (alarme se p < α)", [0.01, 0.05, 0.10], value=0.05)
    measure = st.radio("Tempo exibido", ["cliente (o que o SLA mede)", "servidor (latency_ms do log)"])
    st.caption(f"Dados: {DATA.relative_to(ROOT)} · {len(df)} pedidos")
time_col = "client_ms" if measure.startswith("cliente") else "latency_ms"

tab1, tab2 = st.tabs(["1. Tempo de resposta", "2. Drift (KS e PSI)"])

# ------------------------------- Passo 1 -------------------------------
with tab1:
    table = percentile_table(df, time_col)
    p95 = table.loc["total", "p95"]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Mediana", f"{table.loc['total', 'mediana']:.1f} ms")
    c2.metric("p95", f"{p95:.1f} ms")
    c3.metric("p99", f"{table.loc['total', 'p99']:.1f} ms")
    c4.metric(f"SLA p95 < {sla_ms} ms", "ATENDE" if p95 < sla_ms else "NÃO ATENDE",
              f"{p95 / sla_ms:.0%} do limite", delta_color="off")
    st.dataframe(table.style.format(precision=1), width="stretch")

    data = [df.loc[df["conjunto"] == s, time_col] for s in SETS]
    names = [SET_NAMES_PT[s] for s in SETS]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
    ax1.boxplot(data, tick_labels=names)
    ax1.set_title("Boxplot")
    ax1.set_ylabel(f"tempo no {measure.split(' ')[0]} (ms)")
    ax2.violinplot(data, showmedians=True)
    ax2.set_xticks(range(1, len(SETS) + 1), names)
    ax2.set_title("Gráfico de violino")
    for ax in (ax1, ax2):
        ax.axhline(sla_ms, color="red", linestyle="--", linewidth=1, label=f"SLA {sla_ms} ms")
        ax.grid(axis="y", alpha=0.3)
    ax1.legend(loc="upper right")
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)

# ------------------------------- Passo 3 -------------------------------
with tab2:
    st.markdown(f"Alarme único: **p-valor < {alpha}**. KS para variáveis contínuas; PSI (p-valor por "
                "permutação, 1000 sorteios) para o rótulo. O controle mostra o ruído natural da amostragem.")
    ref = df[df["conjunto"] == "reference"]
    rows, tables = [], {}
    for s in ["control", "production"]:
        cur = df[df["conjunto"] == s]
        for column, role in [("mean_L", "entrada"), ("top1_score", "saída, complementar")]:
            ks = ks_compare(ref[column], cur[column], alpha=alpha)
            rows.append({"comparação": f"referência × {SET_NAMES_PT[s]}", "variável": f"{column} ({role})",
                         "método": "KS", "valor": ks["D"], "tamanho": f"D crítico {ks['D_crit']:.3f}", "p-valor": ks["p"]})
        psi, tables[s], p_psi = psi_with_p(ref["top1_label"], cur["top1_label"])
        rows.append({"comparação": f"referência × {SET_NAMES_PT[s]}", "variável": "top1_label (saída)",
                     "método": "PSI", "valor": psi, "tamanho": f"faixa clássica: {psi_band(psi)}", "p-valor": p_psi})
    result = pd.DataFrame(rows)
    result["veredito"] = np.where(result["p-valor"] < alpha, "MUDOU", "sem mudança")
    st.dataframe(
        result.style.format({"valor": "{:.3f}", "p-valor": "{:.2g}"})
        .map(lambda v: "color: #c0583a; font-weight: bold" if v == "MUDOU" else "", subset=["veredito"]),
        width="stretch", hide_index=True,
    )

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 4.6))
    plot_ecdfs(ax1, df, "mean_L", "mean_L (brilho médio, 0 a 255)", "Entrada: brilho (KS)")
    plot_ecdfs(ax2, df, "top1_score", "top1_score (confiança top-1, 0 a 1)", "Saída: confiança (KS)")
    fig.tight_layout()
    st.pyplot(fig)
    plt.close(fig)

    left, right = st.columns(2)
    with left:
        st.subheader("Rótulo top-1 por conjunto (PSI)")
        shares = pd.DataFrame({"referência": tables["production"]["referência"],
                               "controle": tables["control"]["atual"],
                               "produção": tables["production"]["atual"]})
        shares.index = [c.split(",")[0] for c in shares.index]
        st.bar_chart(shares, horizontal=True, stack=False)
    with right:
        st.subheader("Produção por tipo de pedido")
        by_type = df[df["conjunto"] == "production"].groupby("tipo").agg(
            n=("request_id", "count"), brilho_mediano=("mean_L", "median"), confianca_mediana=("top1_score", "median"))
        st.dataframe(by_type.sort_values("n", ascending=False).style.format(precision=2), width="stretch")
        st.caption("O tipo só é conhecido porque a produção é simulada.")
