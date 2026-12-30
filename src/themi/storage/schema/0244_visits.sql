-- AP4: a visit is a session on a shared screen, for a few minutes. `visit_where` names the
-- screen in words ("Wall") and is NULL for an ordinary session; `visit_key` is the screen, for
-- ending its visits; `visit_back` is where the screen goes afterwards. Only a touch moves
-- `expires_at`, by `visit_idle` seconds (0: nothing does), and never past `visit_until`.
-- `visit_only`: the one part of the site it opens, or '' for the website.
ALTER TABLE web_sessions ADD COLUMN visit_where TEXT;
ALTER TABLE web_sessions ADD COLUMN visit_key TEXT;
ALTER TABLE web_sessions ADD COLUMN visit_back TEXT;
ALTER TABLE web_sessions ADD COLUMN visit_idle INTEGER;
ALTER TABLE web_sessions ADD COLUMN visit_until TEXT;
ALTER TABLE web_sessions ADD COLUMN visit_only TEXT NOT NULL DEFAULT '';
