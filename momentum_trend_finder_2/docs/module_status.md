# Estado dos módulos

Atualizado em 18/12/2026. Implementação, reprodução e eficácia financeira
são marcos diferentes. Não são atribuídos percentuais de conclusão.

| Módulo | Evidência preservada | Próxima pendência |
| --- | --- | --- |
| M01 - Data Quality and Source Verification | Auditor offline aplicado ao pacote GIR; integridade e cobertura inspecionadas | Conciliar lacunas, calendário independente, eventos, ajustes e metadados dos benchmarks |
| M02 - Baseline Reproduction | Referências registradas; pacote GIR localizado | Recuperar código/dados originais MTF e verificar condições de reprodução |
| M03 - Market Regime | Experimentos anteriores preservados | Demonstrar benefício consistente dos filtros e da exposição |
| M04 - Stock Selection and Relative Strength | Núcleo novo executável com oito critérios, RS experimental e testes sintéticos; perfil de pesquisa de 2013 separado dos baselines | Revisar convenções, universo do RS e fundamentos históricos antes dos backtests |
| M05 - VCP and Entry Optimization | Detector experimental de contrações integrado a M04, pivô congelado em t-1 e confirmação de volume em t; testes sintéticos | Validar parâmetros e classificação com gráficos rotulados de forma independente |
| M06 - Exit and Portfolio Management | Núcleo de risco/saídas e motor cronológico integrados; diário de sinais, custos, caixa e posições conferido em dados inventados | Rever dados e hipóteses para o primeiro diagnóstico; eficácia financeira não demonstrada |
| M07 - Performance Lab | Experimentos anteriores e utilitário SPXBenchmark identificados | Reconciliar referências e convenções dos benchmarks |
| M08 - Machine Learning | Ridge e Gradient Boosting já experimentados | Preservar resultados; eficácia preditiva ainda não demonstrada |

Nenhum módulo recebe certificação financeira integral nesta entrega.
Não houve novo backtest, replay ou treinamento. Os parâmetros dos baselines
anteriores foram preservados. O novo perfil técnico de pesquisa está em
rascunho e não significa aprovação de alteração metodológica.

Prioridade: cumprir os [cinco objetivos](research_objectives.md). O motor foi
integrado em cenários sintéticos; fechar dados e regras do primeiro diagnóstico
é a próxima pendência do objetivo 1. Revisar os perfis e o detector M05 antes do ensaio
com dados e referência verificados. A programação de M04 já pode ser revisada
em [núcleo técnico](technical_screen.md), a de M05 em [VCP e entradas](vcp_entries.md),
e a de M06 em [risco e saídas](risk_exits.md).
