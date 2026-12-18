# M05 — VCP e observação de entradas

O módulo `mtf2/vcp.py` implementa uma aproximação geométrica verificável de VCP,
integrada ao filtro técnico M04 pelo comando `scan-setups`. Ele produz
**candidaturas experimentais para revisão**, não ordens ou execuções simuladas.
Os parâmetros novos permanecem em rascunho, sem substituir baselines anteriores.

A referência conceitual é Minervini (2013), páginas impressas 198–203, e as
seções sobre VCP e volume no pivô de Minervini (2017). Os textos descrevem
contrações sucessivamente menores e redução de volume na região final.
O algoritmo de extremos locais e suas tolerâncias numéricas são propostas de
engenharia. Não são uma definição matemática fornecida pelo autor nem uma
certificação de que o programa reconheça todos os padrões visuais válidos.

## Cronologia dos cálculos

Para avaliar uma possível entrada após o fechamento da sessão `t`:

1. A formação é construída somente com dados até o fechamento de `t-1`.
2. Um extremo local só é conhecido após as sessões necessárias à confirmação.
3. O pivô e a mínima final ficam fixados antes da barra `t`.
4. O fechamento e volume final de `t` verificam o rompimento observado.
5. M04 também precisa aprovar o ativo com informações disponíveis até o
   fechamento de `t`. A candidatura pode então ser revisada para a próxima sessão.

Não se usa o volume final de `t` para justificar uma execução anterior naquele
dia. Preço, gap e preenchimento da sessão seguinte não são presumidos. As
condições observadas precisarão ser reavaliadas pelo futuro módulo de execução.

## Extremos e contrações

O perfil de exemplo usa 100 sessões anteriores e raio de duas sessões. Um topo
tem máxima estritamente superior às máximas das duas sessões anteriores e das
duas posteriores. Um fundo usa a condição simétrica sobre mínimas. O registro
contém a data do extremo e a data em que sua confirmação ficou disponível.

Extremos consecutivos do mesmo tipo são condensados no mais extremo; empates
mantêm o primeiro. Uma barra que seja simultaneamente topo e fundo local é
ambígua: não se inventa uma sequência intradiária. Se estiver dentro da formação
selecionada, sua classificação fica incompleta e não produz candidatura válida.

Cada contração é um par topo–fundo, com profundidade `(topo - fundo) / topo`.
O programa escolhe a maior sequência final de duas a seis contrações que
cumpra a regra explícita de redução e termine no fundo confirmado mais recente.
Essa seleção usa exclusivamente o histórico congelado. Não procura o padrão
que teria produzido melhor retorno. Todos os pares observados ficam na saída.

No perfil ilustrativo, cada profundidade seguinte deve ser no máximo 80% da
anterior; a última deve ser no máximo 8%, com fundo ocorrido há até 15 sessões.
Esses limites são escolhas experimentais para revisão, sem calibração em dados
de mercado. Não foram promovidos a protocolo aprovado. Fundos e topos da
sequência continuam disponíveis para inspeção humana; não se impõe que todos
os topos sejam iguais nem se transforma uma simples base lateral em VCP.

O pivô é o topo da contração final; sua mínima é uma referência estrutural.
Desde esse fundo, a formação não pode ter perdido a mínima ou ultrapassado o
pivô antes da barra avaliada. Isso evita usar uma formação já invalidada ou
contar um rompimento antigo como entrada nova. Essa referência ainda não é uma
regra de stop executável ou uma promessa de perda máxima.

## Volume e gatilho observado

| Verificação | Perfil ilustrativo e janela |
| --- | --- |
| Secagem | Média das últimas três sessões de `t-1` <= 70% da média das 50 sessões anteriores a essas três |
| Localização da secagem | As três sessões devem pertencer à região da contração final |
| Rompimento | Fechamento de `t` > pivô congelado e fechamento de `t-1` <= pivô |
| Expansão de volume | Volume final de `t` >= 1,35 × média das 50 sessões anteriores a `t` |
| Extensão | Fechamento até 5% acima do pivô |
| Integridade da barra | Mínima de `t` >= mínima da contração final |

O volume do dia de rompimento não altera a formação nem entra na sua própria
média de comparação. O limite de 1,35 mantém uma configuração reconhecível de
pesquisa anterior; não passa a ser regra permanente do protocolo de validação.

Volume zero nas janelas usadas fica indisponível para esta análise, em vez de
ser interpretado como prova de ausência de oferta. Sessões faltantes não são
preenchidas. Falhas de dados e ambiguidades ficam marcadas como `INCOMPLETE`.
Ausência de um padrão com dados completos é uma rejeição normal, não uma falha
de coleta. Uma candidatura exige que os filtros necessários sejam conhecidos
e atendidos; `PASS` sozinho indica cálculo completo, não aprovação de compra.

## Executar o exemplo sintético

```bash
python examples/synthetic/generate_vcp.py outputs/synthetic_vcp
python -m mtf2 scan-setups outputs/synthetic_vcp/panel.csv \
  --as-of 2024-02-23 \
  --calendar outputs/synthetic_vcp/sessions.csv \
  --universe outputs/synthetic_vcp/universe.json \
  --profile configs/minervini_2013_research_draft.json \
  --vcp-profile configs/vcp_geometry_research_draft.json \
  --output outputs/synthetic_vcp/setups.json
```

O painel contém 300 sessões inventadas. `LEADER` apresenta contrações de 20%,
aproximadamente 10,20% e 5,15%, pivô 97 e mínima final 92. Seu fechamento 98 com
expansão de volume forma uma candidatura. `FLAT` e `DECLINE` não passam pela
combinação. O relatório contém os cinco hashes de entrada, os dois perfis,
M04 completo e os detalhes da formação e do gatilho de cada membro.

## Validação e limites

Os testes verificam cálculos manuais, confirmação atrasada de extremos,
invariância a dados futuros, congelamento da formação e da média de volume,
ausência de secagem/expansão, rompimentos somente intradiários, excesso de
extensão, mínima perdida, formações antigas, barras ambíguas e integração com
M04. Uma geometria aprovada não pode contornar o filtro de tendência.

Os testes são inteiramente sintéticos. Ainda faltam rotulagem independente de
gráficos reais e avaliação de falsos positivos/negativos. Extremos estritos
podem perder padrões válidos com platôs; raio, janelas e tolerâncias influenciam
a detecção. O estágio de tendência é conferido na avaliação atual; não há prova
automática de sua manutenção durante toda a base. Fundamentos, regime, risco,
saídas e contabilização permanecem módulos separados. O primeiro núcleo M06
está em [risco e saídas](risk_exits.md), e a integração em [motor cronológico](chronological_engine.md).
O próximo passo é fechar dados e especificação do primeiro ensaio diagnóstico.
