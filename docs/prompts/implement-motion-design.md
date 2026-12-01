# Prompt — implementar o motion design em toda a SilviaStore

Use este prompt em uma tarefa futura de implementação. Ele não autoriza alterações fora do escopo aprovado nem substitui a leitura do repositório.

```text
Trabalhe no repositório SilviaStore.

OBJETIVO
Implemente progressivamente um sistema de motion design para toda a SilviaStore, inspirado em princípios oficiais da Apple e adaptado à web, sem copiar a identidade visual do iOS, sem inventar parâmetros oficiais e sem prejudicar acessibilidade, desempenho ou clareza operacional.

LEITURA OBRIGATÓRIA
1. Leia integralmente AGENTS.md.
2. Leia integralmente docs/motion-design.md e trate-o como norma.
3. Leia README.md, a arquitetura atual e as instruções locais aplicáveis.
4. Inspecione a interface, CSS, módulos JavaScript, testes e fluxo de build antes de editar.
5. Verifique o estado do Git e preserve alterações existentes do usuário.

RESTRIÇÕES
- Não reescreva a aplicação nem altere regras de negócio para acomodar animações.
- Preserve a arquitetura HTML/CSS/JavaScript sem dependências de runtime de terceiros, salvo autorização explícita.
- Não use “Apple-like” como justificativa isolada. Para cada padrão, declare propósito, causa/efeito e fallback.
- Não apresente tokens, durações, curvas ou presets da SilviaStore como valores oficiais da Apple.
- Não use animação como única comunicação de estado, erro, sucesso, carregamento, hierarquia ou seleção.
- Não bloqueie interação até uma animação terminar.
- Não introduza `transition: all`, timeouts como fonte da verdade, loops decorativos em repouso ou `will-change` global.
- Prefira transform e opacity. Só anime layout/filter/blur após medição e justificativa.
- Toda API avançada deve ter fallback correto; motion é aprimoramento progressivo.

FASE 0 — DIAGNÓSTICO E PLANO
Antes de implementar:
1. Catalogue por arquivo/componente as transições atuais, inconsistências, feedback ausente, movimento contínuo e riscos de acessibilidade/performance.
2. Mapeie os fluxos principais: login/MFA, navegação, dashboard, filtros, importação, tabelas, metas, diagnóstico, vendas, modais/drawers/toasts e estados de carregamento/erro/vazio.
3. Para cada candidato, registre: estado inicial/final, propósito, padrão do catálogo, reversão/redirecionamento, redução de movimento e risco.
4. Classifique em P0 fundação, P1 feedback/controles, P2 transições estruturais e P3 expressão excepcional.
5. Proponha PRs pequenos e uma área piloto. Não comece a migração global sem apresentar esse plano no resumo da tarefa.

FASE 1 — FUNDAÇÃO
1. Centralize os tokens aprovados de duração, easing, distância, escala e stagger em styles/system.css, adaptando nomes apenas se houver convenção melhor já existente.
2. Implemente `prefers-reduced-motion: reduce` para CSS e um helper mínimo baseado em `matchMedia` apenas se a lógica JavaScript precisar da preferência. Observe mudanças da preferência durante a sessão.
3. Se houver repetição real, crie primitivas mínimas e documentadas. Não crie framework interno prematuramente.
4. Garanta que estado e DOM final sejam corretos com animações ausentes.
5. Adicione testes para qualquer lógica JavaScript de estado, preferência, cancelamento ou coordenação.

FASE 2 — PILOTO
Escolha um fluxo frequente, reversível e de baixo risco. Implemente:
- feedback imediato de press/seleção/foco;
- uma transição estrutural clara, se fizer sentido;
- cancelamento/reversão/redirecionamento;
- alternativa de movimento reduzido;
- testes automatizados aplicáveis;
- verificação manual da matriz do manual.

Compare antes/depois em clareza, tempo até interação, foco, estabilidade visual e custo de renderização. Se o piloto não atingir os critérios, simplifique antes de expandir.

FASE 3 — PADRÕES COMPARTILHADOS
Padronize, nesta ordem, somente os elementos que existem no produto:
1. press, hover, focus e seleção;
2. expand/collapse, abas e filtros;
3. modal, drawer, popover e navegação;
4. toast/status, sucesso, erro, loading e progresso;
5. inserção, remoção e reorder;
6. gráficos e atualização de dados;
7. shared element/View Transitions apenas onde identidade espacial for inequívoca.

Use o catálogo de docs/motion-design.md. Se precisar de um padrão ausente, acrescente primeiro ao manual: propósito, comportamento, redução de movimento, performance e critérios de teste.

SPRINGS E MOVIMENTO TEMPORIZADO
- Use curvas temporizadas para opacity, color e mudanças simples sem velocidade inicial relevante.
- Use spring real apenas quando posição/escala/gesto se beneficiarem de posição e velocidade contínuas.
- Trate smooth, snappy e bouncy como presets da SilviaStore, não cópias numéricas da Apple.
- Smooth é o padrão estrutural; snappy serve a controles; bouncy é excepcional, contido e proibido em tarefas críticas ou repetitivas.
- Não espere a estabilização física para liberar a função.

INTERRUPÇÃO E REDIRECIONAMENTO
Para cada animação acionável:
- aceite nova intenção imediatamente;
- continue do estado visual atual;
- preserve velocidade se usar spring;
- reverta o caminho quando a ação for inversa;
- cancele callbacks/promises obsoletos para que não sobrescrevam o estado novo;
- não enfileire animações;
- teste abrir→fechar, fechar→abrir, cinco alternâncias rápidas, navegação durante transição e remoção do nó.

CONTINUIDADE ESPACIAL
- Defina origem, destino e caminho consistente.
- Use caminho simétrico na volta, exceto quando a semântica exigir outro destino.
- Preserve identidade de elementos persistentes e foco.
- Se a origem não estiver mais visível, use saída neutra curta.
- Shared element é opcional e deve cair para troca direta/crossfade sem quebrar a tarefa.

ACESSIBILIDADE
- Respeite `prefers-reduced-motion: reduce` em CSS e JS.
- Na versão reduzida, remova deslocamento amplo, zoom, paralaxe, rotação, blur animado e bounce; use estado imediato ou crossfade curto quando necessário.
- Preserve informação por texto, ícone, forma, estado ARIA ou anúncio semântico.
- Verifique teclado, foco visível e ordem de tabulação antes, durante e após saída/entrada.
- Não mantenha conteúdo invisível focável.
- Não crie movimento automático persistente; se inevitável, ofereça pausa/stop.

PERFORMANCE
- Meça as interações modificadas em hardware/CPU representativo e viewport estreito.
- Evite layout thrashing: agrupe leituras e escritas.
- Cancele requestAnimationFrame, listeners e animações de nós removidos.
- Pause trabalho não essencial fora do viewport ou em aba oculta.
- Não introduza regressão perceptível de INP, layout shifts causados pelo efeito ou long tasks.
- Execute a suíte e o build do repositório.

TESTES
Automatize o que for determinístico:
- seleção de tokens/presets e preferência reduzida;
- máquina de estados, cancelamento e callbacks obsoletos;
- estado final após repetição/reversão;
- foco e operabilidade, quando a infraestrutura permitir.

Valide manualmente:
- Chrome/Edge e Safari atual, com fallback;
- desktop e móvel;
- teclado e ponteiro/touch;
- temas claro/escuro;
- movimento normal/reduzido;
- ação única, repetição rápida, reversão e navegação durante movimento;
- CPU limitada/dados representativos.

ROLLOUT
- Faça PRs pequenos: fundação, piloto, padrões e migração por área.
- Use flag/fallback para mudanças estruturais amplas se houver mecanismo existente; não invente infraestrutura pesada apenas para isso.
- Não combine migração de motion com refatoração funcional não relacionada.
- Depois de cada fase, registre métricas/observações, exceções e decisão de expandir, ajustar ou reverter.

CRITÉRIOS DE ACEITAÇÃO POR PR
- propósito funcional explícito;
- estado inicial/final e fallback corretos;
- tokens compartilhados, sem números mágicos injustificados;
- resposta imediata e função não bloqueada;
- interrupção/reversão/redirecionamento sem salto, fila ou estado incorreto;
- continuidade espacial coerente;
- movimento reduzido completo e confortável;
- teclado, foco e semântica corretos;
- sem regressão perceptível de performance/layout;
- testes relevantes aprovados;
- manual atualizado para novos padrões/tokens.

VALIDAÇÃO FINAL
Execute, no mínimo:
- node --test
- node scripts/build-cloud.mjs

Revise o diff para confirmar que não há mudança de negócio acidental, dependência desnecessária, segredo, dado da loja ou artefato de build versionado.

ENTREGA
Informe:
1. inventário e decisões de design;
2. arquivos alterados por fase;
3. padrões/tokens criados ou reutilizados;
4. comportamento com movimento reduzido;
5. como interrupção e redirecionamento foram resolvidos;
6. testes e medições executados, com resultados;
7. rollout/flags/fallbacks;
8. riscos, exceções e trabalho restante;
9. commit e PR conforme o fluxo do repositório.

Não declare a implementação “Apple-compliant”. Diga que ela é inspirada em orientações oficiais e adaptada/validada para a SilviaStore web.
```
