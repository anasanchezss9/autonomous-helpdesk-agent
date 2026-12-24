# Agente Autônomo de Help Desk de TI

Um Databricks App em que um agente assume a fila de chamados de TI e trabalha sozinho: lê o chamado, busca a
solução na base de conhecimento por similaridade, responde o solicitante por e-mail e fecha o chamado. Quando nenhum
artigo cobre o problema, escala para o analista com menos chamados abertos e avisa no Slack. Cada passo é gravado
numa tabela de auditoria no Unity Catalog.

A demo mostra a diferença entre um chatbot, que responde, e um agente, que age dentro do sistema, e a trilha de
auditoria que mostra o que ele fez. A tela imita uma fila do ServiceNow.

Versão em inglês (principal): [README.md](README.md).

> Todos os dados são sintéticos (analistas, solicitantes, chamados e artigos fictícios). E-mail e Slack são
> simulados: as mensagens são gravadas em tabelas; nada é enviado a uma caixa de e-mail ou canal real.

## O que demonstra

- **Laço de tool calling**: um modelo Claude no Databricks Model Serving decide quais das sete ferramentas chamar
  (buscar na base, consultar carga dos analistas, resolver, reatribuir, enviar e-mail, Slack).
- **Busca na base de conhecimento**: Vector Search sobre os artigos, com decisão por similaridade (responder ou escalar).
- **Governança**: cada leitura e escrita vira uma linha em `action_log`, no Unity Catalog.
- **Interoperabilidade**: as mesmas sete ações são expostas como servidor MCP em `/mcp`.
- **Taxa de automação**: KPI no topo da fila (resolvidos pela IA / total resolvido).

## Idiomas

A interface tem o seletor **EN | PT** no cabeçalho. O padrão é inglês. A escolha fica salva no navegador, e
`?lang=pt` ou `?lang=en` na URL seleciona diretamente. O seletor muda a interface e o idioma em que o agente escreve
ao solicitante e aos analistas. A fila e a base de conhecimento são semeadas em inglês e continuam em inglês nos dois
modos.

## Arquitetura

| Componente | Tecnologia | Papel |
|---|---|---|
| Interface | HTML único servido pelo FastAPI | Fila, base de conhecimento, caixa de Gmail/Slack simulada, auditoria |
| Backend | FastAPI + uvicorn | API REST e servidor MCP na mesma porta |
| Agente | Claude no Databricks Model Serving (`LLM_ENDPOINT`) | Laço de tool calling |
| Busca | Vector Search sobre `kb_articles` | Encontra o artigo que responde o chamado |
| Dados | Unity Catalog via SQL warehouse | `tickets`, `analysts`, `kb_articles`, `sent_emails`, `slack_messages`, `action_log` |

## Estrutura do repositório

| Caminho | Conteúdo |
|---|---|
| `app/app.py` | API, montagem do MCP e frontend estático |
| `app/server/agent_runner.py` | Laço de tool calling no endpoint do modelo, com o idioma da resposta |
| `app/server/routes.py` | Endpoints do app, incluindo o disparo do agente |
| `app/server/servicenow_core.py` | Acesso às tabelas e ao Vector Search |
| `app/server/servicenow_server.py` | As sete ferramentas expostas por MCP |
| `app/server/seed_data.py` | Analistas, base de conhecimento e fila sintéticos |
| `app/server/demo_reset.py` | Volta a demo ao estado inicial |
| `app/setup.py` | Cria schema e tabelas, carrega os dados e cria o índice |
| `app/frontend/dist/index.html` | A interface inteira (textos em inglês e português) |
| `docs/demo-script.md` | Roteiro sugerido de 2 minutos (em inglês) |

## Como rodar

Requisitos: workspace Databricks com Unity Catalog, SQL warehouse, endpoint de serving para um modelo de chat (o padrão
é `databricks-claude-sonnet-5`), Vector Search e o Databricks CLI configurado com um perfil.

```bash
# 1. Cria o schema, as tabelas, os dados e o índice do Vector Search.
cd app
python3 setup.py --profile <perfil> --warehouse <warehouse-id> --vs-endpoint <nome-do-endpoint-vs>

# 2. Cria o app com o warehouse e o endpoint do modelo como recursos.
databricks apps create helpdesk-agente-autonomo -p <perfil> --json '{"resources":[
  {"name":"sql-warehouse","sql_warehouse":{"id":"<warehouse-id>","permission":"CAN_USE"}},
  {"name":"llm","serving_endpoint":{"name":"databricks-claude-sonnet-5","permission":"CAN_QUERY"}}]}'

# 3. Sobe o código e faz o deploy. O app.yaml lê o warehouse dos recursos do app.
databricks sync . /Workspace/Users/<voce>/helpdesk-agente-autonomo/app -p <perfil>
databricks apps deploy helpdesk-agente-autonomo \
  --source-code-path /Workspace/Users/<voce>/helpdesk-agente-autonomo/app -p <perfil>

# 4. Libera o service principal do app no warehouse e no catálogo.
#    Sem isso o app sobe e a tela fica vazia.
```

Localmente: `DATABRICKS_PROFILE=<perfil> WAREHOUSE_ID=<warehouse-id> uvicorn app:app --reload` dentro de `app/`.

Entre rodadas da demo, clique em **Resetar demo** no app (ou rode `setup.py` de novo).

## Limitações conhecidas

- **Atualização da base pela interface.** Quando um analista publica uma solução, o artigo é gravado na tabela e o
  app pede ao Vector Search que sincronize. O índice sincroniza sob demanda, e o service principal do app tem essa
  sincronização negada mesmo com MANAGE no índice e CAN_RUN no pipeline dele; o app registra o resultado na trilha
  de auditoria (`index_sync`). Para o laço "aprender com o analista" funcionar na hora, o `search_kb` também encontra
  os artigos publicados em tempo de execução (`KB-RT-*`) por palavras em comum, até a próxima sincronização feita
  pelo dono do índice (ou troque o índice para pipeline contínuo, que custa mais).
- **Permissões.** O agente pode fechar e reatribuir qualquer chamado. Não há segurança em nível de linha nem identidade
  por usuário. Num cenário real, quem fecha e quem reatribui devem ser perfis diferentes.
- **Canais simulados.** E-mail e Slack são tabelas. Para conectar a sistemas reais, troque as funções de
  `servicenow_core.py` por chamadas de API; o laço do agente não muda.
- **Retenção do Vector Search.** A tabela de origem mantém o histórico do Delta por 365 dias (definido pelo
  `setup.py`). Se o índice parar de sincronizar com erro de retenção, recrie o índice.

## Licença

Exemplo para demonstrações. Adapte aos seus dados e à sua governança antes de qualquer uso real.
