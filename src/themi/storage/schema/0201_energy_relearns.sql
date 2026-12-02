-- EM2b: the one-off re-learn of the energy baselines through the kinds table. Its row says
-- it ran (so it runs once) and where the cells from before were kept.
CREATE TABLE energy_relearns (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    backup_table TEXT NOT NULL,
    outcomes INTEGER NOT NULL
);
