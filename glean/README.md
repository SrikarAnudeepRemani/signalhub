# SignalHub inside Glean

SignalHub plugs into Glean through Glean's two documented extension points.

| Need | Glean feature | SignalHub piece |
|---|---|---|
| Ask about, connect and disconnect signals from Glean Assistant or Agents | **Remote MCP server as Actions** (Admin console → Platform → Actions) | `https://<API_URL>/mcp`: tools `list_signals`, `get_signal_status`, `connect_signal`, `disconnect_signal`, `get_overview`, `get_recent_items`, `search_items`, `create_event` |
| Find captured items in Glean Search and in Assistant answers | **Indexing API custom datasource** | `glean/datasource.json` + `glean/index_items.py`; each document is visible only to its owner (`allowedUsers`) |

## A. Add SignalHub as a remote MCP server (Glean admin)
1. Go to Glean **Admin console → Platform → Actions** (some tenants label it *Tools*) and add a **remote MCP server**.
2. URL: `https://<API_URL>/mcp` (Streamable HTTP).
3. **Authentication:**
   - **Demo:** use **API key**. Glean sends `Authorization: Bearer <key>`; use a SignalHub key from Settings → *Create a key*.
   - **Production:** use **OAuth User**. Each user authorizes once through the enterprise IdP (Entra ID), and SignalHub maps the verified email to the user's account.
4. Enable the tools for a test group, then ask Glean Assistant: *"Which SignalHub signals are connected?"*, *"What did I capture from Outlook today?"*, *"Disconnect Slack."*, *"Book 30 minutes tomorrow at 3 PM."* (`create_event` cannot invite guests, on purpose.)

## B. Make captured items searchable (Indexing API)
```bash
export GLEAN_INSTANCE=<your-instance> GLEAN_INDEXING_TOKEN=<indexing token from Glean admin>
export SIGNALHUB_API=https://<API_URL> SIGNALHUB_PAT=<shp_pat_...> OWNER_EMAIL=<user's Glean email>
uv run --project backend python glean/index_items.py --setup     # creates the "signalhub" datasource
uv run --project backend python glean/index_items.py             # indexes the latest items
```
Then enable the datasource for a test group in the Glean admin console.

The script adds what is there when it runs, so run it on a schedule to keep the search current. Adding every item the moment it is captured is not built. Its place would be `app/core/services/fanout.py`. Questions to Glean Assistant do not need any of this, because part A reads the live data.

## C. Demo without a Glean tenant
Glean has no free self-serve tenant, so the **same MCP server** is shown in two other standard MCP hosts.
- **MCP Inspector:**
  1. Run `npx @modelcontextprotocol/inspector`.
  2. Choose transport *Streamable HTTP*, URL `https://<API_URL>/mcp`, header `Authorization: Bearer <shp_pat_...>`.
  3. List the tools, then call `list_signals` and `get_recent_items`.
- **Claude Code:**
  ```bash
  claude mcp add --transport http signalhub https://<API_URL>/mcp --header "Authorization: Bearer <shp_pat_...>"
  claude   # "Use signalhub: summarise everything I captured in the last hour"
  ```
- **Check the Glean document mapping without a tenant:** `uv run --project backend python glean/index_items.py --dry-run`

The same server also works in Microsoft Copilot Studio and ChatGPT connectors, so one integration covers every enterprise AI surface.
