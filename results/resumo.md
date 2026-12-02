# Resumo das estatísticas de monitoramento

## 1. Tempo de resposta (POST /classify)

Tempo no cliente (ida e volta, o que o SLA mede) e no servidor (`latency_ms` do log), em ms:

|  | n | mín. | mediana | p90 | p95 | p99 | máx. |
|---|---|---|---|---|---|---|---|
| cliente · referência | 300 | 48.6 | 77.7 | 96.3 | 101.9 | 119.7 | 124.2 |
| cliente · controle | 300 | 46.2 | 80.2 | 97.1 | 101.9 | 107.3 | 129.0 |
| cliente · produção | 300 | 47.2 | 79.2 | 97.6 | 102.2 | 125.7 | 174.5 |
| cliente · total | 900 | 46.2 | 79.1 | 97.1 | 102.1 | 119.7 | 174.5 |
| servidor · referência | 300 | 38.6 | 52.9 | 62.5 | 65.0 | 84.0 | 90.0 |
| servidor · controle | 300 | 38.9 | 53.6 | 61.3 | 63.9 | 72.7 | 91.3 |
| servidor · produção | 300 | 36.1 | 51.5 | 61.6 | 66.0 | 86.9 | 159.1 |
| servidor · total | 900 | 36.1 | 52.9 | 61.6 | 64.9 | 83.3 | 159.1 |

Diferença mediana cliente - servidor: 26.6 ms (rede local, HTTP e montagem do pedido).

**SLA "p95 < 400 ms": ATENDE** — p95 no cliente = 102.1 ms (26% do limite).

![Boxplot e violino](latencia_boxplot_violino.png)
