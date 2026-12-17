# Momentum Trend Finder 2.0

Este diretório contém a base de pesquisa do MTF 2.0. Preserve o utilitário
SPXBenchmark existente na raiz e mantenha as mudanças restritas à tarefa.

- Antes de modificar métodos, leia docs/project_brief.md e docs/module_status.md.
- O protocolo de comparação aprovado deve ser preservado. Sua íntegra ainda
  precisa ser recuperada; não preencha lacunas com parâmetros novos.
- A prioridade atual é M01 e preparação de M02. Não execute novos backtests,
  replays de carteira ou treinamentos antes de verificar dados e referência
  original. Os testes sintéticos do verificador podem ser executados.
- Mudanças metodológicas relevantes precisam da aprovação humana prevista
  no projeto. Correções de infraestrutura não são aprovação de uma estratégia.
- Resultados antigos permanecem vinculados às versões que os produziram.
- Não adicione dados privados, credenciais, PDFs de livros ou cópias integrais
  de relatórios privados ao repositório público.
- Não faça downloads de mercado em testes. Use exemplos identificados como
  sintéticos. Nenhuma função desta base envia ordens financeiras.

Verificação local: `python -m unittest discover -s tests -v` a partir deste diretório.
