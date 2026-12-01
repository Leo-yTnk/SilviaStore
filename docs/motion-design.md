# SilviaStore — manual de motion design inspirado nos princípios da Apple

## 1. Escopo e status das regras

Este documento transforma orientações públicas da Apple sobre movimento em uma norma de produto para a **SilviaStore web**. O objetivo não é copiar a aparência do iOS nem afirmar equivalência com componentes nativos. É adotar as qualidades que tornam uma interface compreensível, responsiva, espacialmente coerente, confortável e eficiente.

Há três níveis de autoridade neste manual:

- **Apple — oficial:** princípio explicitamente documentado nas Human Interface Guidelines (HIG), na documentação técnica ou em sessões da Apple.
- **Síntese:** conclusão organizada a partir de mais de uma orientação oficial. A lista de 20 princípios abaixo é uma síntese deste manual, não uma lista numerada publicada pela Apple.
- **SilviaStore — adaptação web:** decisão proposta para HTML, CSS e JavaScript deste projeto. Durações, curvas, distâncias e tokens são nossos valores iniciais e devem ser calibrados com testes.

Quando houver conflito, acessibilidade, clareza da tarefa e resposta imediata têm prioridade sobre expressão visual.

## 2. Base oficial verificada

Fontes primárias consultadas em 30 de novembro de 2026:

- [Apple HIG — Motion](https://developer.apple.com/design/human-interface-guidelines/motion): movimento com propósito, opcional, breve, preciso, coerente com gestos e expectativas.
- [WWDC18 — Designing Fluid Interfaces](https://developer.apple.com/videos/play/wwdc2018/803/): responsividade, interrupção, redirecionamento, continuidade espacial, feedback contínuo, momentum, rubber-banding e molas.
- [WWDC23 — Explore SwiftUI animation](https://developer.apple.com/videos/play/wwdc2023/10156/): springs como padrão, presets `smooth`, `snappy` e `bouncy`, duração perceptiva e continuidade de velocidade.
- [SwiftUI — Animation](https://developer.apple.com/documentation/swiftui/animation): comportamento dos presets e preservação de velocidade entre springs persistentes.
- [SwiftUI — Spring](https://developer.apple.com/documentation/swiftui/spring): modelos por massa/rigidez/amortecimento ou duração/razão de amortecimento.
- [Apple — Reduced Motion evaluation criteria](https://developer.apple.com/help/app-store-connect/manage-app-accessibility/reduced-motion-evaluation-criteria): gatilhos de desconforto e necessidade de substituir profundidade, paralaxe, blur e movimentos problemáticos.

Para a adaptação web:

- [W3C Media Queries Level 5 — `prefers-reduced-motion`](https://www.w3.org/TR/mediaqueries-5/#prefers-reduced-motion): preferência do usuário por movimento não essencial reduzido ou substituído.
- [W3C Web Animations](https://www.w3.org/TR/web-animations-1/): modelo de reprodução, cancelamento, reversão e controle do tempo corrente.
- [W3C CSS View Transitions Level 1](https://www.w3.org/TR/css-view-transitions-1/): transições visuais entre estados do documento; é aprimoramento progressivo, não requisito de base.

## 3. Vinte princípios normativos

| # | Princípio | Regra para a SilviaStore | Origem |
| --- | --- | --- | --- |
| 1 | Propósito | Anime apenas para explicar causa e efeito, orientar, dar feedback, preservar contexto ou chamar atenção necessária. | Apple — oficial |
| 2 | Resposta imediata | O primeiro feedback deve começar no mesmo ciclo perceptível da ação, sem delay decorativo. | Apple — oficial |
| 3 | Brevidade | Termine a comunicação assim que ela for compreendida; nunca faça o usuário esperar a cauda física. | Apple — oficial |
| 4 | Precisão | Anime somente as propriedades que carregam significado. | Apple — oficial |
| 5 | Continuidade espacial | Origem, trajetória e destino devem construir um mapa mental consistente. | Apple — oficial |
| 6 | Caminhos simétricos | Quando a ação é reversa, use o caminho inverso, salvo mudança semântica explícita. | Apple — oficial |
| 7 | Interrupção | O usuário pode agir durante a animação; a interface não fica bloqueada por acabamento visual. | Apple — oficial |
| 8 | Redirecionamento | Nova intenção muda o destino a partir do estado visual atual, sem salto nem reinício aparente. | Apple — oficial |
| 9 | Reversibilidade | Abrir/fechar, expandir/recolher e selecionar/desselecionar devem preservar causalidade. | Síntese |
| 10 | Manipulação direta | Em drag/resize, o conteúdo acompanha o ponteiro um a um quando tecnicamente adequado. | Apple — oficial |
| 11 | Momentum | Velocidade e direção do gesto podem informar o destino; posição isolada nem sempre expressa a intenção. | Apple — oficial |
| 12 | Limites elásticos | Se houver gesto além do limite, comunique resistência; não use rubber-band apenas como ornamento. | Apple — oficial |
| 13 | Feedback contínuo | Toda fase de uma interação longa deve mostrar que o sistema continua respondendo. | Apple — oficial |
| 14 | Antecipação | Pistas discretas podem indicar a direção ou transformação antes da conclusão. | Apple — oficial |
| 15 | Física coerente | Comportamentos relacionados devem parecer parte da mesma família, mesmo usando técnicas diferentes. | Apple — oficial |
| 16 | Sobriedade | Bounce, rotação, zoom, blur e paralaxe exigem propósito mais forte que “parecer premium”. | Apple — oficial |
| 17 | Hierarquia | Coreografia determina prioridade; elementos secundários não competem com a ação principal. | Síntese |
| 18 | Previsibilidade | A mesma relação de causa e efeito usa o mesmo padrão em toda a aplicação. | Síntese |
| 19 | Movimento opcional | Informação e operabilidade permanecem completas com movimento reduzido ou ausente. | Apple — oficial |
| 20 | Desempenho | Movimento instável, atrasado ou caro viola a sensação de resposta e deve ser simplificado. | Síntese |

## 4. Modelo mental: estados, não efeitos

Projete cada interação nesta ordem:

1. Defina estado inicial e estado final, inclusive foco, acessibilidade e persistência.
2. Explique a relação causal entre eles em uma frase.
3. Escolha o menor movimento capaz de comunicar essa relação.
4. Defina como a interação se comporta se for repetida, invertida ou redirecionada no meio.
5. Defina a alternativa com movimento reduzido.
6. Só então escolha spring, easing, duração e propriedades.

Uma animação não deve ser a fonte da verdade. O estado da aplicação deve ser atualizado de modo determinístico; a animação apenas representa a transição entre estados.

## 5. Tempo, easing e springs

### 5.1 Curvas temporizadas

Use transições temporizadas para opacidade, cor, borda e mudanças simples sem energia inicial relevante.

- **Linear:** apenas progresso contínuo, skeleton shimmer muito discreto ou rotação realmente uniforme. Não usar em entradas/saídas.
- **Ease-out:** entrada e feedback que precisam responder rapidamente e assentar suavemente.
- **Ease-in:** saída breve quando o destino não precisa permanecer visível.
- **Ease-in-out:** troca entre dois estados estáveis com peso equivalente.

Curvas CSS não são molas. Uma `cubic-bezier()` pode imitar o perfil perceptivo de uma spring sem bounce, mas não preserva velocidade nem resolve redirecionamento físico por si só.

### 5.2 Modelo de mola

Uma spring amortecida pode ser expressa por:

```text
m·x¨ + c·x˙ + k·(x - alvo) = 0
```

- `m`: massa, resistência à aceleração.
- `k`: rigidez, força de retorno ao alvo.
- `c`: amortecimento, dissipação de energia.
- `x` e `x˙`: posição e velocidade atuais.
- `ζ = c / (2√(km))`: razão de amortecimento.

Interpretação:

- `ζ < 1`: subamortecida, com overshoot/bounce.
- `ζ = 1`: criticamente amortecida, volta mais rápido sem overshoot teórico.
- `ζ > 1`: superamortecida, sem overshoot e mais lenta.

Na SilviaStore, spring é preferível para posição, escala e interações gestuais quando a continuidade de velocidade importa. Não invente parâmetros “oficiais da Apple”: os presets web abaixo são aproximações próprias.

### 5.3 Duração perceptiva e estabilização

- **Duração perceptiva:** quando o usuário sente que o elemento chegou e já pode seguir.
- **Tempo de estabilização:** quando a simulação física está praticamente em repouso.

Nunca bloqueie ação, foco, clique ou atualização de estado até a estabilização completa. Critérios de conclusão funcional devem usar o estado lógico ou um limiar perceptivo, não a última oscilação invisível.

### 5.4 Presets propostos

| Preset SilviaStore | Uso | Perfil | Limites iniciais |
| --- | --- | --- | --- |
| `smooth` | painéis, layout, navegação contextual | sem bounce perceptível | 240–360 ms perceptivos |
| `snappy` | controles, seleção, hover/press, feedback local | rápido, pequeno overshoot somente se útil | 140–240 ms |
| `bouncy` | confirmação excepcional e não crítica | bounce visível e contido | no máximo 1 overshoot claro; não usar por padrão |

Os nomes se inspiram nos presets do SwiftUI, mas os valores web são tokens da SilviaStore e não equivalentes numéricos da Apple.

## 6. Interrupção, reversão e redirecionamento

Regras obrigatórias para animação acionável:

- Não use uma fila que aguarde `finish` para aceitar a próxima intenção.
- Ao alternar estado, leia o progresso/estado visual atual e anime dali para o novo alvo.
- Para CSS transitions, mudar o valor-alvo deve continuar da propriedade computada atual; teste cliques rápidos para detectar saltos.
- Para Web Animations API, mantenha referência da animação, use `reverse()`, ajuste `playbackRate` ou cancele após consolidar o estado; trate a rejeição de `finished` por cancelamento.
- Para spring em JavaScript, conserve posição e velocidade ao trocar o alvo.
- Eventos de finalização antigos não podem sobrescrever o estado solicitado mais recentemente; use identidade/versão da transição ou `AbortController` quando apropriado.
- Foco e semântica não aguardam a animação. Um painel fechado não pode continuar capturando tabulação durante a saída.

Cenários mínimos de teste: abrir→fechar antes de terminar; fechar→abrir; cinco alternâncias rápidas; trocar rota durante transição; remover o nó animado; ativar movimento reduzido durante a sessão quando o navegador comunicar a mudança.

## 7. Continuidade espacial e coreografia

### 7.1 Regras espaciais

- Um detalhe aberto a partir de um cartão deve aparentar derivar daquele cartão quando isso melhora o entendimento.
- Fechamento retorna à origem visível; se a origem saiu do viewport ou não existe mais, use uma saída neutra curta.
- Navegação hierárquica mantém direção consistente. Não entrar por um eixo e voltar por outro sem significado.
- Elementos persistentes não devem desaparecer e reaparecer sem necessidade; preserve identidade, posição relativa e foco.
- Shared element transition é opcional. A ausência de suporte deve resultar em troca instantânea/crossfade correto, nunca em bloqueio.

### 7.2 Coreografia

- Um protagonista por transição. Elementos auxiliares acompanham com menor distância, contraste ou duração.
- Use stagger somente quando revelar ordem de leitura. Limite proposto: 20–40 ms entre poucos grupos e 120 ms de atraso acumulado.
- Não anime listas extensas item a item. Anime o contêiner ou apenas itens recém-inseridos/alterados.
- Dados críticos atualizam imediatamente; números não devem “contar” por tanto tempo que atrasem a leitura.
- Loading não deve simular trabalho nem manter skeleton após conteúdo disponível.

## 8. Catálogo de padrões

| Padrão | Uso recomendado | Evitar | Redução de movimento |
| --- | --- | --- | --- |
| Press | escala/opacidade mínima para confirmar contato | bounce grande ou atraso no clique | mudança instantânea de cor/contraste |
| Hover/focus | revelar affordance sem mover layout | efeito disponível apenas no hover | foco permanece visível e estático |
| Fade/crossfade | troca de conteúdo equivalente | esconder mudança estrutural importante | instantâneo ou fade ≤ 100 ms |
| Slide | painel com origem/destino espacial claro | usar direção arbitrária | instantâneo/crossfade |
| Expand/collapse | conteúdo que pertence ao acionador | animar grandes alturas com reflow contínuo | estado final imediato |
| Modal/drawer | preservar relação com a superfície de origem | zoom agressivo, bloquear até a cauda | fade curto; sem zoom/slide amplo |
| Toast/status | feedback não bloqueante | depender só da entrada animada | aparecer estático; anúncio semântico |
| Seleção/toggle | estado binário local | atrasar alteração real | estado instantâneo |
| Reorder | manter identidade dos itens | teletransportar ou animar lista inteira | atualização direta com foco preservado |
| Inserção/remoção | mostrar consequência de ação | remover do DOM antes de foco/estado seguro | instantâneo ou fade curto |
| Shared element | continuidade detalhe↔origem | usar quando identidade é ambígua | troca direta/crossfade |
| Progresso | indicar atividade/duração | spinner eterno sem mensagem | indicador estático/textual quando necessário |
| Erro | chamar atenção para campo específico | shake repetido ou como único sinal | borda, ícone e texto persistentes |
| Sucesso | confirmação breve | confete/bounce em tarefas frequentes | ícone e texto persistentes |
| Gráficos | explicar entrada/alteração de dados | reanimar a cada filtro ou ocultar valores | render final imediato |

### Materiais, blur e “Liquid Glass”

A Apple descreve materiais e Liquid Glass em seus próprios sistemas, mas a SilviaStore não deve imitar marca, assets ou comportamento proprietário. Na web, transparência/blur só pode ser usado como tratamento de superfície quando:

- contraste e legibilidade continuam aprovados em ambos os temas;
- o fundo não cria ruído;
- há fallback sólido para suporte/performance insuficientes;
- blur não é animado com movimento reduzido;
- o efeito não substitui hierarquia, borda ou foco.

## 9. Tokens propostos para a SilviaStore

O contrato abaixo inclui valores de referência. Os tokens adotados ficam em `styles/system.css`. Adicione os demais quando houver um componente que precise deles.

```css
:root {
  /* Durações temporizadas */
  --motion-duration-instant: 0ms;
  --motion-duration-fast: 120ms;
  --motion-duration-control: 180ms;
  --motion-duration-state: 240ms;
  --motion-duration-structure: 320ms;

  /* Curvas temporizadas, não springs físicas */
  --motion-ease-enter: cubic-bezier(0.16, 1, 0.3, 1);
  --motion-ease-exit: cubic-bezier(0.7, 0, 0.84, 0);
  --motion-ease-standard: cubic-bezier(0.65, 0, 0.35, 1);

  /* Distâncias e escalas máximas usuais */
  --motion-distance-xs: 4px;
  --motion-distance-sm: 8px;
  --motion-distance-md: 16px;
  --motion-press-scale: 0.985;

  /* Coreografia */
  --motion-stagger-step: 30ms;
  --motion-stagger-cap: 120ms;
}

@media (prefers-reduced-motion: reduce) {
  :root {
    --motion-duration-fast: 0ms;
    --motion-duration-control: 0ms;
    --motion-duration-state: 80ms;
    --motion-duration-structure: 80ms;
    --motion-distance-xs: 0px;
    --motion-distance-sm: 0px;
    --motion-distance-md: 0px;
    --motion-press-scale: 1;
    --motion-stagger-step: 0ms;
    --motion-stagger-cap: 0ms;
  }
}
```

Convenção de implementação:

- tokens globais em `styles/system.css`;
- utilidades ou padrões compartilhados em um módulo de motion dedicado somente se reduzirem duplicação real;
- estados específicos próximos ao componente;
- JavaScript apenas para gesto, spring real, coordenação, interrupção avançada ou API que CSS não resolva com clareza.

### Padrões aplicados

- **Navegação móvel:** o menu percorre 8 px a partir do cabeçalho, com opacidade e transformação reversíveis por CSS. Ao fechar, `inert` retira os links da navegação imediatamente. O foco retorna ao acionador quando ainda está no menu.
- **Controles, abas e filtros:** feedback de pressão e transições breves de cor acompanham o estado nativo. As áreas expansíveis conservam a semântica de `details` e mudam a cor do acionador.
- **Navegação, Vendas, importação, diagnóstico e MFA:** o cabeçalho ou o conteúdo recém-revelado recebe um fade discreto. Fechar ou navegar oculta o conteúdo imediatamente. Gráficos, números e tabelas são atualizados diretamente.
- **Movimento reduzido:** os padrões aplicados usam 0 ms, deslocamento zero e escala 1. A regra vale também quando a preferência muda durante a sessão.
- **Técnica:** as transições são temporizadas. Os fluxos atuais são acionados por controles discretos e dispensam simulação de mola ou transições avançadas de elementos compartilhados.

## 10. Acessibilidade

Requisitos mínimos:

- Detecte `prefers-reduced-motion: reduce` em CSS e `matchMedia` quando a lógica JavaScript depender da preferência.
- Escute mudanças da media query se o sistema de motion estiver ativo durante a sessão.
- Remova/substitua paralaxe, grandes deslocamentos, zoom, rotação, blur animado, flashes, auto-scroll e bounce.
- Não dependa de movimento, cor ou som isoladamente. Use texto, ícone, forma, estado ARIA ou anúncio apropriado.
- Mantenha foco visível e previsível antes, durante e após transições. Não mova foco apenas para seguir a animação.
- Pausa/stop deve existir para movimento automático persistente; prefira não criá-lo.
- Evite animações vestibulares em grandes áreas e na periferia do viewport.
- Garanta que o estado final seja renderizado mesmo com animações desativadas, APIs indisponíveis ou JavaScript interrompido.

“Reduzir” não significa tornar tudo lentamente animado. Em geral, significa remover deslocamento e profundidade, usar mudança instantânea ou um crossfade muito curto e preservar toda a informação.

## 11. Performance

- Meta principal: interação sem atraso perceptível e sem long tasks causadas pelo sistema de motion.
- Prefira `transform` e `opacity`; evite animar `width`, `height`, `top`, `left`, `filter` e sombras grandes em áreas extensas.
- Não aplique `will-change` globalmente nem permanentemente; use de forma temporária e medida.
- Agrupe leituras de layout antes das escritas para evitar layout thrashing.
- Cancele animações, listeners e `requestAnimationFrame` de elementos removidos.
- Pause animações não essenciais fora do viewport ou com a aba oculta.
- Não aumente dependências de runtime apenas para easing ou transições simples.
- Meça em hardware representativo, viewport estreito e com dados reais. Chrome DevTools pode apoiar diagnóstico, mas o critério é a experiência observada.

Orçamentos propostos para rollout:

- sem regressão perceptível de INP nas interações modificadas;
- zero animações infinitas em repouso, exceto progresso ativo e necessário;
- no máximo uma transição estrutural dominante por região;
- nenhuma animação deve adiar disponibilidade funcional;
- ausência de shifts de layout introduzidos apenas pelo efeito.

## 12. Estratégia de testes

### 12.1 Automatizados

- Testes unitários para seleção de tokens/presets, máquina de estados, cancelamento e preferência reduzida quando houver lógica JS.
- Testes de integração para cliques rápidos, reversão, remoção durante animação e estado final.
- Testes com `prefers-reduced-motion` em `reduce` e `no-preference`.
- Testes de acessibilidade para foco, semântica e operabilidade por teclado.
- Screenshot/visual regression apenas para estados estáveis relevantes; não faça snapshots dependentes de frame intermediário.

### 12.2 Manuais

Matriz mínima por padrão novo:

- Chrome/Edge e Safari atual, com fallback verificado onde APIs diferirem;
- desktop e viewport móvel;
- teclado e ponteiro/touch quando aplicável;
- claro e escuro;
- movimento normal e reduzido;
- CPU limitada ou dispositivo representativo;
- ação única, repetição rápida, reversão e navegação durante o movimento.

## 13. Rollout recomendado

1. **Inventário:** catalogue transições existentes, inconsistências, animações contínuas e áreas sem feedback.
2. **Fundação:** introduza tokens, preferência reduzida e pequenas primitivas sem mudar toda a aplicação.
3. **Piloto:** aplique em um fluxo de baixo risco e alta frequência, medindo clareza, bugs e performance.
4. **Padrões:** estabilize press, seleção, modal/drawer, expand/collapse e feedback.
5. **Estrutural:** adicione continuidade de layout/shared element apenas onde a origem e o destino forem claros.
6. **Expansão:** migre tela por tela, mantendo flag/fallback quando a mudança for ampla.
7. **Auditoria:** remova efeitos redundantes, tokens mortos e código antigo; documente exceções.

Cada etapa deve caber em PR revisável. Não combine implementação global de motion com reestruturação funcional não relacionada.

## 14. Critérios de aceitação

Uma mudança de motion só está pronta quando todos os itens aplicáveis forem verdadeiros:

- [ ] Existe propósito funcional escrito ou evidente; o efeito não é apenas decorativo.
- [ ] Estado inicial, final e alternativa sem movimento estão corretos.
- [ ] O padrão usa tokens compartilhados ou documenta a exceção.
- [ ] A interação responde imediatamente e não bloqueia até a animação terminar.
- [ ] Cliques/gestos repetidos interrompem, revertem ou redirecionam sem salto, fila ou estado incorreto.
- [ ] Origem, direção e retorno preservam continuidade espacial.
- [ ] `prefers-reduced-motion: reduce` remove movimento problemático e mantém informação/operabilidade.
- [ ] Foco, teclado, leitores de tela e semântica permanecem corretos.
- [ ] O movimento não introduz layout shift, long task ou regressão perceptível.
- [ ] O fallback sem API avançada funciona.
- [ ] Testes automatizados aplicáveis e matriz manual foram executados.
- [ ] A documentação foi atualizada se um novo padrão ou token foi criado.

## 15. Anti-padrões

- Copiar durações ou “curvas da Apple” não publicadas e tratá-las como oficiais.
- Adicionar bounce para comunicar qualidade premium.
- Colocar `transition: all` em componentes compartilhados.
- Atrasar clique/navegação para a saída terminar.
- Usar timeout fixo como fonte da verdade do estado.
- Reiniciar uma animação do primeiro frame após cada clique.
- Animar grandes listas item por item ou toda atualização de dados.
- Desabilitar animação com uma regra global que quebre eventos/estado final.
- Esconder erro, sucesso ou carregamento quando animações estão desativadas.
- Usar View Transitions, blur ou springs como requisito sem fallback.

---

Este manual deve evoluir com evidência: testes com a loja, métricas de interação, auditorias de acessibilidade e limitações reais dos navegadores. A inspiração é Apple; o sistema, os valores e a responsabilidade de produto são da SilviaStore.
