# Referência VCP sob licença MIT

Em 19/12/2026, o usuário escolheu seguir com a referência MIT do tradermonty.
Foram incorporados somente calculadores e leitores necessários à comparação
offline, na versão fixada em `third_party/tradermonty_vcp/UPSTREAM.json`.
Licença e atribuição estão preservadas, e os sete arquivos recebidos mantêm
seus bytes originais. Não é adoção automática de regras para a carteira.

## Comparação executável

`experiments.compare_vcp_reference` usa os dados e observações de um diagnóstico
anterior identificado por hashes. Não recalcula sua carteira nem modifica o
M05 antigo. Extrai as classificações já registradas e calcula descritores de
referência sobre o mesmo fechamento de formação, anterior à sessão do sinal.

O MIT conserva sua janela padrão de 120 barras; o MTF conserva a de 100.
Portanto, a comparação mede divergências entre implementações/defaults e não
isola um único parâmetro. Os três resultados externos ficam separados:
geometria, volume e estado de execução no fechamento da formação. Nenhum deles
vira ordem ou candidatura de compra na camada MTF.

O volume usa exatamente a janela de 120 barras empregada pela geometria,
preservando as coordenadas das contrações. A função original exclui a barra
mais nova do numerador recente, mas a inclui na média de 50 barras. Como o
descritor é observado no fechamento anterior, essa barra é a última barra de
formação, não a futura barra de rompimento. A diferença fica explícita e não
foi corrigida silenciosamente no código recebido.

Os extremos externos são retrospectivos dentro do prefixo observado; a data do
extremo não é tratada como sua data de confirmação. O adaptador corta todos os
dados posteriores ao fechamento da formação. Testes verificam que mudar a barra
do sinal ou acrescentar barras futuras não altera a leitura anterior.

## Executar um ensaio previamente congelado

```bash
python -m experiments.compare_vcp_reference private/comparison_freeze.json \
  --expected-sha256 HASH_DO_CONGELAMENTO \
  --output outputs/comparison.json
```

O arquivo privado registra hashes do adaptador e dos arquivos MIT, o recibo
original dos dados e o resultado anterior esperado. O programa exige painel
e identidades completos, verifica hashes e recusa sobrescrever saídas.
Código, licença e testes são públicos; entradas, classificações de mercado,
gráficos e resultados ficam no acervo privado.

O DIAG-001 e o pacote `mtf2` continuam congelados. Esta entrega não muda stops,
custos, dimensionamento ou a proposta A/B do objetivo 2. Mais detecções ou mais
concordância não significam mais acerto ou rentabilidade: faltam rótulos
independentes e, depois, comparação financeira sob regras próprias revisadas.
