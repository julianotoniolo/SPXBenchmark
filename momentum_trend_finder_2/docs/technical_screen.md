# Núcleo de seleção técnica — M04

O comando `screen-universe` calcula o Trend Template e força relativa em uma
única data, após o fechamento. Seu resultado explica cada aprovação, rejeição
ou informação insuficiente. É código de pesquisa executável, sem simulação de
carteira, ordens, custos ou métricas de desempenho.

## Perfil de pesquisa

`configs/minervini_2013_research_draft.json` registra um **perfil novo e em
rascunho**, separado dos parâmetros e resultados dos baselines anteriores.
A referência é o Trend Template de Minervini (2013), página impressa 79.
O rating do IBD é proprietário e não foi reproduzido aqui.

| Critério | Implementação do perfil |
| --- | --- |
| 1 | Fechamento > MM150 e MM200 |
| 2 | MM150 > MM200 |
| 3 | MM200 atual > MM200 de 21 sessões antes |
| 4 | MM50 > MM150 e MM200 |
| 5 | Fechamento > MM50 |
| 6 | Fechamento >= 1,30 × mínima de 252 sessões |
| 7 | Fechamento >= 0,75 × máxima de 252 sessões |
| 8 | Percentil experimental de retorno >= 70 |

Médias usam fechamentos. Extremos usam mínimas e máximas intradiárias, na mesma
base de ajuste dos demais preços. As janelas incluem a sessão avaliada.
Os critérios estritos entre médias rejeitam igualdade; os limites de distância
e percentil aceitam igualdade. O critério de máxima permite uma nova máxima.

O mês de 21 sessões, o ano de 252 e a comparação entre dois pontos da MM200
são convenções de engenharia para revisão. A última não demonstra uma
inclinação continuamente positiva durante o mês. O perfil de 2013 usa 30%
acima da mínima; nenhuma mudança para 25% de outra edição é feita implicitamente.

## Força relativa experimental

Para cada membro do universo explícito na data `t`:

`retorno = fechamento[t] / fechamento[t - rs_lookback] - 1`

Com 252 intervalos, são necessárias **253 sessões**. O percentil é
`100 × (número de retornos menores + 0,5 × número de retornos iguais) / N`.
Empates recebem o mesmo valor. Duas ações empatadas recebem 50; com somente
duas ações de retornos distintos, os percentis são 25 e 75. Não se arredonda
antes da seleção. O valor depende do universo e não equivale ao IBD RS Rating.

Nesta primeira versão, se qualquer membro não tiver a janela de RS completa,
o ranking de todo o universo fica indisponível. Nenhum membro desaparece do
relatório. Essa política conservadora torna explícitas falhas de coleta e
históricos curtos, inclusive IPOs. Uma futura regra de elegibilidade de IPOs
precisa ser definida e testada antes de alterar essa política.

## Contrato dos insumos

- Painel CSV: `date,symbol,security_id,open,high,low,close,volume`.
- Calendário CSV: coluna `date`, sessões únicas e crescentes.
- Universo JSON: `schema_version=1`, `as_of`, `available_as_of`, `data_kind`,
  `source`, `price_basis`, `prices_same_basis=true` e lista `members` com
  `symbol` e `security_id`. A data do universo deve ser a da avaliação e sua
  disponibilidade declarada não pode ser posterior a ela.
- Perfil JSON explícito, com todos os parâmetros do `TrendProfile` e
  `methodology_status=draft`. Não há parâmetros de investimento ocultos.

O identificador separa classes e instrumentos: um ticker reutilizado com outro
`security_id` é rejeitado. As identidades e a disponibilidade declaradas ainda
precisam de verificação externa. O comando não faz auditoria econômica de
eventos, dividendos ou composição histórica apenas por receber essas declarações.

Observações posteriores a `as_of` não entram nos cálculos. O prefixo histórico
é verificado sem ordenar, preencher ou corrigir preços. Datas faltantes nas
janelas tornam os critérios dependentes desconhecidos; o preço anterior não
substitui o fechamento da data. Barras históricas duplicadas, fora do calendário,
desordenadas ou com OHLCV inválidos geram erro. Volume zero é permitido na
seleção de tendência, mas a revisão de liquidez permanece separada.

## Demonstração reproduzível

Somente valores inventados, sem downloads, em um calendário fictício:

```bash
python examples/synthetic/generate_screen.py outputs/synthetic_screen
python -m mtf2 screen-universe outputs/synthetic_screen/panel.csv \
  --as-of 2024-02-23 \
  --calendar outputs/synthetic_screen/sessions.csv \
  --universe outputs/synthetic_screen/universe.json \
  --profile configs/minervini_2013_research_draft.json \
  --output outputs/synthetic_screen/screen.json
```

Resultado esperado: `LEADER` passa na seleção técnica; `FLAT` e `DECLINE`
são rejeitados. O relatório inclui os quatro hashes de entrada, o perfil,
valores calculados, oito critérios e motivos individuais. `PASS` indica que
os critérios foram calculados, mesmo quando todas as ações forem rejeitadas.
`INCOMPLETE` e código de saída 2 indicam informação insuficiente. Erros de
insumo também saem com código 2 e mensagem de erro, sem relatório de seleção.

## Sequência até o backtesting

1. Conferir este núcleo com cálculos independentes e testes de cronologia.
2. Revisar [VCP/pivô/volume](vcp_entries.md) e [saídas/risco](risk_exits.md),
   já programados, e conferir o [motor integrado](chronological_engine.md) com exemplos verificáveis.
3. Revisar e congelar a especificação do experimento, identificar baseline,
   resolver a qualidade dos dados e as convenções de execução/custos.
4. Executar reprodução de referência e backtest comparável com SPY e QQQ,
   incluindo SPMO e FFTY quando seus dados estiverem disponíveis e validados.

Os testes atuais verificam o programa com dados sintéticos. Não aprovam o
perfil como método de investimento nem demonstram desempenho econômico.
Fundamentos, regime, revisão do detector VCP e gatilhos, saídas, tamanho de
posição e simulação ainda são dependências para uma estratégia completa. A autorização para
programar este núcleo não substitui a revisão das mudanças metodológicas.
