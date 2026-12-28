// DUMMY news for testing the frontend. Not a real announcement. Delete this file (and its
// <script> tag in index.html) to remove it; tools/export_frontend.py never touches it.
(window.NEWS_DATA ||= { news: [], sectors: [], sector_symbols: {} }).news.unshift({
  id: "dummy-reinsurance-policy",
  title: "[DUMMY] Directive on compulsory reinsurance cession to domestic reinsurers",
  headline: "[DUMMY] Insurance Authority raises compulsory cession to domestic reinsurers to 30%",
  source: {
    name: "DUMMY", section: "test_data", url: "#", page_url: "#",
    published_at: "2026-12-27T10:00:00+05:45", document_type: "directive",
  },
  relevance: {
    level: "high", score: 0.9,
    reason: "Test item: a rule that moves premium from insurers to the two listed reinsurers (NRIC, HRL).",
    scope: ["sector", "symbol"], type: "direct",
  },
  summary: {
    short: "Test item: insurers must cede 30% of every policy to domestic reinsurers, up from 20%, from the next fiscal year.",
    detailed: "Test item, not a real announcement. The Nepal Insurance Authority directs life and non-life insurers to cede at least 30% of each policy's sum insured to reinsurers licensed in Nepal, up from 20%, from the start of the next fiscal year. Foreign reinsurance is allowed only for the share above domestic capacity.",
    nepse_relevance: "More premium flows to Nepal Reinsurance (NRIC) and Himalayan Reinsurance (HRL); insurers keep less premium but also less risk.",
  },
  impact: {
    overall_impact: "mixed", impact_strength: "medium", time_horizon: "medium_term",
    reasoning: "What happened: compulsory domestic cession rises from 20% to 30%. Why it matters: premium income shifts from insurers to reinsurers. Who: NRIC and HRL (Others sector), non-life and life insurers. Mechanism: reinsurers gain premium volume and investment float; insurers retain less premium, offset by reinsurance commission and lower claim exposure. Direct for reinsurers, indirect for insurers; medium term. Could change with reinsurer capacity limits and commission rates.",
    uncertainties: ["Reinsurance commission rates are not stated.", "Domestic reinsurers may lack capacity for large risks."],
  },
  market: false,
  overall: { label: "bullish", score: 0.15, confidence: 0.7, reasoning: "Clear gain for reinsurers; small cost for insurers." },
  horizon: {
    short_term: { label: "bullish", score: 0.2 },
    medium_term: { label: "bullish", score: 0.15 },
    long_term: { label: "neutral", score: 0.05 },
  },
  sectors: [
    { name: "Others", label: "bullish", score: 0.45, confidence: 0.75, impact: "positive", via: null,
      reasoning: "Both listed reinsurers (NRIC, HRL) sit in Others and receive more ceded premium." },
    { name: "Non Life Insurance", label: "bearish", score: -0.2, confidence: 0.6, impact: "negative", via: null,
      reasoning: "Lower retained premium; partly offset by commission and lower claim risk." },
    { name: "Life Insurance", label: "neutral", score: -0.05, confidence: 0.5, impact: "negative", via: null,
      reasoning: "Life policies cede little premium, so the effect is small." },
  ],
  symbols: [
    { symbol: "NRIC", company_name: "Nepal Reinsurance Company Limited", sector: "Others",
      label: "bullish", score: 0.5, confidence: 0.75, reasoning: "Largest domestic reinsurer; gains the most ceded premium." },
    { symbol: "HRL", company_name: "Himalayan Reinsurance Limited", sector: "Others",
      label: "bullish", score: 0.45, confidence: 0.7, reasoning: "Private reinsurer; gains ceded premium." },
  ],
  warnings: ["DUMMY test item: not a real announcement."],
});
