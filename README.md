# Loja Silvia

Plataforma de gestão da loja. A primeira versão entrega uma visão geral e o módulo **Controle de Vendas**.

## Executar

Sirva o diretório por HTTP com o servidor estático da sua preferência, como o Live Server do VS Code, e abra `index.html`. A aplicação não exige instalação de dependências nem etapa de build. Os caminhos relativos permitem usar a mesma estrutura em um domínio ou subdiretório.

No Controle de Vendas, use **Ver exemplo** para explorar o painel sem um CSV real. Para a conferência, importe o CSV da operadora. O módulo reconhece **Forma de Pagamento** e **Valor Bruto** como colunas obrigatórias. O restante depende das colunas disponíveis e das regras preenchidas. A previsão usa datas e valores do CSV ou taxas e prazos em dias corridos definidos na interface. O painel distingue previsões de valores recebidos informados.

Os dados ficam na memória da página e se encerram ao recarregar. Os campos de conferência por dia e por meio são independentes. Arquivos da operação e dados pessoais devem ficar fora do repositório.

## Resumo de vendas com Gemini

1. Crie uma chave na área de [chaves do Google AI Studio](https://aistudio.google.com/apikey).
2. Na raiz do projeto, crie um arquivo local chamado `.env` e adicione `GEMINI_API_KEY=sua_chave`. O arquivo é ignorado pelo Git. Guarde a chave no computador que executa o servidor.
3. Com Node.js 22 ou superior, execute `node server.mjs` na raiz e abra [Loja Silvia no servidor local](http://127.0.0.1:4173/).
4. Importe um CSV ou abra o exemplo. Volte à Visão geral e clique em **Gerar resumo**.

O botão envia ao Gemini a contagem de vendas e os totais de valor bruto, líquido e taxas, com a cobertura desses campos. O CSV e os registros individuais ficam no navegador. O servidor atende apenas no próprio computador. Para uso em equipe, o Gemini precisa de um servidor autenticado com a chave configurada no ambiente.

## Sistema visual

Inter é usada no corpo e nos controles. Inter Tight é usada nos títulos. As fontes variáveis são importadas por `styles/fonts.css`, com arquivos locais e licenças SIL Open Font License em `assets/fonts/`.

As referências do iPhone orientaram a hierarquia de títulos, os grupos com divisores internos, os ícones sobre fundos coloridos e a navegação compacta. A composição, a paleta índigo e a navegação lateral são próprias da Loja Silvia. Os modos claro e escuro compartilham os mesmos componentes, com cores semânticas próprias. A escolha de tema é a única preferência salva neste navegador. No celular, o menu fica na parte inferior e as tabelas mantêm rolagem horizontal.

| Elemento | Implementação |
| --- | --- |
| Fundamentos | Tokens de cor semântica, espaçamento, raio, tipografia e movimento em `styles/system.css` |
| Navegação | Barra lateral ou inferior, indicação da página ativa, links por hash e navegação interna em segmentos |
| Superfícies | Painel, lista agrupada, atalho e ícone de categoria reutilizáveis |
| Ações | Botões de ação principal e secundária, foco visível e suporte a teclado |
| Dados | Indicadores, filtros, gráficos rotulados e tabelas com cabeçalhos semânticos |
| Estados | Painel vazio, exemplo fictício, mensagens de importação e erros |

## Sistema de movimento

| Uso | Duração | Propriedade |
| --- | --- | --- |
| Resposta de botões, navegação e atalhos | 140 ms | Cor, fundo, borda e escala no pressionamento |
| Entrada de módulo e painel importado | 240 ms | Opacidade e deslocamento vertical de 5 px |

Os movimentos compartilham a curva `cubic-bezier(.2,.7,.25,1)` e cedem à preferência do sistema por movimento reduzido. A navegação move o foco para o título ou a seção de destino. Os valores financeiros aparecem imediatamente.

## Arquitetura e plano

- `index.html` contém a estrutura comum e as telas. `src/shell.js` coordena rotas, foco e atalhos. Para adicionar um módulo, use uma tela com título próprio e conecte-a à navegação.
- `src/sales.js` reúne leitura, validação, cálculo e apresentação do CSV de vendas. `styles/sales.css` organiza os gráficos, filtros e tabelas com os tokens compartilhados.
- As fases seguintes descrevem o escopo previsto. A implementação depende da validação das fontes de dados e do fluxo da loja.

| Fase | Entrega prevista | Critério de aceite |
| --- | --- | --- |
| 1 · Vendas | Importação local, filtros, previsão diária e conferência | Totais e recebimentos conferem com a amostra da operadora |
| 2 · Produtos e estoque | Catálogo por SKU, entradas, saídas, ajustes e saldo | Toda mudança de saldo pode ser explicada por movimentos registrados |
| 3 · Compras e fornecedores | Fornecedores, importação de NF-e e conferência de itens | Uma nota revisada gera entradas rastreáveis e fica protegida contra importação duplicada |
| 4 · Financeiro | Fluxo de caixa, fechamento e visão consolidada | Cada entrada tem origem identificada e os fechamentos podem ser conferidos |
| 5 · Uso em equipe | Autenticação, permissões, histórico e backup | Cada perfil acessa as operações autorizadas e é possível recuperar um backup validado |

Para a versão compartilhada, a arquitetura prevista usa entidades de produto, movimento, fornecedor, compra, venda e recebimento. Definir os identificadores de importação e o contrato de dados antes de integrar módulos. Validar permissão, recuperação e auditoria antes de armazenar relatórios da operação em um serviço compartilhado.
