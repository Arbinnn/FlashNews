import json

from scrapers.common import merge_items, safe_name
from scrapers.nepse import file_paths, first_page
from scrapers.nrb import is_english, parse_list as nrb_parse
from scrapers.sebon import folder_for, parse_list as sebon_parse


def test_merge_items_keeps_history_and_updates(tmp_path):
    f = tmp_path / "items.json"
    merge_items(f, [{"k": 1, "v": "a"}, {"k": 2, "v": "b"}], key=lambda i: i["k"])
    merged = merge_items(f, [{"k": 3, "v": "c"}, {"k": 2, "v": "B"}], key=lambda i: i["k"])
    assert [(i["k"], i["v"]) for i in merged] == [(3, "c"), (2, "B"), (1, "a")]
    assert json.loads(f.read_text()) == merged


def test_safe_name():
    assert safe_name("x/2026-12-18/SLBBL Pdf_1.pdf") == "SLBBL_Pdf_1.pdf"
    assert safe_name("https://x/uploads/My%20File.pdf?v=1") == "My_File.pdf"


def test_nepse_helpers():
    assert [i["n"] for i in first_page([{"id": 1, "n": 0}, {"id": 1, "n": 1}, {"id": 2, "n": 2}], rows=1)] == [0, 1]
    assert list(file_paths({"a": [{"f": "x/y.PDF"}, "z.txt"], "b": "q.jpg?v=1"})) == ["x/y.PDF", "q.jpg?v=1"]


def test_nrb_parse_list_both_layouts():
    a = ('</header><ul><li> <div> <span class="text-primary"> <a href="https://x/a/" target="_blank">'
         'Notice &amp; one</a> </span> </div> <div><span class="mr-3 text-muted">December 14, 2026</span></div></li>'
         '<li><div class="media-body"><p class="mb-1 mt-0"> प्रेस विज्ञप्ति </p><p><i></i> August 29, 2026</p>'
         '<p><a href="https://x/b/" class="f">Read More <i></i></a></p></div></li></ul><nav class="pagination-block">')
    assert nrb_parse(a) == [
        {"title": "Notice & one", "date": "2026-12-14", "page_url": "https://x/a/"},
        {"title": "प्रेस विज्ञप्ति", "date": "2026-08-29", "page_url": "https://x/b/"}]
    assert is_english("Current Macroeconomic Situation – English (2026/27)")
    assert not is_english("Current Macroeconomic and Financial Situation-Nepali (2083/84)")


def test_sebon_parse_list():
    sample = ('<tbody><tr><td>Notice &amp; one</td><td>2026-12-17</td><td>'
              '<a href="https://x/uploads/a.jpg">English</a></td><td></td></tr>'
              '<tr><td><a href="https://x/news/n">News</a></td><td>2026-12-01</td><td></td><td></td></tr></tbody>')
    rows = sebon_parse(sample)
    assert rows[0] == {"title": "Notice & one", "date": "2026-12-17", "links": {"English": "https://x/uploads/a.jpg"}}
    assert rows[1]["links"] == {"article": "https://x/news/n"}
    assert folder_for(".png") == "image" and folder_for(".docx") == "other"


def test_giwms_bs_dates_and_cards():
    from scrapers.giwms import bs_to_iso, parse_list
    assert bs_to_iso("२५ मंसिर, २०८३") == "2026-12-11"
    assert bs_to_iso("१ बैशाख, २०८३") == "2026-04-14"
    assert bs_to_iso("३० मंसिर, २०८३") == "2026-12-16"  # 29-day month in the table: rolls over
    assert bs_to_iso("not a date") is None
    page = """<div class="category-1-grid"><div class="grid__card"><h3 class="card__title">
      <a href="
        /content/1/x/
      ">  Notice  A </a></h3><p><i class="fas fa-clock"></i> २ पुष, २०८३ </p></div>
      <div class="pagination">"""
    assert parse_list(page, "https://mof.gov.np") == [
        {"page_url": "https://mof.gov.np/content/1/x/", "title": "Notice A", "date_bs": "२ पुष, २०८३"}]
