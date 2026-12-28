-- TP10: backups can go to a folder too, each place with its own record of what worked.
ALTER TABLE backup_runs ADD COLUMN place TEXT NOT NULL DEFAULT 's3';
