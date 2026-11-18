# The structure tree, with an example

A tagged PDF holds two things:

1. **The page**, which is what a sighted reader sees: text and pictures drawn at positions.
2. **The structure tree**, hidden and meant for screen readers: it says what each piece IS (heading, paragraph, table, figure) and in what ORDER to read it.

## A sample page, as a sighted student sees it

```
+--------------------------------------------+
|  Week 3: Enrolment                         |   <- big bold text
|                                            |
|  Enrolment grew in every faculty.          |   <- paragraph
|                                            |
|  [ bar chart picture ]                     |   <- picture
|                                            |
|  Faculty      Students                     |   <- table
|  Science      1200                         |
|  Arts          900                         |
+--------------------------------------------+
```

Without a tree, a screen reader has only loose text. It cannot tell the title from a paragraph, cannot find the chart, and reads the table cell by cell with no row or column names.

## The same page as a structure tree

```
StructTreeRoot                     <- the top of the tree
 └─ Document  (/S /Document)
     ├─ H1   "Week 3: Enrolment"                 page 1
     ├─ P    "Enrolment grew in every faculty."  page 1
     ├─ Figure                                    page 1
     │     /Alt "Image on page 1. No description available yet."
     └─ Table                                     page 1
         ├─ TR
         │   ├─ TH "Faculty"
         │   └─ TH "Students"
         ├─ TR
         │   ├─ TD "Science"
         │   └─ TD "1200"
         └─ TR
             ├─ TD "Arts"
             └─ TD "900"
```

Every box in the tree is a dictionary with these keys:

| Key | Meaning | Example |
|---|---|---|
| `/S` | what it is | `/H1`, `/P`, `/Figure`, `/Table` |
| `/K` | its children, in reading order | the list under Table |
| `/Pg` | the page it belongs to | page 1 |
| `/Alt` | the alternative text, used by Figures | the sentence above |

## What a screen reader does with it

It walks the tree from the top, depth first, and speaks each node:

> "Heading level 1: Week 3: Enrolment. Enrolment grew in every faculty. Graphic: Image on page 1. No description available yet. Table with 3 rows and 2 columns. Faculty, Students..."

The reading order is the ORDER OF THE TREE, not the order things sit on the page. That is why the tagger's job (opendataloader) matters so much.

## Where our code touches it

- `_walk` in `placeholders.py` visits every node, depth first, exactly as above.
- `placeholders()` finds each Figure and fixes its `/Alt` if it is empty or fake ("image 3").
- `placeholder_figures()` lists the Figures whose `/Alt` is our placeholder, in tree order, with page and id.
- The matching rule pairs those Figures with the pictures `find_images` found on the same page.
- Piece 3 will write the real description into the matching Figure's `/Alt`.

## The mismatch case, drawn

Page 3 has three pictures: a bar chart, a school logo, a line chart. The tagger made only two Figures:

```
Document
 ├─ Figure  /Alt "Image on page 3. ..."     <- the bar chart? or the logo?
 └─ Figure  /Alt "Image on page 3. ..."     <- the line chart? or the logo?
```

The tree says "two figures on page 3" but not WHICH pictures they are. That is why we skip when the counts differ.

## How to see a real tree yourself

With pikepdf (already installed in your venv), print the tree for any tagged PDF:

```python
import pikepdf

def show(node, depth=0, seen=None):
    seen = seen if seen is not None else set()
    if isinstance(node, pikepdf.Array):
        for child in node:
            show(child, depth, seen)
    elif isinstance(node, pikepdf.Dictionary):
        if node.objgen != (0, 0):
            if node.objgen in seen:
                return
            seen.add(node.objgen)
        if "/S" in node:
            alt = node.get("/Alt")
            print("  " * depth + str(node.S) + (f'  Alt={str(alt)!r}' if alt is not None else ""))
        if "/K" in node:
            show(node.K, depth + 1, seen)

with pikepdf.open("some_output_(accessible).pdf") as pdf:
    show(pdf.Root.StructTreeRoot)
```

Run it on one of your own agent's output PDFs. You will see exactly the shape above, and you will be able to point at the Figure nodes.
