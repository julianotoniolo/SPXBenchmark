# M06 — posições, risco, saídas e contabilização

Implementação de pesquisa da versão 0.4.0, em 18/12/2026. Os módulos `risk.py`,
`plans.py` e `exits.py` dimensionam candidaturas e verificam eventos hipotéticos
de saída. Não enviam ordens, alteram contas ou executam backtests de mercado.
Os parâmetros permanecem em rascunho e os baselines anteriores são preservados.

## Dimensionamento por risco

O stop inicial é a mínima estrutural da contração final identificada por M05.
Não se aproxima esse stop artificialmente para fazer a operação caber no risco.
Na abertura seguinte, o programa rejeita preço abaixo/igual ao pivô, extensão
excessiva e distância estrutural maior que o limite declarado. A extensão é
conferida também depois do slippage de compra.

O perfil ilustrativo declara 0,5% do patrimônio por operação, peso individual
de até 10%, exposição bruta até 100%, risco agregado planejado até 3%, dez
posições e distância inicial até 8%. São parâmetros experimentais explícitos,
não recomendações pessoais ou regras aprovadas do protocolo de benchmarks.
O alvo está desativado por padrão explícito (`null`); o trailing ilustrativo
é 10%, atualizado somente depois do fechamento. Uma variante com alvo deve
declarar seu múltiplo de risco de preço. Não há parcial automática implícita.

O patrimônio de referência é caixa mais posições marcadas no fechamento
anterior. As quantidades inteiras respeitam simultaneamente:

| Restrição | Cálculo |
| --- | --- |
| Risco por operação | Orçamento dividido pela perda modelada por ação, incluindo custos dos dois lados |
| Caixa | Débito de compra com comissão e custo fixo |
| Peso individual | Notional de entrada em relação ao patrimônio de referência |
| Exposição bruta | Espaço restante após posições e reservas já propostas |
| Risco agregado | Espaço restante após risco das posições e reservas já propostas |
| Quantidade de posições | Posições existentes mais reservas anteriores |
| Identidade | Nenhuma adição ao mesmo instrumento ou a outra classe do mesmo emissor |

O risco aberto das posições mede a diferença entre a marcação atual e o valor
líquido de saída modelado no stop. O risco de uma nova compra inclui seus custos
de entrada e saída. Não é uma estimativa de VaR, correlação ou perda extrema.

As candidaturas são processadas em prioridade explicitamente declarada no
fechamento do sinal. Cada proposta reserva caixa, notional, risco e uma vaga,
sem alterar a conta original. Não se reutiliza o mesmo orçamento para aprovar
várias compras isoladamente. Se faltar a abertura de uma candidatura, as
posteriores ficam pendentes; não se pula uma prioridade desconhecida.

Os limites usam patrimônio e marcações congelados no fechamento anterior.
Gaps das posições existentes podem mudar a exposição efetiva na abertura.
O futuro motor de carteira precisará tratar essa reavaliação explicitamente.
Uma posição com saída pendente ou stop já ultrapassado bloqueia novas reservas
até que o evento seja resolvido.

## Custos e valores monetários

`Decimal` preserva os cálculos monetários sem conversão binária dos valores
de entrada. A comissão é proporcional ao notional mais taxa fixa por ordem.
O slippage de mercado aumenta a compra e reduz a venda. O risco inicial usa
a compra com custos menos a venda líquida modelada no stop. A quantidade é
arredondada para baixo e os totais efetivos são novamente conferidos.

O perfil de demonstração contém 10 bps de comissão, 5 bps de slippage e taxa
fixa zero. Esses valores não são uma tabela de corretora nem uma atualização
dos custos dos estudos antigos. Não há arredondamento específico de corretora,
ticks, execução parcial por liquidez, impostos, câmbio ou alavancagem.

O planejamento nominal exige preços e níveis estruturais em base `raw`, com
moeda explicitamente igual. Um proxy de retorno total não pode ser tratado
como preço nominal de compra/venda sem conciliar quantidades e eventos. Essa
verificação não certifica a origem dos dados ou resolve eventos corporativos.

## Saídas e cronologia

O observador de uma barra recebe os níveis conhecidos anteriormente e um
calendário explícito. Não permite pular ou repetir sessões sem resolver o estado.
Uma posição nova sem barra processada só pode alegar a entrada explicitamente
modelada na abertura daquele dia, com preço e custo correspondentes.

| Evento observado | Tratamento hipotético |
| --- | --- |
| Decisão de saída tomada no fechamento anterior | Abertura atual com custos de mercado |
| Abertura no stop ou abaixo dele | Abertura com slippage; não força preenchimento no stop |
| Stop atingido no intradiário | Stop anterior com slippage modelado |
| Alvo opcional atingido | Preço limite declarado, sem melhoria favorável presumida |
| Stop e alvo atingidos na mesma barra, sem ordem revelada pela abertura | `INCOMPLETE`, sem escolher o resultado favorável ou inventar lucro |
| Volume zero | Evento não resolvido; não há preenchimento ou avanço artificial do estado |
| Trailing calculado ao fechamento | Só pode valer na sessão seguinte |
| Novo nível de trailing já acima do fechamento | Agenda saída para a abertura seguinte; não vende retroativamente naquele nível |
| Invalidação de tendência fornecida ao fechamento | Agenda saída para a abertura seguinte |

O trailing implementado é uma convenção de decisão após o fechamento, não a
réplica de uma ordem móvel contínua da corretora. O stop nunca é alargado por
essa atualização. A máxima do dia não pode criar um stop que supostamente teria
sido executado numa mínima ocorrida antes. A SEC explica que o stop dispara
uma ordem de mercado e não garante o preço de execução; ordens limitadas
também podem não ser executadas. [Fonte primária](https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins/investor-bulletins-15).

Os preenchimentos são hipóteses simplificadas para testar o programa. Mesmo
uma barra que cruza um limite não prova fila, liquidez ou preenchimento integral.
O modelo ainda precisa de verificação antes de qualquer uso financeiro.

## Vendas parciais e conservação de caixa

`close_lot` calcula venda total ou de quantidade explicitamente fornecida.
Distribui o custo de entrada proporcionalmente às ações vendidas, conserva
o custo residual e impede vender mais ações do que restam. O lucro líquido é
o resultado de preço menos custos de entrada alocados e custos de saída.
A política de quando realizar uma parcial não está definida por essa função.
Ela também não escolhe a ordem intradiária entre várias vendas.

## Demonstração integrada

Tudo neste exemplo é inventado, incluindo o caixa de 100.000 e as aberturas:

```bash
python examples/synthetic/generate_risk.py outputs/synthetic_risk
python -m mtf2 scan-setups outputs/synthetic_risk/panel.csv \
  --as-of 2024-02-23 \
  --calendar outputs/synthetic_risk/sessions.csv \
  --universe outputs/synthetic_risk/universe.json \
  --profile configs/minervini_2013_research_draft.json \
  --vcp-profile configs/vcp_geometry_research_draft.json \
  --output outputs/synthetic_risk/setups.json
python -m mtf2 plan-entries outputs/synthetic_risk/setups.json \
  --portfolio outputs/synthetic_risk/portfolio.json \
  --openings outputs/synthetic_risk/openings.csv \
  --calendar outputs/synthetic_risk/sessions.csv \
  --risk-profile configs/risk_execution_research_draft.json \
  --output outputs/synthetic_risk/plans.json
```

O exemplo resulta em proposta de 73 ações: abertura 98,5, preço modelado
98,54925, stop estrutural 92, débito 7.201,28934525 e perda planejada até o
stop de 495,35998725, considerando os custos declarados. Não houve compra ou
garantia de perda máxima. Valores completos ficam na saída; não se exibem
centavos arredondados como se fossem a precisão do modelo.

O snapshot declara caixa, posições, moeda, base de preço, fonte, disponibilidade
e prioridade por identidade/emissor. Aberturas CSV contêm exatamente
`date,symbol,security_id,currency,open`, sem máxima, mínima ou fechamento futuros.
O calendário deve ser o mesmo arquivo congelado pelo M04/M05 e incluir a
próxima sessão. Moeda ausente no universo deve ser declarada e a análise
refeita; não é inferida do ticker. O relatório identifica os cinco insumos por
SHA-256 e mantém `portfolio_mutated=false` e `execution_assumed=false`.

## Próxima etapa

O [motor cronológico](chronological_engine.md) foi integrado e suas transições
verificadas com cenários sintéticos. Ainda faltam política definitiva de saídas/parciais,
exposição adaptativa, regime, decisões sobre IPOs/universo de RS, validação
independente de VCP, eventos corporativos e dados verificados. O registro
[da especificação em rascunho](../registry/research_spec_draft.json) mantém
backtests de mercado desabilitados até a revisão das condições.
