# Preparação para integrar e testar a carteira

Atualizado em 18/12/2026. M04, M05 e o primeiro núcleo M06 estão programados.
Isso permite avançar na integração de software, sem declarar a estratégia
financeiramente validada ou recuperar por suposição o MTF 1.0 original.

| Condição | Situação e evidência exigida |
| --- | --- |
| Código dos componentes | Implementado e testado com dados inventados; ainda falta o motor cronológico completo de carteira |
| Especificação | Perfis de tendência, VCP e risco em rascunho; hashes registrados |
| Revisão metodológica | Pendente para tolerâncias, RS/universo, entradas, saídas, prioridades e exposição |
| Dados M01 | Calendário, fontes, ajustes, universo, eventos e benchmarks precisam de verificação econômica |
| Baseline M02 | Código/dados originais e convenções ainda precisam de identificação e reconciliação |
| Execução | Modelo de gaps e ambiguidades programado; liquidez, ticks, arredondamento e eventos ainda não certificados |
| Comparação M07 | Período, custos, capital e contabilização comparáveis com SPY/QQQ; SPMO/FFTY conforme disponibilidade validada |
| Validação temporal | Hipóteses e critérios congelados antes dos novos resultados; separar reprodução, testes históricos e evidência prospectiva |

O próximo avanço de programação é ligar os componentes em ordem temporal e
verificar caixa, quantidades, reservas, preços disponíveis e saídas com cenários
sintéticos. Não há comando de backtest de mercado nesta versão. Alterar um
campo JSON para `true` não cria nem autoriza um executor.

O registro em `registry/research_spec_draft.json` documenta o que existe e o
que ainda precisa de decisão. As referências e bloqueios dos estudos antigos
em `registry/baselines.json` continuam preservados. A configuração usada para
demonstrar o software não substitui o protocolo aprovado de comparação.
