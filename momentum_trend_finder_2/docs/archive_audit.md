# Auditoria de entrada do pacote GIR

`audit-gir-archive` lê o formato arquivado Entry01/Entry02, sem executar
backtests, importar programas do ZIP ou obter dados de mercado pela internet.
É uma verificação de M01; não libera a reprodução de M02.

## O que é conferido

- Identidade SHA-256 do ZIP contra o registro anterior fornecido, quando houver.
- CRC do arquivo e recibos congelados de insumos e implementação.
- Datas, composição arquivada e matriz de disponibilidade histórica.
- Grade de cotações: números, intervalos OHLC, volume, duplicatas e ordenação.
- Cobertura de preços nos dias em que o código consta na composição arquivada.
- Sinais de disponibilidade que admitam preços ausentes ou inválidos.
- Presença de SPY, QQQ, SPMO e FFTY no pacote, sem introduzir séries substitutas.

Os recibos podem conter hashes diretamente ou dentro de um objeto `sha256`.
O auditor registra divergências; não atualiza os recibos para fazê-los passar.
Integridade interna não certifica que os dados estavam disponíveis na data
de uma decisão ou que representam corretamente eventos corporativos.

## Três escopos diferentes

1. A grade completa pode conter observações vazias fora da vida de uma empresa.
   Essas observações são contadas e preservadas.
2. A cobertura do universo usa todos os dias de participação, antes de excluir
   códigos que não passam na disponibilidade técnica. Isso evita esconder
   lacunas apenas por selecionar os ativos com dados suficientes.
3. Os benchmarks são auditados no snapshot completo e em uma projeção
   diagnóstica explícita da janela já declarada pelo protocolo arquivado.
   A projeção guarda a identidade da fonte; não preenche ou repara preços.

Erros fora da janela do benchmark continuam no relatório integral e exigem
revisão do pré-histórico e do aquecimento. Um erro dentro da janela é falha
de estrutura. A quantidade mínima de barras para cada indicador não é
certificada por essa separação.

## Limites do resultado

O calendário e a composição são referências internas ao arquivo. Precisam
de verificação independente. Campos OHLC e `adjusted_*` idênticos não são
duas fontes independentes nem demonstram que a série não ajustada existe.
Volume zero é registrado para revisão; não é automaticamente convertido
em volume ausente ou usado para reconstruir uma execução.

Um resultado `INCOMPLETE` mantém pendências explícitas. Não comprova ausência
integral de survivorship bias, qualidade econômica ou vantagem financeira.
Um `FAIL` identifica uma divergência verificável no escopo correspondente.
Os códigos de saída permanecem 0 para PASS, 1 para FAIL e 2 para INCOMPLETE
ou erro de uso. Nenhuma dessas classificações autoriza operações financeiras.

## Privacidade e reprodução da auditoria

O código e os testes sintéticos podem ser revisados no Git. O pacote real,
seus dados e os relatórios detalhados permanecem fora do repositório público.
Guarde no acervo privado o hash anterior, o relatório JSON e o commit do
auditor utilizado. Para repetir apenas a inspeção, use o mesmo ZIP e comando;
não execute `reproduce.py` de dentro do pacote nesta etapa.
