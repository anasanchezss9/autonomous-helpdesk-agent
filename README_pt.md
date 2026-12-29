# Chamados de help desk de TI resolvidos por um agente, com trilha de auditoria

A fila de TI enche de perguntas iguais: como instalar o Office, como configurar a VPN, acesso a uma pasta compartilhada.
Cada uma espera por um analista, e as urgentes esperam atrás delas. O custo é o tempo entre o pedido e a resposta, e o
dia dos analistas gasto em perguntas que uma base de conhecimento já responderia.

Este build põe um agente na fila. Ele lê o chamado, pesquisa a base de conhecimento por similaridade, responde ao
solicitante por e-mail e fecha o chamado quando um artigo cobre o problema. Quando nenhum cobre, ele escala para o
analista menos ocupado e publica um alerta no Slack. Quando o analista publica a solução como artigo, o próximo chamado
parecido é respondido a partir dele. Cada passo é gravado numa tabela de auditoria: um chatbot responde, um agente age
no sistema e deixa um rastro, e esse rastro é o que a demo mostra.

Tudo roda em dados sintéticos: os analistas, os solicitantes, os chamados e os artigos são fictícios, e e-mail e Slack são
simulados como tabelas. Nada chega a uma caixa de e-mail ou canal real.

> **Português.** Versão principal em inglês: [README.md](README.md). A interface tem o seletor **EN | PT** no topo, e o
> inglês é o padrão. A escolha fica lembrada no navegador, e `?lang=pt` ou `?lang=en` na URL seleciona diretamente. O
> seletor muda a interface e o idioma em que o agente escreve aos solicitantes e analistas. A fila e a base de
> conhecimento são semeadas em inglês e continuam em inglês nos dois modos, porque são dados da demo.

Dois minutos e meio de app ([vídeo, MP4](docs/media/helpdesk-agente-autonomo-en.mp4)): a fila, um chamado novo que o
agente responde a partir da base de conhecimento, uma escalação para o analista menos ocupado, o artigo do analista que o
próximo chamado parecido usa, e a trilha de auditoria. Depois, as mesmas sete ações aparecem via MCP.

## O que mostra

A demo não tem números de desempenho fixos: a fila e os contadores voltam ao estado inicial com **Reset demo**. Estes são
os passos do vídeo e o que cada um prova.

| Passo | O que mostra |
|---|---|
| A fila | Treze chamados em quatro prioridades (P1 a P4), os abertos e a taxa de automação |
| A base de conhecimento | Oito artigos, pesquisados por similaridade com o chamado |
| O agente responde | Um chamado resolvido a partir de um artigo, com a resposta enviada ao solicitante |
| A escalação | Nenhum artigo cobre: o chamado vai para o analista menos ocupado, e um alerta é publicado no Slack |
| O artigo novo | A solução do analista é publicada, e o próximo chamado parecido é resolvido a partir dela na hora |
| A trilha de auditoria | Cada leitura e escrita, como uma linha que pode ser lida de volta |

## Arquitetura

![Arquitetura: o analista de TI, o solicitante e um cliente MCP opcional, o Databricks App com a interface e a API, o laço do agente e o log de ações, o Model Serving, o Vector Search, o SQL warehouse e as tabelas do Unity Catalog](docs/img/arquitetura.svg)

- O app é um Databricks App: FastAPI e uvicorn servem a interface num único arquivo, a API REST e o servidor MCP em
  `/mcp`, na mesma porta.
- O laço do agente chama um endpoint Claude no Model Serving. A cada passo, o modelo decide qual das sete ferramentas
  chamar: pesquisar a base de conhecimento, consultar a carga dos analistas, responder e resolver, reatribuir, enviar
  e-mail e publicar no Slack.
- O Vector Search indexa a tabela `kb_articles`. A pesquisa responde o chamado a partir de um artigo, ou o agente escala.
- Todas as tabelas estão no Unity Catalog e são acessadas por um SQL warehouse: `tickets`, `analysts`, `kb_articles`,
  `sent_emails`, `slack_messages` e `action_log`. O service principal do app recebe os privilégios listados nos passos
  de instalação.

## O app

**Fila.** Os chamados por prioridade, os contadores de status e a taxa de automação, com a carga dos analistas à esquerda.

![Fila com os contadores, a divisão das resoluções entre o agente e o time e os chamados por status](docs/img/01-fila-en.png)

**Base de conhecimento.** Os artigos que o agente pesquisa por similaridade com cada chamado.

![Base de conhecimento com seus artigos](docs/img/02-base-conhecimento-en.png)

**Um chamado.** O chamado abre num painel lateral com número, prioridade, texto e solicitante, que é um usuário fictício.

![Chamado no painel lateral: INC0010005, integração ERP com a transportadora parou de sincronizar](docs/img/03-chamado-escalado-en.png)

## Como rodar

Requisitos: um workspace Databricks com Unity Catalog, um SQL warehouse, um endpoint de serving para um modelo de chat (o
padrão é `databricks-claude-sonnet-5`), Vector Search e o Databricks CLI configurado com um perfil.

```bash
# 1. Crie o schema, as tabelas, os dados e o índice do Vector Search.
#    Use um endpoint de Vector Search que exista no seu workspace.
cd app
python3 setup.py --profile <perfil> --warehouse <warehouse-id> --vs-endpoint <nome-do-endpoint-vs>

# 2. Crie o app com o warehouse e o endpoint do modelo como recursos.
databricks apps create helpdesk-agente-autonomo -p <perfil> --json '{"resources":[
  {"name":"sql-warehouse","sql_warehouse":{"id":"<warehouse-id>","permission":"CAN_USE"}},
  {"name":"llm","serving_endpoint":{"name":"databricks-claude-sonnet-5","permission":"CAN_QUERY"}}]}'

# 3. Envie o código e faça o deploy. O app.yaml lê o warehouse dos recursos do app.
databricks sync . /Workspace/Shared/helpdesk-agente-autonomo/app -p <perfil>
databricks apps deploy helpdesk-agente-autonomo \
  --source-code-path /Workspace/Shared/helpdesk-agente-autonomo/app -p <perfil>

# 4. Dê ao service principal do app acesso ao warehouse e ao catálogo.
#    Sem isso o app sobe, mas a tela fica vazia.
#    O client ID sai de: databricks apps get helpdesk-agente-autonomo -p <perfil>
#    (campo service_principal_client_id)
#    GRANT USE CATALOG ON CATALOG <catalogo> TO `<sp-client-id>`;
#    GRANT USE SCHEMA, SELECT, MODIFY ON SCHEMA <catalogo>.<schema> TO `<sp-client-id>`;
```

Localmente, `DATABRICKS_PROFILE=<perfil> WAREHOUSE_ID=<warehouse-id> uvicorn app:app --reload` dentro de `app/`. Entre
rodadas da demo, clique em **Reset demo** no app, ou rode `setup.py` de novo.

## Como foi construído

O app gira em torno de um laço: o modelo lê o chamado e escolhe uma ferramenta, o app a executa sobre as tabelas, e o
resultado volta ao modelo até o chamado ser respondido ou escalado. Estas são as decisões e armadilhas que o moldaram:

- **Os canais são tabelas.** E-mail e Slack são `sent_emails` e `slack_messages`. Para conectar sistemas reais, troque as
  funções de `servicenow_core.py` por chamadas de API; o laço não muda.
- **Alguns endpoints de modelo rejeitam `temperature`.** A chamada de chat tenta de novo sem o parâmetro quando o endpoint
  o recusa.
- **Um artigo publicado vira pesquisável na hora.** A base é sincronizada sob demanda, mas o service principal do app
  não tem permissão para essa sincronização, mesmo com MANAGE no índice. Até a próxima sincronização, o `search_kb` também
  casa os artigos publicados em tempo de execução (`KB-RT-*`) por palavras em comum, e o laço "aprender com o analista"
  funciona na demo.
- **O Vector Search guarda histórico por 365 dias.** O `setup.py` define o histórico de mudanças Delta da tabela de origem,
  porque um índice que fica atrás dessa retenção para de sincronizar com erro e precisa ser recriado.
- **A resposta do agente segue o idioma escolhido no topo.** A fila e os artigos ficam em inglês nos dois modos.

## Ressalvas

- Exemplo para demonstrações. Adapte aos seus dados e à sua governança antes de qualquer uso real.
- O agente pode fechar e reatribuir qualquer chamado. Não há segurança em nível de linha nem identidade por usuário; numa
  implantação real, os papéis que fecham chamados devem ser separados dos que reatribuem.
- E-mail e Slack são tabelas, não canais reais.
- O índice depende da retenção acima. Se parar de sincronizar, recrie-o.
