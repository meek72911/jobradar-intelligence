-- seed.sql — dev only. Replace user id with Meek's auth.users id after first signup.
-- insert into profiles (user_id, target_roles, locations, seniority) values ('00000000-0000-0000-0000-000000000000', '{AI Engineer,Automation Engineer}', '{Remote,Bengaluru}', 'mid');
-- insert into resumes (user_id, variant_key, source_text, version) values ('00000000-0000-0000-0000-000000000000', 'ai_automation', 'PASTE SOURCE RESUME FACTS HERE', 1);
insert into companies (name, careers_url, ats_type, ats_board_token, team_size, source) values
  ('Example Startup A', 'https://boards.greenhouse.io/examplestartupa', 'greenhouse', 'examplestartupa', 45, 'yc'),
  ('Example Startup B', 'https://api.lever.co/v0/postings/examplestartupb', 'lever', 'examplestartupb', 80, 'wellfound');
