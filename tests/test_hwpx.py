"""Unit tests for the HWPX -> Markdown extractor."""

from __future__ import annotations

import base64
import io
import zipfile

import pytest

from kr_doc_mcp.hwpx import HwpxError, parse_hwpx_bytes, parse_hwpx_to_markdown
from tests.factory import build_hwpx, default_section


@pytest.fixture(scope="module")
def sample_bytes() -> bytes:
    return build_hwpx()


@pytest.fixture(scope="module")
def sample_b64(sample_bytes: bytes) -> str:
    return base64.b64encode(sample_bytes).decode()


class TestMarkdownExtraction:
    def test_basic_structure(self, sample_b64):
        res = parse_hwpx_to_markdown(base64_data=sample_b64, filename="sample.hwpx")
        assert res["ok"] is True
        assert res["filename"] == "sample.hwpx"
        md = res["markdown"]
        # heading styles: style "heading 1" and outline paragraph level 2
        assert md.startswith("# 2026년 4분기 정산 보고서\n")
        assert "\n## 1. 개요\n" in md
        # tab / lineBreak handling
        assert "안녕하세요. 탭과\n줄바꿈입니다." in md
        # bullet from paraPr heading type BULLET
        assert "\n- 첫째 항목\n" in md

    def test_metadata(self, sample_b64):
        res = parse_hwpx_to_markdown(base64_data=sample_b64)
        meta = res["metadata"]
        assert meta["title"] == "2026년 4분기 정산 보고서"
        assert meta["language"] == "ko"
        assert meta["creator"] == "홍길동"
        assert meta["created_at"] == "2026-10-01T01:00:00Z"
        assert meta["modified_at"] == "2026-12-20T05:30:00Z"
        assert meta["subject"] == "분기 정산"
        assert meta["keywords"] == "정산,부가세"
        assert meta["hwpx_version"] == "5.1.0"
        assert meta["application"] == "Hancom Office Hangul"

    def test_metadata_can_be_omitted(self, sample_b64):
        res = parse_hwpx_to_markdown(base64_data=sample_b64, include_metadata=False)
        assert res["metadata"] is None

    def test_markdown_table(self, sample_b64):
        md = parse_hwpx_to_markdown(base64_data=sample_b64)["markdown"]
        assert "| 항목 | 금액 | 비고 |" in md
        assert "| --- | --- | --- |" in md
        assert "| 공급가액 | 1,000,000 | VAT 별도 \\| 원 |" in md  # pipe escaped
        # merged cell: "합계" spans 2 columns -> next grid cell is empty
        assert "| 합계 |   | 1,100,000 |" in md

    def test_tables_can_be_plain_rows(self, sample_b64):
        res = parse_hwpx_to_markdown(base64_data=sample_b64, include_tables=False)
        md = res["markdown"]
        assert "| --- | --- |" not in md
        assert "공급가액 | 1,000,000 | VAT 별도 \\| 원" in md
        assert res["stats"]["tables"] == 1

    def test_images_and_equations(self, sample_b64):
        res = parse_hwpx_to_markdown(base64_data=sample_b64)
        md = res["markdown"]
        assert "![image](BinData/image1.png)" in md
        assert "$E = mc^2$" in md
        assert res["stats"]["images"] == 1
        assert res["stats"]["equations"] == 1
        # include_images=False keeps the count but drops the placeholder
        res2 = parse_hwpx_to_markdown(base64_data=sample_b64, include_images=False)
        assert "![image]" not in res2["markdown"]
        assert res2["stats"]["images"] == 1

    def test_stats(self, sample_b64):
        res = parse_hwpx_to_markdown(base64_data=sample_b64)
        stats = res["stats"]
        assert stats["sections"] == 1
        assert stats["headings"] == 2
        assert stats["tables"] == 1
        assert stats["table_rows"] == 3
        assert stats["embedded_files"] == 1
        assert stats["truncated"] is False
        assert stats["characters"] == len(res["markdown"])

    def test_truncation(self, sample_b64):
        res = parse_hwpx_to_markdown(base64_data=sample_b64, max_chars=60)
        assert res["truncated"] is True
        assert res["stats"]["truncated"] is True
        assert "[... truncated ...]" in res["markdown"]
        assert any("truncated" in w for w in res["warnings"])

    def test_data_url_prefix(self, sample_bytes):
        payload = "data:application/hwp+zip;base64," + base64.b64encode(sample_bytes).decode()
        res = parse_hwpx_to_markdown(base64_data=payload)
        assert res["ok"] is True
        assert "# 2026년 4분기 정산 보고서" in res["markdown"]

    def test_whitespace_in_base64_is_tolerated(self, sample_bytes):
        b64 = base64.b64encode(sample_bytes).decode()
        wrapped = "\n".join(b64[i:i + 40] for i in range(0, len(b64), 40))
        res = parse_hwpx_to_markdown(base64_data=wrapped)
        assert res["ok"] is True

    def test_file_path_input(self, tmp_path, sample_bytes, monkeypatch):
        monkeypatch.setenv("KR_DOC_MCP_ALLOW_FILE_PATH", "1")
        path = tmp_path / "report.hwpx"
        path.write_bytes(sample_bytes)
        res = parse_hwpx_to_markdown(file_path=str(path))
        assert res["ok"] is True
        assert res["filename"] == "report.hwpx"
        assert "# 2026년 4분기 정산 보고서" in res["markdown"]

    def test_file_path_disabled_by_default(self, tmp_path, sample_bytes, monkeypatch):
        monkeypatch.delenv("KR_DOC_MCP_ALLOW_FILE_PATH", raising=False)
        path = tmp_path / "report.hwpx"
        path.write_bytes(sample_bytes)
        res = parse_hwpx_to_markdown(file_path=str(path))
        assert res["ok"] is False
        assert res["error"]["code"] == "INVALID_ARGUMENT"
        assert "base64_data" in res["error"]["message"]

    def test_max_chars_zero_uses_hard_limit(self, sample_b64):
        res = parse_hwpx_to_markdown(base64_data=sample_b64, max_chars=0)
        assert res["ok"] is True
        assert res["truncated"] is False

    def test_max_chars_invalid_type(self, sample_b64):
        res = parse_hwpx_to_markdown(base64_data=sample_b64, max_chars="lots")  # type: ignore[arg-type]
        assert res["ok"] is False
        assert res["error"]["code"] == "INVALID_ARGUMENT"


class TestMultipleSectionsAndMergedCells:
    def test_multiple_sections_joined(self):
        sec1 = '<?xml version="1.0"?><hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph"><hp:p paraPrIDRef="0" styleIDRef="0"><hp:run><hp:t>첫 번째 구역</hp:t></hp:run></hp:p></hs:sec>'
        sec2 = '<?xml version="1.0"?><hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph"><hp:p paraPrIDRef="0" styleIDRef="0"><hp:run><hp:t>두 번째 구역</hp:t></hp:run></hp:p></hs:sec>'
        res = parse_hwpx_bytes(build_hwpx([sec1, sec2]))
        assert res["stats"]["sections"] == 2
        assert "첫 번째 구역\n\n---\n\n두 번째 구역" in res["markdown"]
        assert any("2 sections" in w for w in res["warnings"])

    def test_rowspan_and_colspan(self):
        # 4x3 grid with a cell spanning 2 rows and one spanning 2 columns
        tc = lambda text, r, c, rs, cs: (  # noqa: E731
            f'<hp:tc><hp:subList><hp:p><hp:run><hp:t>{text}</hp:t></hp:run></hp:p></hp:subList>'
            f'<hp:cellAddr colAddr="{c}" rowAddr="{r}"/><hp:cellSpan colSpan="{cs}" rowSpan="{rs}"/></hp:tc>'
        )
        tbl = (
            '<hp:tbl rowCnt="4" colCnt="3">'
            f'<hp:tr>{tc("구분",0,0,2,1)}{tc("세부",0,1,1,1)}{tc("금액",0,2,1,1)}</hp:tr>'
            f'<hp:tr>{tc("1분기",1,1,1,1)}{tc("100",1,2,1,1)}</hp:tr>'
            f'<hp:tr>{tc("합계",2,0,1,2)}{tc("400",2,2,1,1)}</hp:tr>'
            f'<hp:tr>{tc("비고",3,0,1,1)}{tc("공란",3,1,1,2)}</hp:tr>'
            "</hp:tbl>"
        )
        sec = (
            '<?xml version="1.0"?><hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
            'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph">'
            f'<hp:p paraPrIDRef="0" styleIDRef="0"><hp:run>{tbl}</hp:run></hp:p></hs:sec>'
        )
        res = parse_hwpx_bytes(build_hwpx([sec]))
        md = res["markdown"]
        lines = [ln for ln in md.splitlines() if ln.startswith("|")]
        assert lines[0] == "| 구분 | 세부 | 금액 |"
        assert lines[2] == "|   | 1분기 | 100 |"
        assert lines[3] == "| 합계 |   | 400 |"
        assert lines[4] == "| 비고 | 공란 |   |"


class TestErrors:
    def test_requires_exactly_one_source(self, sample_b64):
        assert parse_hwpx_to_markdown()["error"]["code"] == "INVALID_ARGUMENT"
        assert parse_hwpx_to_markdown(file_path="x.hwpx", base64_data=sample_b64)["error"]["code"] == "INVALID_ARGUMENT"

    def test_file_not_found(self, monkeypatch):
        monkeypatch.setenv("KR_DOC_MCP_ALLOW_FILE_PATH", "1")
        res = parse_hwpx_to_markdown(file_path="/nonexistent/nope.hwpx")
        assert res["ok"] is False
        assert res["error"]["code"] == "NOT_FOUND"

    def test_invalid_base64(self):
        res = parse_hwpx_to_markdown(base64_data="!!!not-base64!!!")
        assert res["ok"] is False
        assert res["error"]["code"] == "INVALID_ARGUMENT"

    def test_not_a_zip(self):
        res = parse_hwpx_to_markdown(base64_data=base64.b64encode(b"hello world").decode())
        assert res["ok"] is False
        assert res["error"]["code"] == "INVALID_HWPX"

    def test_zip_without_hwpx_sections(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("hello.txt", "not hwpx")
        res = parse_hwpx_to_markdown(base64_data=base64.b64encode(buf.getvalue()).decode())
        assert res["ok"] is False
        assert res["error"]["code"] == "INVALID_HWPX"

    def test_wrong_mimetype(self):
        data = build_hwpx(mimetype="application/pdf")
        res = parse_hwpx_to_markdown(base64_data=base64.b64encode(data).decode())
        assert res["ok"] is False
        assert res["error"]["code"] == "INVALID_HWPX"

    def test_doctype_is_rejected(self):
        evil = (
            '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">]>'
            '<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
            'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph">'
            '<hp:p><hp:run><hp:t>&lol;</hp:t></hp:run></hp:p></hs:sec>'
        )
        data = build_hwpx([evil])
        res = parse_hwpx_to_markdown(base64_data=base64.b64encode(data).decode())
        assert res["ok"] is False
        assert res["error"]["code"] == "UNSAFE_XML"

    def test_too_many_zip_entries(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("Contents/section0.xml", "<hs:sec xmlns:hs='x'/>")
            for i in range(2100):
                zf.writestr(f"extra/{i}.txt", "")
        res = parse_hwpx_to_markdown(base64_data=base64.b64encode(buf.getvalue()).decode())
        assert res["ok"] is False
        assert res["error"]["code"] == "ZIP_SAFETY"

    def test_zip_bomb_ratio(self):
        big_text = " " * 3_000_000
        sec = (
            '<?xml version="1.0"?><hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
            'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph">'
            f'<hp:p><hp:run><hp:t>{big_text}</hp:t></hp:run></hp:p></hs:sec>'
        )
        data = build_hwpx([sec])
        res = parse_hwpx_to_markdown(base64_data=base64.b64encode(data).decode())
        assert res["ok"] is False
        assert res["error"]["code"] == "ZIP_SAFETY"

    def test_empty_document_warns(self):
        sec = '<?xml version="1.0"?><hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph"/>'
        res = parse_hwpx_bytes(build_hwpx([sec]))
        assert res["ok"] is True
        assert res["markdown"] == ""
        assert any("No extractable text" in w for w in res["warnings"])


def test_parse_bytes_rejects_empty_input():
    with pytest.raises(HwpxError) as exc:
        parse_hwpx_bytes(b"")
    assert exc.value.code == "INVALID_ARGUMENT"


def test_default_section_builder_is_deterministic_in_content():
    # sanity: default builder and explicit section produce the same Markdown
    a = parse_hwpx_bytes(build_hwpx())
    b = parse_hwpx_bytes(build_hwpx([default_section()]))
    assert a["markdown"] == b["markdown"]
    assert a["stats"] == b["stats"]
