"""Parte 2: relatório das estatísticas de monitoramento a partir da coleta (results/*.csv)
e do log do servidor (logs/inference.jsonl). Não precisa do serviço no ar.

Gera em results/:
- latencia_percentis.csv          mediana, p90, p95, p99 do tempo (cliente e servidor), por conjunto e total
- latencia_boxplot_violino.png    boxplot e gráfico de violino do tempo no cliente
- drift_ks_psi.csv                KS (mean_L, top1_score) e PSI (top1_label) contra a referência, com p-valores
- drift_ks_acumuladas.png         distribuições acumuladas de mean_L e top1_score (o KS é a maior distância vertical)
- drift_top1_label_barras.png     proporção de cada rótulo top-1 por conjunto (base do PSI)
- resumo.md                       tabelas e vereditos em Markdown
- dados_analise.csv               um pedido por linha, já unido ao log (entrada do dashboard)

Uso:
    uv run python scripts/report_stats.py                 # SLA padrão: p95 < 400 ms
    uv run python scripts/report_stats.py --sla-ms 100
"""

import argparse
import sys
from pathlib import Path

import matplotlib
import pandas as pd

matplotlib.use("Agg")  # só grava PNG; não abre janela (funciona em qualquer terminal)
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # permite "from analysis ..." rodando o script de qualquer pasta
from analysis.stats import (  # noqa: E402
    ALPHA, BOOTSTRAP_SAMPLES, PSI_EPS, PSI_PERMUTATIONS, PSI_TOP, SET_NAMES_PT, SETS, bootstrap_ci, drift_table,
    join_with_log, load_collection, load_log, percentile_table, sla_verdict,
)
import numpy as np  # noqa: E402

DASHBOARD_COLUMNS = ["conjunto", "ordem", "envio", "tipo", "request_id", "client_ms", "latency_ms",
                     "mean_L", "top1_label", "top1_score"]


def md_table(df, digits: int = 1) -> str:
    """DataFrame -> tabela Markdown (sem dependências extras)."""
    header = "| " + " | ".join(["", *map(str, df.columns)]) + " |"
    sep = "|" + "---|" * (len(df.columns) + 1)
    body = [
        "| " + " | ".join([str(idx), *(f"{v:.{digits}f}" if isinstance(v, float) else str(v) for v in row)]) + " |"
        for idx, row in zip(df.index, df.itertuples(index=False))
    ]
    return "\n".join([header, sep, *body])


def latency_section(df, out: Path, sla_ms: float) -> str:
    """Passo 1: percentis, boxplot/violino e veredito do SLA sobre o tempo no cliente."""
    client = percentile_table(df, "client_ms")
    server = percentile_table(df, "latency_ms")
    table = pd.concat({"cliente": client, "servidor": server})
    table.index = [f"{medida} · {conjunto}" for medida, conjunto in table.index]
    table.to_csv(out / "latencia_percentis.csv", float_format="%.3f")

    # Figura: boxplot (esq.) e violino (dir.) do tempo no cliente, por conjunto
    data = [df.loc[df["conjunto"] == s, "client_ms"] for s in SETS]
    names = [SET_NAMES_PT[s] for s in SETS]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.5), sharey=True)
    ax1.boxplot(data, tick_labels=names)
    ax1.set_title("Boxplot")
    ax1.set_ylabel("tempo de resposta no cliente (ms)")
    ax2.violinplot(data, showmedians=True)
    ax2.set_xticks(range(1, len(SETS) + 1), names)
    ax2.set_title("Gráfico de violino")
    for ax in (ax1, ax2):
        ax.grid(axis="y", alpha=0.3)
    fig.suptitle(f"POST /classify — tempo de resposta no cliente ({len(df)} pedidos válidos)")
    fig.tight_layout()
    fig.savefig(out / "latencia_boxplot_violino.png", dpi=120)
    plt.close(fig)

    p95 = client.loc["total", "p95"]
    low, high = bootstrap_ci(df["client_ms"], 95)
    overhead = (df["client_ms"] - df["latency_ms"]).median()
    verdict = sla_verdict(low, high, sla_ms)
    return "\n\n".join([
        "## 1. Tempo de resposta (POST /classify)",
        "Tempo no cliente (ida e volta, o que o SLA mede) e no servidor (`latency_ms` do log), em ms:",
        md_table(table),
        f"Diferença mediana cliente - servidor: {overhead:.1f} ms (rede local, HTTP e montagem do pedido).",
        f"**SLA \"p95 < {sla_ms:.0f} ms\": {verdict}** — p95 no cliente = {p95:.1f} ms "
        f"(IC 95% por bootstrap, {BOOTSTRAP_SAMPLES} reamostragens: {low:.1f} a {high:.1f} ms; "
        f"{high / sla_ms:.0%} do limite no extremo superior). O veredito usa o intervalo: ATENDE se o "
        "limite superior fica abaixo do SLA, NÃO ATENDE se o inferior fica acima, INCONCLUSIVO se o SLA cai dentro.",
        "![Boxplot e violino](latencia_boxplot_violino.png)",
    ])


def ecdf(values):
    """Distribuição acumulada empírica: x ordenado e fração de valores <= x."""
    x = np.sort(np.asarray(values, dtype=float))
    return x, np.arange(1, len(x) + 1) / len(x)


def max_gap(ref, cur):
    """Ponto x onde as acumuladas mais se afastam (onde o KS mede D) e as duas alturas ali."""
    grid = np.sort(np.concatenate([ref, cur]))
    f_ref = np.searchsorted(np.sort(ref), grid, side="right") / len(ref)
    f_cur = np.searchsorted(np.sort(cur), grid, side="right") / len(cur)
    i = int(np.argmax(np.abs(f_ref - f_cur)))
    return grid[i], f_ref[i], f_cur[i]


def plot_ecdfs(ax, df, column: str, xlabel: str, title: str) -> None:
    """Acumuladas dos 3 conjuntos numa variável; seta vermelha = D entre referência e produção."""
    for s, style in zip(SETS, ["-", "--", "-"]):
        x, y = ecdf(df.loc[df["conjunto"] == s, column])
        ax.step(x, y, where="post", linestyle=style, label=SET_NAMES_PT[s])
    ref = df.loc[df["conjunto"] == "reference", column].to_numpy()
    prod = df.loc[df["conjunto"] == "production", column].to_numpy()
    x0, y_ref, y_cur = max_gap(ref, prod)
    ax.annotate("", xy=(x0, y_cur), xytext=(x0, y_ref), arrowprops={"arrowstyle": "<->", "color": "red"})
    ax.annotate(f"D = {abs(y_cur - y_ref):.3f}", xy=(x0, (y_ref + y_cur) / 2), xytext=(6, 0),
                textcoords="offset points", color="red", va="center")
    ax.set_xlabel(xlabel)
    ax.set_ylabel("fração dos pedidos com valor ≤ x")
    ax.set_title(title)
    ax.grid(alpha=0.3)
    ax.legend(loc="upper left")


def unexpected_classes(df, top: int = PSI_TOP, n: int = 8) -> pd.DataFrame:
    """Classes que caem em "outras" no PSI (fora das `top` mais frequentes da referência), por conjunto."""
    keep = df.loc[df["conjunto"] == "reference", "top1_label"].value_counts().index[:top]
    other = df[~df["top1_label"].isin(keep)]
    counts = pd.crosstab(other["top1_label"].str.split(",").str[0], other["conjunto"])
    counts = counts.reindex(columns=SETS, fill_value=0).rename(columns=SET_NAMES_PT)
    return counts.sort_values("produção", ascending=False).head(n)


def drift_section(df, out: Path) -> str:
    """Passo 3: KS (mean_L, top1_score) e PSI (top1_label) contra a referência; alarme se p ajustado (Holm) < 0,05."""
    result, tables = drift_table(df)
    result.to_csv(out / "drift_ks_psi.csv", index=False, float_format="%.4f")
    shown = result.assign(
        valor=result["valor"].map("{:.3f}".format),
        p=[f"{p:.2g} ± {e:.2f}" if e else f"{p:.2g}" for p, e in zip(result["p"], result["erro_p"])],
        p_holm=result["p_holm"].map("{:.2g}".format),
    ).drop(columns="erro_p").rename(columns={"p": "p-valor", "p_holm": "p ajustado (Holm)",
                                              "tamanho": "referência de tamanho"}).set_index("comparação")

    # Figura 1: acumuladas (KS) da entrada e da saída contínua
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 4.8))
    plot_ecdfs(ax1, df, "mean_L", "mean_L (brilho médio, 0 a 255)", "Entrada: brilho (KS)")
    plot_ecdfs(ax2, df, "top1_score", "top1_score (confiança top-1, 0 a 1)", "Saída: confiança (KS, complementar)")
    fig.tight_layout()
    fig.savefig(out / "drift_ks_acumuladas.png", dpi=120)
    plt.close(fig)

    # Figura 2: proporção de cada rótulo top-1 (10 mais frequentes da referência + "outras")
    shares = pd.DataFrame({"referência": tables["production"]["referência"],
                           "controle": tables["control"]["atual"],
                           "produção": tables["production"]["atual"]})
    shares.index = [c.split(",")[0] for c in shares.index]  # rótulo curto: "ballpoint, ballpoint pen" -> "ballpoint"
    ax = shares.iloc[::-1].plot.barh(figsize=(8, 5.5), width=0.8)
    ax.set_xlabel("proporção dos pedidos")
    ax.set_title("Saída: rótulo top-1 por conjunto (PSI)")
    ax.grid(axis="x", alpha=0.3)
    ax.figure.tight_layout()
    ax.figure.savefig(out / "drift_top1_label_barras.png", dpi=120)
    plt.close(ax.figure)

    # Parcela de cada categoria no PSI da produção (o PSI é a soma da última coluna)
    contrib = tables["production"].copy()
    contrib.index = [c.split(",")[0] for c in contrib.index]
    contrib = contrib.rename(columns={"atual": "produção", "parcela_psi": "parcela no PSI"})
    contrib[["referência", "produção"]] *= 100  # em %

    # Produção por tipo de pedido: explica QUAL problema mexeu na entrada e na saída
    prod_df = df[df["conjunto"] == "production"]
    by_type = prod_df.groupby("tipo").agg(n=("request_id", "count"), mean_L_mediana=("mean_L", "median"),
                                          confianca_mediana=("top1_score", "median"))
    by_type.insert(1, "% observada", 100 * by_type["n"] / len(prod_df))
    by_type = by_type.sort_values("n", ascending=False)

    return "\n\n".join([
        "## 2. Drift: referência × controle e referência × produção",
        "Três perguntas diferentes: **significância** (a diferença dificilmente é acaso? p-valor), **magnitude** "
        "(quanto mudou? D e PSI) e **relevância operacional** (é um risco para o serviço? decisão humana, que "
        "nenhum teste responde). KS: p-valor do teste de duas amostras. PSI: p-valor por permutação "
        f"({PSI_PERMUTATIONS} sorteios; a escolha das {PSI_TOP} categorias é refeita em cada sorteio; ± = erro de "
        f"Monte Carlo); proporções nulas recebem o piso {PSI_EPS:g} para evitar log(0). Os 3 testes de cada "
        f"comparação formam uma família: alarme se o **p ajustado por Holm < {ALPHA:g}**. \"Sem evidência de "
        "mudança\" NÃO prova que as distribuições são iguais. O controle tem a mesma receita da referência: os "
        "valores dele mostram o ruído natural da amostragem.",
        md_table(shown),
        "![Distribuições acumuladas (KS)](drift_ks_acumuladas.png)",
        "![Rótulo top-1 por conjunto (PSI)](drift_top1_label_barras.png)",
        "Parcela de cada categoria no PSI da produção (proporções em %):",
        md_table(contrib, digits=3),
        f"Classes agrupadas em \"outras\" (fora das {PSI_TOP} mais frequentes da referência), em número de "
        "pedidos — mudanças DENTRO de \"outras\" não aparecem no PSI:",
        md_table(unexpected_classes(df)),
        "Produção por tipo de pedido (só existe na simulação; em produção real o tipo é desconhecido). "
        "Planejado: 57% normal, 20% pouca luz, ~6,7% cada borrada/comprimida/baixa resolução, 3% sem conteúdo:",
        md_table(by_type, digits=2),
    ])


def main() -> None:
    parser = argparse.ArgumentParser(description="Relatório de estatísticas de monitoramento (Parte 2).")
    parser.add_argument("--results", type=Path, default=ROOT / "results", help="pasta com os CSVs da coleta")
    parser.add_argument("--log", type=Path, default=ROOT / "logs" / "inference.jsonl", help="log do servidor")
    parser.add_argument("--sla-ms", type=float, default=400, help="limite do SLA para o p95, em ms (padrão: 400)")
    args = parser.parse_args()

    try:
        df = join_with_log(load_collection(args.results), load_log(args.log))
    except (FileNotFoundError, ValueError) as exc:
        sys.exit(f"ERRO: {exc}")
    df = df[df["http_status"] == 200]  # só pedidos válidos (a coleta já garante; aqui é defesa)
    # Dados já unidos ao log, só com as colunas usadas (sem imagens nem dados pessoais): o dashboard
    # lê este arquivo, então funciona mesmo sem o log (que não é versionado)
    df[DASHBOARD_COLUMNS].to_csv(args.results / "dados_analise.csv", index=False)

    sections = ["# Resumo das estatísticas de monitoramento",
                latency_section(df, args.results, args.sla_ms),
                drift_section(df, args.results)]
    (args.results / "resumo.md").write_text("\n\n".join(sections) + "\n", encoding="utf-8")
    print("\n\n".join(sections))
    print(f"\nArquivos gravados em: {args.results}")


if __name__ == "__main__":
    main()
