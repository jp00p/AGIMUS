-- Apply with the previous bot stopped. An existing wallet keeps all balances.
SET @wallet_sql = IF(EXISTS(SELECT 1 FROM information_schema.tables
  WHERE table_schema = DATABASE() AND table_name = 'crystal_pattern_buffers'),
  'RENAME TABLE crystal_pattern_buffers TO pattern_buffer_credits',
  'SELECT COUNT(*) FROM pattern_buffer_credits');
PREPARE migrate_wallet FROM @wallet_sql;
EXECUTE migrate_wallet;
DEALLOCATE PREPARE migrate_wallet;

-- Holodeck. Character variants use stable source symbols from the local catalog.
CREATE TABLE IF NOT EXISTS holo_profiles (
  owner_id VARCHAR(64) PRIMARY KEY,
  welcome_level INT NULL,
  last_level INT NULL,
  preferences JSON NOT NULL,
  FOREIGN KEY (owner_id) REFERENCES users(discord_id)
);
CREATE TABLE IF NOT EXISTS holo_instances (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  owner_id VARCHAR(64) NOT NULL,
  symbol VARCHAR(128) NOT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  INDEX holo_owner (owner_id, symbol),
  FOREIGN KEY (owner_id) REFERENCES users(discord_id)
);
CREATE TABLE IF NOT EXISTS holo_archive (
  owner_id VARCHAR(64) NOT NULL,
  symbol VARCHAR(128) NOT NULL,
  discovered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (owner_id, symbol)
);
CREATE TABLE IF NOT EXISTS holo_events (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  owner_id VARCHAR(64) NOT NULL,
  event_type VARCHAR(32) NOT NULL,
  details JSON NOT NULL,
  receipt VARCHAR(96) NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY holo_receipt (owner_id, receipt),
  INDEX holo_history (owner_id, event_type, id),
  INDEX holo_year (created_at)
);
CREATE TABLE IF NOT EXISTS holo_trades (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  sender VARCHAR(64) NOT NULL,
  recipient VARCHAR(64) NOT NULL,
  terms JSON NOT NULL,
  status VARCHAR(16) NOT NULL DEFAULT 'active',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  INDEX holo_inbox (recipient, status),
  INDEX holo_outbox (sender, status)
);
CREATE TABLE IF NOT EXISTS holo_accomplishments (
  owner_id VARCHAR(64) NOT NULL,
  milestone VARCHAR(96) NOT NULL,
  reward JSON NOT NULL,
  earned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  announced_at TIMESTAMP NULL,
  PRIMARY KEY (owner_id, milestone)
);
