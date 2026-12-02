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
   - **produção** (simulação realista: o app passou a ser usado também à noite e em ambientes internos). Planejado: 57% como a
     referência, 20% com pouca luz, ~20% com outros problemas de captura (borrada, muito comprimida, baixa resolução) e 3% sem
     conteúdo (ruído). Observado, por ser um sorteio: 59%, 22%, 16,3% e 2,7% (tabela da seção 3).
2. **Coleta** (`scripts/collect_sets.py`): 10 pedidos de aquecimento descartados; os 900 pedidos enviados um por vez, em ordem
   sorteada entre os conjuntos; tempo de ida e volta medido no cliente (`time.perf_counter`); resposta do modelo e `request_id`
   gravados em `results/<conjunto>.csv`.
3. **Análise** (`scripts/report_stats.py` + `analysis/stats.py`, 10 testes automatizados): cada pedido é ligado à sua linha do log
   pelo `request_id` (a análise para se faltar algum); percentis com intervalo de confiança, boxplot e violino do tempo; KS e PSI
   contra a referência, com correção para múltiplos testes.

Integridade da coleta oficial: 900/900 respostas com status 200, `request_id` únicos e a classe top-1 recebida pelo cliente igual
à registrada no log em 100% dos pedidos.

## 2. Passo 1 — tempo de resposta do `POST /classify`

| Medida (900 pedidos) | mediana | p90 | p95 (IC 95%) | p99 | máx. |
|---|---|---|---|---|---|
| Cliente: ida e volta (o que o SLA mede) | 79,1 ms | 97,1 ms | **102,1 ms** (99,9 a 104,4) | 119,7 ms | 174,5 ms |
| Servidor: `latency_ms` do log | 52,9 ms | 61,6 ms | 64,9 ms | 83,3 ms | 159,1 ms |

![Boxplot e violino do tempo de resposta](results/latencia_boxplot_violino.png)

- **SLA "p95 < 400 ms": atende com folga.** 95% dos pedidos foram respondidos em até 102,1 ms. O intervalo de confiança de
  95% do p95 (bootstrap, 2000 reamostragens) vai de 99,9 a 104,4 ms: mesmo o extremo superior fica em 26% do limite. O veredito
  usa o intervalo, não só o valor pontual: atende se o extremo superior fica abaixo do SLA, não atende se o inferior fica acima,
  e é inconclusivo se o limite cai dentro dele.
- **Os três conjuntos têm o mesmo tempo** (p95 de 101,9, 101,9 e 102,2 ms): o tipo de imagem não afeta a latência.
- **O cliente vê ~27 ms a mais que o servidor** (mediana da diferença: 26,6 ms, cerca de 1/3 do total): montagem do pedido,
  transporte e camada HTTP fora do trecho medido pelo servidor. Medir só no servidor subestimaria o que o usuário sente;
  por isso o SLA é avaliado no cliente.
- **O violino mostra algo que o boxplot esconde:** dois "morros" (~60 e ~85 ms), ou seja, dois grupos de tempos. A causa não foi
  investigada; as hipóteses a testar são a resolução da imagem (320 a 800 px) e o estado da CPU.
- Os pedidos mais lentos (até 174,5 ms) são lentidão real do servidor, que mediu quase o mesmo tempo neles.
- **Por que percentis:** numa coleta anterior, um defeito de medição gerou um pedido de 2.119 ms (seção 4). Ele dominava o
  máximo e a média, mas o p95 da referência só passou de 101,9 para 106,4 ms. Um caso extremo quase não move o p95.

## 3. Passos 2 e 3 — referência × produção (e controle)

As variáveis vêm das perguntas de monitoramento definidas na Parte 1 (`docs/crisp_dm.md`): **P1, "as fotos mudaram?"**,
respondida por uma característica da imagem que o modelo recebe, o brilho `mean_L`; e **P2, "as respostas mudaram?"**,
respondida pelo que o serviço devolve, a classe top-1 `top1_label`. Uma de cada lado, e uma de cada tipo (contínua e
categórica), para exercitar os dois métodos pedidos. Saída complementar: `top1_score` (confiança top-1, contínua).

**Como ler a tabela.** Ela responde a duas de três perguntas diferentes:
- **significância**: a diferença dificilmente é acaso? Responde o p-valor;
- **magnitude**: quanto a distribuição mudou? Respondem o D do KS e o valor do PSI;
- **relevância operacional**: a mudança é um risco para o serviço? Nenhum teste responde; é uma decisão de quem opera o serviço.

**Métodos.**
- **KS** (`mean_L`, `top1_score`): teste de duas amostras do `scipy`; D é a maior distância vertical entre as distribuições acumuladas.
- **PSI** (`top1_label`): as 10 classes mais frequentes na referência + "outras"; proporções nulas recebem o piso 0,0001 para evitar
  log(0). O p-valor vem de um teste de permutação com 1000 sorteios, em que o procedimento **inteiro** é refeito a cada sorteio,
  inclusive a escolha das 10 classes, para que a escolha não favoreça a referência original. O "±" é o erro de Monte Carlo do p-valor.
- **Múltiplos testes:** os 3 testes de cada comparação formam uma família, e os p-valores são ajustados por **Holm-Bonferroni**,
  que mantém em até 5% a chance de pelo menos um falso alarme na família. **Alarme se o p ajustado < 0,05.**
- **"Sem evidência de mudança" não prova que as distribuições são iguais:** só diz que, com 300 pedidos, a diferença observada
  pode ser acaso.

| Comparação | Variável | Método | Valor | p-valor | p ajustado (Holm) | Veredito |
|---|---|---|---|---|---|---|
| referência × controle | `mean_L` (entrada) | KS | 0,070 | 0,45 | 1 | sem evidência de mudança |
| referência × controle | `top1_label` (saída) | PSI | 0,056 | 0,60 ± 0,02 | 1 | sem evidência de mudança |
| referência × controle | `top1_score` (saída, complementar) | KS | 0,040 | 0,97 | 1 | sem evidência de mudança |
| referência × produção | `mean_L` (entrada) | KS | **0,163** | 0,00065 | **0,002** | **mudança significativa** |
| referência × produção | `top1_label` (saída) | PSI | 0,115 | 0,11 ± 0,01 | 0,22 | sem evidência de mudança |
| referência × produção | `top1_score` (saída, complementar) | KS | 0,077 | 0,34 | 0,34 | sem evidência de mudança |

O ajuste de Holm não mudou nenhum veredito: a entrada da produção continua muito abaixo de 0,05 (0,002), e as saídas, acima.
O erro de Monte Carlo do PSI (±0,01) é pequeno diante da distância entre 0,11 e 0,05, então 1000 sorteios bastam para estes vereditos.

![Distribuições acumuladas: brilho e confiança](results/drift_ks_acumuladas.png)

![Classe top-1 por conjunto](results/drift_top1_label_barras.png)

**Conclusão.** Na simulação, há mudança estatisticamente significativa na distribuição do brilho médio de entrada (`mean_L`:
KS D = 0,163; p ajustado = 0,002). Cerca de 9% das imagens da produção têm brilho abaixo de 60, o que não ocorre na referência
nem no controle. Nas saídas, não foi encontrada evidência suficiente, a 5%, de mudança na distribuição da classe prevista
(`top1_label`: PSI = 0,115; p ajustado = 0,22) nem da confiança (`top1_score`: KS D = 0,077; p ajustado = 0,34). Ou seja, uma
mudança detectável na entrada não produziu mudança detectável nas saídas monitoradas, com 300 pedidos por conjunto.

Isso **não prova** que as saídas ficaram iguais, nem que **a qualidade das previsões se manteve**: sem os rótulos verdadeiros
(*ground truth*), não há como medir acertos, e confiança alta não é sinônimo de acerto. O que se pode afirmar é a estabilidade
estatística das duas variáveis de saída monitoradas. O controle não disparou nenhum alarme, o que mostra que os critérios não
acusam mudança onde ela não existe.

**Brilho não é iluminação.** O KS mostra que a distribuição do brilho médio mudou. Aqui sabemos que a causa é a pouca luz porque
a produção foi construída assim. Em produção real, brilho baixo também pode vir de um objeto escuro fotografado com boa luz.
Por isso, para monitorar a iluminação de verdade, `mean_L` deveria ser combinado ao contraste (`std_L`), à nitidez (`sharpness`)
e ao histograma de luminância.

Por que a mudança na entrada quase não aparece na saída (detalhe por tipo de pedido, conhecido só por ser uma simulação):

| Tipo de pedido na produção | n | % observada | brilho mediano | confiança mediana |
|---|---|---|---|---|
| normal | 177 | 59,0% | 111 | 0,96 |
| pouca luz | 66 | 22,0% | 62 | 0,98 |
| comprimida | 19 | 6,3% | 113 | 0,99 |
| baixa resolução | 19 | 6,3% | 106 | 0,32 |
| borrada | 11 | 3,7% | 104 | 0,27 |
| sem conteúdo | 8 | 2,7% | 118 | 0,10 |

- A **pouca luz** (22% da produção) é o que move o brilho, e a confiança do modelo fica alta (0,98). Confiança alta não garante
  que a classe esteja certa; só que o modelo não ficou inseguro.
- O que deixa o modelo inseguro (borrada, baixa resolução, sem conteúdo) soma só ~13% dos pedidos e quase não muda o brilho.
- A própria referência já tem ~19% de respostas com confiança abaixo de 0,4 (fotos ambíguas para as classes do ImageNet), o que
  dilui esses 13% no KS da confiança.

**O que o PSI não mostra.** O PSI é a soma de parcelas por categoria (tabela completa em `results/resumo.md`). Quase metade dele
vem da categoria "outras", que dobrou (8,7% → 17%). Mas mudanças **dentro** de "outras" ficam invisíveis para o PSI. Classes
agrupadas em "outras", em número de pedidos:

| Classe (fora das 10 da referência) | referência | controle | produção |
|---|---|---|---|
| American black bear | 4 | 4 | 10 |
| laptop | 2 | 2 | 9 |
| kite | 0 | 0 | 8 |
| sandbar | 8 | 11 | 7 |
| ruffed grouse | 1 | 1 | 4 |

A classe "kite" (pipa) nunca aparece na referência nem no controle e surge 8 vezes na produção. É o tipo de sinal que uma métrica
dedicada a classes inesperadas captaria melhor (seção 5). Ela não foi transformada em teste aqui porque escolher a métrica depois
de ver os dados inflaria o risco de falso alarme; fica como recomendação para o monitoramento contínuo.

Lição de monitoramento: drift de entrada nem sempre vira problema de saída, e um problema de saída pode vir de algo que a
variável de entrada escolhida não enxerga. Por isso monitora-se ao menos uma variável de cada lado.

## 4. Decisões e problemas encontrados

![Problemas reais encontrados e como foram corrigidos](docs/figuras/problemas_parte2.png)

| Decisão | Por quê |
|---|---|
| 300 pedidos por conjunto (mínimo: 100) | Em simulação sem drift, com 100 × 100 o PSI do rótulo passava de 0,25 em 46% das vezes e o KS passava do limiar 0,10 em 64%: alarmes falsos. Com 300 × 300, o D crítico (0,111) fica próximo do 0,10 usado na disciplina |
| Conjunto de controle | Dá a régua do ruído: sem ele, um PSI de 0,115 não teria com o que ser comparado |
| Produção com predominância de pouca luz | Numa mistura equilibrada de problemas (escuras + claras + borradas...), os efeitos no brilho se anulam (D ≈ 0,07) e o KS não veria nada. A receita foi testada antes, sem o modelo |
| Ruído sintético fora da referência | Uma imagem de ruído não é "input ideal"; ela virou os 3% sem conteúdo da produção |
| Envio intercalado entre os conjuntos | **Problema real:** enviados em sequência, os conjuntos tiveram medianas de 63, 78 e 92 ms. Como controle e referência têm a mesma receita, a diferença era a CPU esquentando, não as imagens. Intercalado: 78, 80 e 79 ms |
| Aquecimento colado à medição e `127.0.0.1` | **Problema real:** o 1º pedido medido levou 2.119 ms no cliente e 50,8 ms no servidor. A conexão ociosa foi fechada durante a montagem das imagens e, no Windows, reconectar a `localhost` tenta IPv6 antes e perde ~2 s. Era defeito do instrumento, não do serviço |
| Critério único de alarme por p-valor e saída com duas leituras | **Problema real:** com faixas fixas, o PSI da produção (0,115) caía em "investigar", mas o teste de permutação mostrou que esse valor sai por acaso em 11% das vezes. As faixas ignoram o tamanho da amostra; o p-valor não. A confiança foi acrescentada porque o rótulo é pouco sensível quando os erros se espalham por muitas classes |
| Holm, intervalo de confiança do p95 e "sem evidência de mudança" | **Revisão externa** do relatório pronto: "sem mudança" afirmava mais do que um p alto permite; 6 testes sem correção inflavam o risco de falso alarme; o veredito do SLA usava só o valor pontual do p95. Corrigido sem mudar nenhum veredito, que agora fica defensável |

## 5. Limitações e recomendações

- **Medição otimista:** um pedido por vez, na mesma máquina (sem rede real e sem disputa de CPU). Com concorrência, o p95 sobe; na
  Parte 1, com 2 pedidos simultâneos, o `/metrics` indicava um p95 de cerca de 250 ms, ainda dentro do SLA. Um teste de carga com
  concorrência crescente (`--workers`) mostraria até onde o SLA se sustenta.
- **Latência depende da máquina:** os KS e PSI se reproduzem exatamente (no teste em clone limpo, `drift_ks_psi.csv` e as
  figuras de drift saíram idênticas byte a byte); os tempos, não: na mesma máquina, o p95 foi de 102,1 ms na coleta oficial e
  de 137,4 ms no clone limpo, ainda dentro do SLA.
- **Poucas fotos-fonte (7) e generalização:** cada pedido é sorteado de forma independente (uma foto ao acaso + variações ao
  acaso), então os testes são válidos para a pergunta "a distribuição gerada por estas receitas mudou?". Mas todos os pedidos
  derivam de só 7 cenas: as conclusões **não se generalizam** para fotos reais quaisquer, cuja diversidade é muito maior. Um
  conjunto curado maior tornaria a referência representativa.
- **Sem rótulos verdadeiros:** o monitoramento mede estabilidade das saídas, não acurácia. Para medir qualidade seria preciso uma
  amostra rotulada (ou, na simulação, comparar a classe de cada variação com a da foto original).
- **`mean_L` só enxerga brilho:** desfoque e compressão passam despercebidos; nitidez, contraste e histograma de luminância
  (já registrados ou deriváveis do log) cobririam isso.
- **Intervalos de confiança:** calculados para o p95. Para o D do KS e o PSI, o relatório usa p-valores; intervalos por bootstrap
  seriam um complemento possível.
- **Recomendações para monitoramento contínuo:** acompanhar a fatia de classes inesperadas ("outras", classes nunca vistas na
  referência) e de baixa confiança, que foi o sinal mais claro; usar janelas maiores (ex.: 1000 pedidos) para ganhar
  sensibilidade nas saídas; e, como os testes se repetem a cada janela, controlar falsos alarmes ao longo do tempo (por exemplo,
  exigir o alarme em janelas consecutivas ou usar Benjamini-Hochberg sobre as janelas).

## 6. Extra: dashboard interativo

`just dashboard` (http://localhost:8501) mostra o conteúdo deste relatório numa página interativa. Ela usa as mesmas funções
de `analysis/stats.py`: nenhum cálculo é repetido, então a página e o relatório não têm como divergir. A barra lateral permite
mudar o limite do SLA, o nível de significância α e a medida de tempo (cliente ou servidor); indicadores, intervalo do p95,
linha do SLA nos gráficos e vereditos são recalculados na hora. A página lê `results/dados_analise.csv` (os 900 pedidos já unidos
ao log, versionado), por isso abre direto num clone recém-baixado, sem o serviço e sem o log.

É um painel de **análise da coleta registrada**, não um sistema de monitoramento em tempo real: para acompanhar o serviço ao
vivo, os mesmos cálculos teriam de rodar periodicamente sobre janelas recentes do log.

![Dashboard: tempo de resposta](docs/figuras/dashboard_tempo.png)

![Dashboard: drift](docs/figuras/dashboard_drift.png)

Uso típico: ajustar o limite ao SLA real do serviço e ver se ele continua atendido (com 100 ms, por exemplo, o veredito vira
"INCONCLUSIVO", porque o limite cai dentro do intervalo do p95); ou mudar α para ver quão robusto é cada veredito (o `mean_L` da
produção continua com mudança significativa mesmo com α = 0,01, porque o p ajustado é 0,002).
