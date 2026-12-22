# Build a Nepal Stock Market News Intelligence & Impact Analysis Pipeline

## 1. Project Objective

Build an automated news intelligence system that collects information from three authoritative Nepalese financial sources:

1. **NEPSE** – Nepal Stock Exchange
2. **NRB** – Nepal Rastra Bank
3. **SEBON** – Securities Board of Nepal

The system should scrape relevant news, notices, circulars, announcements, reports, and policy updates, extract their content, and use an LLM to determine whether the information is relevant to NEPSE or could potentially influence the Nepalese stock market.

For every relevant piece of information, the system must:

- Preserve the original source and content.
- Generate a concise but informative summary.
- Determine whether it affects the overall NEPSE market, a particular sector, or specific listed securities.
- Identify the affected sector(s) and stock symbol(s).
- Classify the potential market impact as positive, negative, neutral, or mixed.
- Explain the reasoning behind the classification.
- Store the structured results in JSON.

The ultimate goal is to build a reliable Nepal stock market intelligence database that can be used by a frontend dashboard, stock analysis tools, and eventually trading decision-support systems.

---

# 2. Overall Workflow

Implement the following pipeline:

SOURCE SCRAPING
    ↓
CONTENT EXTRACTION
    ↓
CONTENT CLEANING & NORMALIZATION
    ↓
DUPLICATE DETECTION
    ↓
LLM-BASED NEPSE RELEVANCE CLASSIFICATION
    ↓
FILTER IRRELEVANT INFORMATION
    ↓
SUMMARIZATION & MARKET IMPACT ANALYSIS
    ↓
SECTOR AND SYMBOL IDENTIFICATION
    ↓
STRUCTURED JSON GENERATION
    ↓
VALIDATION & STORAGE

Each stage should be independent and modular.

---

# 3. Step 1: Data Collection

Create separate scrapers for each source.

### A. NEPSE

Collect:
- Company announcements.
- Listed company disclosures.
- Corporate actions.
- Dividend announcements.
- Bonus share announcements.
- Right share announcements.
- AGM and SGM notices.
- Financial statements.
- Quarterly reports.
- Trading-related notices.
- Market operation notices.
- Listing and delisting information.
- Suspension and resumption announcements.
- Regulatory and operational updates.

### B. Nepal Rastra Bank (NRB)

Collect:
- Monetary policy.
- Interest rate policy.
- Bank rate changes.
- CRR and SLR changes.
- Banking regulations.
- Monetary policy reviews.
- Foreign exchange policy.
- Inflation reports.
- Macroeconomic reports.
- Banking sector directives.
- Merger and acquisition-related regulatory updates.
- Liquidity-related announcements.
- Changes to lending and deposit regulations.

### C. SEBON

Collect:
- Regulatory announcements.
- New securities approvals.
- IPO approvals.
- FPO approvals.
- Right share approvals.
- Mutual fund approvals.
- Debenture approvals.
- Broker-related regulations.
- Market manipulation investigations.
- Regulatory enforcement actions.
- Policy changes.
- Investor protection announcements.
- Capital market development initiatives.

### Scraper requirements

- Build independent scraper modules for NEPSE, NRB, and SEBON.
- Identify new content using publication dates, URLs, and unique identifiers.
- Extract title, publication date, source, URL, content, and document type.
- Support HTML pages and downloadable documents, particularly PDFs.
- Handle pagination and dynamically loaded content where necessary.
- Implement retry mechanisms, timeouts, and error handling.
- Log scraping failures without interrupting other sources.
- Avoid scraping the same announcement repeatedly.
- Store the original content before sending it to the LLM.

Do not assume that all relevant information is published under a page called "News." Explore each source's announcements, notices, publications, circulars, and document sections.

---

# 4. Step 2: Content Extraction and Normalization

Extract readable content from the collected sources.

For HTML:
- Extract the article title.
- Extract the publication date.
- Extract the complete article body.
- Remove navigation, advertisements, menus, and unrelated page elements.

For PDFs:
- Extract text using suitable PDF extraction libraries.
- Preserve document structure where possible.
- Handle Nepali and English text.
- Support scanned PDFs using OCR when necessary.

Normalize the extracted content:
- Remove unnecessary whitespace.
- Normalize dates.
- Remove duplicated text.
- Preserve important financial figures, percentages, monetary values, and company names.
- Retain the original language.
- Generate a cleaned text representation for LLM processing.

Never discard the original extracted content.

---

# 5. Step 3: Duplicate Detection

Before processing content with the LLM, detect duplicate announcements.

Use:
- Source URL matching.
- Title similarity.
- Content hashing.
- Publication date comparison.
- Fuzzy text similarity where appropriate.

The same announcement might appear on multiple pages or be published by multiple sources.

Do not automatically discard information simply because its title is similar. Verify whether the underlying content is actually duplicated.

Maintain source references when multiple sources publish the same information.

---

# 6. Step 4: NEPSE Relevance Classification

This is one of the most important stages.

Use an LLM to determine whether each collected document is relevant to Nepal's stock market.

The LLM must evaluate both direct and indirect market implications.

### Direct relevance

Examples:
- A listed company announces a dividend.
- NRB changes banking regulations.
- SEBON approves an IPO.
- NEPSE announces a trading suspension.
- A listed hydropower company publishes its financial results.

### Indirect relevance

Examples:
- NRB increases interest rates, potentially affecting bank profitability and stock valuations.
- Changes in monetary policy affect liquidity in the financial system.
- Government infrastructure spending affects construction and hydropower companies.
- Changes in import restrictions affect manufacturing and trading companies.
- Inflation and foreign exchange movements affect business costs and market sentiment.
- Changes in taxation affect listed companies' profitability.

### Relevance classification

Classify each document into one of these categories:

- `high`: Direct and significant relevance to NEPSE.
- `medium`: Indirect but potentially meaningful implications for NEPSE.
- `low`: Weak or speculative connection to NEPSE.
- `irrelevant`: No meaningful connection to NEPSE.

Only retain `high` and `medium` relevance documents by default.

The LLM must explain why the information is relevant.

Do not classify an announcement as relevant merely because it mentions a bank, company, financial institution, or Nepal.

The classification must be based on actual economic, financial, regulatory, or market implications.

---

# 7. Step 5: NEPSE Sector and Symbol Mapping

Use the following existing file as the primary reference for identifying listed companies and their sectors:

`@scrappinig/Nepsealpha_Sector_scrapping/data/nepse_listed_securities.json`

Inspect this file before implementing the mapping system.

Understand its existing JSON structure, including:
- Company names.
- Trading symbols.
- Sector classifications.
- Security types.
- Any available identifiers.

Do not modify or overwrite the original file.

Use it as the reference database for mapping news to NEPSE-listed securities.

### Mapping logic

For every relevant news item, determine its potential impact scope.

There are three possible scopes:

**A. Entire NEPSE**

Use when the news has broad implications for the overall Nepalese stock market.

Examples:
- Monetary policy changes.
- Major interest rate changes.
- Market-wide regulatory changes.
- Significant liquidity changes.
- Major economic developments.
- Changes in stock market trading rules.

**B. Sector-specific**

Use when the news primarily affects one or more NEPSE sectors.

Examples:
- NRB changes banking regulations → Banking.
- Government changes hydropower licensing policy → Hydropower.
- Changes in insurance regulations → Life Insurance or Non-Life Insurance.
- Changes in hotel taxation → Hotels and Tourism.

**C. Symbol-specific**

Use when the news concerns a particular listed company or a clearly identifiable group of companies.

Examples:
- A company announces its quarterly earnings.
- A company announces a dividend.
- A company receives regulatory approval.
- A company announces a merger.
- A company faces a significant legal or operational issue.

### Important mapping rules

1. Always use the actual trading symbols from `nepse_listed_securities.json`.
2. Never invent a symbol.
3. Never assume that a company mentioned in an article is listed on NEPSE.
4. If a company is not listed, do not assign an unrelated listed company's symbol.
5. If a news item affects multiple sectors, include all relevant sectors.
6. A market-wide announcement can also have additional sector-specific impacts.
7. Distinguish between directly affected companies and companies that may experience indirect effects.
8. If the impact cannot be confidently mapped, use an empty symbol or sector list and explain why.
9. Do not force every news item into a sector or symbol.

---

# 8. Step 6: Market Impact Analysis

For every relevant news item, determine the potential direction and nature of its impact.

### Impact classification

Use:

- `positive`
- `negative`
- `neutral`
- `mixed`
- `uncertain`

### Impact strength

Use:

- `high`
- `medium`
- `low`

### Impact reasoning

The LLM must explain:

1. What happened?
2. Why does it matter to NEPSE?
3. Which sectors or companies could be affected?
4. Through what economic or financial mechanism could the impact occur?
5. Is the impact direct or indirect?
6. Is the impact likely to be short-term or long-term?
7. What uncertainties could change the expected impact?

### Important distinction

Do not confuse good news with positive stock market impact.

For example:

- An increase in interest rates might be positive for some deposit-focused banking activities but negative for borrowing, credit growth, and equity valuations.
- A hydropower project approval might be positive for the relevant company but not necessarily for the entire hydropower sector.
- An increase in government infrastructure spending might benefit some sectors while creating additional fiscal or inflationary pressures.

The LLM must analyze the financial implications instead of simply assigning sentiment based on positive or negative language.

The impact classification represents an analytical assessment, not a guaranteed prediction of future stock prices.

---

# 9. Step 7: News Summarization

For every retained document, generate:

### A. Headline
A concise headline that communicates the main development.

### B. Summary
A factual summary containing the important information.

### C. NEPSE relevance
Explain why this news matters to the Nepalese stock market.

### D. Market impact
Explain the potential consequences for the affected market, sector, or company.

### E. Affected securities
Identify the exact NEPSE symbols where applicable.

### F. Time horizon
Classify the expected relevance as:
- `short_term`
- `medium_term`
- `long_term`

### Summarization rules

- Preserve important financial figures and percentages.
- Do not invent facts.
- Do not introduce information absent from the source unless explicitly identified as external context.
- Separate factual information from analytical interpretation.
- Avoid unnecessary repetition.
- Keep summaries concise but sufficiently informative.
- Preserve important dates, amounts, company names, and regulatory details.
- Generate summaries in English, even if the original document is in Nepali.
- Retain the original source language and original content.

---

# 10. Step 8: JSON Output Structure

Store every relevant news item as a structured JSON object.

Use the following schema as the target structure:

```json
{
  "id": "unique_news_id",
  "title": "Original announcement title",
  "headline": "AI-generated concise headline",
  "source": {
    "name": "NRB",
    "url": "https://example.com/news",
    "published_at": "2026-12-22T10:00:00+05:45",
    "document_type": "monetary_policy"
  },
  "content": {
    "original_language": "ne",
    "original_text": "Original extracted content",
    "cleaned_text": "Normalized extracted content"
  },
  "classification": {
    "is_nepse_relevant": true,
    "relevance_level": "high",
    "relevance_reason": "Explanation of why this announcement matters to NEPSE",
    "impact_scope": [
      "market",
      "sector"
    ],
    "impact_type": "indirect"
  },
  "summary": {
    "short": "Short summary",
    "detailed": "Detailed factual summary",
    "nepse_relevance": "Why this information matters to NEPSE"
  },
  "impact_analysis": {
    "overall_impact": "negative",
    "impact_strength": "medium",
    "time_horizon": "medium_term",
    "reasoning": "Explanation of the potential market impact",
    "uncertainties": [
      "Relevant uncertainty"
    ]
  },
  "affected_entities": {
    "market": true,
    "sectors": [
      {
        "name": "Commercial Banks",
        "impact": "negative",
        "impact_strength": "medium",
        "relationship": "indirect",
        "reason": "Explanation"
      }
    ],
    "symbols": [
      {
        "symbol": "NABIL",
        "company_name": "Nabil Bank Limited",
        "impact": "negative",
        "impact_strength": "medium",
        "relationship": "indirect",
        "reason": "Explanation"
      }
    ]
  },
  "confidence": {
    "relevance": 0.95,
    "impact": 0.78,
    "entity_mapping": 0.90
  },
  "processing": {
    "processed_at": "2026-12-22T12:00:00+05:45",
    "llm_model": "model_name",
    "status": "completed"
  }
}
```

This is an illustrative schema. Adapt sector names, document types, and symbol references to the actual structure of the listed securities file.

### JSON requirements

- Use valid JSON.
- Use consistent field names.
- Use ISO 8601 timestamps with Nepal's timezone where appropriate.
- Use actual NEPSE symbols.
- Do not include markdown inside JSON.
- Do not create duplicate news records.
- Keep source information and AI-generated analysis separate.
- Use `null` or empty arrays when information is unavailable.
- Validate every generated object against a defined schema before saving.

---

# 11. Step 9: Storage Architecture

Organize the generated data in a maintainable structure.

Suggested structure:

```text
news_intelligence/
│
├── scrapers/
│   ├── nepse.py
│   ├── nrb.py
│   └── sebon.py
│
├── extraction/
│   ├── html_extractor.py
│   ├── pdf_extractor.py
│   ├── ocr_extractor.py
│   └── cleaner.py
│
├── classification/
│   ├── relevance_classifier.py
│   ├── impact_analyzer.py
│   ├── sector_mapper.py
│   └── symbol_mapper.py
│
├── llm/
│   ├── client.py
│   ├── prompts.py
│   ├── summarizer.py
│   └── structured_output.py
│
├── storage/
│   ├── json_writer.py
│   ├── database.py
│   └── validators.py
│
├── data/
│   ├── raw/
│   ├── processed/
│   ├── relevant/
│   └── rejected/
│
├── config/
│   ├── settings.py
│   └── sources.py
│
├── logs/
│
├── main.py
└── requirements.txt
```

You may improve this structure if a better architecture is appropriate.

### Storage behavior

Maintain separate records for:

- Raw scraped content.
- Successfully extracted documents.
- Relevant NEPSE news.
- Rejected or irrelevant documents.
- Processing failures.

Relevant news should be stored in JSON files, preferably organized by year and month.

For example:

```text
data/relevant/
    2026/
        12/
            news.json
```

Use append/update operations rather than overwriting previously collected news.

Design storage so it can later be migrated to PostgreSQL without changing the scraping or LLM modules.

---

# 12. Step 10: LLM Architecture

Keep the LLM provider interchangeable.

Create a common LLM client interface so that models from different providers can be used without modifying the rest of the pipeline.

Requirements:

- Configurable API provider.
- Configurable model.
- API keys loaded from environment variables.
- Structured JSON output.
- Retry handling.
- Rate-limit handling.
- Token usage tracking.
- Logging of failed LLM requests.
- Configurable temperature and other supported parameters.

Use structured output or JSON schema enforcement whenever supported.

Avoid sending irrelevant documents to the LLM unnecessarily.

For efficiency, use separate logical processing stages:

1. Relevance classification.
2. Detailed analysis and summarization.
3. Entity and sector mapping.

You may combine stages when the document is straightforward, but preserve the logical separation of responsibilities.

---

# 13. Step 11: Reliability and Validation

The pipeline must prioritize accuracy over the number of news items collected.

Implement the following checks:

- Every retained news item must have a valid source URL.
- Every symbol must exist in `nepse_listed_securities.json`.
- Every sector must match the available sector taxonomy.
- Relevance and impact classifications must use predefined values.
- Confidence scores must be between 0 and 1.
- Missing information must not be fabricated.
- Summaries must not introduce unsupported financial figures.
- Failed LLM responses must not be saved as completed analyses.
- Duplicate announcements must be handled consistently.

For ambiguous market impacts, use `uncertain` instead of forcing a positive or negative classification.

Keep a record of the original source text so that every AI-generated conclusion can be traced back to its source.

---

# 14. Step 12: Execution and Automation

The application should support:

### Initial run
Scrape available historical announcements and process them.

### Incremental run
Only fetch and process new announcements since the previous successful run.

### Manual execution
Allow individual source scrapers to run independently.

Examples:

```bash
python main.py --source nepse
python main.py --source nrb
python main.py --source sebon
python main.py --source all
```

### Processing existing data

Allow previously scraped but unprocessed documents to be processed without scraping them again.

### Automation

Design the application to support scheduled execution, such as every 30 minutes or at configurable intervals.

Avoid repeatedly processing documents that have already been successfully analyzed.

---

# 15. Implementation Instructions

Before writing code:

1. Inspect the existing project directory and its structure.
2. Inspect `@scrappinig/Nepsealpha_Sector_scrapping/data/nepse_listed_securities.json`.
3. Understand its actual schema and available sector/symbol mappings.
4. Investigate the three source websites and identify their relevant announcement and document endpoints.
5. Determine whether the websites use HTML, JavaScript rendering, APIs, or downloadable PDFs.
6. Design the architecture around the actual source structures.
7. Identify the most suitable scraping, extraction, OCR, validation, and LLM dependencies.
8. Explain the proposed architecture and dependencies before implementing it.

Then implement the system in modular stages.

Do not build a frontend yet.

Do not modify existing unrelated NepseAlpha projects or source data.

Do not hardcode assumptions about the websites without inspecting them.

Write clean, maintainable, type-annotated Python code with appropriate error handling, logging, documentation, and tests.

The final system should be capable of reliably transforming raw NEPSE, NRB, and SEBON announcements into structured, traceable, sector-aware, and symbol-aware Nepal stock market intelligence.

# Additional Step: Sentiment Analysis

Implement a dedicated LLM-based sentiment analysis module for every news item that passes NEPSE relevance classification.

The objective is to determine the sentiment of each announcement and its potential implications for NEPSE, individual sectors, and listed securities.

## 1. Sentiment Classification

Every relevant news item must receive one of three sentiment labels:

- `bullish`
- `bearish`
- `neutral`

Also generate a numerical sentiment score between -1 and +1.

| Score | Sentiment |
|---|---|
| +0.70 to +1.00 | Strongly bullish |
| +0.30 to +0.69 | Bullish |
| +0.10 to +0.29 | Slightly bullish |
| -0.09 to +0.09 | Neutral |
| -0.10 to -0.29 | Slightly bearish |
| -0.30 to -0.69 | Bearish |
| -0.70 to -1.00 | Strongly bearish |

The sentiment label must be consistent with the numerical score.

## 2. Two Levels of Sentiment Analysis

### A. Overall News Sentiment

Analyze the announcement itself and determine whether its overall implications are bullish, bearish, or neutral for the Nepalese stock market.

Consider:
- Economic implications.
- Regulatory implications.
- Monetary policy implications.
- Corporate performance.
- Financial conditions.
- Investor confidence.
- Liquidity conditions.
- Market expectations.

### B. Entity-Specific Sentiment

Calculate sentiment separately for every affected sector and security.

For example, an NRB interest rate announcement could have different implications for banking, hydropower, finance, and other sectors.

Do not assign the same sentiment to every affected sector or company.

Each sector and symbol must have its own:
- Sentiment label.
- Sentiment score.
- Impact reasoning.
- Confidence score.

## 3. Sentiment Analysis Rules

- Analyze the actual financial implications rather than positive or negative words in the announcement.
- Distinguish between factual information and market interpretation.
- Consider whether an announcement is likely to improve or worsen company profitability, liquidity, financing costs, or investor confidence.
- Consider both short-term and long-term sentiment.
- Do not automatically classify good financial results as bullish without considering context.
- Do not assume negative economic news affects every sector negatively.
- If the implications are genuinely unclear, use neutral and explain the uncertainty.
- Do not confuse uncertainty with neutrality.
- Never invent sentiment based on unavailable information.

## 4. Updated JSON Structure

Add the following fields to every retained news record:

```json
{
  "sentiment": {
    "overall": {
      "label": "bullish",
      "score": 0.75,
      "confidence": 0.91,
      "reasoning": "The announcement is expected to improve market liquidity and investor confidence."
    },
    "time_horizon": {
      "short_term": {
        "label": "bullish",
        "score": 0.65
      },
      "medium_term": {
        "label": "bullish",
        "score": 0.72
      },
      "long_term": {
        "label": "neutral",
        "score": 0.05
      }
    },
    "sectors": [
      {
        "name": "Commercial Banks",
        "label": "bullish",
        "score": 0.60,
        "confidence": 0.85,
        "reasoning": "Potential improvement in credit demand and lending activity."
      },
      {
        "name": "Hydropower",
        "label": "bearish",
        "score": -0.35,
        "confidence": 0.75,
        "reasoning": "Higher financing costs could affect leveraged hydropower companies."
      }
    ],
    "symbols": [
      {
        "symbol": "NABIL",
        "label": "bullish",
        "score": 0.55,
        "confidence": 0.82,
        "reasoning": "Potential implications for the company's lending and profitability."
      }
    ]
  }
}
```

The example values are illustrative. Generate actual scores from the analyzed announcement.

## 5. Scoring Requirements

- Score range: -1.00 to +1.00.
- Positive values indicate bullish sentiment.
- Negative values indicate bearish sentiment.
- Values near zero indicate neutral sentiment.
- Confidence range: 0.00 to 1.00.
- Sentiment scores must be numeric, not strings.
- Sentiment labels must agree with the score thresholds.
- Missing or unsupported entity-level sentiment must not be fabricated.
- Every score must have an accompanying explanation.

Do not calculate overall sentiment by simply averaging sector sentiment scores. Consider the breadth and significance of the affected entities and the actual market-wide implications.

Keep sentiment analysis separate from impact strength:
- Sentiment describes the direction of the expected effect.
- Impact strength describes the potential magnitude of that effect.
- Confidence describes how reliable the assessment is.

## 6. Integration

Create a separate module:

`classification/sentiment_analyzer.py`

Integrate it into the existing pipeline after relevance classification.

The final processing order should be:

1. Scrape NEPSE, NRB, and SEBON.
2. Extract and normalize content.
3. Detect duplicates.
4. Classify NEPSE relevance.
5. Reject irrelevant documents.
6. Summarize relevant news.
7. Analyze overall sentiment.
8. Analyze sector-specific sentiment.
9. Analyze symbol-specific sentiment.
10. Analyze market impact and time horizon.
11. Validate all classifications and scores.
12. Store the final JSON.

Ensure that sentiment analysis, impact analysis, and relevance classification remain separate logical responsibilities, even if they share an LLM request for efficiency.