# Preparação para integrar e testar a carteira

Atualizado em 18/12/2026. M04, M05 e o primeiro núcleo M06 estão programados.
Isso permite avançar na integração de software, sem declarar a estratégia
financeiramente validada ou recuperar por suposição o MTF 1.0 original.

| Condição | Situação e evidência exigida |
| --- | --- |
| Código dos componentes | M04/M05/M06 e motor cronológico integrados e verificados em dados inventados; adaptador de diagnóstico limitado condicionado a congelamentos verificáveis |
| Especificação | Perfis de tendência, VCP e risco em rascunho; hashes registrados |
| Revisão metodológica | Pendente para tolerâncias, RS/universo, entradas, saídas, prioridades e exposição |
| Dados M01 | Calendário, fontes, ajustes, universo, eventos e benchmarks precisam de verificação econômica |
| Baseline M02 | Código/dados originais e convenções ainda precisam de identificação e reconciliação |
| Execução | Modelo de gaps e ambiguidades programado; liquidez, ticks, arredondamento e eventos ainda não certificados |
| Comparação M07 | Período, custos, capital e contabilização comparáveis com SPY/QQQ; SPMO/FFTY conforme disponibilidade validada |
| Validação temporal | Hipóteses e critérios congelados antes dos novos resultados; separar reprodução, testes históricos e evidência prospectiva |

A integração registra e verifica caixa, quantidades, reservas, preços e saídas
em ordem temporal. O comando sintético permanece restrito a dados inventados.
A versão 0.6.0 acrescenta `run-diagnostic`, com as verificações descritas em
[diagnóstico congelado](frozen_diagnostic.md). Dados, perfis e execução são
congelados antes dos sinais/resultados; não há autorização geral de otimização.
O primeiro ensaio limitado está preservado no acervo privado. Isso não fecha
as pendências da base global, da referência original ou da validação financeira.

O registro em `registry/research_spec_draft.json` documenta o que existe e o
que ainda precisa de decisão. As referências e bloqueios dos estudos antigos
em `registry/baselines.json` continuam preservados. A configuração usada para
demonstrar o software não substitui o protocolo aprovado de comparação.

O roteiro de cinco objetivos está em [objetivos prioritários](research_objectives.md).
