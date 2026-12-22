from pipeline.dedup import apply_duplicates, find_duplicates
from tests.conftest import make_doc

BODY = "नेपाल राष्ट्र बैंकले बैंक तथा वित्तीय संस्थाहरूलाई निर्देशन जारी गरेको छ। " * 20


def test_same_file_url_is_duplicate():
    a = make_doc(doc_id="a", section="circulars", content_hash="x")
    b = make_doc(doc_id="b", section="notices", content_hash="y", page_url="https://www.nrb.org.np/other/")
    assert find_duplicates([a, b]) == {"b": "a"}


def test_shared_list_page_url_is_not_identity():
    page = "https://nepalstock.com/news-and-alerts"
    a = make_doc(doc_id="a", url=page, page_url=page, title="Price Adjusted - Sikles Hydropower Limited (SIKLES)", content_hash="1",
                 cleaned_text="Price Adjusted - Sikles Hydropower Limited (SIKLES)")
    b = make_doc(doc_id="b", url=page, page_url=page, title="Price Adjusted - Sikles Hydropower Limited (SIKLESP)", content_hash="2",
                 cleaned_text="Price Adjusted - Sikles Hydropower Limited (SIKLESP)")
    assert find_duplicates([a, b]) == {}


def test_same_content_hash_is_duplicate_and_tracked():
    a = make_doc(doc_id="a", url="https://x/a.pdf", content_hash="same")
    b = make_doc(doc_id="b", url="https://x/b.pdf", content_hash="same", published_at="2026-12-19T00:00:00+05:45")
    dups = find_duplicates([a, b])
    assert dups == {"b": "a"}
    apply_duplicates([a, b], dups)
    assert b["duplicate_of"] == "a" and a["also_published"][0]["doc_id"] == "b"


def test_similar_title_different_amounts_is_not_duplicate():
    a = make_doc(doc_id="a", url="https://x/a.pdf", content_hash="1", cleaned_text=BODY + "रु.१०० अर्ब",
                 title="साउन ६ गते रु.१०० अर्बको ८३ दिने निक्षेप संकलन")
    b = make_doc(doc_id="b", url="https://x/b.pdf", content_hash="2", cleaned_text=BODY + "रु.५० अर्ब",
                 title="साउन १ गते रु.५० अर्बको ९० दिने निक्षेप संकलन")
    assert find_duplicates([a, b]) == {}


def test_fuzzy_duplicate_same_title_numbers_and_content():
    a = make_doc(doc_id="a", url="https://x/a.pdf", content_hash="1", cleaned_text=BODY,
                 title="Monetary Policy 2083/84 1st Quarter Review")
    b = make_doc(doc_id="b", url="https://x/b.pdf", content_hash="2", cleaned_text=BODY + " ।",
                 title="Monetary Policy 2083-84 1st Quarter Review", published_at="2026-12-20T00:00:00+05:45")
    assert find_duplicates([a, b]) == {"b": "a"}


def test_fuzzy_needs_close_dates():
    a = make_doc(doc_id="a", url="https://x/a.pdf", content_hash="1", cleaned_text=BODY, title="Same title")
    b = make_doc(doc_id="b", url="https://x/b.pdf", content_hash="2", cleaned_text=BODY, title="Same title",
                 published_at="2027-03-01T00:00:00+05:45")
    assert find_duplicates([a, b]) == {}
