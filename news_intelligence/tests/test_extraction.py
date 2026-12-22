from config.sources import document_type
from extraction.cleaner import bs_year, clean_text, content_hash, detect_language, to_iso
from extraction.html_extractor import article_text, html_to_text


def test_clean_text_drops_markers_footers_and_repeats():
    raw = ("<!-- PAGE 1 -->\nHeader of the bank limited office\nरु. ३२,६५,०५६ फिर्ता\n"
           "Post Box No.: 9031, Phone: 01-5541057, Email: support@sebon.gov.np\n"
           "<!-- PAGE 2 -->\nHeader of the bank limited office\n•\nLast line")
    out = clean_text(raw)
    assert "PAGE" not in out and "Post Box" not in out
    assert out.count("Header of the bank") == 1
    assert "रु. ३२,६५,०५६ फिर्ता" in out  # figures and language kept as-is
    assert "•" not in out and out.endswith("Last line")


def test_footer_rule_keeps_sentences_with_one_email():
    line = "राय सुझाव ७ दिनभित्र बोर्डको इमेल support@sebon.gov.np मा पठाउनुहोस्।"
    assert clean_text(line) == line


def test_content_hash_ignores_spacing_and_digit_script():
    assert content_hash("रु. १०० अर्ब") == content_hash("रु.  100\nअर्ब")
    assert content_hash("a") != content_hash("b")


def test_language_and_dates():
    assert detect_language("नेपाल राष्ट्र बैंक") == "ne"
    assert detect_language("Monetary Policy Review") == "en"
    assert to_iso("2026-12-18") == ("2026-12-18T00:00:00+05:45", "day")
    assert to_iso("2026-12-18T11:03:15.067") == ("2026-12-18T11:03:15+05:45", "second")
    assert to_iso(None) == (None, None)
    assert bs_year("2026-12-18") == 2083 and bs_year("2026-04-01") == 2082


def test_html_extraction():
    assert html_to_text("<p>One &amp; two</p><p><span>Three</span></p>") == "One & two\nThree"
    txt, files = article_text('<section class="singel-page"><h1>T</h1><p>a&nbsp;</p><p> </p>'
                              '<a href="/uploads/f.pdf">f</a></section>')
    assert txt == "# T\n\na\n" and files == ["/uploads/f.pdf"]


def test_document_type_rules():
    assert document_type("nepse", "corporate_disclosures", "Declaration of Dividend [LBBL]") == "dividend"
    assert document_type("nrb", "notices", "Invitation for Bids for Supply") == "tender"
    assert document_type("nrb", "notices", "Quarterly Economic Bulletin report") == "financial_report"
    assert document_type("nrb", "notices", "Annual report") == "notice"  # 'report' is not 'repo'
