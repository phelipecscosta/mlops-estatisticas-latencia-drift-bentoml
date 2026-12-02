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

## 2. Drift: referência × controle e referência × produção

Critério único de alarme: **p-valor < 0,05** (a diferença dificilmente é acaso). KS: p-valor do teste de duas amostras; PSI: p-valor por permutação (1000 sorteios). O D e o PSI medem o TAMANHO da mudança; o D crítico e a faixa clássica do PSI (< 0,10 estável · 0,10–0,25 investigar · > 0,25 mudança) são só referências de tamanho. O controle tem a mesma receita da referência: os valores dele mostram o ruído natural da amostragem.

|  | variável | método | valor | referência de tamanho | p-valor | veredito |
|---|---|---|---|---|---|---|
| referência × controle | mean_L (entrada) | KS | 0.070 | D crítico 0.111 | 0.45 | sem mudança |
| referência × controle | top1_label (saída) | PSI | 0.056 | faixa clássica: estável | 0.6 | sem mudança |
| referência × controle | top1_score (saída, complementar) | KS | 0.040 | D crítico 0.111 | 0.97 | sem mudança |
| referência × produção | mean_L (entrada) | KS | 0.163 | D crítico 0.111 | 0.00065 | MUDOU |
| referência × produção | top1_label (saída) | PSI | 0.115 | faixa clássica: investigar | 0.11 | sem mudança |
| referência × produção | top1_score (saída, complementar) | KS | 0.077 | D crítico 0.111 | 0.34 | sem mudança |

![Distribuições acumuladas (KS)](drift_ks_acumuladas.png)

![Rótulo top-1 por conjunto (PSI)](drift_top1_label_barras.png)

Categorias que mais contribuíram para o PSI da produção: outras (0.056); tray (0.023); stone wall (0.018).

Produção por tipo de pedido (só existe na simulação; em produção real o tipo é desconhecido):

|  | n | mean_L_mediana | confianca_mediana |
|---|---|---|---|
| normal | 177 | 111.16 | 0.96 |
| pouca_luz | 66 | 62.36 | 0.98 |
| comprimida | 19 | 113.41 | 0.99 |
| baixa_res | 19 | 106.06 | 0.32 |
| borrada | 11 | 103.79 | 0.27 |
| sem_conteudo | 8 | 118.30 | 0.10 |
