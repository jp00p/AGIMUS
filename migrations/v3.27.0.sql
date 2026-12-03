-- If multiple games are listed, reconcile their wagers before choosing which game to keep active.
-- The unique key rejects conflicting data without modifying any game or wager.
SELECT id, chair_user_id, status, created_at
FROM tongo_games
WHERE status IN ('open', 'in_progress')
ORDER BY created_at, id;

-- A completed payout remains final even if a maintainer later edits the game status.
CREATE TABLE IF NOT EXISTS tongo_settlements (
  game_id INT PRIMARY KEY,
  settled_at DATETIME NULL DEFAULT NULL,
  FOREIGN KEY (game_id) REFERENCES tongo_games(id)
);

-- The exact settlement time is unknown for earlier rounds. Existing reward rows also
-- protect partially recorded legacy payouts from being distributed a second time.
INSERT INTO tongo_settlements (game_id)
SELECT g.id FROM tongo_games g
WHERE g.status = 'resolved'
   OR EXISTS (SELECT 1 FROM tongo_game_rewards r WHERE r.game_id = g.id)
ON DUPLICATE KEY UPDATE game_id = tongo_settlements.game_id;

-- Each one-use Discord reward menu can authorize one purchase.
CREATE TABLE IF NOT EXISTS tongo_dividend_redemptions (
  message_id BIGINT UNSIGNED PRIMARY KEY,
  user_discord_id VARCHAR(64) NOT NULL,
  reward_type ENUM('buffer', 'wishlist', 'replication') NOT NULL,
  cost INT UNSIGNED NOT NULL,
  badge_instance_id INT NULL,
  crystal_instance_id INT NULL,
  redeemed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (user_discord_id) REFERENCES users(discord_id),
  FOREIGN KEY (badge_instance_id) REFERENCES badge_instances(id),
  FOREIGN KEY (crystal_instance_id) REFERENCES crystal_instances(id)
);

-- AGIMUS Wrapped. A scan becomes visible only after all of its recaps are ready.
CREATE TABLE IF NOT EXISTS wrapped_scans (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  guild_id BIGINT UNSIGNED NOT NULL,
  recap_year SMALLINT UNSIGNED NOT NULL,
  cutoff BIGINT UNSIGNED NOT NULL,
  published_at TIMESTAMP NULL,
  channel_totals JSON NULL,
  INDEX idx_wrapped_year (guild_id, recap_year, id)
);

CREATE TABLE IF NOT EXISTS wrapped_scan_channels (
  scan_id BIGINT UNSIGNED NOT NULL,
  channel_id BIGINT UNSIGNED NOT NULL,
  parent_id BIGINT UNSIGNED NOT NULL,
  result JSON NULL,
  PRIMARY KEY (scan_id, channel_id),
  FOREIGN KEY (scan_id) REFERENCES wrapped_scans(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS wrapped_recaps (
  scan_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  facts JSON NOT NULL,
  translator JSON NULL,
  word_anchor INT NULL,
  PRIMARY KEY (scan_id, user_id),
  INDEX idx_wrapped_user (user_id),
  FOREIGN KEY (scan_id) REFERENCES wrapped_scans(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS wrapped_card_images (
  scan_id BIGINT UNSIGNED NOT NULL,
  user_id BIGINT UNSIGNED NOT NULL,
  card VARCHAR(20) NOT NULL,
  fingerprint CHAR(64) CHARACTER SET ascii NOT NULL,
  png MEDIUMBLOB NOT NULL,
  PRIMARY KEY (scan_id, user_id, card),
  FOREIGN KEY (scan_id, user_id) REFERENCES wrapped_recaps(scan_id, user_id) ON DELETE CASCADE
);

ALTER TABLE tongo_games
  ADD COLUMN active_game_slot TINYINT GENERATED ALWAYS AS (
    CASE WHEN status IN ('open', 'in_progress') THEN 1 ELSE NULL END
  ) VIRTUAL,
  ADD UNIQUE KEY uq_tongo_single_active (active_game_slot);
