# Validação do Motion Design System

## Escopo do piloto

A implementação evolui o movimento já presente na branch. O pacote publicado mantém o HTML, CSS e JavaScript existentes, com uma camada de motion comum ao aplicativo e ao login. Regras de cálculo, contratos de importação, autorização e persistência foram preservados. O desenvolvimento do catálogo e do laboratório permanece no repositório local.

| Antes | Agora |
| --- | --- |
| Seleção por fundo estático e sidebar imediata | Indicador persistente, interpolação da coluna e menu estreito com backdrop, Escape e retorno de foco |
| Painéis fechavam de imediato | Altura animada nos dois sentidos, reversão sem fila e conteúdo inerte enquanto sai |
| KPIs eram recriados e gráficos trocavam no mesmo instante | Cards com chave estável, valor final acessível imediatamente, correspondência de datas nos gráficos e FLIP em rankings |
| Diagnóstico e importação exibiam texto de status | Feedback acompanha operações reais. O diagnóstico pode ser cancelado e a resposta validada aparece sem simulação de digitação |
| Catálogo de padrões em texto | Checklist por ID, demonstrações de grupo e comparação interativa dos três presets físicos |

## Reproduzir

```sh
node --test
node scripts/build-cloud.mjs
node scripts/check-motion-browser.mjs "caminho-para-o-executável-Chrome-ou-Edge"
node server.mjs
```

Abra o [Motion Lab local](http://127.0.0.1:4173/motion-lab.html). Ele fica fora do pacote Cloudflare. A suíte de navegador usa perfil temporário e importa uma amostra de 240 registros sintéticos. O executável pode ser selecionado pelo argumento ou pela variável `MOTION_BROWSER_PATH`. A variável `MOTION_SCREENSHOT_PATH` permite capturar o dashboard desktop. A suíte usa tempo virtual e conclui a animação de altura pelo controle da WAAPI, após testar a reversão.

## Resultados

| Verificação | Resultado |
| --- | --- |
| Node.js 22 | 15 testes aprovados, incluindo cálculo, importação, deduplicação, permissões, MFA, Gemini e molas físicas |
| Build Cloudflare | Pacote gerado com os recursos necessários ao login e ao aplicativo; o Motion Lab permanece local |
| Chrome headless | 21 verificações em desktop e 21 em tablet. 22 em viewport estreito, mais 22 com movimento reduzido. |
| Edge headless | 21 verificações em desktop e 21 em tablet. 22 em viewport estreito, mais 22 com movimento reduzido. |

Os cenários de navegador usam arquivo em memória e uma resposta de hashing determinística para evitar atrasos aleatórios de I/O em tempo virtual. A suíte Node cobre hashing e deduplicação. A falha de rede do Gemini é simulada.

## Select personalizado

A classe `silvia-select` aplica o componente aos elementos `<select>` de seleção única. O navegador continua responsável pelo valor, pelo teclado e pelos eventos do campo. Nos navegadores com suporte à personalização, o menu usa separadores, sombra, desfoque estático e uma transição apenas de opacidade. A entrada usa o token de controles (180 ms) e a saída usa o token micro (120 ms). O campo e as opções têm 44 px de altura mínima, com alinhamento pelos tokens de espaço e cantos proporcionais aos da superfície. O campo funciona com o menu nativo onde a personalização não está disponível.

No Motion Lab, use o campo **Animação** para experimentar o menu. As opções **Movimento reduzido** e **Tema claro** também afetam essa demonstração.

Chrome e Edge passaram nas verificações automatizadas de estilo do menu, preferência de movimento e preservação do rótulo e das opções nos selects de mapeamento gerados por uma importação. Após a revisão de motion e espaçamento, a suíte registrou 25 verificações em desktop e tablet e 26 em viewport estreito, com e sem movimento reduzido. O teste do Worker confirmou a entrega da folha de estilo na sessão autenticada simulada.

No Chrome headless, o filtro de comparação foi exercitado com mouse e teclado em 1366 px no tema escuro e em 360 px no tema claro com movimento reduzido. Os dois cenários confirmaram seleção com seta e Enter, fechamento com Escape e por clique externo, retorno de foco e cinco reaberturas seguidas. Safari, Firefox, toque em aparelho e leitores de tela seguem pendentes para esse componente.

A revisão também confirmou no Chrome que a troca de tela fecha o menu, preserva o valor selecionado e move o foco ao título da tela de destino. A ativação do movimento reduzido durante a sessão remove a transição imediatamente.

## Evidências

- [Dashboard desktop com dados demonstrativos](evidence/motion-dashboard.png).
- [Motion Lab com presets e catálogo](evidence/motion-lab.png).
- [Estado e evidências por animação](motion-checklist.md).

## Desempenho

- Opacidade e transformação ficam nos elementos afetados. A altura do painel e a coluna da sidebar usam layout real porque os vizinhos acompanham a mudança.
- A reconstrução integral do dashboard é evitada em mudanças que atingem apenas ações do plano. Alterações nas metas preservam as regiões sem dependência delas. A mudança do breakpoint do gráfico recalcula apenas a série histórica.
- A geometria dos rankings é coletada em lotes antes da escrita. A animação só considera itens visíveis e descarta deslocamentos de 160 px ou mais. A série histórica usa um único ciclo de atualização por transição. Alterações incompatíveis recebem um fade curto.
- O estado financeiro é calculado antes de animações visuais. Valores indisponíveis mantêm o estado textual. O spinner aparece durante processamento real e a preferência do sistema interrompe as animações JavaScript em andamento.
- O cenário de regressão usa 240 registros e exercita mudança de filtro, atualização de série e ranking, abertura e fechamento repetidos, cancelamento e movimento reduzido. O tempo virtual do navegador permite verificar estados e geometria, sem produzir medidas representativas de FPS, CLS ou INP.

## Limitações e refinamentos

- A validação de autenticação, acesso, Supabase e contrato do Gemini usa respostas simuladas da suíte existente. O ambiente real com credenciais e dados comerciais não foi usado.
- Ficam pendentes Firefox, Safari, Safari no iPhone, Chrome no Android, toque em hardware, leitores de tela, mudança de preferência durante uma sessão real e medições de FPS, CLS e INP em dispositivos representativos. Os tamanhos de tablet e celular foram verificados por viewport.
- A identidade visual entre páginas (A02), as atualizações parciais de tabelas (E61), as etapas detalhadas da importação (H99) e as bordas de rolagem (J124) estão entre os pontos em aberto. A checklist contém justificativas dos casos que não se aplicam à interface atual.
- As molas físicas são demonstradas no laboratório. Para os fluxos comerciais atuais, as transições temporizadas dispensam elasticidade. A prévia de catálogo representa cada grupo e a checklist aponta os componentes reais para teste individual.
