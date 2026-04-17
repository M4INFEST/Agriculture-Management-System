-- Supabase Table Migrations for Agricultural AI Integration

-- 1. Predictions Table
CREATE TABLE IF NOT EXISTS predictions (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    crop TEXT,
    district TEXT,
    primary_pest TEXT,
    top_pesticide TEXT,
    best_roi REAL
);

-- 2. Feedback Table
CREATE TABLE IF NOT EXISTS feedback (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    feedback_id TEXT UNIQUE,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    pesticide_used TEXT,
    effectiveness_score REAL,
    farmer_rating INTEGER,
    roi_actual REAL
);

-- Enable Row Level Security (RLS) if needed
ALTER TABLE predictions ENABLE ROW LEVEL SECURITY;
ALTER TABLE feedback ENABLE ROW LEVEL SECURITY;

-- Note: You may need to create policies to allow inserts/selects from the web app.
-- CREATE POLICY "Allow anonymous insert" ON predictions FOR INSERT WITH CHECK (true);
-- CREATE POLICY "Allow anonymous insert" ON feedback FOR INSERT WITH CHECK (true);

-- 3. AI Predictions Table
CREATE TABLE IF NOT EXISTS ai_predictions (
    id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
    user_id UUID REFERENCES auth.users(id),
    crop TEXT,
    district TEXT,
    season TEXT,
    land_size FLOAT,
    farmer_budget FLOAT,
    primary_pest TEXT,
    top3_pests JSONB,
    top_pesticide TEXT,
    mix_ratio TEXT,
    estimated_cost FLOAT,
    predicted_roi FLOAT,
    pipeline_latency FLOAT,
    advice TEXT,
    status TEXT DEFAULT 'success',
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- 4. AI Feedback Table
CREATE TABLE IF NOT EXISTS ai_feedback (
    id UUID DEFAULT gen_random_uuid() PRIMARY KEY,
    user_id UUID REFERENCES auth.users(id),
    prediction_id UUID REFERENCES ai_predictions(id),
    pesticide_used TEXT,
    effectiveness_score FLOAT,
    farmer_rating INT,
    roi_actual FLOAT,
    yield_before FLOAT,
    yield_after FLOAT,
    comments TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Index for fast history queries per user
CREATE INDEX IF NOT EXISTS idx_ai_pred_user ON ai_predictions(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_ai_feedback_pred ON ai_feedback(prediction_id);
