# Preparação de M02

## Referências distintas

- MTF 1.0: reproduzir o cálculo acadêmico exige notebooks/scripts, snapshots,
  configuração e saídas originais. O relatório não substitui esses insumos.
- GIR Entry01/Entry02: o pacote contém código e dados, mas mantém limitações
  econômicas. A auditoria de entrada já inspecionou integridade e cobertura,
  sem executar estratégias. A pasta Entry02 depende da pasta irmã Entry01.
- SPXBenchmark: utilitário legado de comparação; não é o motor de carteira MTF.

O registro em ../registry/baselines.json mantém essas identidades separadas.
Nenhuma entrada desse registro é liberada para execução por esta entrega.

## Checklist antes de repetir um cálculo

1. Identificar código, commit ou hash do arquivo, versão do ambiente e comando.
2. Identificar o snapshot de dados, origem, coleta, ajustes, eventos e universo.
3. Declarar janela completa do snapshot, incluindo aquecimento e última sessão.
4. Conferir datas, integridade e cobertura sem preencher preços ausentes.
5. Recuperar as regras aprovadas e os critérios de contabilização do experimento.
6. Vincular curvas, ordens e métricas esperadas à mesma configuração.
7. Registrar bloqueios e revisar a condição de reprodução antes de executar.

Uma reprodução deve repetir um cálculo identificável. Um novo limiar, uma
nova coleta ou outra regra caracteriza alteração que precisa ser documentada.

## Pontos a reconciliar no benchmark legado

O script atual utiliza ^GSPC. Esse índice de preço não pode ser apresentado
automaticamente como retorno total comparável a uma ação ajustada por
proventos. SPY/QQQ e controles adicionais exigem convenções explícitas.

Também precisam ser revistas as barras efetivamente disponíveis em cada
horizonte, o alinhamento de datas, a frequência do intercepto de regressão e
a forma de exibir beta. Esses pontos foram identificados por leitura estática;
o script legado não foi executado nem alterado nesta entrega.
