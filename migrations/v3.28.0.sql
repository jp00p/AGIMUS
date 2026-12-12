INSERT INTO crystal_types (name, rarity_rank, icon, effect, description)
SELECT 'Cronchy Crystal', 6, 'cronchy_crystal.png', 'cronchy_crystal', 'Very blessed, it''s like catnip!'
WHERE NOT EXISTS (SELECT 1 FROM crystal_types WHERE name = 'Cronchy Crystal');

CREATE TABLE IF NOT EXISTS crystal_grant_receipts (
  grant_key VARCHAR(64) NOT NULL,
  user_discord_id VARCHAR(64) NOT NULL,
  granted_at DATETIME DEFAULT NULL,
  PRIMARY KEY (grant_key, user_discord_id),
  FOREIGN KEY (user_discord_id) REFERENCES users(discord_id)
) ENGINE=InnoDB;

DROP PROCEDURE IF EXISTS grant_v3280_cronchy_crystals;
DELIMITER //
CREATE PROCEDURE grant_v3280_cronchy_crystals(IN recipient VARCHAR(64), IN grant_quantity INT)
BEGIN
  DECLARE receipt_key VARCHAR(64) DEFAULT 'v3.28.0-cronchy-introduction';
  DECLARE crystal_type INT;
  DECLARE completed_at DATETIME;
  DECLARE minted INT DEFAULT 0;
  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  START TRANSACTION;
  INSERT INTO crystal_grant_receipts (grant_key, user_discord_id)
  VALUES (receipt_key, recipient)
  ON DUPLICATE KEY UPDATE grant_key = receipt_key;

  SELECT granted_at INTO completed_at FROM crystal_grant_receipts
  WHERE grant_key = receipt_key AND user_discord_id = recipient FOR UPDATE;

  IF completed_at IS NULL THEN
    SELECT id INTO crystal_type FROM crystal_types WHERE name = 'Cronchy Crystal';
    WHILE minted < grant_quantity DO
      INSERT INTO crystal_instances (crystal_type_id, owner_discord_id, status)
      VALUES (crystal_type, recipient, 'available');
      INSERT INTO crystal_instance_history (crystal_instance_id, event_type, to_user_id)
      VALUES (LAST_INSERT_ID(), 'admin', recipient);
      SET minted = minted + 1;
    END WHILE;
    UPDATE crystal_grant_receipts SET granted_at = CURRENT_TIMESTAMP
    WHERE grant_key = receipt_key AND user_discord_id = recipient;
  END IF;
  COMMIT;
END//
DELIMITER ;
CALL grant_v3280_cronchy_crystals('681142740679000082', 10);
CALL grant_v3280_cronchy_crystals('735658100958298154', 1);
DROP PROCEDURE grant_v3280_cronchy_crystals;

-- The column and both indexes are installed together by a single InnoDB ALTER.
SET @crystal_trade_ddl = IF(
  EXISTS (SELECT 1 FROM information_schema.columns
    WHERE table_schema = DATABASE() AND table_name = 'crystal_instance_trades'
      AND column_name = 'unavailable_crystal_id'),
  'SELECT 1',
  'ALTER TABLE crystal_instance_trades
    ADD COLUMN unavailable_crystal_id INT DEFAULT NULL,
    ADD INDEX idx_crystal_trade_outgoing (requestor_id, status),
    ADD INDEX idx_crystal_trade_incoming (requestee_id, status)'
);
PREPARE crystal_trade_migration FROM @crystal_trade_ddl;
EXECUTE crystal_trade_migration;
DEALLOCATE PREPARE crystal_trade_migration;
