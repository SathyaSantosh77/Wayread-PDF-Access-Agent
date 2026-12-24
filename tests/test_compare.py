import importlib.util
import os

HERE = os.path.dirname(__file__)
spec = importlib.util.spec_from_file_location("compare", os.path.join(HERE, "..", "evals", "compare.py"))
compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)


def write(path, text):
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_compare_finds_green_worse_and_rule_changes(tmp_path):
    old = write(tmp_path / "old.csv", "file,validated\na.pdf,False\nb.pdf,True\nc.pdf,False\ngone.pdf,True\n")
    os.mkdir(tmp_path / "new")
    os.mkdir(tmp_path / "new" / "s1")
    write(tmp_path / "new" / "s1" / "results.csv",
          "file,validated,issues_left,commit,model\na.pdf,True,,d881198,m\nb.pdf,False,verapdf:7.4.2-1,d881198,m\n")
    write(tmp_path / "new" / "results.csv", "file,validated,issues_left,commit,model\nc.pdf,False,verapdf:7.21.7-1,d881198,m\n")
    lines = compare.compare(compare.load(old), compare.load(str(tmp_path / "new")))
    text = "\n".join(lines)
    assert "Turned green: 1\n  a.pdf" in text
    assert "Stopped passing: 1\n  b.pdf" in text
    assert "commit d881198, model m" in text
    assert "no issues_left column" in text                     # the old run is older than the column
    assert "  verapdf:7.4.2-1: 0 -> 1" in text
    assert "Only in the old run: 1\n  gone.pdf" in text


def test_compare_marks_a_file_with_more_rules_as_worse(tmp_path):
    head = "file,validated,issues_left\n"
    old = write(tmp_path / "old.csv", head + "a.pdf,False,verapdf:7.21.7-1\n")
    new = write(tmp_path / "new.csv", head + "a.pdf,False,verapdf:7.21.7-1;verapdf:7.4.2-1\n")
    text = "\n".join(compare.compare(compare.load(old), compare.load(new)))
    assert "WORSE a.pdf: 1 -> 2 (new: verapdf:7.4.2-1)" in text
