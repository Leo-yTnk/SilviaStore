# SilviaStore 2.0

A SilviaStore complementa o Gestão Mobility com análise comercial, importação de relatórios e conferência de recebimentos. A operação de caixa continua no sistema de origem.

## Executar

Na raiz do projeto, execute:

```sh
node server.mjs
```

Abra [SilviaStore](http://127.0.0.1:4173/). Use Node.js 22 ou superior. O frontend é HTML, CSS e módulos JavaScript, sem dependências de runtime de terceiros. A importação precisa de HTTPS ou localhost para calcular hashes dos arquivos. Um servidor estático serve a interface em desenvolvimento, com o diagnóstico indisponível sem seu endpoint.

### Primeiros passos

1. Abra **Central de dados** e selecione um CSV ou o XML processado de uma NF-e.
2. Confira o perfil detectado e o mapeamento. Revise a prévia, os registros repetidos e o relatório de erros.
3. Confirme para incluir as linhas novas e válidas na Visão geral. A importação financeira de pagamentos também abre **Vendas** para conferência.
4. Use **Visão geral** para filtrar por data e comparar o período. Configure metas mensais e dias habituais de operação em **Planejamento**.

## Contratos de importação

Os campos abaixo representam conceitos e podem ser mapeados para cabeçalhos diferentes. Exporte valores monetários em reais, quantidades com até quatro casas decimais e datas `DD/MM/AAAA` ou ISO. Datas com fuso explícito são convertidas para São Paulo. É possível importar CSV UTF-8, Windows-1252 ou UTF-16 com BOM, delimitado por ponto e vírgula, vírgula ou tabulação. Limite de 5 MB por arquivo.

| Perfil | Campos obrigatórios | Dados opcionais e uso |
| --- | --- | --- |
| Vendas detalhadas | Data, identificador do cupom, identificador da linha, quantidade, bruto da linha | PDV, hora, SKU, nome, categoria, status, operação, desconto ou líquido comercial, custo histórico total, despesas variáveis totais |
| Relatório da operadora | Meio de pagamento, bruto | Data da venda, código da transação, split, cupom, operadora, bandeira, parcela, taxa em reais, base sujeita a taxas, líquido e liberação |
| Recebimentos confirmados | Data do depósito, meio, identificador do recebimento, valor | Operadora, para comparar previsões e depósitos do mesmo grupo |
| Produtos | SKU, nome | Categoria |
| Estoque | Data da posição, SKU, saldo | Estoque mínimo |
| Lançamentos financeiros | Data, identificador, valor | Guarda o registro local para uso futuro no fluxo de caixa |
| NF-e | XML processado de produção, modelo 55, protocolo compatível e itens | Guarda a prévia dos itens e um hash da chave para deduplicação. Ainda não concilia XML fiscal, fornecedor, estoque ou custo. |

O CSV de operadora com **Forma de Pagamento** e **Valor Bruto** continua compatível. A identificação de transações usa operadora, código original e split. No comercial, cada cupom é identificado pela data, pelo PDV quando mapeado e pelo código do cupom. A linha usa o identificador de origem dentro desse cupom. Mantenha o mesmo mapeamento de identidade ao reimportar arquivos. Para lotes de pagamento sem identificador, use relatórios de datas não sobrepostas. Um arquivo sem datas ou com sobreposição exige identificadores para impedir dupla contagem entre arquivos.

Arquivos são identificados por SHA-256. Registros idênticos com identificador estável são ignorados. Divergências no mesmo identificador aparecem como erro e mantêm o registro previamente confirmado. A reversão retira apenas as linhas gravadas pelo lote. Linhas que outro lote ignorou como duplicadas não são recriadas automaticamente. Para recuperar essas linhas, reverta e reimporte o lote correspondente. Relatórios sem status devem conter apenas registros finalizados. Registre devoluções de mercadorias em linhas próprias, com a operação **Devolução**, em vez de tratar cancelamentos como devoluções.

A importação mantém somente os campos operacionais mapeados. Nomes de clientes, documentos, endereços, e-mails, números de cartão e o arquivo original ficam fora da base normalizada. Não mapeie identificadores pessoais como chaves operacionais. Mantenha arquivos da loja fora do Git.

## Dashboard e critérios

- O painel separa faturamento bruto e líquido comercial de valores da operadora. O líquido comercial desconta devoluções quando registradas. O ticket médio divide o faturamento bruto pela quantidade de vendas válidas, contando uma venda por cupom distinto.
- As taxas médias precisam da base sujeita a taxas. Previsão e confirmação são analisadas pelas datas de liberação e depósito, respectivamente. Diferenças só são mostradas quando os grupos por operadora ou meio coincidem. As anotações manuais em **Vendas**, os filtros por meio e as regras de taxa e prazo desse módulo continuam independentes e ficam na aba atual. O painel consolidado usa os CSVs confirmados.
- O CMV usa o custo histórico total informado na linha. As devoluções revertem a receita e o custo histórico quando disponíveis. Para contribuição, informe todas as despesas variáveis atribuíveis, inclusive taxas se forem contabilizadas na margem. Custos ausentes continuam indisponíveis.
- A comparação usa os registros importados de cada período, com diferenças absoluta e percentual. Dias sem registros ficam como lacunas na série. Os alertas aplicam limiares como queda de 10% na receita, queda de 5% no ticket médio, aumento de 10% na taxa efetiva e participação de 35% de um produto.
- As metas pertencem a um mês. O realizado no dashboard usa a interseção entre o filtro e o mês do último dia selecionado. O histórico usa o mês correspondente. A estimativa de fechamento usa os dias habituais informados no calendário e os dados desde o início do mês. Feriados e exceções de abertura não são calculados automaticamente.
- A posição de estoque mostra a última informação importada até o fim do período. Para custo médio móvel futuro, cada entrada deverá vincular compra e movimentação. Calcule `(valor anterior + custo da entrada) / (quantidade anterior + quantidade da entrada)` com a entrada rastreada. Novos custos não devem reescrever o custo histórico das vendas.

## Persistência e privacidade

Na publicação privada, os dados de operação ficam em memória na aba. No servidor local em `127.0.0.1:4173`, **Configurações** permite optar por guardar os dados normalizados, metas e ações no perfil do navegador. Use essa opção em perfil de uso exclusivo da loja. A confirmação e reversão de lotes atualizam o painel. A sincronização entre usuários ainda não está habilitada.

## Diagnóstico com Gemini

1. Crie uma chave no [Google AI Studio](https://aistudio.google.com/apikey).
2. No servidor local, defina `GEMINI_API_KEY` no arquivo `.env` ignorado pelo Git. Na publicação, use um secret do Worker.
3. Importe dados e use **Gerar diagnóstico** na Visão geral. Abra **Inteligência comercial** para revisar as evidências e adicionar recomendações ao plano.

A API recebe somente números agregados e chaves de indicadores. O servidor valida a entrada, pede uma resposta em JSON e confirma se cada recomendação aponta para um valor disponível, um comparativo ou uma lacuna. A interface mostra a evidência numérica calculada localmente. As possíveis causas e o impacto esperado são apresentados como hipóteses e expectativas.

## Publicação privada

O Cloudflare Worker serve a home somente após o Supabase validar a sessão e o segundo fator. A lista de acesso no PostgreSQL tem duas vagas, por UUID das contas. O navegador recebe um cookie de sessão protegido. O primeiro acesso de cada conta pede a configuração de um autenticador TOTP. A sessão dura até uma hora e exige novo login quando expira.

### Supabase

1. No projeto escolhido, mantenha o provedor Email ativo. Desative novos cadastros públicos e habilite o cadastro e a verificação de fatores TOTP. Deixe desativados os outros métodos de MFA se não forem usados nesse projeto.
2. Abra **Authentication → Users** e crie as duas contas individualmente, com e-mail confirmado e senhas iniciais fortes entregues de forma privada. Copie o UUID de cada usuário.
3. No **SQL Editor**, execute `supabase/migrations/20261130164000_silvia_store_access.sql`. Depois execute o comando abaixo substituindo os UUIDs. A vaga 1 é para a primeira conta e a vaga 2 é para a segunda.

```sql
insert into silvia_private.members (slot, user_id)
values (1, 'UUID_DA_PRIMEIRA_CONTA'::uuid), (2, 'UUID_DA_SEGUNDA_CONTA'::uuid);
```

A Data API do Supabase precisa expor o esquema `public` para chamar a função de autorização. A tabela de membros fica no esquema privado com RLS e sem acesso direto pelos papéis da aplicação. Para revogar um acesso, remova o membro no SQL Editor. Os relatórios e registros individuais continuam no navegador.

A migração opcional `supabase/migrations/20261130220000_silvia_store_bi.sql` prepara o esquema privado `silvia_bi`. Aplique depois da migração de acesso, primeiro em homologação. Ela cria as tabelas com relacionamentos por loja, índices, RLS, unicidade e auditoria sem alterar tabelas operacionais existentes. A aplicação atual funciona sem essa migração. Mantenha `silvia_bi` fora dos esquemas expostos no PostgREST. Para a futura sincronização, ainda são necessários cadastro de lojas e membros, operações transacionais no servidor, testes com as permissões de cada papel e autorização para habilitar o armazenamento compartilhado.

### GitHub Actions e Cloudflare

1. No Cloudflare, ative o subdomínio `workers.dev` em **Workers & Pages** e gere um token com edição de Workers restrito à conta da loja.
2. No GitHub, em **Settings → Secrets and variables → Actions**, crie o secret `CLOUDFLARE_API_TOKEN` e a variável `CLOUDFLARE_ACCOUNT_ID`. O workflow **Loja Silvia · Cloudflare** executa os testes e publica a cada envio à `main`. Para o primeiro deploy, use **Run workflow** depois de configurar os valores.
3. No Worker `silvia-store`, em **Settings → Variables and Secrets**, adicione `SUPABASE_URL` (URL do projeto), `SUPABASE_PUBLISHABLE_KEY` (chave publicável, sem privilégios administrativos) e, para o diagnóstico, `GEMINI_API_KEY` como secret. Use a URL HTTPS publicada pelo Worker. Enquanto o Supabase não estiver configurado, a home fica bloqueada.
4. Entre com cada conta e confirme o código do autenticador. Em uma janela anônima, verifique que a home redireciona para o login e que uma conta fora da lista também fica bloqueada.

O servidor local em Node é uma opção para desenvolvimento no próprio computador e roda fora do fluxo de autenticação da nuvem. Mantenha o Worker como endereço da versão compartilhada.

## Arquitetura e validação

| Área | Arquivos |
| --- | --- |
| Navegação e telas | `index.html`, `src/shell.js`, `styles/bi.css` |
| Importação | `src/csv.mjs`, `src/imports.mjs`, `src/data-view.mjs` |
| Repositório local | `src/bi-store.mjs` |
| Indicadores e relatórios | `src/metrics.mjs`, `src/dashboard.mjs`, `src/bi-ui.mjs` |
| Metas e diagnóstico | `src/goals-view.mjs`, `src/diagnosis-view.mjs`, `src/diagnosis-contract.mjs`, `api/gemini.mjs` |
| Controle de Vendas | `src/sales.js` |
| Servidor e autenticação | `server.mjs`, `worker/index.mjs`, `supabase/migrations/` |

Execute `node --test` para validar cálculos, importações, contratos do diagnóstico e autenticação do Worker com APIs simuladas. Execute `node scripts/build-cloud.mjs` para empacotar a publicação. As páginas de catálogo, movimentações de estoque, compras, fluxo de caixa, custo médio, demonstrativos e marketing indicam o estado de desenvolvimento. O esquema relacional prepara essas integrações.
