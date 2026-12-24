# Ranking de Reclamações do Banco Central: SQL analítico e estatística (2024 T3 a 2026 T3)

Sou Wdenildo Júnior, analista de dados no Recife. Este projeto analisa nove trimestres oficiais do Ranking de Reclamações do Banco Central do Brasil (BCB) para responder uma pergunta direta: **instituições menores realmente têm desempenho pior no índice, ou parte dessa diferença nasce da regra de publicação do próprio ranking?**

**[Abrir o painel interativo](https://wdenildo.github.io/reclamacoes-bancos-bcb/)**: gráfico de funil por porte, com filtros, tabela por faixa de clientes e concentração de volume, no computador ou no celular.

[![Prévia do painel interativo](site/previa.png)](https://wdenildo.github.io/reclamacoes-bancos-bcb/)

## Resposta direta

**O recorte publicado pelo BCB exagera a diferença entre bancos grandes e pequenos, mas o comportamento muda conforme a faixa de tamanho da base.**

No recorte oficial com índice publicado (**592 registros**, 140 instituições), as demais instituições parecem muito piores que o Top 15 (mediana de **73,39** contra **31,33**). Isso acontece em grande parte porque o BCB só publica o índice de Demais quando a instituição atinge **30 ou mais procedentes observadas** no trimestre, deixando de fora **1.101 registros** (incluindo 292 com zero procedentes extrapoladas e 97 que passam de 30 após extrapolação, mas têm até 29 observadas). Os únicos 2 registros com índice publicado e zero procedentes pertencem ao Top 15.

Quando incluímos **todos os 1.652 registros com clientes informados** (425 instituições), as medianas de Top 15 (**31,33**) e Demais (**33,75**) ficam próximas, mas a leitura real aparece em camadas:

- **Acima de 100 mil clientes:** as medianas ficam parecidas em todas as faixas (**30,09 a 34,27**), porém a taxa agregada (total de procedentes dividido pelo total de clientes) cai nas maiores bases (**93,72** em 100 mil a 1 M; **88,86** em 1 M a 10 M; **33,68** acima de 10 M).
- **Abaixo de 100 mil clientes:** o índice segue alto e muito instável (mediana de **442,48** abaixo de 10 mil clientes e **98,86** entre 10 mil e 100 mil). Um registro com 147 clientes e algumas dezenas de procedentes salta para milhares de pontos por efeito de denominador pequeno.
- **Ressalva essencial junto da resposta:** os arquivos do BCB só listam instituições que receberam reclamações no trimestre. Quem teve zero reclamações respondidas nem aparece na base, o que também infla os números nas faixas menores e impede afirmar que o porte, sozinho, causa menos reclamações.

| Faixa de clientes | Registros com clientes > 0 | Com índice publicado | % publicado | Mediana (todos com clientes > 0) | Mediana (só publicados) | Taxa agregada (/M) |
|---|---:|---:|---:|---:|---:|---:|
| `< 10 mil` | 317 | 14 | 4,4% | 442,48 | 42.587,11 | 5.747,31 |
| `10 mil a 100 mil` | 299 | 31 | 10,4% | 98,86 | 1.839,15 | 483,77 |
| `100 mil a 1 M` | 428 | 85 | 19,9% | 34,27 | 161,16 | 93,72 |
| `1 M a 10 M` | 414 | 284 | 68,6% | 30,09 | 66,93 | 88,86 |
| `> 10 M` | 194 | 178 | 91,8% | 30,11 | 31,47 | 33,68 |

## Contexto, público e decisão apoiada

Times de risco operacional, ouvidoria, compliance e pesquisa setorial acompanham o Ranking do BCB como termômetro de atendimento. Comparar índices brutos de bases de 10 mil clientes com bases de 100 milhões na mesma régua distorce a priorização.

O pipeline apoia três leituras práticas:
1. **Comparação por faixa de porte:** usar gráfico de funil com limites de controle em torno da taxa agregada do sistema (**43,61** procedentes extrapoladas por milhão de clientes) em vez de ranquear índices brutos sem controle de escala.
2. **Separação do viés de publicação:** incluir os registros sem índice publicado (abaixo de 30 procedentes observadas) antes de concluir que instituições menores têm desempenho pior.
3. **Priorização de volume:** em 2026 T3, as 10 instituições com maior volume concentram **55,9%** das reclamações procedentes extrapoladas, e as 20 maiores concentram **76,0%** (em 181 instituições com reclamações no trimestre).

## Metodologia oficial do Banco Central

Toda a modelagem segue a [Nota Técnica do Ranking de Reclamações do BCB (v1.0, 30/07/2024)](https://www.bcb.gov.br/content/meubc/Documents/nota-tecnica-reclamacoes-24.pdf) e a página oficial [Entenda o Ranking de Reclamações](https://www.bcb.gov.br/meubc/rankingreclamacoesentenda):

- **Critério para publicar o índice (pp. 5 e 6):** o **Top 15** reúne as 15 instituições com maior número de clientes (por isso os 2 registros com índice 0,0 e zero procedentes estão no Top 15, em 2024 T4 e 2025 T2). A listagem **Demais** inclui apenas instituições com **30 ou mais reclamações reguladas procedentes observadas** no trimestre. Os 97 registros de Demais que somam 30 ou mais procedentes após extrapolação continuam sem índice oficial porque ficaram entre 1 e 29 procedentes observadas.
- **Estimativa Estatística de Procedentes, EEP (p. 7):** o BCB analisa uma amostra das demandas respondidas no trimestre, calcula `p = procedentes analisadas / total analisadas` (incluindo canceladas após resposta) e extrapola para o total respondido (`N`): `EEP = p * N`. Em conglomerados, a EEP é a soma das EEPs individuais. Este projeto cobre **2024 T3 a 2026 T3** (9 trimestres, 1.693 registros, 2.346.607 reclamações respondidas e 487.949 procedentes extrapoladas).
- **Seleção da amostra (pp. 8 e 9):** amostragem aleatória simples dimensionada por distribuição binomial com `p = 0,5` (valor conservador) e os mesmos parâmetros `z` e `e` para todas as instituições no período.
- **Os 55 registros com `analisadas > respondidas`:** a Nota Técnica documenta esse carry-over na **p. 8, nota de rodapé 5**: *"Demandas respondidas no final do trimestre podem ser analisadas somente no trimestre seguinte"*, com compensação entre início e fim de trimestre e distorção muito pequena segundo simulações do BCB.

## Método estatístico, modelos de contagem e sensibilidade

1. **Testes não-paramétricos (recorte publicado vs todos com clientes informados):**
   - **Critério de grupo:** cada instituição entra como Top 15 ou Demais pela categoria em que aparece mais vezes somando todos os seus trimestres; se houver empate, vale a primeira em ordem alfabética. O mesmo critério vale nos dois recortes.
   - **Perfil de carteira da instituição:** o perfil mais frequente nos trimestres considerados; em empate, vale o primeiro em ordem alfabética. A mesma regra vale na view SQL `vw_piora_estrutural`, que antes usava `ANY_VALUE` e podia mudar de resultado entre execuções.
   - No recorte publicado (`n = 140` instituições): Top 15 (mediana **31,33**, `n = 22`) vs Demais (**73,39**, `n = 118`): Mann-Whitney `p = 0,00029`, Cliff's delta = **-0,488**; Spearman `log10(clientes)` vs índice = **-0,627** (`p = 1,15e-16`).
   - Em **todos os registros com clientes informados** (`n = 1.652`, 425 instituições): Top 15 (**31,33**, `n = 22`) vs Demais (**33,75**, `n = 403`): diferença de **-2,42 pontos** (Mann-Whitney `p = 0,442`; Cliff's delta = **-0,097**, desprezível); Spearman cai para **-0,071** (`p = 0,144`).
   - Perfil de carteira (exposição a crédito via SCR no recorte publicado): crédito intensivo (**76,59**, `n = 57`), carteira mista (**57,51**, `n = 22`) e contas/pagamentos (**36,82**, `n = 61`). Kruskal-Wallis global `H = 4,30` (`p = 0,116`) e contraste após correção de Holm-Bonferroni `p_Holm = 0,176` (não passa do limiar de 5%).
2. **Modelo de contagem Binomial Negativa (erro padrão agrupado por instituição):**
   - Correlacionar o índice (`procedentes / clientes`) com `clientes` gera acoplamento mecânico negativo pelo denominador comum. Modelar a contagem diretamente em função de `log(clientes)` com erro agrupado por instituição (tratando trimestres repetidos) testa diretamente se a elasticidade `beta` difere de 1 (proporcionalidade constante).
   - **Por que `beta` varia tanto entre recortes:**
     - **Todos com clientes > 0 (`n = 1.652`, 425 inst.):** `beta = 0,423` (IC 95% `[0,378; 0,468]`, `p < 0,0001` contra 1) nas extrapoladas e `beta = 0,353` (IC 95% `[0,302; 0,404]`) nas procedentes observadas. Esse valor baixo é puxado pelas micro-bases (`< 100 mil clientes`), que só aparecem no CSV quando tiveram reclamação no trimestre.
     - **Acima de 100 mil clientes (`n = 1.036`, 230 inst.):** removendo micro-bases, a elasticidade sobe para `beta = 0,802` (IC 95% `[0,671; 0,934]`, `p = 0,0032` contra 1), coerente com a queda da taxa agregada de 93,7 para 33,7 nas maiores bases.
     - **Recorte publicado (`n = 592`, 140 inst.):** `beta = 0,324` nas extrapoladas e `beta = 0,170` nas observadas. Esse `beta` é **enviesado para baixo** porque o corte oficial de 30 procedentes trunca a contagem na cauda inferior das instituições menores.
   - **Aviso sobre contagem extrapolada:** a EEP (`p * N`) é uma estimativa estatística, não uma contagem pura, e carrega variância da amostragem. Por isso, o modelo é repetido sobre procedentes observadas.

## Arquitetura do projeto

```
reclamacoes-bancos-bcb/
├── data/
│   ├── raw/                  # 9 CSVs oficiais do BCB (2024 T3 a 2026 T3) + manifest.json
│   ├── silver/               # reclamacoes_clean.parquet (tipos, chaves canônicas, perfis)
│   └── gold/                 # reclamacoes_bcb.duckdb + resumo_analitico.json
├── sql/
│   ├── 01_modelo_estrela.sql # dim_periodo, dim_instituicao e fato_reclamacao_trimestre
│   └── 02_analises_sql.sql   # 4 views analíticas (window functions, QoQ, MM4T, Pareto)
├── src/reclamacoes_bcb/
│   ├── ingest.py             # Download oficial do BCB + SHA-256 e modo --offline
│   ├── clean.py              # Padronização de nomes, cálculo de razões e perfis de carteira
│   ├── warehouse.py          # Execução do modelo estrela e views em DuckDB
│   ├── checks.py             # 12 checagens automatizadas de integridade e reconciliação
│   ├── stats.py              # Testes não-paramétricos, Binomial Negativa, sensibilidade e funil
│   └── cli.py                # Interface CLI (ingest, model, checks, stats, all)
├── tests/                    # 17 testes automatizados com pytest
└── site/                     # Painel interativo estático (HTML, CSS, JS, dados.json, dados.js)
```

## Qualidade de dados (12 checagens automatizadas)

Todas as 12 checagens em `src/reclamacoes_bcb/checks.py` passam sobre a base oficial:
- Grão único `(periodo_sk, instituicao_sk)` sem duplicidades e 0 chaves estrangeiras órfãs.
- **Reconciliação da fórmula oficial do índice:** **592/592 (100,0%)** dentro da tolerância de arredondamento de 1 unidade extrapolada documentada no FAQ do BCB.
- **Consistência de clientes:** **1.692/1.693 (99,94%)** atendem `clientes_total >= max(clientes_ccs, clientes_scr)`.
- **Carry-over entre trimestres:** **55/1.693 (3,25%)** têm `analisadas > respondidas`, dentro do comportamento documentado pela Nota Técnica do BCB (p. 8, nota de rodapé 5).

## Limitações e o que os dados não permitem concluir

1. **Ausência de instituições sem reclamações no trimestre:** o CSV do BCB registra apenas quem recebeu reclamações no período, elevando artificialmente as taxas observadas nas faixas pequenas.
2. **Amostragem e extrapolação:** a EEP é uma estimativa com erro amostral, não uma contagem exata.
3. **Sem inferência causal:** mesmo com elasticidade abaixo de 1 acima de 100 mil clientes, diferenças de mix de produto (consignado, cartão, conta digital) impedem atribuir a queda da taxa agregada apenas ao tamanho da base.
4. **Conglomerados:** mudanças societárias alteram a composição dos conglomerados ao longo dos trimestres (Nota Técnica, p. 6, nota de rodapé 3).

## Como reproduzir localmente

```bash
uv sync --dev
uv run python -m reclamacoes_bcb all --offline
uv run pytest -q
uv run ruff check src tests
```

O painel interativo está publicado em https://wdenildo.github.io/reclamacoes-bancos-bcb/. Para abrir localmente, abra `site/index.html` no navegador ou rode `python3 -m http.server 8000 --directory site`.

## Fonte e licença dos dados

Dados públicos abertos do [Banco Central do Brasil (Ranking de Reclamações)](https://dadosabertos.bcb.gov.br/) e metodologia da [Nota Técnica v1.0 (30/07/2024)](https://www.bcb.gov.br/content/meubc/Documents/nota-tecnica-reclamacoes-24.pdf). Código sob licença MIT.
