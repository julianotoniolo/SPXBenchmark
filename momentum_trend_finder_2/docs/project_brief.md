# Project Brief - MTF 2.0

Data: 18/12/2026. Rascunho operacional para a organização do desenvolvimento;
não substitui o Project Brief anterior nem representa aprovação de método novo.

## Problema e objetivo

Transformar os experimentos do Momentum Trend Finder 1.0 e do Global
Investment Radar em uma base rastreável, na qual cada resultado corresponda
a código, dados, parâmetros e regras de execução identificados.

Investigar se a estratégia consegue superar SPY e QQQ em retorno absoluto e
ajustado ao risco, após custos. Manter SPMO e FFTY como referências adicionais,
inclusive quando controles simples superarem a estratégia pesquisada.

## Entrega atual

Verificadores de snapshots OHLCV e pacotes GIR, mais o primeiro núcleo de seleção
técnica do novo algoritmo: médias, extremos anuais, Trend Template e força
relativa experimental. A seleção explica resultados individuais em uma data;
foi verificada somente com exemplos sintéticos e cálculos independentes.
Os perfis novos são rascunhos explícitos, separados dos baselines anteriores.

M05 foi integrado: extremos confirmados com atraso conhecido, contrações
sucessivas, pivô congelado na sessão anterior, secagem e expansão de volume.
O resultado é uma candidatura observada ao fechamento para revisão da próxima
sessão. Não há execução intradiária presumida. O detector requer validação
independente com gráficos reais; testes sintéticos verificam a implementação.

M06 acrescenta dimensionamento por stop estrutural e custos, reservas sequenciais
de caixa/risco, limites de posição/emissor e primitivas de saídas. Gaps não são
preenchidos artificialmente no stop, conflitos stop/alvo ficam sem resultado
inventado e trailing calculado ao fechamento só pode atuar na sessão seguinte.
O núcleo foi verificado com cenários inventados, com verificação sintética de entradas e saídas.

Na versão 0.5.0, o motor cronológico conecta esses componentes e registra sinais,
planos, entradas, saídas, caixa e posições por sessão em dados inventados.
O usuário adotou cinco objetivos: primeiro diagnóstico, controles simples,
origem do resultado, estabilidade e acompanhamento prospectivo congelado.
Esse roteiro organiza o trabalho sem substituir os oito módulos originais.

A auditoria de entrada foi aplicada ao pacote GIR arquivado, com resultados
detalhados preservados no acervo privado e pendências explícitas. O benchmark
legado da raiz permanece uma referência separada.

## Diretrizes preservadas

- Mesmo capital inicial, intervalo temporal e contabilização comparável.
- Protocolo de validação aprovado em 15/12/2026 preservado; íntegra pendente
  de recuperação. Custos de estudos anteriores não viram padrões permanentes.
- Examinar survivorship bias, look-ahead, vazamento e sobreajuste.
- Distinguir reprodução, validação temporal e acompanhamento prospectivo.
- Registrar resultados positivos e negativos e evitar repetir estudos sem motivo.
- Aprovação humana para alterações metodológicas relevantes.
- Nenhuma execução automática de ordens financeiras.

## Separação de funções

MTF 2.0: pesquisa e validação. GIR: inteligência de mercado e eventual aplicação
dos componentes validados. GitHub: versionamento, revisão e rastreabilidade.
Uma futura aplicação como agente depende do amadurecimento dessa base.

## Condições para a próxima etapa

Recuperar fontes e configurações originais, conferir a qualidade dos dados,
reconciliar divergências documentais e identificar a referência exata a repetir.
Essa preparação não está concluída apenas porque o verificador foi implementado.
O desenvolvimento do núcleo pode avançar enquanto essa preparação ocorre.
A versão 0.6.0 mantém os quatro perfis numéricos e acrescenta um
[adaptador congelado](frozen_diagnostic.md). O primeiro diagnóstico limitado
foi registrado privadamente, sem substituir a reprodução do MTF 1.0 ou
certificar dados/eficácia para pesquisa geral. M01/M02 continuam pendentes
fora do recorte verificado; controles e revisão do detector precisam de
especificação anterior a novas execuções. Detalhes em [núcleo técnico](technical_screen.md),
[VCP e entradas](vcp_entries.md), [risco e saídas](risk_exits.md) e
[preparação do backtesting](backtest_readiness.md).
O foco completo está nos [cinco objetivos](research_objectives.md).
