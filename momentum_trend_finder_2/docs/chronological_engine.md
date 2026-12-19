# Motor cronológico — integração sintética da versão 0.5.0

Implementado em 18/12/2026 para avançar no objetivo 1. Conecta M04, M05 e M06
sem executar estudos com preços de mercado. A função e o comando rejeitam
`data_kind=market`; os perfis permanecem em rascunho. A simulação inventada
verifica o programa e não demonstra retorno de investimento.

## Ordem de informação e eventos

1. O estado inicial é o fechamento da sessão imediatamente anterior ao início.
2. M04/M05 geram candidaturas com informações disponíveis naquele fechamento.
3. Na sessão seguinte, planos de entrada usam somente a abertura e os limites
   de caixa/risco do fechamento anterior, na prioridade já declarada.
4. Saídas usam stops/alvos anteriores e decisões de saída já pendentes.
5. Fechamentos marcam posições e podem atualizar trailing/invalidação para a
   sessão seguinte. Os sinais atuais também ficam para a sessão seguinte.

Saídas de abertura e receitas intradiárias não financiam compras daquele mesmo
dia nesta convenção. Posições antigas ainda ocupam capacidade no momento da
alocação. A restrição M06 que bloqueia novas compras diante de saída pendente
também foi preservada. Essas escolhas conservadoras são explícitas e precisam
de revisão antes de um experimento financeiro; não são declaradas superiores.

O diário ordena as etapas de cálculo; eventos simultâneos de abertura não
representam uma reconstrução de ticks. Não existe execução real ou pressuposto
de liquidez integral certificado.

## Estado, caixa e ambiguidades

- A carteira inicial, os preços e os arquivos de entrada não são alterados.
- Cada compra debita preço modelado e comissão uma vez. Cada venda credita
  receita líquida e distribui o custo de entrada conforme o lote.
- Quantidades, marcas de fechamento, stops, pendências, caixa e patrimônio
  ficam registrados por sessão, ao lado dos planos e sinais que os originaram.
- Os sinais do último dia são registrados como pendentes, sem preencher uma
  compra na mesma barra ou depois do fim da janela.
- Posições abertas no final são marcadas; não há liquidação final forçada nem
  conversão de valorização não realizada em caixa.
- Uma sessão com preço obrigatório ausente, análise incompleta ou conflito
  stop/alvo sem cronologia é interrompida antes de confirmar suas alterações.
  O relatório conserva o prefixo válido e identifica a sessão não resolvida.
- Uma posição fora do universo atual continua exigindo preços para marcação e
  saídas. Não desaparece da carteira. A saída opcional por falha técnica exige
  uma decisão conhecida; ausência de decisão não vira reprovação inventada.

`exit_on_known_trend_failure=false` é a configuração ilustrativa atual. Quando
explicitamente ativada, uma reprovação M04 conhecida ao fechamento agenda
saída na abertura seguinte, inclusive a partir do fechamento inicial. Isso
é uma opção de pesquisa, não uma mudança aprovada da estratégia anterior.

## Contrato dos dados inventados

O painel mantém `date,symbol,security_id,open,high,low,close,volume`.
O calendário contém sessões explícitas, únicas e ordenadas. O arquivo de
fixture declara `data_kind=synthetic`, preço `raw`, uma moeda, registro estável
de instrumentos/emissores, carteira inicial, universos datados e eventos
corporativos vazios. Eventos não suportados são rejeitados, sem ajuste inventado.

Cada universo declara seus membros, data de disponibilidade e prioridade de
alocação para aquela sessão. A presença de um instrumento no registro global
não o torna automaticamente elegível no passado. Não se preenche uma composição
faltante com a composição mais recente. Tickers reutilizados exigiriam outro
identificador e um modelo de eventos; não são emendados nesta versão.

## Demonstração reproduzível

```bash
python examples/synthetic/generate_engine.py outputs/synthetic_engine
python -m mtf2 simulate-synthetic outputs/synthetic_engine/panel.csv \
  --fixture outputs/synthetic_engine/fixture.json \
  --calendar outputs/synthetic_engine/sessions.csv \
  --profile configs/minervini_2013_research_draft.json \
  --vcp-profile configs/vcp_geometry_research_draft.json \
  --risk-profile configs/risk_execution_research_draft.json \
  --engine-profile configs/engine_synthetic_research_draft.json \
  --start 2024-02-23 --end 2024-02-28 \
  --output outputs/synthetic_engine/ledger.json
```

Os valores são totalmente inventados e foram calculados também manualmente:

| Sessão fictícia | Evento / posição | Caixa após a sessão |
| --- | --- | ---: |
| 22/02/2024 | Estado inicial sem posições | 100.000 |
| 23/02/2024 | Sinal ao fechamento; nenhuma compra naquele dia | 100.000 |
| 26/02/2024 | Compra modelada de 73 ações na abertura, com custos | 92.798,71065475 |
| 27/02/2024 | Posição mantida; stop 99 só vale na sessão seguinte | 92.798,71065475 |
| 28/02/2024 | Gap de abertura em 95, venda modelada em 94,95250 | 99.723,31162225 |

O resultado negativo fictício é um teste de contabilidade e de gaps. Não é
resultado do MTF em mercado real, taxa de retorno validada ou comparação com
SPY/QQQ. A saída identifica sete arquivos por SHA-256 e distingue simulação
sintética de avaliação de mercado.

## Verificações

Os testes novos conferem valores manuais, conservação de caixa, posições
residuais, custos dos dois lados, sequência sinal/entrada/saída, atualização de
stop somente na sessão seguinte, prioridades e reservas compartilhadas.
Também verificam que preços futuros ou máxima/mínima/fechamento do próprio
dia não alteram a quantidade definida na abertura.

Há controles negativos para dados ausentes, volume zero, composição faltante,
identidade trocada, disponibilidade futura, saída opcional desconhecida,
conflitos de execução e tentativas de sobrescrever os sete insumos. Nenhum
teste baixa preços ou envia ordens. Ainda faltam dados econômicos revisados,
regime, regras definitivas de saída/parcial, eventos e avaliação financeira.
