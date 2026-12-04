# Relatório de créditos — contrato de dados

## Objetivo e fonte

O relatório de créditos usa como fonte de verdade `DMD.dbo.VW_DASH_FIN_BOL_B_`. A cobrança usa separadamente `DMD.dbo.VW_DASH_FIN_BOL_A_`. A planilha `Relacao_Clientes.xlsx` foi usada para construir as primeiras versões e é apenas referência histórica; seus nomes e sua granularidade não substituem os da view.

## Contrato vigente: view de crédito

Nomes e tipos observados no catálogo SQL Server em 02/12/2026. A aplicação lê as 15 colunas com esses nomes exatos, entre colchetes no SQL, e preserva os campos adicionais no banco local.

| Coluna da view | Tipo SQL | Campo local | Tratamento |
| --- | --- | --- | --- |
| `Cod. Cliente` | `int` | `customer_code` | Identificador textual após leitura. |
| `Razão Social` | `varchar(80)` | `customer_name` | Nome para exibição e busca. |
| `CNPJ` | `varchar(14)` | `document` | Preserva zeros à esquerda. |
| `Cod. Estabelecimento` | `int` | `establishment_code` | Código próprio do estabelecimento. |
| `Estabelecimento` | `varchar(18)` | `establishments` | Nome de um estabelecimento por linha; o nome interno legado permanece por compatibilidade. |
| `Limite de Crédito` | `numeric(18,4)` | `credit_limit` | Pode ser nulo; nulo não vira zero. |
| `Limite Disponível` | `numeric(19,4)` | `available_limit` | Pode ser nulo ou negativo. |
| `Cod. Vendedor` | `int` | `seller` | A view fornece código, não nome do vendedor. |
| `Cod. Supervisor` | `int` | `supervisor_code` | Preservado separadamente do nome. |
| `Supervisor` | `varchar(30)` | `supervisor` | Nome para exibição e filtro. |
| `Qtd. Parcelas Atrasadas` | `int` | `overdue_title_count` | Contagem de parcelas, apesar do nome interno legado. |
| `Média Dias Atraso` | `decimal(38,6)` | `average_overdue_days` | Preserva a parte decimal. |
| `Maior Atraso (Dias)` | `int` | `largest_overdue_days` | Maior atraso observado em dias. |
| `Maior Valor Compra` | `numeric(18,4)` | `largest_purchase` | Preserva quatro casas decimais. |
| `Data Última Compra` | `smalldatetime` | `last_purchase` | Exibida como data; pode ser nula. |

Na consulta de 02/12/2026, a view retornou 28.357 linhas; 2.536 tinham ambos os limites nulos, 7.791 tinham média de atraso fracionária e 8.449 não tinham data de última compra. Esses valores são observações da carga, não regras permanentes. `python manage.py load_credit_view --check-only` valida todas as linhas antes da ativação local. A base local preserva as quatro casas decimais da view; a tela e a exportação XLSX arredondam valores monetários para duas casas. Limite nulo aparece como `—`.

## Referência histórica: planilha

Referência analisada em 24/11/2026: 12.097 linhas de dados, 12 colunas, SHA-256 `d89b6817abc92727ad5b7effa3ac929f3adebea81fa5c39ee667a5fe2cf9b546`. A planilha não informa a data de atualização dos dados.

### Granularidade e identidade observadas na planilha

- Cada linha exibida representa uma associação **cliente + vendedor + supervisor**, com os indicadores de crédito do cliente repetidos quando há mais de uma associação comercial. Essa é a granularidade observada na planilha, não uma regra confirmada da view futura.
- `Cod_Cliente` identifica o cliente, mas não identifica uma linha: 215 códigos aparecem duas vezes. Nesses pares, `CNPJ`, limites, indicadores, datas e `Estabelecimentos` são iguais; `Vendedor` muda em todos os pares e `Supervisor` muda em 212.
- A combinação `Cod_Cliente` + `Vendedor` + `Supervisor` é única na amostra. Ela pode identificar linhas nos dados de desenvolvimento, mas não é uma chave definitiva para a futura view. Não criar restrição de unicidade persistente baseada nessa suposição.
- Valores de crédito pertencem ao cliente. Em totais por cliente ou da carteira, deduplicar pelo identificador confirmado do cliente; nunca somar limites das linhas de vendedores sem essa deduplicação. Em listagens, preservar todas as associações.

### Campos da planilha antiga

Nomes abaixo são exatamente os cabeçalhos da planilha histórica. A implementação atual usa os nomes da view listados acima. Não juntar dados de boletos para tentar reconstruir os campos de crédito.

| Coluna da planilha | Tipo normalizado | Regra de leitura e exibição |
| --- | --- | --- |
| `Cod_Cliente` | texto | Obrigatório; preservar como identificador, sem conversão numérica. |
| `Razao_Social` | texto | Obrigatório; retirar espaços externos para busca e exibição, preservando o valor de origem para conferência. |
| `CNPJ` | texto | Obrigatório na amostra; preservar dígitos e zeros à esquerda. Confirmar com a origem se o campo também pode representar CPF. Não completar com zeros por suposição. |
| `Limite_Credito` | decimal(18,2) | Valor monetário em reais; zero é válido. Sem arredondamento por ponto flutuante. |
| `Limite_Disponivel` | decimal(18,2) | Valor monetário em reais; **negativo é válido na amostra** e deve ser exibido com sinal. |
| `Qtd_Titulos_Atrasados` | inteiro não negativo | Contagem informada pela origem. Não recalcular a partir dos boletos locais sem regra aprovada. |
| `Atraso_Medio_Dias` | inteiro não negativo | Dias informados pela origem; confirmar definição de média e arredondamento. |
| `Maior_Compra` | decimal(18,2) | Valor monetário em reais; confirmar se representa maior compra histórica e qual período cobre. |
| `Ultima_Compra` | data ou nulo | Exibir em `dd/mm/aaaa`; `NULL` textual da planilha equivale a ausência de data. Confirmar se `01/01/1900` também é sentinela de ausência. |
| `Vendedor` | texto | Nome/código de exibição da associação comercial; preservar múltiplas associações do mesmo cliente. |
| `Supervisor` | texto | Nome/código de exibição da associação comercial. |
| `Estabelecimentos` | texto | Lista de estabelecimentos da origem; preservar texto integral. A separação por vírgula e o cadastro correspondente precisam ser confirmados antes de normalizar ou filtrar. |

### Metadados operacionais necessários

- **Data/hora de carregamento**: registrar quando a planilha for carregada no ambiente de desenvolvimento e mostrar esse horário ao usuário; não apresentá-lo como data de referência de negócio, que a planilha não informa. Se a futura view oferecer uma data de referência, armazená-la separadamente.
- **Escopo por estado/estabelecimento**: a planilha contém clientes ligados a mais de um estabelecimento e, às vezes, a mais de um estado. Nas Sprints 2 a 4, preservar o texto integral de `Estabelecimentos` e limitar a consulta aos perfis autenticados já autorizados. O filtro ou controle de acesso por estado depende da definição posterior da origem; a coluna `UF` dos boletos não é substituto confiável.

### Notas de planejamento anteriores à integração

- `apps/imports/tasks.py` usa `LEGACY_DATABASE_VIEW`; o `.env` local define `VW_DASH_FIN_BOL_A_`. Essa consulta continua destinada exclusivamente aos **títulos de cobrança**.
- Os filtros atuais por ano de emissão do título e por nome de cliente são específicos da cobrança. A Sprint 2 deve criar leitura própria para créditos **a partir da planilha de referência**, por meio de um contrato de fonte que permita trocar o adaptador quando a view estiver pronta, mantendo o fluxo de boletos intacto.
- `Customer` e `Receivable` não representam hoje uma posição de crédito por cliente e associação comercial. A Sprint 2 deve definir estrutura de leitura própria ou adaptação explícita, sem armazenar limite de crédito como valor de boleto. Dados pessoais da planilha não devem ser versionados em fixtures ou testes; usar exemplos sintéticos.

### Casos observados na planilha

| Caso observado | Ocorrências | Critério de aceitação |
| --- | ---: | --- |
| Código de cliente repetido | 215 pares | Preservar as duas linhas comerciais; não duplicar valores em agregados por cliente. |
| `Limite_Disponivel` negativo | 427 linhas | Preservar o sinal e permitir pesquisa/ordenação corretas. |
| `Ultima_Compra` como texto `NULL` | 1.087 linhas | Apresentar como ausência de data, sem erro de conversão. |
| `Ultima_Compra` igual a `01/01/1900` | 37 linhas | Não converter automaticamente em nulo até a origem confirmar que é sentinela. |
| `CNPJ` numérico com menos de 14 dígitos na planilha | 2.764 linhas | Tratar como texto na aplicação; não inferir zeros ou tipo de documento. |
| Mais de um estabelecimento na mesma célula | 5.259 linhas | Preservar todos os estabelecimentos, sem transformar a lista em um único estado. |

### Comparação de negócio ainda pendente

1. Confirmar com a equipe de dados a correspondência semântica entre as métricas antigas da planilha e as colunas atuais da view; os nomes e tipos SQL já foram mapeados.
2. Confirmar a granularidade da view, a chave estável da associação comercial e o identificador único de cliente; esclarecer se `CNPJ` pode conter CPF.
3. Confirmar a definição e o período de `Qtd_Titulos_Atrasados`, `Atraso_Medio_Dias`, `Maior_Compra`, `Limite_Credito` e `Limite_Disponivel`.
4. Confirmar a semântica de `NULL` e `01/01/1900` em `Ultima_Compra` e a data de referência dos dados.
5. Definir o vínculo de cliente com estado/estabelecimento quando houver vários, para filtros e permissões.
6. Reconciliar contagem de linhas, clientes distintos e indicadores monetários por cliente entre a nova view e uma extração da mesma data. A planilha de referência não serve como total permanente, pois a base poderá mudar.

**Registro histórico da Sprint 1:** a planilha definiu o contrato inicial. A view SQL substituiu esse contrato como origem vigente.

## Implementação inicial da Sprint 2 (histórico)

- `apps.credits` armazena posições de crédito em `CreditSnapshot` e `CreditRecord`, sem alterar `Customer`, `Receivable` ou a coleta de boletos. A linha da planilha é preservada por `source_row`, inclusive quando o mesmo cliente tem dois vendedores.
- `SpreadsheetCreditSource` continua disponível para a planilha histórica. `DatabaseCreditSource` lê as 15 colunas da view e preenche o contrato interno `CreditRow` com os campos adicionais.
- A carga valida a origem inteira antes de ativar uma nova posição e faz a troca em transação. Uma carga inválida mantém a posição anterior. A planilha não é copiada para o repositório.
- `python manage.py load_credit_spreadsheet /caminho/Relacao_Clientes.xlsx` carrega a planilha no banco configurado para o processo. No Docker, o caminho informado precisa existir **dentro do contêiner web**.
- Endpoints somente de leitura para Administrador e Gestor: `GET /api/credits/` (50 linhas por página, máximo 100), `GET /api/credits/<id>/` e `GET /api/credits/status/`. O status informa a hora de carregamento, não uma data de referência de negócio.
- A lista aceita `q` (código, razão social ou documento), `seller` (código do vendedor), `supervisor` (nome ou código do supervisor), `establishment`, `page`, `page_size` e `ordering`. As sugestões do filtro de supervisor incluem nomes e códigos e respeitam os demais filtros. A ordenação aceita campos de cliente, limites, atraso, compra, vendedor e supervisor; prefixo `-` inverte a ordem. A view não oferece uma coluna de UF para filtro.

## Implementação da Sprint 3

- A navegação abre `/credits/`, uma lista de consulta com as 15 colunas da view, busca, filtros por código do vendedor, supervisor e estabelecimento e ordenação. A tabela ocupa a altura disponível da tela e carrega automaticamente mais 25 linhas ao rolar para baixo. Os links de página continuam disponíveis como alternativa quando o JavaScript ou o carregamento automático falhar. Filtros permanecem nas páginas e ao voltar do detalhe.
- `/credits/<id>/` exibe os indicadores de crédito e os dados do cliente e da equipe. O controle **Ver associação** expande, na mesma página, todos os 15 campos de cada outra linha do mesmo código de cliente; a linha atual permanece visível. **Baixar PDF do cliente** gera, somente após o clique, um PDF com a linha atual e as demais associações. O navegador baixa o arquivo diretamente, sem envio por e-mail ou armazenamento permanente no servidor. A aplicação não soma limites entre linhas.
- As páginas mostram o horário de **carregamento** da posição e uma mensagem quando ainda não há dados; não apresentam esse horário como data-base de negócio.
- O acesso exige login e perfil Administrador ou Gestor. As páginas aceitam apenas `GET` e não oferecem edição. O botão **Exportar XLSX** gera o arquivo somente após o clique, com as 15 colunas da view e todas as linhas que correspondem aos filtros e à ordenação atuais, inclusive as de outras páginas. O navegador baixa o arquivo diretamente; ele não é enviado por e-mail nem salvo como relatório no servidor. A rota `/credits/export/` aplica a mesma permissão da lista e impede cache do arquivo.
- Os campos de pesquisa, vendedor, supervisor e estabelecimento mostram as opções disponíveis ao receber um clique, mesmo que o campo já tenha um valor selecionado. A lista considera os outros três filtros e carrega mais opções ao rolar. Durante a digitação, a lista mostra até dez sugestões correspondentes ao texto. Ao escolher uma sugestão ou concluir a edição de um filtro, os resultados são atualizados automaticamente. A mudança da ordenação também atualiza os resultados. O botão **Aplicar** permite enviar o formulário diretamente. A rota autenticada `GET /api/credits/filter-options/` não armazena a resposta em cache.

## Verificação no banco real em 02/12/2026

- Conexão com o banco SQL Server `DMD` pelo usuário configurado em `DB_USER` funcionou a partir do container de coleta.
- A view de cobrança usada anteriormente, `dbo.VW_FIN_BOL_A`, tinha 21 colunas e não continha observação nem supervisor. A configuração passou a apontar para `dbo.VW_DASH_FIN_BOL_A_`, que inclui `Supervisor`, `Observacao` e `Status_Documento`; o esquema observado está em [inventario-views-cobranca-2026-12-03.md](inventario-views-cobranca-2026-12-03.md). A leitura completa da nova view ainda precisa ser confirmada quando houver acesso à rede do SQL Server.
- A permissão de `SELECT` em `dbo.VW_DASH_FIN_BOL_B_` passou a funcionar para `multifoco` em `NOVA-BD02`/`DMD`: `SELECT TOP (1) *` retornou uma linha e 15 colunas. Os nomes observados são `Cod. Cliente`, `Razão Social`, `CNPJ`, `Cod. Estabelecimento`, `Estabelecimento`, `Limite de Crédito`, `Limite Disponível`, `Cod. Vendedor`, `Cod. Supervisor`, `Supervisor`, `Qtd. Parcelas Atrasadas`, `Média Dias Atraso`, `Maior Atraso (Dias)`, `Maior Valor Compra` e `Data Última Compra`. Os valores dos clientes não foram expostos neste teste.
- `DatabaseCreditSource` e `python manage.py load_credit_view --check-only` consultam a view própria, exigem as 15 colunas atuais e validam os tipos SQL antes de ler dados. A conferência da view inteira passou com 28.357 linhas. A carga normal ativa a posição somente após validação completa e preserva a posição anterior em caso de falha. `CREDIT_DATABASE_VIEW` pode sobrescrever o nome da view de créditos sem alterar `LEGACY_DATABASE_VIEW`.
- A posição local foi ativada da view em 02/12/2026 com 28.357 linhas (snapshot 2). A posição anterior da planilha permanece inativa para histórico; a página `/credits/` e a API `/api/credits/` responderam com a posição da view.
