# Diagnóstico financeiro após revisão dos gráficos

Em 19/12/2026 o usuário solicitou revisar as divergências e depois avaliar
rentabilidade com o detector MIT. O novo executor experimental fica fora do
núcleo congelado. A autorização se aplica a este diagnóstico; não redefine
o protocolo permanente, não reproduz o scanner inteiro do fornecedor e não
certifica a classificação visual como verdade independente.

## Contrato A/B

- A: M04 de tendência/RS aprovado no fechamento.
- B: o mesmo M04 e geometria MIT válida congelada no fechamento anterior,
  com estado `Breakout` no fechamento atual. Pivô e contrações não são
  recalculados com a barra que confirma o sinal.
- O estado usa os calculadores MIT originais: volume confirmado a partir de
  1,5 vez sua referência e distância do pivô na faixa `Breakout` de até 3%,
  sujeito às demais verificações do componente. Não se afrouxam tolerâncias
  por causa dos gráficos revisados.
- O volume recebe 120 barras anteriores mais a barra atual. Isso conserva
  as coordenadas cronológicas da geometria congelada; sua média de 50 inclui
  a barra atual, conforme convenção original explicitada.
- Ambos compram somente na próxima abertura, sem condição artificial de gap
  de alta nem trava de pivô exclusiva de B nessa ablação. Stops e tamanho são
  conhecidos a partir da abertura e do patrimônio do fechamento anterior.
- Stop inicial comum de 8% abaixo do preço de compra modelado, como proposto
  no desenho A/B. É uma regra deste experimento, separada do stop estrutural
  do diagnóstico antigo; não altera o arquivo de perfil original.
- Mesmos custos, limites, prioridade alfabética e trailing. As receitas de
  vendas do mesmo pregão não financiam novas entradas. Não há alvo, parciais
  ou venda final forçada. Caixa sem juros.

Os limites e custos vêm do perfil anterior, congelado por hash. Limites iguais
não garantem exposição, volatilidade ou beta iguais; o relatório inclui exposição
e caixa para contextualizar retorno e risco.

## Execução e evidência

`experiments.mit_profitability` exige um novo recibo que identifica código,
dados verificados, resultado antigo, geometrias MIT já observadas e revisão
dos gráficos anterior ao novo resultado financeiro. As séries do M04 são
reutilizadas, não reescolhidas após o confronto. Os benchmarks mantêm a
convenção explicitada de custos e dividendos como recebíveis sem reinvestimento.

```bash
python -m experiments.mit_profitability private/profit_freeze.json \
  --expected-sha256 HASH_DO_CONGELAMENTO \
  --output outputs/profitability.json
```

Testes sintéticos verificam contas manuais com custos, quantidades, stops e
gaps, reservas compartilhadas, caixa, preço de entrada, barras futuras,
dados ausentes, coordenadas das contrações e a distinção entre formação em
t-1, sinal no fechamento t e compra na abertura seguinte.

O recorte de dados é o mesmo piloto retrospectivo de conveniência. A revisão
dos gráficos é assistida pela mesma IA, sem rótulos independentes. Por isso,
o resultado é diagnóstico e não estima acurácia ou evidência fora da amostra.
Código e documentação são públicos; gráficos, dados e resultados ficam privados.
