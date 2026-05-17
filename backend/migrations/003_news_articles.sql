-- News / article citations linked to facilities, sourced from Gemini
-- deep_research grounding URLs and classifier matching (services/citation_matcher.py).
-- One row per (article URL); facility_id may be NULL if classifier did not
-- match the article to a specific facility (article still surfaces at county level).

CREATE TABLE IF NOT EXISTS news_articles (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  facility_id INTEGER REFERENCES facilities(id),
  county TEXT,
  title TEXT NOT NULL,
  source TEXT,
  url TEXT NOT NULL UNIQUE,
  published_date TEXT,
  snippet TEXT,
  fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_news_articles_facility ON news_articles(facility_id);
CREATE INDEX IF NOT EXISTS idx_news_articles_county ON news_articles(county);
