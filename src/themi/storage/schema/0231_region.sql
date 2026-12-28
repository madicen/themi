-- HH12: a household has a country. Before this every one was set up as if in the US, with its
-- money, units, clock, crisis line and emergency number, so the ones here now keep those.
-- What someone changed already stays.
INSERT OR IGNORE INTO household_settings (module, key, value, updated_at)
    SELECT v.module, v.key, v.value, f.updated_at
    FROM family f, (
        SELECT 'region' AS module, 'country' AS key, '"US"' AS value
        UNION ALL SELECT 'region', 'currency', '"USD"'
        UNION ALL SELECT 'region', 'units', '"us"'
        UNION ALL SELECT 'region', 'clock', '"12"'
        UNION ALL SELECT 'safety', 'crisis_line', '"988"'
        UNION ALL SELECT 'safety', 'emergency_number', '"911"'
    ) v;
