"""Source registry: which sections each scraper produces, and document-type rules."""
from __future__ import annotations

import re

# source -> section -> default document_type (used when no title rule matches)
SECTIONS: dict[str, dict[str, str]] = {
    "nepse": {
        "corporate_disclosures": "company_disclosure",
        "news_and_alerts": "market_notice",
    },
    "nrb": {
        "media_releases": "press_release",
        "notices": "notice",
        "circulars": "circular",
        "macroeconomic_situation": "macroeconomic_report",
        "monetary_policy": "monetary_policy",
    },
    "sebon": {
        "press_releases": "press_release",
        "notices": "notice",
        "news": "news",
        "activities_action": "regulatory_publication",
    },
    "doed": {"notices": "notice"},
    "mof": {"press_releases": "press_release"},
}
SOURCE_NAMES = {"nepse": "NEPSE", "nrb": "NRB", "sebon": "SEBON", "doed": "DoED", "mof": "MoF"}

# First match wins. Patterns run on the lower-cased title (English and Nepali keywords).
DOCUMENT_TYPE_RULES: list[tuple[str, str]] = [
    (r"शेयर खरिद वा विक्री|सूचना सम्प्रेषण", "investor_advisory"),
    (r"monetary policy|मौद्रिक नीति", "monetary_policy"),
    (r"macroeconomic|आर्थिक तथा वित्तीय स्थिति", "macroeconomic_report"),
    (r"dividend|लाभांश", "dividend"),
    (r"bonus|बोनस", "bonus_share"),
    (r"right share|हकप्रद", "right_share"),
    (r"\bagm\b|\bsgm\b|annual general meeting|साधारण सभा", "agm_sgm"),
    (r"book clos", "book_closure"),
    (r"quarter|त्रैमासिक|financial statement|financial report|unaudited|audited", "financial_report"),
    (r"merger|acquisition|गाभ्ने|गाभिने|प्राप्ति", "merger_acquisition"),
    (r"\bipo\b|\bfpo\b|public issue|सार्वजनिक निष्काशन|prospectus|विवरण-?पत्र", "securities_issuance"),
    (r"listing|सूचीकरण", "listing"),
    (r"suspen|resum|halt|स्थगन", "trading_suspension"),
    (r"price adjust", "price_adjustment"),
    (r"deposit (collection )?auction|\brepo\b|बोलकबोल|निक्षेप संकलन|ऋणपत्र|bond|treasury|ट्रेजरी", "liquidity_operation"),
    (r"exchange rate|foreign exchange|विदेशी विनिमय", "foreign_exchange"),
    (r"directive|निर्देशन|निर्देशिका|circular|परिपत्र", "directive"),
    (r"policy|नीति|regulation|नियमावली", "policy"),
    (r"\border\b|आदेश|enforcement action|कारवाही|सचेत", "enforcement"),
    (r"tender|\bbids?\b|bidding|बोलपत्र|दरभाउपत्र|procurement|खरिद सम्झौता|खरीद सम्झौता|quotation|लिलाम", "tender"),
    (r"vacancy|recruit|विज्ञापन|नियुक्ति|resignation|राजीनामा", "personnel"),
]


def document_type(source: str, section: str, title: str) -> str:
    low = title.lower()
    for pattern, kind in DOCUMENT_TYPE_RULES:
        if re.search(pattern, low):
            return kind
    return SECTIONS[source][section]
