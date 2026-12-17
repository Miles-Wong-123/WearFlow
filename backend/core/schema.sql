CREATE TABLE IF NOT EXISTS assets (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    object_key text NOT NULL UNIQUE,
    content_type text NOT NULL,
    size_bytes bigint NOT NULL CHECK (size_bytes > 0),
    sha256 text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS models (
    id text PRIMARY KEY,
    name text NOT NULL,
    asset_id uuid NOT NULL REFERENCES assets,
    thumbnail_id uuid NOT NULL REFERENCES assets,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS uploads (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    original_id uuid NOT NULL REFERENCES assets,
    mode text NOT NULL CHECK (mode IN ('manual','auto')),
    status text NOT NULL CHECK (status IN ('queued','processing','ready','failed','uncertain')),
    error text,
    lease_owner uuid,
    lease_until timestamptz,
    dispatched boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE uploads ADD COLUMN IF NOT EXISTS completed_items integer NOT NULL DEFAULT 0;
ALTER TABLE uploads ADD COLUMN IF NOT EXISTS total_items integer;
CREATE TABLE IF NOT EXISTS candidates (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    upload_id uuid NOT NULL REFERENCES uploads,
    asset_id uuid NOT NULL REFERENCES assets,
    ordinal integer NOT NULL,
    bbox jsonb,
    category text NOT NULL CHECK (category IN ('top','bottom','shoes')),
    color text NOT NULL DEFAULT '',
    pattern text NOT NULL DEFAULT '',
    material text,
    UNIQUE (upload_id, ordinal)
);
CREATE TABLE IF NOT EXISTS garments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    candidate_id uuid NOT NULL UNIQUE REFERENCES candidates,
    asset_id uuid NOT NULL REFERENCES assets,
    category text NOT NULL CHECK (category IN ('top','bottom','shoes')),
    color text NOT NULL,
    pattern text NOT NULL,
    material text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS tryons (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    operation_key text NOT NULL UNIQUE,
    retry_of uuid REFERENCES tryons,
    model_id text NOT NULL REFERENCES models,
    model_asset_id uuid NOT NULL REFERENCES assets,
    generation_model text NOT NULL,
    status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','processing','succeeded','failed','uncertain')),
    result_id uuid REFERENCES assets,
    error text,
    lease_owner uuid,
    lease_until timestamptz,
    dispatched boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((status = 'succeeded') = (result_id IS NOT NULL))
);
ALTER TABLE tryons ADD COLUMN IF NOT EXISTS provider_task_id text;
ALTER TABLE tryons ADD COLUMN IF NOT EXISTS poll_deadline timestamptz;
CREATE TABLE IF NOT EXISTS tryon_items (
    tryon_id uuid NOT NULL REFERENCES tryons,
    category text NOT NULL CHECK (category IN ('top','bottom','shoes')),
    garment_id uuid NOT NULL REFERENCES garments,
    asset_id uuid NOT NULL REFERENCES assets,
    PRIMARY KEY (tryon_id, category)
);
CREATE INDEX IF NOT EXISTS upload_queue ON uploads (created_at) WHERE status IN ('queued','processing');
CREATE INDEX IF NOT EXISTS tryon_queue ON tryons (created_at) WHERE status IN ('queued','processing');

CREATE INDEX IF NOT EXISTS tryon_model_snapshot ON tryons (model_id, model_asset_id);
CREATE TABLE IF NOT EXISTS tryon_reused_requests (
    operation_key text PRIMARY KEY,
    tryon_id uuid NOT NULL REFERENCES tryons,
    retry_of uuid REFERENCES tryons
);

ALTER TABLE uploads ADD COLUMN IF NOT EXISTS preview_model_id text REFERENCES models;
ALTER TABLE tryons ADD COLUMN IF NOT EXISTS preview_only boolean NOT NULL DEFAULT false;
CREATE TABLE IF NOT EXISTS preview_layers (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id uuid NOT NULL UNIQUE REFERENCES tryons,
    model_id text NOT NULL REFERENCES models,
    model_asset_id uuid NOT NULL REFERENCES assets,
    garment_id uuid NOT NULL REFERENCES garments,
    garment_asset_id uuid NOT NULL REFERENCES assets,
    category text NOT NULL CHECK (category IN ('top','bottom','shoes')),
    layer_asset_id uuid REFERENCES assets,
    error text,
    UNIQUE(model_id,model_asset_id,garment_id,garment_asset_id,category)
);

ALTER TABLE tryons ADD COLUMN IF NOT EXISTS throttle_retries integer NOT NULL DEFAULT 0;
-- Recover preview jobs explicitly rejected during submission on the previous release.
UPDATE tryons t SET status='queued', dispatched=false, error=NULL, throttle_retries=1, lease_until=NULL
WHERE t.status='failed' AND t.provider_task_id IS NULL AND t.throttle_retries=0
  AND t.error='千问请求未成功（HTTP 429）。请核对地域、模型和账户配置。'
  AND EXISTS (SELECT 1 FROM preview_layers l WHERE l.source_id=t.id AND l.layer_asset_id IS NULL);

ALTER TABLE candidates ADD COLUMN IF NOT EXISTS audience text CHECK (audience IN ('men','women','unisex'));
ALTER TABLE garments ADD COLUMN IF NOT EXISTS audience text NOT NULL DEFAULT 'unisex'
    CHECK (audience IN ('men','women','unisex'));

CREATE TABLE IF NOT EXISTS accounts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email text NOT NULL UNIQUE,
    password_hash text NOT NULL
);
CREATE SEQUENCE IF NOT EXISTS account_username_number;
ALTER TABLE accounts ADD COLUMN IF NOT EXISTS username varchar(32) NOT NULL
    DEFAULT ('用户' || nextval('account_username_number'));
CREATE UNIQUE INDEX IF NOT EXISTS accounts_username_unique ON accounts(username);
CREATE TABLE IF NOT EXISTS registration_codes (
    email text PRIMARY KEY,
    digest text NOT NULL,
    issued_at timestamptz NOT NULL DEFAULT now(),
    attempts integer NOT NULL DEFAULT 0
);
ALTER TABLE registration_codes ADD COLUMN IF NOT EXISTS purpose text NOT NULL DEFAULT 'registration'
    CHECK (purpose IN ('registration','reset'));
CREATE TABLE IF NOT EXISTS account_sessions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id uuid NOT NULL REFERENCES accounts ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS auth_limits (
    key text PRIMARY KEY,
    attempts integer NOT NULL,
    resets_at timestamptz NOT NULL
);
ALTER TABLE uploads ADD COLUMN IF NOT EXISTS owner_id uuid REFERENCES accounts;
ALTER TABLE tryons ADD COLUMN IF NOT EXISTS owner_id uuid REFERENCES accounts;
CREATE INDEX IF NOT EXISTS uploads_owner ON uploads(owner_id);
CREATE INDEX IF NOT EXISTS tryons_owner ON tryons(owner_id);
CREATE OR REPLACE VIEW account_garments AS
    SELECT g.*, u.owner_id FROM garments g JOIN candidates c ON g.candidate_id=c.id
    JOIN uploads u ON c.upload_id=u.id;

CREATE TABLE IF NOT EXISTS starter_items (
    asset_id uuid PRIMARY KEY REFERENCES assets,
    name text NOT NULL,
    category text NOT NULL CHECK (category IN ('top','bottom','shoes')),
    color text NOT NULL,
    pattern text NOT NULL
);
CREATE TABLE IF NOT EXISTS starter_layers (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    model_asset_id uuid NOT NULL REFERENCES assets,
    garment_asset_id uuid NOT NULL REFERENCES starter_items,
    image_url text NOT NULL,
    UNIQUE(model_asset_id, garment_asset_id)
);
ALTER TABLE uploads ADD COLUMN IF NOT EXISTS starter_asset_id uuid REFERENCES starter_items;
CREATE UNIQUE INDEX IF NOT EXISTS owner_starter_item ON uploads(owner_id, starter_asset_id);
CREATE TABLE IF NOT EXISTS starter_releases (version text PRIMARY KEY);
ALTER TABLE starter_items ADD COLUMN IF NOT EXISTS community_key text UNIQUE;
ALTER TABLE starter_items ADD COLUMN IF NOT EXISTS product_id uuid REFERENCES assets;

ALTER TABLE accounts ADD COLUMN IF NOT EXISTS avatar_jpeg bytea;
ALTER TABLE accounts ADD COLUMN IF NOT EXISTS avatar_version uuid;
