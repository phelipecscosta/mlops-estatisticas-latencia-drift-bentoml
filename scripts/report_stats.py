"""Parte 2: relatório das estatísticas de monitoramento a partir da coleta (results/*.csv)
e do log do servidor (logs/inference.jsonl). Não precisa do serviço no ar.

Gera em results/:
- latencia_percentis.csv          mediana, p90, p95, p99 do tempo (cliente e servidor), por conjunto e total
- latencia_boxplot_violino.png    boxplot e gráfico de violino do tempo no cliente
- resumo.md                       tabelas e vereditos em Markdown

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
from analysis.stats import SET_NAMES_PT, SETS, join_with_log, load_collection, load_log, percentile_table  # noqa: E402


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
    overhead = (df["client_ms"] - df["latency_ms"]).median()
    verdict = "ATENDE" if p95 < sla_ms else "NÃO ATENDE"
    return "\n\n".join([
        "## 1. Tempo de resposta (POST /classify)",
        "Tempo no cliente (ida e volta, o que o SLA mede) e no servidor (`latency_ms` do log), em ms:",
        md_table(table),
        f"Diferença mediana cliente - servidor: {overhead:.1f} ms (rede local, HTTP e montagem do pedido).",
        f"**SLA \"p95 < {sla_ms:.0f} ms\": {verdict}** — p95 no cliente = {p95:.1f} ms "
        f"({p95 / sla_ms:.0%} do limite).",
        "![Boxplot e violino](latencia_boxplot_violino.png)",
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

    sections = ["# Resumo das estatísticas de monitoramento", latency_section(df, args.results, args.sla_ms)]
    (args.results / "resumo.md").write_text("\n\n".join(sections) + "\n", encoding="utf-8")
    print("\n\n".join(sections))
    print(f"\nArquivos gravados em: {args.results}")


if __name__ == "__main__":
    main()
