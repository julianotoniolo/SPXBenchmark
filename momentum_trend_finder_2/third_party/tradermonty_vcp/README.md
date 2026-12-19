# Calculadores VCP — TraderMonty, licença MIT

Fonte: [tradermonty/claude-trading-skills](https://github.com/tradermonty/claude-trading-skills),
commit `b901d2d0a40acacd16d72d6e4115e70d3355b71b`.
Copyright (c) 2026 TraderMonty. O texto integral está em [LICENSE](LICENSE).

`upstream/` mantém os arquivos selecionados **sem alteração**. `UPSTREAM.json`
registra caminho original, Git blob SHA e SHA-256; a identidade de bytes foi
conferida antes da execução. São calculadores de padrão, volume, estado de
execução e seus leitores de barras. Não foram importados cliente FMP, workflows,
chaves ou operações financeiras. A licença desta pasta não redefine a licença
dos demais componentes do repositório.

O adaptador original do MTF fica em `experiments/`, fora do pacote de negociação
congelado. Executa estes arquivos em subprocesso isolado com socket desabilitado,
sem inserir os nomes genéricos `calculators` no processo do motor.

Os defaults originais permanecem preservados. Um resultado válido desse detector
é uma classificação geométrica, não uma recomendação de investimento nem uma
reprodução de todo o scanner upstream. Instruções e limites em
[comparação offline](../../docs/mit_reference_comparison.md).
