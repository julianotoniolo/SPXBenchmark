# Cinco objetivos específicos prioritários

Adotados pelo usuário em 18/12/2026. Este roteiro organiza os oito módulos
existentes; não os renumera nem altera o protocolo de benchmarks aprovado.
As decisões metodológicas relevantes continuam sujeitas à revisão humana.

| Objetivo | Entrega e critério de conclusão | Estado atual |
| --- | --- | --- |
| 1. Fechar o motor e o primeiro backtest diagnóstico | Motor cronológico verificável, dados e regras congelados, operações e curva de patrimônio rastreáveis | Motor testado e primeiro diagnóstico histórico limitado preservado privadamente; validação econômica e reprodução original continuam pendentes |
| 2. Comparar controles simples | Tendência/RS, versão com VCP, SPY e QQQ, com convenções explícitas e risco/custos comparáveis | Primeiro confronto retrospectivo A/B com referência MIT executado sob regras congeladas; resultados privados, sem conclusão fora da amostra |
| 3. Examinar a origem do resultado | Separar contribuição de seleção, exposição ao mercado, concentração, custos e saídas | Registro de operações/caixa disponível no motor sintético; atribuição empírica ainda pendente |
| 4. Verificar estabilidade | Períodos, critérios e análises de sensibilidade predefinidos, contabilizando todas as variantes | Planejado; histórico GIR já examinado não será chamado de evidência prospectiva nova |
| 5. Acompanhar prospectivamente uma versão congelada | Regra/versionamento fixados antes das observações futuras, registro de sinais e decisões sem ordens automáticas | Posterior à seleção e revisão da versão; nenhum acompanhamento agendado ou iniciado nesta entrega |

## Prioridade imediata

O objetivo 1 recebeu um primeiro ensaio operacional limitado, condicionado a
[congelamentos de dados, regras e código](frozen_diagnostic.md). Seus dados e
resultados permanecem privados. Isso não certifica a base global, reproduz o
MTF 1.0 ou demonstra benefício econômico. O objetivo 2 recebeu um primeiro confronto com controle de tendência/RS,
após revisão assistida dos gráficos e congelamento das regras experimentais.
A revisão independente e a ampliação temporal/universal continuam pendentes. O ensaio concluído não constitui liberação financeira geral.

Não se adicionam ML, agente ou novos filtros por padrão enquanto esse ciclo
inicial não tiver produzido uma decisão verificável. Experimentos posteriores
devem indicar a hipótese, o componente alterado, as condições de aprovação ou
rejeição e a justificativa para usar novamente uma amostra já examinada.

## Comparações e decisões

Um controle de tendência/RS precisa de uma regra de entrada e referência de
stop explicitamente definidas para permitir a comparação com VCP. Essa regra
não será inventada após observar qual versão ganhou. Custos, risco, saídas,
capital e tratamento do caixa precisam ser descritos antes do experimento.

Cada relatório deverá mostrar retorno absoluto e ajustado ao risco, custos,
operações, exposição e limitações. Melhor retorno com risco muito maior não
receberá a mesma interpretação de uma melhoria simultânea. Resultados negativos
e módulos sem benefício permanecem registrados.

Referências de trabalho: [motor cronológico](chronological_engine.md),
[condições do backtesting](backtest_readiness.md) e
[especificação em rascunho](../registry/research_spec_draft.json).

O confronto financeiro MIT é descrito em [diagnóstico A/B](mit_profitability.md).
Ele não substitui os resultados antigos nem representa busca de parâmetros.
