from conftest import LEGACY
from nepali_pdf.extractors.ocr import OcrLine
from nepali_pdf.formatter import assemble, ocr_to_markdown, strip_repeated
from nepali_pdf.quality import assess


def L(text, block=1, par=1, height=30):
    return OcrLine(text=text, height=height, block=block, par=par)


def test_paragraph_lines_joined_without_rewording():
    md = ocr_to_markdown([L("यस कम्पनीको वार्षिक"), L("साधारण सभा बस्ने।"), L("Next para", par=2)])
    assert md == "यस कम्पनीको वार्षिक साधारण सभा बस्ने।\n\nNext para"


def test_lists_and_heading():
    md = ocr_to_markdown([
        L("साधारण सभाको सूचना", block=1, height=60),
        L("१. लाभांश स्वीकृत गर्ने।", block=2), L("२. सञ्चालक नियुक्ति।", block=2),
        L("1. Approve dividend", block=3),
    ])
    assert md.splitlines()[0] == "## साधारण सभाको सूचना"
    assert "- १. लाभांश स्वीकृत गर्ने।\n- २. सञ्चालक नियुक्ति।" in md
    assert "1. Approve dividend" in md


def test_page_separators():
    assert assemble([(1, "a"), (2, "b")]) == "<!-- PAGE 1 -->\n\na\n\n<!-- PAGE 2 -->\n\nb\n"
    assert assemble([(1, "a"), (2, "b")], separators=False) == "a\n\nb\n"


def test_running_header_footer_kept_once():
    bodies = ["लाभांश घोषणा", "साधारण सभा", "सञ्चालक नियुक्ति", "शेयर बाँडफाँड"]
    pages = [f"ABC Bank Ltd.\n{b}\nबैठक बस्ने\nविवरण {b}\nPage {i}" for i, b in enumerate(bodies, 1)]
    out = strip_repeated(pages)
    assert out[0] == pages[0]
    assert all(p == f"{b}\nबैठक बस्ने\nविवरण {b}" for b, p in zip(bodies[1:], out[1:]))


def test_quality_accepts_valid_nepali():
    q = assess("यस कम्पनीको वार्षिक साधारण सभा मिति २०८३/०९/२४ गते बस्ने भएकोले जानकारी गराइन्छ। "
               "Nepal Stock Exchange Ltd.")
    assert q.score == 100 and q.status == "OK"


def test_quality_flags_corruption():
    assert assess("").status == "FAILED"
    assert assess(LEGACY).status != "OK"
    assert assess("साधारण सभा सÏबȞी सूचना यस कȥनीको दशǐ वा\nʌष ɷ क साधारण �").status != "OK"
    assert assess("ि ाो ्य ुत " * 10).status != "OK"  # words starting with vowel signs
