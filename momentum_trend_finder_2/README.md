# Momentum Trend Finder 2.0

Base inicial de pesquisa quantitativa, separada do utilitário SPXBenchmark
existente na raiz. Também houve uso histórico do nome Momentum Trader Finder.

O objetivo é investigar uma metodologia inspirada em SEPA/VCP, comparando
retorno e risco com SPY e QQQ. SPMO e FFTY são controles complementares.
Superioridade financeira é uma hipótese a testar.

Esta entrega contém a auditoria offline de M01 e os **núcleos executáveis de
M04, M05 e M06**: Trend Template, força relativa experimental, contrações,
pivô/volume, dimensionamento de posições e primitivas de saídas. Organiza M02 e preserva os
baselines anteriores do MTF e do Global Investment Radar.

Os perfis novos são rascunhos de pesquisa. O programa explica candidaturas,
reserva risco e caixa hipotéticos e verifica saídas com cronologia explícita.
Não envia ordens. O motor cronológico possui testes sintéticos e um adaptador
para [diagnóstico histórico congelado](docs/frozen_diagnostic.md), condicionado
a dados, escopo, código e regras identificados por hashes. Não há otimização
automática nem liberação geral para pesquisa de desempenho. O trabalho segue
os [cinco objetivos prioritários](docs/research_objectives.md).

## Executar os testes

Python 3.10 ou superior; somente a biblioteca padrão é necessária.

```bash
cd momentum_trend_finder_2
python -m unittest discover -s tests -v
```

## Conferir o exemplo sintético

```bash
python -m mtf2 audit-prices examples/synthetic/prices.csv \
  --start 2024-01-02 --as-of 2024-01-04 \
  --calendar examples/synthetic/sessions.csv \
  --metadata examples/synthetic/metadata.json
```

Os valores do exemplo foram inventados para testar o programa. Não são preços
de mercado, sinais de compra ou resultados de backtest.

## Auditar um snapshot local

Use CSV UTF-8 com colunas `date,open,high,low,close,volume` e datas
`YYYY-MM-DD`. Declare explicitamente o início e fim do snapshot, incluindo
eventual aquecimento. O calendário de referência usa a coluna `date`.

```bash
python -m mtf2 audit-prices private/prices.csv \
  --start 2020-01-02 --as-of 2024-12-31 \
  --calendar private/sessions.csv --metadata private/metadata.json \
  --output outputs/data_audit.json
```

O programa verifica hashes, datas, duplicatas, ordenação, OHLC, números finitos,
volume e correspondência com as sessões fornecidas. Não ordena, preenche,
ajusta nem sobrescreve os insumos. Datas fora da janela são erros.

| Estado | Significado | Código de saída |
| --- | --- | --- |
| PASS | Checagens de estrutura e declarações atendidas | 0 |
| FAIL | Erro detectado no snapshot, calendário ou integridade | 1 |
| INCOMPLETE | Falta calendário, metadados ou revisão declarada | 2 |

Erros de uso e de acesso aos arquivos também saem com código 2. Avisos, como
volume zero, exigem interpretação. Um PASS **não certifica economicamente os
dados**, não demonstra ausência integral de vieses e não libera backtests.
Os relatórios mantêm `economic_certification=false` e
`strategy_evaluation_performed=false`.

Para dados de mercado, documente a evidência das revisões de composição
histórica, eventos, ajustes e disponibilidade temporal. O verificador confere
essas declarações, mas não valida sozinho seu conteúdo econômico.

## Executar a seleção técnica sintética

```bash
python examples/synthetic/generate_screen.py outputs/synthetic_screen
python -m mtf2 screen-universe outputs/synthetic_screen/panel.csv \
  --as-of 2024-02-23 \
  --calendar outputs/synthetic_screen/sessions.csv \
  --universe outputs/synthetic_screen/universe.json \
  --profile configs/minervini_2013_research_draft.json \
  --output outputs/synthetic_screen/screen.json
```

O exemplo inventado seleciona `LEADER` tecnicamente e rejeita `FLAT` e
`DECLINE`. Cada ação tem oito critérios e valores calculados. O ranking usa
percentis de retorno no universo informado e **não é o rating do IBD**.
Os hashes dos insumos e o perfil acompanham a saída. O resultado de seleção
não é um sinal de compra. Veja [contrato, fórmulas e limitações](docs/technical_screen.md).

## Conferir VCP e entradas experimentais

```bash
python examples/synthetic/generate_vcp.py outputs/synthetic_vcp
python -m mtf2 scan-setups outputs/synthetic_vcp/panel.csv \
  --as-of 2024-02-23 \
  --calendar outputs/synthetic_vcp/sessions.csv \
  --universe outputs/synthetic_vcp/universe.json \
  --profile configs/minervini_2013_research_draft.json \
  --vcp-profile configs/vcp_geometry_research_draft.json \
  --output outputs/synthetic_vcp/setups.json
```

O exemplo inventado tem três contrações sucessivas, secagem de volume e
rompimento observado após o fechamento. A formação e o pivô são fixados na
sessão anterior. `LEADER` fica como candidatura para revisão da próxima sessão;
nenhuma execução é presumida. A detecção geométrica ainda requer validação
independente com gráficos reais. Veja [regras, cronologia e limites de M05](docs/vcp_entries.md).

## Dimensionamento, custos e saídas

O comando `plan-entries` recebe a saída M04/M05, um snapshot de carteira, prioridade
conhecida no fechamento e aberturas da próxima sessão. Calcula quantidades
inteiras com stop estrutural, custos, caixa, peso, exposição, risco agregado
e limite de posições. Cada candidatura reserva orçamento antes da próxima.
Não altera a conta ou presume que a compra aconteceu.

As primitivas de saída tratam gaps, stop/alvo na mesma barra, trailing para a
sessão seguinte e alocação de custos em vendas parciais. Os valores monetários
usam `Decimal`. São hipóteses de pesquisa, sem garantia de preenchimento ou
perda máxima. A demonstração integrada e o contrato dos insumos estão em
[M06: risco, posições e saídas](docs/risk_exits.md).

## Verificar a integração cronológica

`simulate-synthetic` conecta sinais de fechamento, planos da abertura seguinte,
saídas e marcações em um diário de carteira. Só aceita fixtures identificadas
como inventadas. Conserva o prefixo resolvido quando falta dado ou cronologia,
sem presumir o resultado da sessão incompleta. Os passos para reproduzir a
compra, atualização de stop e gap fictícios estão em
[motor cronológico](docs/chronological_engine.md).

## Auditar o pacote GIR arquivado

```bash
python -m mtf2 audit-gir-archive private/gir_entry02.zip \
  --output outputs/gir_archive_audit.json
```

Para conferir a identidade contra um registro anterior, acrescente
`--expected-sha256` seguido do hash já registrado para o ZIP. Sem esse registro,
a identidade permanece pendente. Não use o hash recalculado de um arquivo
desconhecido como se fosse uma referência independente anterior.

O comando confere os recibos congelados e os dados presentes no arquivo.
Separa ausência de cotação na grade de ausência em dias de participação no
universo histórico. Audita benchmarks no snapshot completo e, separadamente,
na janela de pesquisa já declarada no protocolo arquivado. Não executa ou
importa os programas incluídos no ZIP. Os detalhes estão em
[Auditoria de arquivos GIR](docs/archive_audit.md).

O programa foi aplicado ao pacote de pesquisa disponível. A inspeção
registrou integridade dos arquivos e pendências de qualidade econômica.
Os dados e relatórios detalhados dessa execução permanecem no acervo privado.

## Próximas referências

- [Project Brief](docs/project_brief.md)
- [Estado dos oito módulos](docs/module_status.md)
- [Inventário de fontes](docs/source_inventory.md)
- [Preparação da reprodução](docs/baseline_reproduction.md)
- [Auditoria de arquivos GIR](docs/archive_audit.md)
- [Núcleo de seleção técnica e sequência até backtesting](docs/technical_screen.md)
- [VCP, pivô e observação de entradas](docs/vcp_entries.md)
- [Risco, posições e saídas](docs/risk_exits.md)
- [Preparação para o motor de carteira e backtesting](docs/backtest_readiness.md)
- [Motor cronológico integrado em dados inventados](docs/chronological_engine.md)
- [Cinco objetivos específicos prioritários](docs/research_objectives.md)
- [Registro de referências](registry/baselines.json)

Os documentos públicos são resumos operacionais. Os materiais privados
permanecem no acervo de pesquisa, com seus resultados e versões preservados.

## Comparar a referência MIT de VCP

O usuário escolheu os calculadores VCP do TraderMonty como referência externa.
A versão e a atribuição MIT estão em [third_party/tradermonty_vcp](third_party/tradermonty_vcp/README.md).
O experimento [de comparação offline](docs/mit_reference_comparison.md) reutiliza
classificações históricas congeladas e observa os descritores externos no mesmo
fechamento de formação. Não altera o motor nem calcula retornos de carteira.
O pacote `mtf2` da versão 0.6.0 e os quatro perfis permanecem preservados.

A etapa posterior, solicitada pelo usuário após a revisão dos gráficos, está
em [diagnóstico financeiro MIT A/B](docs/mit_profitability.md). Ela usa recibo
próprio e regras comuns de risco/custos, separadas dos baselines congelados.
