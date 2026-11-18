"""Test utility: build minimal .docx files (stdlib only) for parser tests."""
import zipfile
from xml.sax.saxutils import escape

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _run(text, bold):
    rpr = "<w:rPr><w:b/></w:rPr>" if bold else ""
    return f'<w:r>{rpr}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def make_docx(path, paragraphs, modified=None):
    """paragraphs: list of items; each item is a list of (text, bold) runs,
    or a dict {"runs": [...], "numbered": True}."""
    body = []
    for item in paragraphs:
        runs, numbered = (item["runs"], item.get("numbered", False)) if isinstance(item, dict) else (item, False)
        ppr = '<w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>' if numbered else ""
        body.append(f"<w:p>{ppr}{''.join(_run(t, b) for t, b in runs)}</w:p>")
    doc = f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{W_NS}"><w:body>{"".join(body)}</w:body></w:document>'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", doc)
        if modified:
            z.writestr("docProps/core.xml",
                       '<?xml version="1.0"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                       'xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
                       f'<dcterms:modified xsi:type="dcterms:W3CDTF">{modified}T10:00:00Z</dcterms:modified></cp:coreProperties>')
    return path
