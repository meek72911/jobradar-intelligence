-- 007_answers_settings.sql — answer library (§26) + automation control center (§60).
-- Approval-required stays ALWAYS ON: no column can disable it by design.
create table if not exists answer_library (
  user_id uuid not null references auth.users(id) on delete cascade,
  question_key text not null,
  answer text not null,
  approved boolean not null default false,
  updated_at timestamptz default now(),
  primary key (user_id, question_key)
);

create table if not exists user_settings (
  user_id uuid primary key references auth.users(id) on delete cascade,
  discovery_on boolean not null default true,
  auto_tailor_on boolean not null default true,
  email_monitoring_on boolean not null default false,
  notifications_on boolean not null default true,
  draft_suggestions_on boolean not null default true,
  updated_at timestamptz default now()
);
