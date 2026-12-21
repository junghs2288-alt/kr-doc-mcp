"""kr-doc-mcp MCP server entry point (Streamable HTTP via FastMCP)."""

import logging
from os import getenv

from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import __version__
from .tools import (
    kr_business_days_calc,
    kr_vat_and_withholding_calc,
    parse_hwpx_to_markdown,
)

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=getenv("LOG_LEVEL", "INFO"),
)

INSTRUCTIONS = """\
kr-doc-mcp gives AI agents three tools that require Korea-specific data most models cannot
produce reliably on their own:

1. parse_hwpx_to_markdown — extract Markdown, tables and metadata from Korean .hwpx
   (Hancom Office Hangul / OWPML) documents. Pass the file as base64_data on hosted
   servers; file_path is disabled unless KR_DOC_MCP_ALLOW_FILE_PATH=1 is set locally.
2. kr_business_days_calc — add/count Korean business days with the official public holiday
   calendar 2024-2035, including substitute holidays (대체공휴일), election days and
   temporary holidays. Modes: add, between, holidays.
3. kr_vat_and_withholding_calc — exact Korean VAT (10%) and withholding tax (3.3%
   freelancer / 8.8% other income) settlement tables, VAT-inclusive or VAT-exclusive.

All tools are stateless, never store uploaded documents, and return structured JSON.
Dates use YYYY-MM-DD. Amounts are KRW.
"""

# MCP Server Setup
# version is reported as serverInfo.version (FastMCP's own version if omitted)
mcp = FastMCP(
    "kr-doc-mcp",
    version=__version__,
    instructions=INSTRUCTIONS,
    mask_error_details=True,
)


# Health endpoint
@mcp.custom_route("/health", methods=["GET"])
async def health_check(request: Request) -> JSONResponse:
    return JSONResponse(
        {
            "status": "healthy",
            "service": "kr-doc-mcp",
            "version": __version__,
            "tools": [
                "parse_hwpx_to_markdown",
                "kr_business_days_calc",
                "kr_vat_and_withholding_calc",
            ],
        }
    )


# Register tools
_READONLY = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}

mcp.tool(title="Parse HWPX to Markdown", annotations=_READONLY)(parse_hwpx_to_markdown)
mcp.tool(title="Korean Business Days Calculator", annotations=_READONLY)(kr_business_days_calc)
mcp.tool(title="Korean VAT & Withholding Calculator", annotations=_READONLY)(
    kr_vat_and_withholding_calc
)


def main() -> None:
    """Let FastMCP own HTTP startup, signal handling and shutdown."""
    mcp.run(
        transport="http",
        host=getenv("HOST", "0.0.0.0" if getenv("K_SERVICE") else "127.0.0.1"),
        port=int(getenv("PORT", "8080")),
        path="/mcp",
        stateless_http=True,
        json_response=True,
        uvicorn_config={"access_log": False},
        show_banner=False,
    )


if __name__ == "__main__":
    main()
