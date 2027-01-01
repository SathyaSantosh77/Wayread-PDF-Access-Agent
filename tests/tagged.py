"""Build small tagged PDFs for tests from a nested outline of tags."""
import pikepdf
from pikepdf import Array, Dictionary, Name


def build(path, outline, pages=1, font="Helvetica", extra=None):
    """outline: list of (kind, content, page=1). content is a string (the text, written on its own line in marked
    content) or a list of children in the same form. Returns the path."""
    pdf = pikepdf.new()
    for _ in range(pages):
        pdf.add_blank_page(page_size=(612, 792))
    streams = {n: [] for n in range(1, pages + 1)}
    count = {n: 0 for n in range(1, pages + 1)}

    def make(item):
        kind, content, *rest = item
        page = rest[0] if rest else 1
        tag = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name("/" + kind), Pg=pdf.pages[page - 1].obj))
        if isinstance(content, str):
            mcid = count[page]
            count[page] += 1
            y = 740 - 20 * mcid
            text = content.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            streams[page].append(f"/{kind} <</MCID {mcid}>> BDC BT /F1 11 Tf 72 {y} Td ({text}) Tj ET EMC")
            tag.K = mcid
        else:
            kids = [make(child) for child in content]
            for kid in kids:
                kid.P = tag
            tag.K = Array(kids)
        return tag

    top = [make(item) for item in outline]
    document = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name.Document, K=Array(top)))
    for tag in top:
        tag.P = document
    root = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot, K=document))
    document.P = root
    for number, page in enumerate(pdf.pages, start=1):
        page.obj.Resources = Dictionary(Font=Dictionary(F1=Dictionary(Type=Name.Font, Subtype=Name.Type1,
                                                                      BaseFont=Name("/" + font))))
        page.obj.Contents = pikepdf.Stream(pdf, "\n".join(streams[number]).encode())
    pdf.Root.StructTreeRoot = root
    pdf.Root.MarkInfo = Dictionary(Marked=True)
    if extra:
        extra(pdf)
    pdf.save(str(path))
    return str(path)
