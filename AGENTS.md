# Instruções para agentes

Este arquivo se aplica a todo o repositório.

## Motion design

- Antes de criar ou alterar interface, navegação, feedback visual, transições, gestos ou animações, leia integralmente [`docs/motion-design.md`](docs/motion-design.md).
- Trate o manual como norma do projeto. Toda animação deve ter propósito funcional, preservar continuidade espacial quando aplicável, responder sem atraso artificial e continuar utilizável durante interrupções ou redirecionamentos.
- Diferencie orientação oficial da Apple de adaptação web da SilviaStore. Não apresente tokens, durações, curvas, catálogos ou decisões deste projeto como especificações da Apple.
- Reutilize os tokens e padrões definidos no manual. Não introduza valores avulsos de duração, easing, distância ou escala sem justificar por que um padrão existente é insuficiente.
- Implemente primeiro o estado final correto e acessível; movimento é aprimoramento progressivo. Nunca use animação como único meio de comunicar estado, erro, sucesso, carregamento ou hierarquia.
- Respeite `prefers-reduced-motion: reduce` em CSS e JavaScript. A alternativa reduzida deve remover deslocamentos, zoom, paralaxe, blur animado, rotação e bounce potencialmente desconfortáveis, preservando a informação por mudança instantânea ou crossfade curto quando necessário.
- Prefira `transform` e `opacity`. Mudanças de layout só são aceitáveis quando a própria geometria é a informação e depois de verificar custo de renderização.
- Animações acionadas pelo usuário devem ser interrompíveis. Uma nova intenção não deve esperar a animação anterior terminar; preserve o estado visual atual, reverta ou redirecione a partir dele e evite filas de animações.
- Antes de concluir uma alteração de motion, valide teclado, foco, leitores de tela quando aplicável, movimento reduzido, cliques/gestos repetidos, viewport estreito, tema claro/escuro e desempenho representativo.
- Mudanças amplas de motion devem seguir rollout progressivo, com fallback sem animação e critérios de aceitação do manual. Não faça uma implantação global não mensurada em uma única alteração.
- Para implementar o sistema em toda a aplicação, use [`docs/prompts/implement-motion-design.md`](docs/prompts/implement-motion-design.md) como roteiro, adaptando-o ao escopo autorizado.

- Mantenha a [checklist dos 124 itens](docs/motion-checklist.md), o catálogo do Motion Lab e o [relatório de validação](docs/motion-validation.md) sincronizados ao mudar uma interação. Registre quais cenários e navegadores foram efetivamente exercitados.

## Validação do repositório

- Execute `node --test` para a suíte automatizada.
- Execute `node scripts/build-cloud.mjs` quando a alteração puder afetar o pacote publicado.
- Preserve a arquitetura sem dependências de runtime de terceiros, salvo autorização explícita em contrário.
