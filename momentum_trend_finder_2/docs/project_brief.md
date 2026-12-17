# Project Brief - MTF 2.0

Data: 17/12/2026. Rascunho operacional para a organização do desenvolvimento;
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
O perfil novo é um rascunho explícito, separado dos baselines anteriores.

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
Entradas VCP e gestão de risco devem completar a especificação antes de congelar
o experimento e passar à reprodução e ao backtesting. Detalhes em
[núcleo técnico](technical_screen.md).
