-- =============================================================================
-- DermaScan AI — Supabase PostgreSQL Schema & Storage Policies
-- Run this SQL in your Supabase SQL Editor when deploying to cloud mode.
-- Local offline mode automatically uses SQLite via SQLAlchemy (`database/dermascan.db`).
-- =============================================================================

create table if not exists public.users (
    id bigserial primary key,
    auth_uid uuid unique,
    username varchar(64) unique not null,
    email varchar(120) unique not null,
    password_hash varchar(255) not null,
    full_name varchar(120),
    created_at timestamptz not null default now()
);

create table if not exists public.analysis_records (
    id bigserial primary key,
    user_id bigint not null references public.users(id) on delete cascade,
    image_path text not null,
    gradcam_path text,
    storage_bucket text default 'dermascan-images',
    original_filename varchar(255),
    predicted_category varchar(64) not null,
    confidence_score double precision not null,
    analysis_date timestamptz not null default now(),
    model_version varchar(128) not null,
    image_quality_status varchar(32) not null default 'good',
    quality_details_json text,
    unsuitable_flag integer not null default 0
);

create index if not exists idx_analysis_records_user_date
    on public.analysis_records (user_id, analysis_date desc);

create table if not exists public.prediction_details (
    id bigserial primary key,
    analysis_id bigint not null references public.analysis_records(id) on delete cascade,
    category varchar(64) not null,
    probability double precision not null
);

create index if not exists idx_prediction_details_analysis_id
    on public.prediction_details (analysis_id);

-- Row Level Security (enable when connecting directly via Supabase Auth JWTs)
alter table public.analysis_records enable row level security;
alter table public.prediction_details enable row level security;
