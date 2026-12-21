"""Synthetic HWPX (OWPML) package builder for tests and the demo sample file.

No real personal documents are included in the repository; every fixture is generated
here from scratch.
"""

from __future__ import annotations

import io
import zipfile

NS = (
    'xmlns:ha="http://www.hancom.co.kr/hwpml/2011/app" '
    'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph" '
    'xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
    'xmlns:hc="http://www.hancom.co.kr/hwpml/2011/core" '
    'xmlns:hh="http://www.hancom.co.kr/hwpml/2011/head" '
    'xmlns:hpf="http://www.hancom.co.kr/schema/2011/hpf" '
    'xmlns:opf="http://www.idpf.org/2007/opf/" '
    'xmlns:dc="http://purl.org/dc/elements/1.1/"'
)

DEFAULT_HEADER = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<hh:head {NS}>
  <hh:refList>
    <hh:styles>
      <hh:style id="0" name="바탕글" type="PARA" paraPrIDRef="0" charPrIDRef="0"/>
      <hh:style id="1" name="heading 1" type="PARA" paraPrIDRef="1" charPrIDRef="0"/>
      <hh:style id="2" name="개요 2" type="PARA" paraPrIDRef="2" charPrIDRef="0"/>
    </hh:styles>
    <hh:paraPrs>
      <hh:paraPr id="0"><hh:align horizontal="JUSTIFY"/><hh:heading type="NONE" idRef="0" level="0"/></hh:paraPr>
      <hh:paraPr id="1"><hh:align horizontal="LEFT"/><hh:heading type="OUTLINE" idRef="0" level="0"/></hh:paraPr>
      <hh:paraPr id="2"><hh:align horizontal="LEFT"/><hh:heading type="OUTLINE" idRef="0" level="1"/></hh:paraPr>
      <hh:paraPr id="3"><hh:align horizontal="LEFT"/><hh:heading type="BULLET" idRef="1" level="0"/></hh:paraPr>
    </hh:paraPrs>
  </hh:refList>
</hh:head>
"""

DEFAULT_HPF = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<opf:package xmlns:opf="http://www.idpf.org/2007/opf/" xmlns:hpf="http://www.hancom.co.kr/schema/2011/hpf" version="1.0">
  <opf:metadata>
    <opf:title>2026년 4분기 정산 보고서</opf:title>
    <opf:language>ko</opf:language>
    <opf:meta name="creator" content="text">홍길동</opf:meta>
    <opf:meta name="lastsaveby" content="text">USER</opf:meta>
    <opf:meta name="CreatedDate" content="text">2026-10-01T01:00:00Z</opf:meta>
    <opf:meta name="ModifiedDate" content="text">2026-12-20T05:30:00Z</opf:meta>
    <opf:meta name="subject" content="text">분기 정산</opf:meta>
    <opf:meta name="keyword" content="text">정산,부가세</opf:meta>
  </opf:metadata>
</opf:package>
"""

VERSION_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<hv:HCFVersion xmlns:hv="http://www.hancom.co.kr/hwpml/2011/version" major="5" minor="1" micro="0" xmlVersion="1.5" application="Hancom Office Hangul"/>
"""


def _p(text: str, para_pr: int = 0, style: int = 0, extra_run: str = "") -> str:
    return (
        f'<hp:p id="0" paraPrIDRef="{para_pr}" styleIDRef="{style}">'
        f'<hp:run charPrIDRef="0"><hp:t>{text}</hp:t>{extra_run}</hp:run>'
        "</hp:p>"
    )


def _table(rows: list[list[tuple[str, int, int]]], col_cnt: int) -> str:
    """rows[r][c] = (text, colSpan, rowSpan). Cell positions are derived automatically."""
    trs = []
    for r_idx, row in enumerate(rows):
        tcs = []
        col = 0
        for text, colspan, rowspan in row:
            tcs.append(
                "<hp:tc>"
                f'<hp:subList><hp:p paraPrIDRef="0" styleIDRef="0"><hp:run><hp:t>{text}</hp:t></hp:run></hp:p></hp:subList>'
                f'<hp:cellAddr colAddr="{col}" rowAddr="{r_idx}"/>'
                f'<hp:cellSpan colSpan="{colspan}" rowSpan="{rowspan}"/>'
                "<hp:cellSz width=\"1000\" height=\"500\"/>"
                "</hp:tc>"
            )
            col += colspan
        trs.append("<hp:tr>" + "".join(tcs) + "</hp:tr>")
    return (
        f'<hp:tbl rowCnt="{len(rows)}" colCnt="{col_cnt}" borderFillIDRef="1">'
        + "".join(trs)
        + "</hp:tbl>"
    )


def default_section() -> str:
    table = _table(
        [
            [("항목", 1, 1), ("금액", 1, 1), ("비고", 1, 1)],
            [("공급가액", 1, 1), ("1,000,000", 1, 1), ("VAT 별도 | 원", 1, 1)],
            [("합계", 2, 1), ("1,100,000", 1, 1)],
        ],
        col_cnt=3,
    )
    pic = '<hp:pic><hc:img binaryItemIDRef="image1"/></hp:pic>'
    equation = "<hp:equation><hp:script>E = mc^2</hp:script></hp:equation>"
    parts = [
        _p("2026년 4분기 정산 보고서", para_pr=1, style=1),
        _p("안녕하세요.\t탭과", extra_run="<hp:lineBreak/><hp:t>줄바꿈입니다.</hp:t>"),
        _p("1. 개요", para_pr=2, style=2),
        _p("표 아래 본문입니다.", para_pr=0, style=0),
        f'<hp:p id="1" paraPrIDRef="0" styleIDRef="0"><hp:run>{table}</hp:run></hp:p>',
        _p("첫째 항목", para_pr=3, style=0),
        f'<hp:p id="2" paraPrIDRef="0" styleIDRef="0"><hp:run>{pic}</hp:run></hp:p>',
        _p("수식", extra_run=equation),
    ]
    body = "\n  ".join(parts)
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f"<hs:sec {NS}>\n  {body}\n</hs:sec>\n"
    )


def build_hwpx(
    sections: list[str] | None = None,
    *,
    header: str = DEFAULT_HEADER,
    hpf: str = DEFAULT_HPF,
    mimetype: str = "application/hwp+zip",
    extra_files: dict[str, bytes] | None = None,
) -> bytes:
    if sections is None:
        sections = [default_section()]
    if extra_files is None:
        extra_files = {"BinData/image1.png": b"\x89PNG\r\n\x1a\n"}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        # mimetype is stored uncompressed as the first entry, per OCF convention
        zf.writestr("mimetype", mimetype, compress_type=zipfile.ZIP_STORED)
        zf.writestr("version.xml", VERSION_XML)
        zf.writestr("Contents/header.xml", header)
        zf.writestr("Contents/content.hpf", hpf)
        for i, section in enumerate(sections):
            zf.writestr(f"Contents/section{i}.xml", section)
        zf.writestr("Preview/PrvText.txt", "preview text")
        for name, data in (extra_files or {}).items():
            zf.writestr(name, data)
    return buf.getvalue()
