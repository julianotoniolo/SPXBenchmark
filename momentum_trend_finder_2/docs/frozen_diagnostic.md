# Diagnóstico histórico com regras congeladas

A versão 0.6.0 acrescenta um adaptador para um ensaio operacional limitado.
Os quatro perfis numéricos existentes permanecem idênticos. O usuário autorizou
fechar o motor e o primeiro diagnóstico, com dados conferidos e regras congeladas.
Essa entrega não substitui os baselines ou o protocolo de comparação aprovado,
cuja íntegra ainda precisa ser recuperada.

## Antes da execução

O pacote privado identifica período, aquecimento, capital, moeda, coorte fixa,
prioridade, custos, saídas, eventos e limitações. Um primeiro hash congela dados
e perfis antes de calcular sinais; um segundo congela o código e a política de
incerteza antes de executar a carteira. A função verifica esses hashes, todos os
arquivos Python do pacote, calendário, painel completo por ativo, identidades,
universos e ausência de eventos nas ações. Hash confirma identidade do arquivo;
não certifica sua qualidade econômica.

Sinais VCP indefinidos não geram entrada e ficam registrados. A política
`no_entry_and_log` consta do congelamento de execução. Dados de tendência/RS
incompletos, barras faltantes de posições e execução stop/alvo ambígua continuam
interrompendo a carteira. O comando sintético mantém sua política original de
interromper screens incompletos. Não se altera o detector nem suas tolerâncias.

## Contabilidade e comparação

Sinais de fechamento permitem planos somente na abertura seguinte. Orçamento
usa patrimônio anterior; vendas do mesmo dia não financiam compras. Posições
finais são marcadas no fechamento, sem liquidação forçada. Não há juros do caixa,
tributos, alavancagem, câmbio ou execução automática de parciais.

SPY e QQQ recebem o mesmo capital e custos de compra, com quantidades inteiras
e caixa residual. Distribuições são direitos a receber na data ex, sem presumir
data de pagamento nem reinvestimento. Portanto, esta curva não é o Total Return
publicado pelo emissor com reinvestimento. A convenção é explícita e pertence
ao diagnóstico; não é uma reconstrução do protocolo anterior.

Métricas usam a curva incluindo o capital inicial: retorno acumulado, CAGR com
252 sessões por ano, Sharpe amostral e Sortino com taxa livre de risco/meta zero,
drawdown máximo e diferença de retorno contra os controles. Razões indefinidas
ficam nulas. Uma execução incompleta não recebe métricas de período completo.

## Executar um pacote já conferido

```bash
python -m mtf2 run-diagnostic private/execution_freeze.json \
  --expected-sha256 HASH_CONFERIDO_ANTES_DA_EXECUCAO \
  --output outputs/diagnostic.json
```

O comando recusa sobrescrever qualquer saída existente. Dados, plano, auditoria,
hashes privados e resultados ficam fora deste repositório público. Somente os
testes inventados, o código genérico e as convenções operacionais são publicados.

Um piloto reduzido e retrospectivo não resolve viés de seleção/sobrevivência,
não é validação fora da amostra, não reproduz o MTF 1.0 sem seus notebooks e
não demonstra superioridade sobre benchmarks. Os relatórios preservam essas
limitações e eventuais resultados nulos ou negativos.
