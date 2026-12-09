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

A classe `silvia-select` aplica o componente aos elementos `<select>` de seleção única. O navegador continua responsável pelo valor, pelo teclado e pelos eventos do campo. O menu personalizado se alinha ao centro do campo e se revela a partir da borda mais próxima ao campo, para baixo ou para cima conforme o espaço disponível, com sombra, separadores e desfoque estático. A máscara de abertura usa o token de estrutura (350 ms) e a opacidade sobe em paralelo com o token rápido (180 ms). A saída usa o token micro (120 ms). O campo e as opções têm 44 px de altura mínima e conteúdo centralizado verticalmente. O menu mantém `overflow: hidden` durante a abertura e volta a `overflow: auto` ao terminar. A largura disponível para as opções só diminui quando o navegador precisa exibir uma barra de rolagem. O movimento reduzido e a ausência de consultas de posição ancorada exibem o menu personalizado imediatamente. Onde a personalização é incompatível, o campo usa o menu nativo.

No Motion Lab, use o campo **Animação** para experimentar o menu. As opções **Movimento reduzido** e **Tema claro** também afetam essa demonstração.

Chrome e Edge passaram em 31 verificações por configuração: desktop, tablet e viewport estreito com movimento padrão e reduzido. A suíte verificou alinhamento, seletores de mapeamento gerados pela importação, configuração de movimento reduzido, período dos dados importados e consulta do mesmo valor em diferentes alturas do gráfico. No Chrome, a abertura real do menu foi exercitada acima e abaixo do campo, confirmando o recorte na direção correta, a transição de opacidade e a troca de `overflow: hidden` para `auto`. O teste do Worker confirmou a entrega da folha de estilo na sessão autenticada simulada.

No Chrome headless, a verificação com mouse e teclado em 1280 px confirmou as coordenadas centrais do menu em relação ao campo, a seleção por seta e Enter, o fechamento por Escape e clique externo, o retorno do foco e cinco reaberturas consecutivas. Safari, Firefox, toque em aparelho e leitores de tela seguem pendentes para esse componente.

## Sidebar e aparência

Chrome e Edge verificaram a mesma posição horizontal da marca, do ícone do botão de menu e do primeiro ícone de navegação ao recolher, durante a transição e ao reverter a sidebar no desktop e no tablet. A suíte também abriu Configurações, alternou o tema e conferiu a preferência armazenada. A sidebar de desktop, o menu móvel, os filtros e a seção Aparência compartilham os tokens de vidro. Os cartões de indicadores usam a cor translúcida com um realce discreto de borda.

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

## Cadastro Mobility 4.2

A ferramenta Tkinter usa a paleta clara, os raios de controles e painéis e as fontes locais do design system. A barra segue os padrões E55 e H97 do catálogo. A quantidade concluída aparece imediatamente e a barra interpola em 180 ms, a partir da posição exibida, com a curva de entrada do site. O Windows pode desativar essa interpolação pela preferência de animação da área do cliente. Seleção de modo, foco, mensagens e ações de parada têm atualização imediata.

Em Tk no Linux, foram exercitados a abertura a 1366 × 768, o painel de revisão no tamanho mínimo, a seleção de modo, a parada por Escape e o redirecionamento e desligamento da animação de progresso. Foram simulados os fluxos de gravação, releitura, divergência e interrupção do lote. A tipografia instalada, o comportamento de foco e os diálogos reais do ERP ainda precisam ser verificados no Windows 7 do caixa.

## Cadastro Mobility 4.3

O fluxo desktop usa quatro etapas com cabeçalho fixo. A troca é imediata e o foco segue para a ação da tela. A barra mantém o padrão E55/H97 e a alternativa estática com movimento reduzido. Revisão, parada e gravação incerta têm feedback textual.

Em Windows com Tk 8.6.17 foram exercitadas as quatro etapas, a ação de verificar gravação, a fonte padrão do Tk e o progresso com animações desativadas. A gramática Python 3.4 foi validada. A gravação, a interrupção durante revisão e a retomada foram simuladas. Continuam pendentes a validação visual e de teclado no Win7, a leitura com OpenPyXL 2.5.14 e o teste com o Mobility real.

## Cadastro Mobility 5.0.10

A janela de progresso usa o texto da etapa e a contagem real de produtos gravados. Ela acompanha o Cadastro sem bloquear a interface e fecha ao final do lote. A edição de etiquetas e a mudança de cópias atualizam a prévia na fileira do produto selecionado quando ele tem cópias.

Em Linux com Tk 9.0.4, foram exercitados a janela de progresso, o fechamento sem parar o lote, a parada pela janela, os controles de cópias no tamanho mínimo e a edição com prévia simulada. O Windows 7, o Mobility e a impressora física ainda precisam de validação.
