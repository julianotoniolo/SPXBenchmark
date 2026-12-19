# Momentum Trend Finder 2.0

Este diretório contém a base de pesquisa do MTF 2.0. Preserve o utilitário
SPXBenchmark existente na raiz e mantenha as mudanças restritas à tarefa.

- Antes de modificar métodos, leia docs/project_brief.md e docs/module_status.md.
- O protocolo de comparação aprovado deve ser preservado. Sua íntegra ainda
  precisa ser recuperada; não preencha lacunas com parâmetros novos.
- O usuário adotou os cinco objetivos de docs/research_objectives.md como foco.
  M04/M05/M06 e o motor cronológico foram integrados em cenários inventados.
  A prioridade é fechar o pacote de dados/regras do primeiro diagnóstico,
  sem acrescentar novos módulos por padrão. M01 e a preparação de M02 continuam como
  condições para avaliar desempenho. Não execute novos backtests, replays de
  carteira ou treinamentos antes de verificar dados e referência original.
  Os testes sintéticos dos módulos podem ser executados.
- O usuário autorizou o primeiro diagnóstico limitado com dados conferidos e
  regras congeladas. Use somente o adaptador docs/frozen_diagnostic.md, com
  hashes de dados/perfis e código conferidos antes da execução. Não trate esse
  ensaio como reprodução do MTF 1.0, validação fora da amostra ou aprovação
  permanente dos perfis. Preserve todas as limitações e resultados privados.
- Mudanças metodológicas relevantes precisam da aprovação humana prevista
  no projeto. Correções de infraestrutura não são aprovação de uma estratégia.
- Resultados antigos permanecem vinculados às versões que os produziram.
- Não adicione dados privados, credenciais, PDFs de livros ou cópias integrais
  de relatórios privados ao repositório público.
- Não faça downloads de mercado em testes. Use exemplos identificados como
  sintéticos. Nenhuma função desta base envia ordens financeiras.

Verificação local: `python -m unittest discover -s tests -v` a partir deste diretório.

- Em 19/12/2026 o usuário escolheu seguir com a referência MIT de VCP do
  TraderMonty. A incorporação e a comparação offline ficam em `third_party/`
  e `experiments/`, preservando os arquivos recebidos e a atribuição.
  Não ativar automaticamente os descritores na carteira nem aplicar a proposta
  de stop comum do objetivo 2. Classificações comparadas não são novas ordens,
  retorno financeiro ou rótulos independentes de verdade.

- Em 19/12/2026 o usuário pediu revisão dos gráficos e posterior avaliação de
  rentabilidade com o detector MIT. O diagnóstico A/B descrito em
  docs/mit_profitability.md fica autorizado em experimento separado, com
  revisão assistida explicitada e novo congelamento antes do resultado.
  O stop comum do ensaio não altera o perfil original nem seu baseline.
