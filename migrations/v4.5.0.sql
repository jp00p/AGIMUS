-- Per-category notification opt-outs. Existing users keep their current settings.
SET @add_dm_types = IF(
  EXISTS (SELECT 1 FROM information_schema.columns
          WHERE table_schema = DATABASE() AND table_name = 'users'
            AND column_name = 'muted_dm_types'),
  'SELECT 1',
  'ALTER TABLE users ADD COLUMN muted_dm_types JSON NULL'
);
PREPARE add_dm_types FROM @add_dm_types;
EXECUTE add_dm_types;
DEALLOCATE PREPARE add_dm_types;

-- Seed Favorites once, including previously fulfilled character Wishlist entries.
-- An empty object records an intentional decision to keep no Favorites.
UPDATE holo_profiles AS p
JOIN (
  SELECT owner_id, JSON_OBJECTAGG(JSON_UNQUOTE(JSON_EXTRACT(details, '$.symbol')), 1) AS favorites
  FROM holo_events
  WHERE event_type = 'received'
    AND JSON_UNQUOTE(JSON_EXTRACT(details, '$.matched')) = 'true'
    AND JSON_TYPE(JSON_EXTRACT(details, '$.symbol')) = 'STRING'
  GROUP BY owner_id
) AS history ON history.owner_id = p.owner_id
SET p.preferences = JSON_SET(p.preferences, '$.favorites', CAST(history.favorites AS JSON))
WHERE JSON_CONTAINS_PATH(p.preferences, 'one', '$.favorites') = 0;
