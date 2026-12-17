# Momentum Trend Finder 2.0

Base inicial de pesquisa quantitativa, separada do utilitário SPXBenchmark
existente na raiz. Também houve uso histórico do nome Momentum Trader Finder.

O objetivo é investigar uma metodologia inspirada em SEPA/VCP, comparando
retorno e risco com SPY e QQQ. SPMO e FFTY são controles complementares.
Superioridade financeira é uma hipótese a testar.

Esta entrega implementa **somente a base de auditoria offline de M01** e
organiza a preparação de M02. Não executa estratégias nem substitui os
experimentos anteriores do MTF ou do Global Investment Radar.

## Executar os testes

Python 3.10 ou superior; somente a biblioteca padrão é necessária.

```bash
cd momentum_trend_finder_2
python -m unittest discover -s tests -v
```

## Conferir o exemplo sintético

```bash
python -m mtf2 audit-prices examples/synthetic/prices.csv \
  --start 2024-01-02 --as-of 2024-01-04 \
  --calendar examples/synthetic/sessions.csv \
  --metadata examples/synthetic/metadata.json
```

Os valores do exemplo foram inventados para testar o programa. Não são preços
de mercado, sinais de compra ou resultados de backtest.

## Auditar um snapshot local

Use CSV UTF-8 com colunas `date,open,high,low,close,volume` e datas
`YYYY-MM-DD`. Declare explicitamente o início e fim do snapshot, incluindo
eventual aquecimento. O calendário de referência usa a coluna `date`.

```bash
python -m mtf2 audit-prices private/prices.csv \
  --start 2020-01-02 --as-of 2024-12-31 \
  --calendar private/sessions.csv --metadata private/metadata.json \
  --output outputs/data_audit.json
```

O programa verifica hashes, datas, duplicatas, ordenação, OHLC, números finitos,
volume e correspondência com as sessões fornecidas. Não ordena, preenche,
ajusta nem sobrescreve os insumos. Datas fora da janela são erros.

| Estado | Significado | Código de saída |
| --- | --- | --- |
| PASS | Checagens de estrutura e declarações atendidas | 0 |
| FAIL | Erro detectado no snapshot, calendário ou integridade | 1 |
| INCOMPLETE | Falta calendário, metadados ou revisão declarada | 2 |

Erros de uso e de acesso aos arquivos também saem com código 2. Avisos, como
volume zero, exigem interpretação. Um PASS **não certifica economicamente os
dados**, não demonstra ausência integral de vieses e não libera backtests.
Os relatórios mantêm `economic_certification=false` e
`strategy_evaluation_performed=false`.

Para dados de mercado, documente a evidência das revisões de composição
histórica, eventos, ajustes e disponibilidade temporal. O verificador confere
essas declarações, mas não valida sozinho seu conteúdo econômico.

## Auditar o pacote GIR arquivado

```bash
python -m mtf2 audit-gir-archive private/gir_entry02.zip \
  --output outputs/gir_archive_audit.json
```

Para conferir a identidade contra um registro anterior, acrescente
`--expected-sha256` seguido do hash já registrado para o ZIP. Sem esse registro,
a identidade permanece pendente. Não use o hash recalculado de um arquivo
desconhecido como se fosse uma referência independente anterior.

O comando confere os recibos congelados e os dados presentes no arquivo.
Separa ausência de cotação na grade de ausência em dias de participação no
universo histórico. Audita benchmarks no snapshot completo e, separadamente,
na janela de pesquisa já declarada no protocolo arquivado. Não executa ou
importa os programas incluídos no ZIP. Os detalhes estão em
[Auditoria de arquivos GIR](docs/archive_audit.md).

O programa foi aplicado ao pacote de pesquisa disponível. A inspeção
registrou integridade dos arquivos e pendências de qualidade econômica.
Os dados e relatórios detalhados dessa execução permanecem no acervo privado.

## Próximas referências

- [Project Brief](docs/project_brief.md)
- [Estado dos oito módulos](docs/module_status.md)
- [Inventário de fontes](docs/source_inventory.md)
- [Preparação da reprodução](docs/baseline_reproduction.md)
- [Auditoria de arquivos GIR](docs/archive_audit.md)
- [Registro de referências](registry/baselines.json)

Os documentos públicos são resumos operacionais. Os materiais privados
permanecem no acervo de pesquisa, com seus resultados e versões preservados.
