# Relatório — AV2, Parte 2: estatísticas de monitoramento

**Disciplina:** MLOps (CESAR School) · **Aluno:** Phelipe Calado de Souza Costa · **Data da coleta oficial:** 02/12/2026

Como reproduzir: ver o [README](README.md), seção "Parte 2". Resumo gerado automaticamente: [`results/resumo.md`](results/resumo.md).
Extra: os mesmos resultados num dashboard interativo em Streamlit (seção 6).

![Visão geral da Parte 2: dos conjuntos de imagens aos vereditos](docs/figuras/pipeline_parte2.png)

## 1. O que foi feito

O serviço é o da Parte 1: classificação de imagens com ResNet-50 (`microsoft/resnet-50`) no BentoML, em CPU, endpoint
`POST /classify`, com uma linha de log JSON por pedido (entradas, saídas e tempos; sem imagens nem dados pessoais).

1. **Três conjuntos de 300 pedidos válidos cada**, gerados em memória, com semente fixa, a partir das fotos de `samples/`:
   - **referência** ("inputs ideais"): variações leves (recorte, rotação, brilho, contraste e cor ±15%, resolução 320–800 px) das 7 fotos reais;
   - **controle**: a mesma receita da referência, com outra semente. Mede o ruído natural das estatísticas quando nada mudou;
   - **produção** (simulação realista: o app passou a ser usado também à noite e em ambientes internos): 57% como a referência,
     20% com pouca luz, ~20% com outros problemas de captura (borrada, muito comprimida, baixa resolução) e 3% sem conteúdo (ruído).
2. **Coleta** (`scripts/collect_sets.py`): 10 pedidos de aquecimento descartados; os 900 pedidos enviados um por vez, em ordem
   sorteada entre os conjuntos; tempo de ida e volta medido no cliente (`time.perf_counter`); resposta do modelo e `request_id`
   gravados em `results/<conjunto>.csv`.
3. **Análise** (`scripts/report_stats.py` + `analysis/stats.py`, 7 testes automatizados): cada pedido é ligado à sua linha do log
   pelo `request_id` (a análise para se faltar algum); percentis, boxplot e violino do tempo; KS e PSI contra a referência.

Integridade da coleta oficial: 900/900 respostas com status 200, `request_id` únicos e a classe top-1 recebida pelo cliente igual
à registrada no log em 100% dos pedidos.

## 2. Passo 1 — tempo de resposta do `POST /classify`

| Medida (900 pedidos) | mediana | p90 | p95 | p99 | máx. |
|---|---|---|---|---|---|
| Cliente: ida e volta (o que o SLA mede) | 79,1 ms | 97,1 ms | **102,1 ms** | 119,7 ms | 174,5 ms |
| Servidor: `latency_ms` do log | 52,9 ms | 61,6 ms | 64,9 ms | 83,3 ms | 159,1 ms |

![Boxplot e violino do tempo de resposta](results/latencia_boxplot_violino.png)

- **SLA "p95 < 400 ms": atende com folga.** 95% dos pedidos foram respondidos em até 102,1 ms (26% do limite).
- **Os três conjuntos têm o mesmo tempo** (p95 de 101,9, 101,9 e 102,2 ms): o tipo de imagem não afeta a latência.
- **O cliente vê ~27 ms a mais que o servidor** (mediana da diferença: 26,6 ms, cerca de 1/3 do total): montagem do pedido,
  transporte e camada HTTP fora do trecho medido pelo servidor. Medir só no servidor subestimaria o que o usuário sente;
  por isso o SLA é avaliado no cliente.
- **O violino mostra algo que o boxplot esconde:** dois "morros" (~60 e ~85 ms), ou seja, dois grupos de tempos
  (hipótese: resolução da imagem ou estado da CPU).
- Os pedidos mais lentos (até 174,5 ms) são lentidão real do servidor, que mediu quase o mesmo tempo neles.
- **Por que percentis:** numa coleta anterior, um defeito de medição gerou um pedido de 2.119 ms (seção 4). Ele dominava o
  máximo e a média, mas o p95 da referência só passou de 101,9 para 106,4 ms. Um caso extremo quase não move o p95.

## 3. Passos 2 e 3 — referência × produção (e controle)

As variáveis vêm das perguntas de monitoramento definidas na Parte 1 (`docs/crisp_dm.md`): **P1, "as fotos mudaram?"**,
respondida por uma característica da imagem que o modelo recebe, o brilho `mean_L`; e **P2, "as respostas mudaram?"**,
respondida pelo que o serviço devolve, a classe top-1 `top1_label`. Uma de cada lado, e uma de cada tipo (contínua e
categórica), para exercitar os dois métodos pedidos.

Variável de **entrada** `mean_L` (brilho médio, contínua) → KS. Variável de **saída** `top1_label` (classe top-1, categórica)
→ PSI (10 classes mais frequentes da referência + "outras"). Saída complementar `top1_score` (confiança top-1, contínua) → KS.
Critério único de alarme: **p-valor < 0,05** (KS: teste de duas amostras; PSI: teste de permutação com 1000 sorteios).
D e PSI medem o tamanho da mudança.

| Comparação | Variável | Método | Valor | p-valor | Veredito |
|---|---|---|---|---|---|
| referência × controle | `mean_L` (entrada) | KS | 0,070 | 0,45 | sem mudança |
| referência × controle | `top1_label` (saída) | PSI | 0,056 | 0,60 | sem mudança |
| referência × controle | `top1_score` (saída, complementar) | KS | 0,040 | 0,97 | sem mudança |
| referência × produção | `mean_L` (entrada) | KS | **0,163** | **0,00065** | **MUDOU** |
| referência × produção | `top1_label` (saída) | PSI | 0,115 | 0,11 | sem mudança |
| referência × produção | `top1_score` (saída, complementar) | KS | 0,077 | 0,34 | sem mudança |

![Distribuições acumuladas: brilho e confiança](results/drift_ks_acumuladas.png)

![Classe top-1 por conjunto](results/drift_top1_label_barras.png)

**Conclusão:** o modelo **recebe dados diferentes** dos que foi preparado para receber (fotos mais escuras: na produção, cerca
de 10% das imagens têm brilho abaixo de 60, o que não ocorre na referência), mas **continua entregando respostas compatíveis**
com a referência, dentro do que 300 pedidos conseguem detectar. O controle não disparou nenhum alarme, o que mostra que os
critérios não acusam mudança onde ela não existe.

Por que a mudança na entrada quase não aparece na saída (detalhe por tipo de pedido, conhecido só por ser uma simulação):

| Tipo de pedido na produção | n | brilho mediano | confiança mediana |
|---|---|---|---|
| normal | 177 | 111 | 0,96 |
| pouca luz | 66 | 62 | 0,98 |
| comprimida | 19 | 113 | 0,99 |
| baixa resolução | 19 | 106 | 0,32 |
| borrada | 11 | 104 | 0,27 |
| sem conteúdo | 8 | 118 | 0,10 |

- A **pouca luz** (22% da produção) é o que move o brilho, mas o modelo nem percebe: a confiança fica em 0,98.
- O que derruba o modelo (borrada, baixa resolução, sem conteúdo) soma só ~13% dos pedidos e quase não muda o brilho.
- A própria referência já tem ~20% de respostas com confiança abaixo de 0,4 (fotos ambíguas para as classes do ImageNet), o que
  dilui esses 13% no KS da confiança.
- Nas barras, a fatia **"outras"** (classes inesperadas) quase dobrou (8,7% → 17%). É o sinal mais visível, mas o PSI soma também
  o vaivém natural das outras 10 classes, e esse ruído o dilui.

Lição de monitoramento: drift de entrada nem sempre vira problema de saída, e um problema de saída pode vir de algo que a
variável de entrada escolhida não enxerga. Por isso monitora-se ao menos uma variável de cada lado.

![Problemas reais encontrados e como foram corrigidos](docs/figuras/problemas_parte2.png)

## 4. Decisões e problemas encontrados

| Decisão | Por quê |
|---|---|
| 300 pedidos por conjunto (mínimo: 100) | Em simulação sem drift, com 100 × 100 o PSI do rótulo passava de 0,25 em 46% das vezes e o KS passava do limiar 0,10 em 64%: alarmes falsos. Com 300 × 300, o D crítico (0,111) fica próximo do 0,10 usado na disciplina |
| Conjunto de controle | Dá a régua do ruído: sem ele, um PSI de 0,115 não teria com o que ser comparado |
| Produção com predominância de pouca luz | Numa mistura equilibrada de problemas (escuras + claras + borradas...), os efeitos no brilho se anulam (D ≈ 0,07) e o KS não veria nada. A receita foi testada antes, sem o modelo |
| Ruído sintético fora da referência | Uma imagem de ruído não é "input ideal"; ela virou os 3% sem conteúdo da produção |
| Envio intercalado entre os conjuntos | **Problema real:** enviados em sequência, os conjuntos tiveram medianas de 63, 78 e 92 ms. Como controle e referência têm a mesma receita, a diferença era a CPU esquentando, não as imagens. Intercalado: 78, 80 e 79 ms |
| Aquecimento colado à medição e `127.0.0.1` | **Problema real:** o 1º pedido medido levou 2.119 ms no cliente e 50,8 ms no servidor. A conexão ociosa foi fechada durante a montagem das imagens e, no Windows, reconectar a `localhost` tenta IPv6 antes e perde ~2 s. Era defeito do instrumento, não do serviço |
| Critério único de alarme (p < 0,05) e saída com duas leituras | **Problema real:** com faixas fixas, o PSI da produção (0,115) caía em "investigar", mas o teste de permutação mostrou que esse valor sai por acaso em 11% das vezes. As faixas ignoram o tamanho da amostra; o p-valor não. A confiança foi acrescentada porque o rótulo é pouco sensível quando os erros se espalham por muitas classes |

## 5. Limitações e recomendações

- **Medição otimista:** um pedido por vez, na mesma máquina (sem rede real e sem disputa de CPU). Com concorrência, o p95 sobe; na
  Parte 1, com 2 pedidos simultâneos, o `/metrics` indicava um p95 de cerca de 250 ms, ainda dentro do SLA.
- **Latência depende da máquina:** os KS e PSI se reproduzem exatamente (no teste em clone limpo, `drift_ks_psi.csv` e as
  figuras de drift saíram idênticas byte a byte); os tempos, não: na mesma máquina, o p95 foi de 102,1 ms na coleta oficial e
  de 137,4 ms no clone limpo, ainda dentro do SLA.
- **Poucas fotos-fonte (7):** a referência é limitada; um conjunto curado maior a tornaria mais representativa.
- **`mean_L` só enxerga brilho:** desfoque e compressão passam despercebidos; a nitidez (`sharpness`, já registrada no log) cobriria isso.
- **Recomendações:** monitorar também a fatia de classes inesperadas ("outras") e de baixa confiança, que foi o sinal mais claro;
  usar janelas maiores (ex.: 1000 pedidos) para ganhar sensibilidade nas saídas.


## 6. Extra: dashboard interativo

`just dashboard` (http://localhost:8501) mostra o conteúdo deste relatório numa página interativa. Ela usa as mesmas funções
de `analysis/stats.py`: nenhum cálculo é repetido, então a página e o relatório não têm como divergir. A barra lateral permite
mudar o limite do SLA, o nível de significância α e a medida de tempo (cliente ou servidor); indicadores, linha do SLA nos
gráficos e vereditos são recalculados na hora. A página lê `results/dados_analise.csv` (os 900 pedidos já unidos ao log,
versionado), por isso abre direto num clone recém-baixado, sem o serviço e sem o log.

![Dashboard: tempo de resposta](docs/figuras/dashboard_tempo.png)

![Dashboard: drift](docs/figuras/dashboard_drift.png)

Uso típico em monitoramento: ajustar o limite ao SLA real do serviço e ver se ele continua atendido; ou mudar α para ver quão
robusto é cada veredito (o `mean_L` da produção continua "MUDOU" mesmo com α = 0,01, porque p = 0,00065).
