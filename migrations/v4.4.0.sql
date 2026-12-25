-- Run before starting the updated bot. A nullable staging column allows a
-- partially completed migration to resume without resetting any user choices.
SET @add_setting = IF(
  EXISTS (SELECT 1 FROM information_schema.columns
          WHERE table_schema = DATABASE() AND table_name = 'users'
            AND column_name = 'holo_achievement_dms'),
  'SELECT 1',
  'ALTER TABLE users ADD COLUMN holo_achievement_dms TINYINT(1) NULL DEFAULT NULL'
);
PREPARE add_setting FROM @add_setting;
EXECUTE add_setting;
DEALLOCATE PREPARE add_setting;

-- The previous preview also serialized its default on unrelated profile saves.
-- Only an explicit toggle event establishes a prior choice.
UPDATE users AS u
LEFT JOIN (
  SELECT owner_id, MAX(id) AS last_choice FROM holo_events
  WHERE event_type = 'achievement_dms' GROUP BY owner_id
) AS choices ON choices.owner_id = u.discord_id
LEFT JOIN holo_events AS e ON e.id = choices.last_choice
SET u.holo_achievement_dms = CASE JSON_UNQUOTE(JSON_EXTRACT(e.details, '$.value'))
  WHEN 'true' THEN 1
  WHEN 'false' THEN 0
  ELSE COALESCE(u.ping_on_badge, 1)
END
WHERE u.holo_achievement_dms IS NULL;

ALTER TABLE users MODIFY COLUMN holo_achievement_dms TINYINT(1) NOT NULL DEFAULT 1;

CREATE TABLE IF NOT EXISTS holo_away_missions (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  owner_id VARCHAR(64) NOT NULL,
  started_at BIGINT UNSIGNED NOT NULL,
  due_at BIGINT UNSIGNED NOT NULL,
  deployment JSON NOT NULL,
  result JSON NULL,
  active_owner VARCHAR(64) GENERATED ALWAYS AS (IF(result IS NULL, owner_id, NULL)) STORED,
  notify_after BIGINT UNSIGNED NULL,
  UNIQUE KEY away_active (active_owner),
  INDEX away_history (owner_id, id),
  INDEX away_due (due_at, active_owner),
  INDEX away_notifications (notify_after),
  FOREIGN KEY (owner_id) REFERENCES users(discord_id)
);

-- Preserve any history categories registered by earlier releases.
SELECT COLUMN_TYPE INTO @events FROM information_schema.columns
WHERE table_schema=DATABASE() AND table_name='badge_instance_history' AND column_name='event_type';
SET @extend = IF(LOCATE('''away_mission''', @events) > 0, 'SELECT 1',
  CONCAT('ALTER TABLE badge_instance_history MODIFY COLUMN event_type ',
         LEFT(@events, CHAR_LENGTH(@events)-1), ',''away_mission'') NOT NULL DEFAULT ''unknown'''));
PREPARE extend_history FROM @extend;
EXECUTE extend_history;
DEALLOCATE PREPARE extend_history;

-- Preserve any history categories registered by earlier releases.
SELECT COLUMN_TYPE INTO @events FROM information_schema.columns
WHERE table_schema=DATABASE() AND table_name='crystal_instance_history' AND column_name='event_type';
SET @extend = IF(LOCATE('''away_mission''', @events) > 0, 'SELECT 1',
  CONCAT('ALTER TABLE crystal_instance_history MODIFY COLUMN event_type ',
         LEFT(@events, CHAR_LENGTH(@events)-1), ',''away_mission'') NOT NULL'));
PREPARE extend_history FROM @extend;
EXECUTE extend_history;
DEALLOCATE PREPARE extend_history;
