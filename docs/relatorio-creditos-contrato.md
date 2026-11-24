# Relatório de créditos — contrato de dados (Sprint 1)

## Objetivo e fonte

Tela autenticada, somente para consulta, baseada na aba `Planilha1` de `Relacao_Clientes.xlsx`. **A planilha é o contrato de implementação das Sprints 2 a 4.** A view usada hoje para cobrança está desatualizada e em ajuste; não deve ser consultada para validar nem restringir este contrato agora. Quando a base estiver pronta, a fonte operacional prevista será a mesma view SQL, configurada como `VW_FIN_BOL_A` neste ambiente. A comparação definitiva entre planilha e view fica para a Sprint 5.

Referência analisada em 24/11/2026: 12.097 linhas de dados, 12 colunas, SHA-256 `d89b6817abc92727ad5b7effa3ac929f3adebea81fa5c39ee667a5fe2cf9b546`. A planilha não informa a data de atualização dos dados.

## Granularidade e identidade

- Cada linha exibida representa uma associação **cliente + vendedor + supervisor**, com os indicadores de crédito do cliente repetidos quando há mais de uma associação comercial. Essa é a granularidade observada na planilha, não uma regra confirmada da view futura.
- `Cod_Cliente` identifica o cliente, mas não identifica uma linha: 215 códigos aparecem duas vezes. Nesses pares, `CNPJ`, limites, indicadores, datas e `Estabelecimentos` são iguais; `Vendedor` muda em todos os pares e `Supervisor` muda em 212.
- A combinação `Cod_Cliente` + `Vendedor` + `Supervisor` é única na amostra. Ela pode identificar linhas nos dados de desenvolvimento, mas não é uma chave definitiva para a futura view. Não criar restrição de unicidade persistente baseada nessa suposição.
- Valores de crédito pertencem ao cliente. Em totais por cliente ou da carteira, deduplicar pelo identificador confirmado do cliente; nunca somar limites das linhas de vendedores sem essa deduplicação. Em listagens, preservar todas as associações.

## Campos do contrato baseado na planilha

Nomes abaixo são **exatamente os cabeçalhos da planilha** e orientam a implementação agora. Os nomes SQL e o mapeamento da view serão comparados somente quando ela estiver pronta. Não juntar dados de boletos para tentar reconstruir os campos de crédito.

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

## Situação no código atual

- `apps/imports/tasks.py` usa `LEGACY_DATABASE_VIEW`; o `.env` local define `VW_FIN_BOL_A`. A consulta atual é normalizada para **títulos de cobrança** e não serve para validar o novo relatório enquanto a view estiver em ajuste.
- Os filtros atuais por ano de emissão do título e por nome de cliente são específicos da cobrança. A Sprint 2 deve criar leitura própria para créditos **a partir da planilha de referência**, por meio de um contrato de fonte que permita trocar o adaptador quando a view estiver pronta, mantendo o fluxo de boletos intacto.
- `Customer` e `Receivable` não representam hoje uma posição de crédito por cliente e associação comercial. A Sprint 2 deve definir estrutura de leitura própria ou adaptação explícita, sem armazenar limite de crédito como valor de boleto. Dados pessoais da planilha não devem ser versionados em fixtures ou testes; usar exemplos sintéticos.

## Casos de dados para validação

| Caso observado | Ocorrências | Critério de aceitação |
| --- | ---: | --- |
| Código de cliente repetido | 215 pares | Preservar as duas linhas comerciais; não duplicar valores em agregados por cliente. |
| `Limite_Disponivel` negativo | 427 linhas | Preservar o sinal e permitir pesquisa/ordenação corretas. |
| `Ultima_Compra` como texto `NULL` | 1.087 linhas | Apresentar como ausência de data, sem erro de conversão. |
| `Ultima_Compra` igual a `01/01/1900` | 37 linhas | Não converter automaticamente em nulo até a origem confirmar que é sentinela. |
| `CNPJ` numérico com menos de 14 dígitos na planilha | 2.764 linhas | Tratar como texto na aplicação; não inferir zeros ou tipo de documento. |
| Mais de um estabelecimento na mesma célula | 5.259 linhas | Preservar todos os estabelecimentos, sem transformar a lista em um único estado. |

## Comparação definitiva quando a view estiver pronta (Sprint 5)

1. Entregar lista de colunas e tipos da `VW_FIN_BOL_A` ampliada, com mapeamento para os 12 nomes acima e uma amostra sem dados pessoais para testes.
2. Confirmar a granularidade da view, a chave estável da associação comercial e o identificador único de cliente; esclarecer se `CNPJ` pode conter CPF.
3. Confirmar a definição e o período de `Qtd_Titulos_Atrasados`, `Atraso_Medio_Dias`, `Maior_Compra`, `Limite_Credito` e `Limite_Disponivel`.
4. Confirmar a semântica de `NULL` e `01/01/1900` em `Ultima_Compra` e a data de referência dos dados.
5. Definir o vínculo de cliente com estado/estabelecimento quando houver vários, para filtros e permissões.
6. Reconciliar contagem de linhas, clientes distintos e indicadores monetários por cliente entre a nova view e uma extração da mesma data. A planilha de referência não serve como total permanente, pois a base poderá mudar.

**Conclusão da Sprint 1:** contrato de entrada, granularidade observada e casos de validação definidos exclusivamente pela planilha. A implementação das Sprints 2 a 4 pode avançar com a planilha e testes sintéticos. A comparação com a view e qualquer ajuste de mapeamento ficam para a Sprint 5.

## Implementação da Sprint 2

- `apps.credits` armazena posições de crédito em `CreditSnapshot` e `CreditRecord`, sem alterar `Customer`, `Receivable` ou a coleta de boletos. A linha da planilha é preservada por `source_row`, inclusive quando o mesmo cliente tem dois vendedores.
- `SpreadsheetCreditSource` valida o cabeçalho e converte as 12 colunas para um contrato interno (`CreditRow`). O serviço de carga aceita esse contrato, de modo que a futura leitura da view possa fornecer os mesmos registros sem mudar a API de consulta.
- A carga valida a planilha inteira antes de ativar uma nova posição e faz a troca em transação. Uma carga inválida mantém a posição anterior. A planilha não é copiada para o repositório.
- `python manage.py load_credit_spreadsheet /caminho/Relacao_Clientes.xlsx` carrega a planilha no banco configurado para o processo. No Docker, o caminho informado precisa existir **dentro do contêiner web**.
- Endpoints somente de leitura para Administrador e Gestor: `GET /api/credits/` (50 linhas por página, máximo 100), `GET /api/credits/<id>/` e `GET /api/credits/status/`. O status informa a hora de carregamento, não uma data de referência de negócio.
- A lista aceita `q` (código, razão social ou documento), `seller`, `supervisor`, `establishment`, `page`, `page_size` e `ordering`. A ordenação aceita os campos de cliente, limites, atraso, compra, vendedor e supervisor; prefixo `-` inverte a ordem. Ainda não há filtro por UF porque a planilha permite vários estados por cliente sem um campo de escopo inequívoco.
