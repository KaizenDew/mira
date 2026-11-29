import asyncio

from mira import providers, site_builder
from mira.tools.schemas import TOOL_RISK, TOOL_SCHEMAS

PAGE = (
    "<!DOCTYPE html><html><head></head><body><div id='root'></div>"
    "<script type='text/babel'>ReactDOM.createRoot(document.getElementById('root')).render(<App />)</script>"
    "</body></html>"
)


def _run(args, raw, tmp_path, opened):
    """raw: tek cevap ya da sırayla dönecek (metin, kesildi_mi) parçaları."""
    replies = list(raw) if isinstance(raw, list) else [(raw, False)]

    async def gen(msgs, max_tokens):
        assert max_tokens == site_builder.MAX_TOKENS
        assert "React 18" in msgs[0]["content"]
        return replies.pop(0) if replies else ("", False)

    async def status(_):
        pass

    return asyncio.run(site_builder.build(args, gen, opened.append, status, base=tmp_path))


def test_builds_saves_and_opens(tmp_path):
    opened = []
    res = _run({"name": "Portföy", "brief": "React portfolio"}, "İşte site:\n```html\n" + PAGE + "\n```", tmp_path, opened)
    assert res["ok"] and res["opened"]
    assert (tmp_path / "portfoy" / "index.html").read_text(encoding="utf-8") == PAGE
    assert opened == [res["url"]] and res["url"].startswith("file:///")


def test_does_not_overwrite_existing_site(tmp_path):
    (tmp_path / "portfolio").mkdir()
    (tmp_path / "portfolio" / "index.html").write_text("eski", encoding="utf-8")
    res = _run({"name": "portfolio", "brief": "x"}, PAGE, tmp_path, [])
    assert res["path"].endswith("portfolio-2\\index.html") or res["path"].endswith("portfolio-2/index.html")
    assert (tmp_path / "portfolio" / "index.html").read_text(encoding="utf-8") == "eski"


def test_truncated_page_is_an_error(tmp_path):
    res = _run({"brief": "x"}, "<!DOCTYPE html><html><body>yarım", tmp_path, [])
    assert res["ok"] is False
    assert not any(tmp_path.iterdir())


def test_tool_registered():
    assert TOOL_RISK["build_website"] == "safe"
    assert any(s["function"]["name"] == "build_website" for s in TOOL_SCHEMAS)
    assert providers.is_code_request("Bana bir portfolio web sitesi yap, react kullan")


def test_cut_off_page_is_continued(tmp_path):
    first, second = PAGE[:60], PAGE[60:]
    res = _run({"name": "p", "brief": "x"}, [(first, True), ("```html\n" + second, False)], tmp_path, [])
    assert res["ok"]
    assert (tmp_path / "p" / "index.html").read_text(encoding="utf-8") == PAGE
