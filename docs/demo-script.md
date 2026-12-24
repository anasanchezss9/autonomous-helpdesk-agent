# Demo script (2 minutes)

The demo has one idea: a chatbot answers, an agent acts, and the audit trail shows what it did.

1. **Queue (20 s).** Open the ServiceNow queue. Thirteen tickets. Some match an article in the knowledge base
   (password, VPN, printer, Office, shared folder). Others do not (an SAP dump, an ERP integration, a Power BI
   mismatch). Point out the 0% automation rate.
2. **Knowledge base (15 s).** Show the eight articles. The agent searches them by similarity.
3. **New ticket (20 s).** Open a ticket from the "+ New ticket" button, for example "Microsoft Teams keeps freezing
   during video calls".
4. **Run the agent (60 s, time-lapsed).** The agent reads one ticket at a time, searches, decides and acts. Say that
   it is not a chatbot: it has seven tools.
5. **Result.** Six tickets answered from the knowledge base, three escalated. The automation rate updates.
6. **E-mail (10 s).** Gmail tab: the reply to the requester is the article's steps, and the ticket is closed.
7. **Escalation (20 s).** Open the SAP Z999 ticket. There is no article, so the agent does not invent a fix. It checks
   the analyst load, reassigns the ticket to the least busy analyst, e-mails them and posts in Slack.
8. **Audit trail (15 s).** Every read, search, e-mail, reassignment and Slack message is one row in a Unity Catalog
   table. This answers "how do I know what it did?".
9. **MCP (10 s).** The same seven actions are exposed over MCP at `/mcp`, so a supervisor agent can call them.

Before recording: click **Reset demo** so the queue is back to its initial state.
