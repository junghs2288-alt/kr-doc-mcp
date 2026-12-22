# kr-doc-mcp — Korean Documents, Business Days & Tax Withholding for AI Agents

[![MCPize](https://img.shields.io/badge/MCPize-Try%20Free%20%C2%B7%2050%20calls%2Fmo-6E56CF)](https://mcpize.com/mcp/kr-doc-mcp)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![tests](https://img.shields.io/badge/tests-119%20passing-brightgreen)](tests)
[![Glama](https://glama.ai/mcp/servers/junghs2288-alt/kr-doc-mcp/badges/score.svg)](https://glama.ai/mcp/servers/junghs2288-alt/kr-doc-mcp)

**[Try Free on MCPize →](https://mcpize.com/mcp/kr-doc-mcp)** — Free tier: 50 tool calls/month at $0. Pro: $9/month for 1,000 calls. Or self-host the MIT code.

**한국어:** 한글 `.hwpx` → 마크다운 변환, 대한민국 영업일·공휴일(대체공휴일) 계산 2024–2035, 부가세 10%·3.3% 원천징수 정산표 — AI 에이전트(Claude, Cursor, VS Code)가 직접 부르는 MCP 서버.

An MCP server that gives AI agents three tools they **cannot reliably do on their own**:

| Tool | What it does | Why an LLM can't do it alone |
| --- | --- | --- |
| `parse_hwpx_to_markdown` | Extracts text, headings, Markdown tables (incl. merged cells), images and metadata from Korean **`.hwpx`** (Hancom Office Hangul / OWPML) files | `.hwpx` is a binary OWPML (ZIP + XML) package — models can't unzip and parse its XML in their head |
| `kr_business_days_calc` | Adds/counts **Korean business days** with the official public-holiday calendar **2024–2035**, including **substitute holidays (대체공휴일)**, election days and temporary holidays | Substitute-holiday rules are year-specific (Seollal/Chuseok only get a substitute when a Sunday overlaps; 제헌절·노동절 became holidays in 2026; 1/1 and 현충일 never do). Models hallucinate these dates |
| `kr_vat_and_withholding_calc` | Exact **Korean VAT 10% + withholding tax** settlement tables (freelancer 3.3% = 3% + 0.3%, other income 8.8% effective on gross, general other income 22% via custom rate, VAT-inclusive or VAT-exclusive) | Multi-step decimal tax math with Korean invoice line items; easy to get rounding or the withholding base wrong |

**Stateless · No external calls · Document content stays in memory (not written to disk or logged) · Runs in a 512 MB container (MCPize hosting tier).**

---

## Quick start (30 seconds)

1. Open the **[MCPize listing](https://mcpize.com/mcp/kr-doc-mcp)** and create a free account to get your API key. The **Free** plan includes 50 tool calls per month.
2. Connect your MCP client:

**Cursor** — add to `~/.cursor/mcp.json` (or `.cursor/mcp.json` in a project):

```json
{
  "mcpServers": {
    "kr-doc-mcp": {
      "url": "https://kr-doc-mcp.mcpize.run",
      "headers": {
        "Authorization": "Bearer YOUR_API_KEY"
      }
    }
  }
}
```

**Claude Desktop / claude.ai / mobile** — on the MCPize listing click **Add it to Claude**, then click **Add** and **Connect**, and sign in with MCPize. It adds `kr-doc-mcp` as a custom connector.

**Claude Code:**

```bash
claude mcp add --transport http --scope user kr-doc-mcp https://kr-doc-mcp.mcpize.run \
  --header "Authorization: Bearer YOUR_API_KEY"
```

**VS Code:**

```bash
code --add-mcp '{"name":"kr-doc-mcp","type":"http","url":"https://kr-doc-mcp.mcpize.run","headers":{"Authorization":"Bearer YOUR_API_KEY"}}'
```

Replace `YOUR_API_KEY` with the key from your MCPize dashboard. No account? Run it yourself — see [Local development](#local-development-from-this-repository).

### What you can ask

- **HWPX → Markdown:** "이 hwpx 계약서를 마크다운으로 정리해줘 — 표는 그대로 유지해." → `parse_hwpx_to_markdown`
- **Korean business days:** "2026-12-24부터 영업일 기준 3일 뒤가 언제야?" → `kr_business_days_calc`
- **VAT + 3.3% withholding:** "공급가 3,300,000원 프리랜서 인보이스 정산표 만들어줘." → `kr_vat_and_withholding_calc`

---

## Tools

### 1. `parse_hwpx_to_markdown`

Parse a Korean `.hwpx` document into clean Markdown.

**Inputs**

| Parameter | Type | Description |
| --- | --- | --- |
| `base64_data` | string | Base64 (or `data:...;base64,...` URL) of the `.hwpx` bytes. **Use this on hosted servers.** |
| `file_path` | string | Local path readable by the server process. **Disabled by default on hosted/remote servers** so a remote caller cannot read server files; for local/stdio use, start the server with `KR_DOC_MCP_ALLOW_FILE_PATH=1`. On MCPize, always use `base64_data`. |
| `filename` | string | Optional filename echoed in the result. |
| `include_metadata` | bool (default `true`) | Title/creator/dates/subject from `Contents/content.hpf`. |
| `include_tables` | bool (default `true`) | Markdown tables when true; plain `a \| b` rows when false. |
| `include_images` | bool (default `true`) | Emit `![image](BinData/...)` placeholders. |
| `max_chars` | int (default `100000`) | Truncate Markdown beyond this length. `0` and values above the hard cap are limited to 1,000,000 characters. |

**Output (excerpt)**

```json
{
  "ok": true,
  "format": "hwpx",
  "filename": "report.hwpx",
  "markdown": "# 2026년 4분기 정산 보고서\n\n## 1. 개요\n\n| 항목 | 금액 | 비고 |\n| --- | --- | --- |\n| 공급가액 | 1,000,000 | VAT 별도 \\| 원 |\n| 합계 |   | 1,100,000 |",
  "metadata": {"title": "2026년 4분기 정산 보고서", "creator": "홍길동", "created_at": "2026-10-01T01:00:00Z", "hwpx_version": "5.1.0"},
  "stats": {"sections": 1, "paragraphs": 7, "headings": 2, "tables": 1, "table_rows": 3, "images": 1, "characters": 198, "truncated": false},
  "warnings": []
}
```

* Headings come from Hangul style names (`heading N`, `개요 N`) and paragraph outline levels.
* Merged cells (`cellSpan`) keep grid positions: spanned slots are left empty in the Markdown row.
* Bullet paragraphs (`paraPr heading type="BULLET"`) become `- item`; tabs and line breaks are preserved.
* Errors are returned as `{"ok": false, "error": {"code": "...", "message": "..."}}` — e.g. `INVALID_HWPX`, `ENCRYPTED_HWPX`, `INPUT_TOO_LARGE`, `ZIP_SAFETY`, `UNSAFE_XML`, `NOT_FOUND`, `INVALID_ARGUMENT`.
* Safety limits: ≤ 40 MB input, ≤ 2,000 zip entries, ≤ 80 MB uncompressed, compression-ratio guard against zip bombs, XML parsed in memory only.

### 2. `kr_business_days_calc`

Korean business-day / deadline calculator based on 「공휴일에 관한 법률」 and 「관공서의 공휴일에 관한 규정」 (대통령령 제36290호, amended 2026-04-30).

**Modes**

| `mode` | Required | Result |
| --- | --- | --- |
| `"add"` (default) | `start_date`, `days` | Nth business day from `start_date` (`start_date` is day 0; negative `days` moves backward) |
| `"between"` | `start_date`, `end_date` | Signed business days after `start_date` up to and including `end_date` |
| `"holidays"` | `year` (or `start_date`) | Full official holiday calendar incl. substitutes |

**Other inputs:** `include_saturday` (default `false`), `extra_holidays` / `extra_working_days` (lists of `YYYY-MM-DD`, e.g. company holidays or make-up workdays), `include_steps` (default `true`, capped at 250 steps).

**Errors:** `INVALID_ARGUMENT` (bad mode, missing `days`/`end_date`, overlapping extra dates), `INVALID_DATE` (not `YYYY-MM-DD`), `YEAR_OUT_OF_RANGE`, `RANGE_TOO_LARGE` (`between` over 10 years or `days` beyond ±2000).

**Example**

```json
// kr_business_days_calc(mode="add", start_date="2026-12-24", days=1)
{
  "ok": true, "mode": "add", "start_date": "2026-12-24", "business_days_to_add": 1,
  "result_date": "2026-12-28", "result_weekday": "Monday", "result_weekday_ko": "월",
  "non_business_days_skipped": [
    {"date": "2026-12-25", "weekday_ko": "금", "reason": "public_holiday", "label": "기독탄신일(성탄절)"},
    {"date": "2026-12-26", "weekday_ko": "토", "reason": "weekend_saturday", "label": "토요일"},
    {"date": "2026-12-27", "weekday_ko": "일", "reason": "weekend_sunday", "label": "일요일"}
  ],
  "data_as_of": "2026-12-21", "supported_years": [2024, 2035]
}
```

**Calendar coverage (verified against KASI / 월력요항):**

* 2024 substitutes: 02-12, 05-06 · 2025: 03-03, 05-06, 10-08 · 2026: 03-02, 05-25, 08-17, 10-05
* 2027: 02-09, 05-03, 07-19, 08-16, 10-04, 10-11, 12-27 · 2028: 10-05 (Chuseok overlaps 개천절)
* 2026 public holidays: 22 days (incl. **노동절 5/1** and **제헌절 7/17**, restored in 2026; 2026 workdays = **245**)
* Election days (2024-04-10, 2025-06-03, 2026-06-03, 2028-04-12) and temporary holidays (2024-10-01, 2025-01-27) are included.
* 2028+ lunar dates are provisional until the official yearly notice; future elections/temporary holidays are added when announced.

### 3. `kr_vat_and_withholding_calc`

Exact Korean VAT + withholding settlement table (Decimal arithmetic, no float drift).

| Parameter | Default | Description |
| --- | --- | --- |
| `amount` | — | KRW amount (number or numeric string, commas allowed) |
| `amount_includes_vat` | `false` | `false`: supply amount (VAT 별도); `true`: amount already includes 10% VAT (역산) |
| `vat_rate_percent` | `10` | VAT rate |
| `withholding_type` | `freelancer_3_3` | `freelancer_3_3` (사업소득 3% + 지방세 0.3%), `other_income_8_8` (8.8% effective rate on the gross payment for other income with 60% deemed expenses — 원고료·인세·일시적 강연료), `none`, `custom` (for general other income without deemed expenses use `custom` with 22%) |
| `withholding_rate_percent` | — | Total rate for `custom` |
| `withholding_basis` | `supply` | `supply` (공급가액, standard for freelancers) or `total` |
| `rounding` | `half_up` | `half_up` / `floor` / `ceil` |
| `truncate_to_10_won` | `false` | Floor computed taxes to 10-won units |

**Example** — `kr_vat_and_withholding_calc(amount=1000000)`

| 항목 | 금액(원) |
| --- | ---: |
| 공급가액 | 1,000,000 |
| 부가가치세 (10%) | 100,000 |
| 청구 합계 (세금계산서·인보이스) | 1,100,000 |
| 원천징수 사업소득세 (3%) | 30,000 |
| 원천징수 지방소득세 (0.3%) | 3,000 |
| 원천징수 합계 | 33,000 |
| **실지급액 (입금액)** | **1,067,000** |

The response also includes `invoice`, `withholding`, `payout` objects with unrounded Decimal strings, `_formatted` variants, a `settlement_table` array (Korean/English labels) and `notes` citing 부가가치세법 제30조 / 소득세법 제127조·제129조. Invalid inputs (negative amount, rate out of range, boolean, missing `withholding_rate_percent` for `custom`) return `INVALID_ARGUMENT` with a message instead of raising.

---

## Pricing

| Plan | Price | What you get |
| --- | --- | --- |
| **Free** | **$0** | **50 tool calls / month** (10 requests/min) — enough to try all three tools |
| **Pro** | **$9 / month** (or $90/year) | 1,000 tool calls / month (50 requests/min), all three tools |
| Enterprise / heavy use | Self-host | MIT code, no limits when you run it locally |

The tools are deterministic and use no LLM tokens of their own: the server is stateless, requires no external services, and uses only the Python standard library for parsing, holiday and tax logic. Plan limits are set on the MCPize listing; payment and API keys are handled by the MCPize gateway.

---

## Connect

### Hosted on MCPize (recommended)

The MCPize listing gives the exact connection settings: **Streamable HTTP at `https://kr-doc-mcp.mcpize.run`** with the header `Authorization: Bearer YOUR_API_KEY` (the gateway URL has no `/mcp` suffix — copy it as shown on the listing). Your API key comes from the MCPize dashboard after you pick a plan.

| Client | How to connect |
| --- | --- |
| Claude Desktop / claude.ai / mobile | Click **Add it to Claude** on the [MCPize listing](https://mcpize.com/mcp/kr-doc-mcp), then click **Add** and **Connect**, and sign in with MCPize |
| Cursor | Add the JSON below to `~/.cursor/mcp.json` or `.cursor/mcp.json` |
| Claude Code | `claude mcp add --transport http --scope user kr-doc-mcp https://kr-doc-mcp.mcpize.run --header "Authorization: Bearer YOUR_API_KEY"` |
| VS Code | `code --add-mcp '{"name":"kr-doc-mcp","type":"http","url":"https://kr-doc-mcp.mcpize.run","headers":{"Authorization":"Bearer YOUR_API_KEY"}}'` |

```json
{
  "mcpServers": {
    "kr-doc-mcp": {
      "url": "https://kr-doc-mcp.mcpize.run",
      "headers": {
        "Authorization": "Bearer YOUR_API_KEY"
      }
    }
  }
}
```

### Local development (from this repository)

Requires Python 3.11+ (tested on 3.12). The FastMCP app speaks Streamable HTTP at `/mcp` on `http://127.0.0.1:8080` and exposes `GET /health`; it needs no API key.

```bash
uv sync
uv run pytest                       # 119 unit + MCP protocol tests
uv run python -m kr_doc_mcp.server  # http://127.0.0.1:8080/mcp, health at /health
KR_DOC_MCP_ALLOW_FILE_PATH=1 uv run python -m kr_doc_mcp.server  # enable local file_path input
# or inspect with: npx @modelcontextprotocol/inspector  (Streamable HTTP → http://127.0.0.1:8080/mcp)
```

Local client config (no account, no API key):

```json
{
  "mcpServers": {
    "kr-doc-mcp": {
      "url": "http://127.0.0.1:8080/mcp"
    }
  }
}
```

## Use cases

* **Freelancer invoices & settlements** — compute supply amount, 10% VAT, 3.3% withholding and the exact net payout for a Korean invoice, in either VAT-exclusive or VAT-inclusive form.
* **Korean filing & payment deadlines** — find the date N Korean business days from today while skipping weekends, public holidays, substitute holidays and election days.
* **Contracts and reports into RAG** — convert Hancom Office `.hwpx` contracts, proposals and reports into Markdown with intact tables before indexing or summarizing.
* **Holiday-aware automation** — list the official holiday calendar for a year (2024–2035) to schedule publishing, reminders or support rotations.
* **Agents that must not guess** — daily stand-ups, accounting and scheduling agents that would otherwise hallucinate Korean dates or tax arithmetic.

## Example prompts

* "이 hwpx 계약서를 마크다운으로 정리해줘 — 표는 그대로 유지해." → client reads the file, sends base64 to `parse_hwpx_to_markdown`
* "오늘(2026-12-24)부터 영업일 기준 3일 안에 낼 서류 마감일이 언제야?" → `kr_business_days_calc(mode="add", start_date="2026-12-24", days=3)`
* "2027년 설 연휴랑 대체공휴일 알려줘." → `kr_business_days_calc(mode="holidays", year=2027)`
* "공급가 3,300,000원 프리랜서 인보이스 정산표 만들어줘. 부가세 포함이야." → `kr_vat_and_withholding_calc(amount=3300000, amount_includes_vat=True)`

## Accuracy, limitations & privacy

* **Holiday data as of 2026-12-21.** Rules: 「공휴일에 관한 법률」 제2조·제3조 and 「관공서의 공휴일에 관한 규정」 제2조·제3조 (대통령령 제36290호, 2026-04-30 개정). Lunar anchors follow KASI lunar tables / 월력요항; 2028+ are provisional.
* **Not legal or tax advice.** The tax tool covers the general VAT 10% and withholding rates (3.3% freelancer business income; 8.8% effective rate on gross for other income with 60% deemed expenses such as manuscripts and one-off lectures — 20% of the 40% taxable base plus 0.8% local tax; general other income without deemed expenses is 22%, entered via `custom` with `withholding_rate_percent=22`). Simplified-taxpayer (간이과세), exempt (면세), zero-rated (영세율) and tax-credit cases are not modelled. Check with a tax professional for filings.
* **HWPX scope:** body text, headings, tables, metadata, pictures (placeholder) and equations are extracted. Headers/footers, footnotes, comments, tracked changes, text boxes in drawings and embedded OLE objects are skipped. Legacy binary `.hwp` is not supported (convert to `.hwpx` in Hangul first).
* **Privacy:** documents are parsed in memory per request. Document contents are not written to disk, logged, or sent to any third-party API; server logs hold only operational metadata (startup, health checks, and error codes/messages such as an invalid archive part name, never cell text). The server itself needs no credentials; self-hosted it uses no API key, and on MCPize the gateway handles your API key.
* **File access:** the `file_path` input is disabled by default (hosted servers cannot read server-local files). Pass documents as `base64_data`; enable `file_path` only for local/stdio use with `KR_DOC_MCP_ALLOW_FILE_PATH=1`.

## Related

- **Apify Actor — [Korean HWP/HWPX Converter](https://apify.com/listenable_target_xto/korean-hwp-converter)** — pay-per-document ($0.03/document) conversion of `.hwp` (HWP 5.x binary) and `.hwpx` files from URLs into Markdown, plain text and JSON tables. Use the Actor for bulk jobs or legacy `.hwp`; use `kr-doc-mcp` when your agent needs the parsed text inline together with Korean business-day and VAT tools.
- **Apify Actor — [Korean Legal Interest Calculator](https://apify.com/listenable_target_xto/korean-legal-interest-calculator)** — batch 한국 법정이자·지연손해금·연체이자, 이자제한법·대부업법 이자 상한 and court claim wording ($0.01 per calculated claim).
- **MCPize listing** — https://mcpize.com/mcp/kr-doc-mcp
- **Glama listing** — https://glama.ai/mcp/servers/junghs2288-alt/kr-doc-mcp
- **Source code** — https://github.com/junghs2288-alt/kr-doc-mcp

## Project layout

```
src/kr_doc_mcp/
  server.py     FastMCP HTTP entry point (/mcp, /health)
  tools.py      MCP tool definitions + docstrings
  hwpx.py       OWPML/HWPX parser (stdlib only)
  holidays.py   Korean holiday engine + business-day calculator
  taxes.py      VAT / withholding Decimal calculator
tests/          pytest suites incl. real Streamable HTTP round-trip
examples/       synthetic sample_report.hwpx (no personal data)
scripts/        make_sample_hwpx.py
mcpize.yaml     MCPize deployment manifest
Dockerfile      optional container build
```

## Self-hosting

The code is MIT-licensed and runs anywhere Python 3.11+ runs (Docker image uses Python 3.13):

```bash
docker build -t kr-doc-mcp .
docker run -p 8080:8080 kr-doc-mcp   # /mcp and /health on :8080
```

Environment variables: `HOST` (default `127.0.0.1`; `0.0.0.0` when `K_SERVICE` is set), `PORT` (default `8080`), `LOG_LEVEL` (default `INFO`), `KR_DOC_MCP_ALLOW_FILE_PATH=1` (opt-in local file access; off by default).

## License

MIT
