CREATE TABLE IF NOT EXISTS users (
    id uuid PRIMARY KEY,
    email text NOT NULL UNIQUE,
    name text NOT NULL,
    password_salt bytea NOT NULL,
    password_hash bytea NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash bytea PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);

CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions (expires_at);

CREATE TABLE IF NOT EXISTS analyses (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    filename text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('photo', 'video')),
    time_seconds double precision CHECK (time_seconds >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    image_jpeg bytea NOT NULL,
    data jsonb NOT NULL
);

CREATE INDEX IF NOT EXISTS analysis_history ON analyses (user_id, created_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS diary (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    analysis_id uuid REFERENCES analyses(id) ON DELETE SET NULL,
    filename text NOT NULL,
    date date NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    servings jsonb NOT NULL,
    totals jsonb NOT NULL
);

CREATE INDEX IF NOT EXISTS diary_by_date ON diary (user_id, date, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS diary_by_analysis ON diary (analysis_id);
