"""Tests for the CIDSet fixer. The PDF is built here, so no sample file is needed."""
import pikepdf

from pdfaccess.fixers.cidset import remove_bad_cidsets


def _pdf_with_cidsets(path, with_cidset, without_cidset):
    """Make a small PDF that holds font descriptions: `with_cidset` of them have a CIDSet, `without_cidset` do not.
    It also holds one dictionary that is NOT a font description but has a /CIDSet key, to prove we leave it alone."""
    pdf = pikepdf.new()
    pdf.add_blank_page()
    keep = []
    for i in range(with_cidset):
        keep.append(pdf.make_indirect(pikepdf.Dictionary(
            Type=pikepdf.Name.FontDescriptor, FontName=pikepdf.Name(f"/AAAAAA+Font{i}"),
            CIDSet=pikepdf.Stream(pdf, b"\x10\x00\x00"))))
    for i in range(without_cidset):
        keep.append(pdf.make_indirect(pikepdf.Dictionary(
            Type=pikepdf.Name.FontDescriptor, FontName=pikepdf.Name(f"/BBBBBB+Font{i}"))))
    keep.append(pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Other, CIDSet=pikepdf.Stream(pdf, b"\x01"))))
    pdf.Root.Keep = pikepdf.Array(keep)                    # something has to point at the objects, or they are dropped
    pdf.save(path)


def _count_cidsets(path):
    with pikepdf.open(path) as pdf:
        return sum(1 for o in pdf.objects if isinstance(o, pikepdf.Dictionary)
                   and o.get("/Type") == "/FontDescriptor" and "/CIDSet" in o)


def test_removes_every_cidset_and_reports_how_many(tmp_path):
    path = str(tmp_path / "f.pdf")
    _pdf_with_cidsets(path, with_cidset=3, without_cidset=2)
    assert remove_bad_cidsets(path) == 3
    assert _count_cidsets(path) == 0


def test_second_run_finds_nothing(tmp_path):
    path = str(tmp_path / "f.pdf")
    _pdf_with_cidsets(path, with_cidset=2, without_cidset=0)
    remove_bad_cidsets(path)
    assert remove_bad_cidsets(path) == 0


def test_file_without_cidset_is_not_rewritten(tmp_path):
    path = tmp_path / "f.pdf"
    _pdf_with_cidsets(str(path), with_cidset=0, without_cidset=2)
    before = path.read_bytes()
    assert remove_bad_cidsets(str(path)) == 0
    assert path.read_bytes() == before                     # not even saved again


def test_other_dictionaries_keep_their_cidset_key(tmp_path):
    path = str(tmp_path / "f.pdf")
    _pdf_with_cidsets(path, with_cidset=1, without_cidset=0)
    remove_bad_cidsets(path)
    with pikepdf.open(path) as pdf:
        others = [o for o in pdf.objects if isinstance(o, pikepdf.Dictionary)
                  and o.get("/Type") == "/Other" and "/CIDSet" in o]
        assert len(others) == 1
