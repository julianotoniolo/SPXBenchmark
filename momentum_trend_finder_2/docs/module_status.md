# Estado dos módulos

Atualizado em 19/12/2026. Implementação, reprodução e eficácia financeira
são marcos diferentes. Não são atribuídos percentuais de conclusão.

| Módulo | Evidência preservada | Próxima pendência |
| --- | --- | --- |
| M01 - Data Quality and Source Verification | Auditor offline aplicado ao pacote GIR; integridade e cobertura inspecionadas | Conciliar lacunas, calendário independente, eventos, ajustes e metadados dos benchmarks |
| M02 - Baseline Reproduction | Referências registradas; pacote GIR localizado | Recuperar código/dados originais MTF e verificar condições de reprodução |
| M03 - Market Regime | Experimentos anteriores preservados | Demonstrar benefício consistente dos filtros e da exposição |
| M04 - Stock Selection and Relative Strength | Núcleo novo executável com oito critérios, RS experimental e testes sintéticos; perfil de pesquisa de 2013 separado dos baselines | Revisar convenções, universo do RS e fundamentos históricos antes dos backtests |
| M05 - VCP and Entry Optimization | Detector original preservado; calculadores MIT externos fixados e adaptador de comparação isolado, sem integração de ordens; testes sintéticos | Revisão assistida e primeiro confronto financeiro A/B registrados privadamente; rotulagem independente e validação temporal continuam pendentes |
| M06 - Exit and Portfolio Management | Núcleo de risco/saídas e motor cronológico integrados; diário de sinais, custos, caixa e posições conferido em dados inventados | Primeiro diagnóstico limitado preservado no acervo privado; ampliar validação e revisar eficácia financeira |
| M07 - Performance Lab | Experimentos anteriores e utilitário SPXBenchmark identificados | Primeiro A/B diagnóstico com controle de tendência/RS e filtro MIT; ampliar dados e reconciliar protocolo completo |
| M08 - Machine Learning | Ridge e Gradient Boosting já experimentados | Preservar resultados; eficácia preditiva ainda não demonstrada |

Nenhum módulo recebe certificação financeira integral nesta entrega.
A versão 0.6.0 acrescenta o adaptador e o primeiro diagnóstico histórico limitado,
com escopo, dados, regras e código congelados. Detalhes e resultados ficam
no acervo privado. Os baselines anteriores e seus parâmetros foram preservados;
os novos perfis de pesquisa não se tornam metodologia permanentemente aprovada.

Prioridade: cumprir os [cinco objetivos](research_objectives.md). O motor possui testes sintéticos e
um [adaptador de diagnóstico congelado](frozen_diagnostic.md). A primeira execução
limitada não conclui M01/M02, validação fora da amostra ou eficácia financeira.
O próximo experimento de controle e a revisão independente do detector precisam
de especificação anterior aos resultados. A programação de M04 já pode ser revisada
em [núcleo técnico](technical_screen.md), a de M05 em [VCP e entradas](vcp_entries.md),
e a de M06 em [risco e saídas](risk_exits.md).

A escolha MIT foi implementada em área isolada, com licença/atribuição e hashes
dos arquivos de origem preservados. O comparador não executa carteira; detalhes
em [referência MIT](mit_reference_comparison.md). Os testes somam 188, incluindo
16 novos do adaptador. Dados e resultados da comparação permanecem privados.

Após pedido explícito do usuário, a revisão dos gráficos foi seguida de um
[diagnóstico financeiro A/B MIT](mit_profitability.md), com código/dados/regras
congelados e resultados preservados no acervo privado. A revisão pela mesma IA
não foi tratada como verdade independente. Os testes somam 209, com 21 novos.
O novo stop comum é específico do ensaio e não altera os baselines.
