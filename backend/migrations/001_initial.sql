-- Hyperscope atlas schema
-- Run with: sqlite3 backend/data/atlas.sqlite < migrations/001_initial.sql

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS operators (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    slug TEXT NOT NULL UNIQUE,
    color_hex TEXT,                       -- map marker color
    parent_company TEXT,
    is_hyperscaler INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS facilities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    operator_id INTEGER REFERENCES operators(id),
    county TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'VA',
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    address TEXT,
    mw_est REAL,                          -- estimated load in MW
    year_online INTEGER,                  -- year facility came online
    parent_campus TEXT,                   -- name of larger campus if part of one
    serving_utility TEXT,
    source_url TEXT,                      -- where we scraped this from
    last_enriched_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_facilities_operator ON facilities(operator_id);
CREATE INDEX IF NOT EXISTS idx_facilities_county ON facilities(county);
CREATE INDEX IF NOT EXISTS idx_facilities_year ON facilities(year_online);

CREATE TABLE IF NOT EXISTS meetings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    facility_id INTEGER REFERENCES facilities(id),
    title TEXT NOT NULL,
    meeting_date DATE NOT NULL,
    youtube_url TEXT,
    agenda_url TEXT,
    transcript_text TEXT,                 -- full transcript cached
    transcript_available INTEGER DEFAULT 0,
    relevance_score REAL,
    summary TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_meetings_facility ON meetings(facility_id);
CREATE INDEX IF NOT EXISTS idx_meetings_date ON meetings(meeting_date);

CREATE TABLE IF NOT EXISTS concerns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    facility_id INTEGER REFERENCES facilities(id),
    meeting_id INTEGER REFERENCES meetings(id),
    quote TEXT NOT NULL,
    speaker TEXT,                         -- best-guess speaker name + role
    timestamp_start INTEGER,              -- seconds into video
    category TEXT NOT NULL CHECK(category IN (
        'water','noise','traffic','power','tax','viewshed',
        'land-use','transparency','health','other'
    )),
    sentiment REAL,                       -- -1.0 to 0.0
    confidence REAL,                      -- 0-1 from classifier
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_concerns_facility ON concerns(facility_id);
CREATE INDEX IF NOT EXISTS idx_concerns_category ON concerns(category);

CREATE TABLE IF NOT EXISTS mitigations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    facility_id INTEGER REFERENCES facilities(id),
    text TEXT NOT NULL,
    category TEXT NOT NULL,
    committer TEXT CHECK(committer IN ('operator','county','both')),
    source_type TEXT CHECK(source_type IN ('meeting','news','proffer','CUP')),
    source_url TEXT,
    source_date DATE,
    verifiability TEXT CHECK(verifiability IN ('high','medium','low')),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_mitigations_facility ON mitigations(facility_id);

CREATE TABLE IF NOT EXISTS facility_scores (
    facility_id INTEGER PRIMARY KEY REFERENCES facilities(id),
    community_concerns_score INTEGER,     -- 0-25
    mitigations_score INTEGER,            -- 0-25
    best_practices_score INTEGER,         -- 0-25
    transparency_score INTEGER,           -- 0-25
    total_score INTEGER,                  -- 0-100
    letter_grade TEXT,                    -- A/B/C/D/F
    axis_rationale_json TEXT,             -- JSON of axis rationale + citations
    brief_text TEXT,                      -- Claude Sonnet 3-para brief
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS operator_scores (
    operator_id INTEGER PRIMARY KEY REFERENCES operators(id),
    gni_total INTEGER,                    -- 0-100 weighted across all facilities
    community_concerns_weighted REAL,
    mitigations_weighted REAL,
    best_practices_weighted REAL,
    transparency_weighted REAL,
    tradeoffs_text TEXT,                  -- Claude Opus 3-5 sentence summary
    rank_rationale TEXT,
    best_facility_id INTEGER REFERENCES facilities(id),
    worst_facility_id INTEGER REFERENCES facilities(id),
    n_facilities INTEGER,
    total_mw REAL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL UNIQUE,
    pipeline_type TEXT NOT NULL CHECK(pipeline_type IN ('facility','suitability','chat','operator')),
    target_id TEXT,                       -- facility id, operator slug, or lat,lng for suitability
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','running','complete','failed')),
    started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP,
    error_message TEXT,
    events_json TEXT                      -- JSON array of SSE events for replay
);

-- Seed default category colors for operator color-coding
INSERT OR IGNORE INTO operators (name, slug, color_hex, is_hyperscaler, parent_company) VALUES
    ('Amazon Web Services',     'aws',           '#FF9900', 1, 'Amazon'),
    ('Microsoft',               'microsoft',     '#00A4EF', 1, 'Microsoft'),
    ('Google',                  'google',        '#4285F4', 1, 'Alphabet'),
    ('Meta',                    'meta',          '#1877F2', 1, 'Meta Platforms'),
    ('Equinix',                 'equinix',       '#ED1C24', 0, 'Equinix Inc'),
    ('Digital Realty',          'digital-realty','#1F2D5A', 0, 'Digital Realty Trust'),
    ('QTS',                     'qts',           '#0033A0', 0, 'Blackstone'),
    ('CyrusOne',                'cyrusone',      '#003B5C', 0, 'KKR'),
    ('Aligned Data Centers',    'aligned',       '#003B71', 0, 'Macquarie'),
    ('Compass Datacenters',     'compass',       '#5B2D90', 0, 'Brookfield'),
    ('Vantage Data Centers',    'vantage',       '#00BFA5', 0, 'DigitalBridge'),
    ('STACK Infrastructure',    'stack',         '#FF6F00', 0, 'IPI Partners'),
    ('DataBank',                'databank',      '#1A237E', 0, 'DigitalBridge'),
    ('Iron Mountain',           'iron-mountain', '#005B41', 0, 'Iron Mountain Inc'),
    ('NTT',                     'ntt',           '#0067B1', 0, 'NTT Group'),
    ('EdgeConneX',              'edgeconnex',    '#7B1FA2', 0, 'EQT'),
    ('Sabey Data Centers',      'sabey',         '#37474F', 0, 'Sabey Corp'),
    ('CloudHQ',                 'cloudhq',       '#0288D1', 0, 'NA'),
    ('Coresite',                'coresite',      '#C62828', 0, 'American Tower'),
    ('Other',                   'other',         '#9E9E9E', 0, 'Various');
