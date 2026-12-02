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

**SLA "p95 < 400 ms": ATENDE** — p95 no cliente = 102.1 ms (IC 95% por bootstrap, 2000 reamostragens: 99.9 a 104.4 ms; 26% do limite no extremo superior). O veredito usa o intervalo: ATENDE se o limite superior fica abaixo do SLA, NÃO ATENDE se o inferior fica acima, INCONCLUSIVO se o SLA cai dentro.

![Boxplot e violino](latencia_boxplot_violino.png)

## 2. Drift: referência × controle e referência × produção

Três perguntas diferentes: **significância** (a diferença dificilmente é acaso? p-valor), **magnitude** (quanto mudou? D e PSI) e **relevância operacional** (é um risco para o serviço? decisão humana, que nenhum teste responde). KS: p-valor do teste de duas amostras. PSI: p-valor por permutação (1000 sorteios; a escolha das 10 categorias é refeita em cada sorteio; ± = erro de Monte Carlo); proporções nulas recebem o piso 0.0001 para evitar log(0). Os 3 testes de cada comparação formam uma família: alarme se o **p ajustado por Holm < 0.05**. "Sem evidência de mudança" NÃO prova que as distribuições são iguais. O controle tem a mesma receita da referência: os valores dele mostram o ruído natural da amostragem.

|  | variável | método | valor | referência de tamanho | p-valor | p ajustado (Holm) | veredito |
|---|---|---|---|---|---|---|---|
| referência × controle | mean_L (entrada) | KS | 0.070 | D crítico 0.111 | 0.45 | 1 | sem evidência de mudança |
| referência × controle | top1_label (saída) | PSI | 0.056 | faixa clássica: estável | 0.6 ± 0.02 | 1 | sem evidência de mudança |
| referência × controle | top1_score (saída, complementar) | KS | 0.040 | D crítico 0.111 | 0.97 | 1 | sem evidência de mudança |
| referência × produção | mean_L (entrada) | KS | 0.163 | D crítico 0.111 | 0.00065 | 0.002 | mudança significativa |
| referência × produção | top1_label (saída) | PSI | 0.115 | faixa clássica: investigar | 0.11 ± 0.01 | 0.22 | sem evidência de mudança |
| referência × produção | top1_score (saída, complementar) | KS | 0.077 | D crítico 0.111 | 0.34 | 0.34 | sem evidência de mudança |

![Distribuições acumuladas (KS)](drift_ks_acumuladas.png)

![Rótulo top-1 por conjunto (PSI)](drift_top1_label_barras.png)

Parcela de cada categoria no PSI da produção (proporções em %):

|  | referência | produção | parcela no PSI |
|---|---|---|---|
| soccer ball | 15.667 | 15.333 | 0.000 |
| tray | 15.333 | 10.000 | 0.023 |
| ballpoint | 14.667 | 14.333 | 0.000 |
| trilobite | 13.000 | 13.667 | 0.000 |
| seashore | 8.333 | 10.667 | 0.006 |
| stone wall | 6.667 | 3.667 | 0.018 |
| mouse | 6.000 | 6.000 | 0.000 |
| notebook | 4.667 | 3.667 | 0.002 |
| yellow lady's slipper | 4.333 | 4.333 | 0.000 |
| space bar | 2.667 | 1.333 | 0.009 |
| outras | 8.667 | 17.000 | 0.056 |

Classes agrupadas em "outras" (fora das 10 mais frequentes da referência), em número de pedidos — mudanças DENTRO de "outras" não aparecem no PSI:

|  | referência | controle | produção |
|---|---|---|---|
| American black bear | 4 | 4 | 10 |
| laptop | 2 | 2 | 9 |
| kite | 0 | 0 | 8 |
| sandbar | 8 | 11 | 7 |
| ruffed grouse | 1 | 1 | 4 |
| suspension bridge | 4 | 2 | 3 |
| shield | 4 | 0 | 2 |
| bolo tie | 0 | 0 | 2 |

Produção por tipo de pedido (só existe na simulação; em produção real o tipo é desconhecido). Planejado: 57% normal, 20% pouca luz, ~6,7% cada borrada/comprimida/baixa resolução, 3% sem conteúdo:

|  | n | % observada | mean_L_mediana | confianca_mediana |
|---|---|---|---|---|
| normal | 177 | 59.00 | 111.16 | 0.96 |
| pouca_luz | 66 | 22.00 | 62.36 | 0.98 |
| comprimida | 19 | 6.33 | 113.41 | 0.99 |
| baixa_res | 19 | 6.33 | 106.06 | 0.32 |
| borrada | 11 | 3.67 | 103.79 | 0.27 |
| sem_conteudo | 8 | 2.67 | 118.30 | 0.10 |
