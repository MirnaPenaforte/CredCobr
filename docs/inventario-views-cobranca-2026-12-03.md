# Inventário das views A de cobrança — 03/12/2026

Consulta somente leitura ao catálogo e às views do SQL Server `DMD`, esquema `dbo`, realizada antes da troca da fonte. A configuração local agora usa `LEGACY_DATABASE_VIEW=VW_DASH_FIN_BOL_A_` para cobrança. A view de créditos B não foi alterada.

## View usada anteriormente: `dbo.VW_FIN_BOL_A`

| Nº | Coluna | Tipo SQL | Aceita nulo |
| ---: | --- | --- | :---: |
| 1 | `Dias_Atraso` | `int` | Sim |
| 2 | `Dat_Vencimento` | `nvarchar(4000)` | Sim |
| 3 | `Dat_Emissao` | `nvarchar(4000)` | Sim |
| 4 | `Vlr_Documento` | `decimal(10,2)` | Sim |
| 5 | `Per_Juros` | `decimal(10,2)` | Sim |
| 6 | `Ao_Dia` | `decimal(10,2)` | Sim |
| 7 | `Vlr_Jrs+Mult` | `decimal(10,2)` | Sim |
| 8 | `Vlr_Atual` | `decimal(10,2)` | Sim |
| 9 | `Status_Documento` | `varchar(1)` | Sim |
| 10 | `Cod_Documento` | `int` | Não |
| 11 | `boleto_pacela` | `varchar(16)` | Não |
| 12 | `CNPJ` | `varchar(14)` | Sim |
| 13 | `Razao_Social` | `varchar(80)` | Sim |
| 14 | `Cidade` | `varchar(25)` | Sim |
| 15 | `UF` | `char(2)` | Sim |
| 16 | `Vendedor` | `varchar(15)` | Sim |
| 17 | `Cod_GrpCli` | `int` | Sim |
| 18 | `Gp_Cliente` | `varchar(25)` | Sim |
| 19 | `Cod_Agente` | `int` | Sim |
| 20 | `Cod_EstOri` | `int` | Sim |
| 21 | `Estabecimento` | `varchar(9)` | Sim |

**Status:** a coluna `Status_Documento` existe. Na consulta agregada, as 80.625 linhas retornaram `A`. A consulta de importação do aplicativo restringe o ano de emissão a 2026 e exclui dois clientes configurados em `build_legacy_query`; por isso a carga trouxe 79.944 linhas. O aplicativo mapeia `Status_Documento` para `Receivable.source_status`.

## Nova fonte configurada: `dbo.VW_DASH_FIN_BOL_A_`

| Nº | Coluna | Tipo SQL | Aceita nulo |
| ---: | --- | --- | :---: |
| 1 | `Dias_Atraso` | `int` | Sim |
| 2 | `Dat_Vencimento` | `nvarchar(4000)` | Sim |
| 3 | `Dat_Emissao` | `nvarchar(4000)` | Sim |
| 4 | `Vlr_Documento` | `decimal(10,2)` | Sim |
| 5 | `Per_Juros` | `decimal(10,2)` | Sim |
| 6 | `Ao_Dia` | `decimal(10,2)` | Sim |
| 7 | `Vlr_Jrs+Mult` | `decimal(10,2)` | Sim |
| 8 | `Vlr_Atual` | `decimal(10,2)` | Sim |
| 9 | `Status_Documento` | `varchar(1)` | Sim |
| 10 | `Num_Documento` | `varchar(15)` | Sim |
| 11 | `Cod_Documento` | `int` | Não |
| 12 | `Par_Documento` | `varchar(1)` | Sim |
| 13 | `Cgc_Cpf` | `varchar(14)` | Sim |
| 14 | `Codigo` | `int` | Não |
| 15 | `Razao_Social` | `varchar(80)` | Sim |
| 16 | `UF` | `char(2)` | Sim |
| 17 | `Vendedor` | `varchar(15)` | Sim |
| 18 | `Supervisor` | `varchar(30)` | Não |
| 19 | `Cod_GrpCli` | `int` | Sim |
| 20 | `Des_GrpCli` | `varchar(25)` | Sim |
| 21 | `Cod_Agente` | `int` | Sim |
| 22 | `Cod_EstOri` | `int` | Sim |
| 23 | `Cod_Estabe` | `int` | Não |
| 24 | `Observacao` | `text` | Sim |

**Status, supervisor e observação:** as três colunas existem. Uma consulta de uma linha retornou status `A`, supervisor preenchido e observação com conteúdo. Não foi possível contar todas as linhas nem listar a distribuição completa de status: a leitura agregada dessa view falhou no SQL Server com erro **245**, tentativa de converter um valor alfanumérico `varchar` em `int`. `SELECT TOP (0)` e `SELECT TOP (1)` funcionaram. A definição SQL da view não ficou disponível ao usuário de consulta. O problema precisa ser corrigido na origem antes de usar essa view para uma carga completa.

Em informação posterior, a equipe confirmou que a view nova também contém as colunas da `VW_FIN_BOL_A`. Esse esquema ampliado ainda não pôde ser conferido diretamente: a conexão SQL Server está indisponível na rede atual. O construtor da consulta dá prioridade às colunas originais (`boleto_pacela`, `CNPJ`, `Gp_Cliente`, `Estabecimento` e `Cidade`) quando elas coexistem com as alternativas listadas acima, preservando as chaves e os dados já usados na cobrança.

## Atualização da base local

Em 03/12/2026, o mesmo task Celery usado pelo botão de atualização do aplicativo importou a `dbo.VW_FIN_BOL_A` com resultado **concluído**: lote local **14**, **79.944 linhas lidas e importadas**, sem erro registrado. O banco local passou de **143.181** para **162.928** boletos. A importação faz atualização/inclusão por chave e mantém os registros antigos; o total local não representa somente a posição atual da view. Após a carga, todos os boletos locais tinham `source_status = 'A'`.

O aplicativo foi configurado para ler `VW_DASH_FIN_BOL_A_` e importar `Supervisor` e `Observacao` para `Receivable.supervisor` e `Receivable.source_observation`; ambos aparecem nos novos Excel de cobrança. `Status_Documento` alimenta o status financeiro A/Q. Para manter a identidade dos boletos já importados, `Cod_Documento` é o ID do título e `Num_Documento` + `Par_Documento` formam a parcela; `Cod_Estabe` é convertido para os nomes de empresa 0 = NOVA PE, 1 = NOVA CE, 3 = NOVA MULT e 4 = NOVA BA, observados na view de créditos. Essa correspondência precisa ser conferida com dados da view A quando o acesso ao SQL Server voltar. Em 03/12/2026, a tentativa de conexão terminou por timeout, antes de ler o esquema; a carga completa ainda não foi executada.

## Regra preparada para `Status_Documento`

- A regra informada para a próxima atualização da view é **`A` = em aberto** e **`Q` = quitado/pago**. A importação passa a gravar o código em `Receivable.source_status` e a atualizar `Receivable.financial_status` para `open` ou `paid` conforme o código. Códigos diferentes são rejeitados para evitar contabilização indevida. Importações sem status não alteram o status financeiro já conhecido.
- Um boleto que muda de `A` para `Q` permanece no banco para histórico, mas deixa de aparecer nas telas e APIs de cobrança, de aceitar novas ações de cobrança e de compor indicadores, rankings e **novos** relatórios Excel. Se a fonte voltar a informar `A`, a próxima importação volta a marcá-lo como aberto.
- O filtro **Status** da lista de boletos continua representando `CollectionStatus.status`, o andamento operacional da cobrança; a lista já exclui os boletos pagos antes de aplicar o filtro.
- A view ainda não disponibilizou `Q` na última consulta registrada: as **162.928** linhas locais tinham `source_status='A'` e `financial_status='open'`. A mudança efetiva na base local ocorrerá após a view ser atualizada e uma nova carga ser executada. Relatórios Excel já gerados são arquivos estáticos e precisam ser regenerados para refletir os pagamentos.

## Posição ativa em 04/12/2026

O lote **15** da `dbo.VW_DASH_FIN_BOL_A_` concluiu com **275.496 boletos distintos**. A importação anterior só atualizava/inseria e mantinha boletos que não reapareciam, o que deixou **87.098** registros antigos `A` na cobrança. A regra foi alterada para tratar cada carga completa como posição atual: boletos ausentes ficam `is_current=False`; boletos presentes ficam `is_current=True` com status financeiro derivado estritamente de `A` ou `Q`. O último lote concluído foi identificado localmente pelo intervalo de atualização, validado contra a contagem de 275.496 e marcado como posição ativa. Uma tentativa de nova conexão ao SQL Server terminou por timeout; nenhum dado da origem foi alterado.

Resultado local: **17.566** boletos atuais `A` em CE, **257.930** atuais `Q` pagos e **87.098** antigos fora da posição. Não há boletos atuais `A` em BA ou PE neste lote. Os seis Excel de cobrança foram regenerados: CE contém 17.566 boletos no consolidado; BA e PE, zero. Nenhuma aba de boletos contém `Q`. A próxima carga bem-sucedida substituirá essa posição automaticamente; uma carga vazia, inválida ou incompleta preserva a posição atual.
