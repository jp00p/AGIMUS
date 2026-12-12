-- The application stores badge_crystals.id in active_crystal_id. Some legacy
-- databases constrain that column to crystal_instances.id instead.
DROP PROCEDURE IF EXISTS migrate_auto_attach_pointer;
DELIMITER //
CREATE PROCEDURE migrate_auto_attach_pointer()
BEGIN
  DECLARE old_fk VARCHAR(64);
  SELECT MAX(CONSTRAINT_NAME) INTO old_fk FROM information_schema.KEY_COLUMN_USAGE
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'badge_instances'
      AND COLUMN_NAME = 'active_crystal_id' AND REFERENCED_TABLE_NAME = 'crystal_instances';
  IF EXISTS (
    SELECT 1 FROM badge_instances b
    WHERE b.active_crystal_id IS NOT NULL AND NOT EXISTS (
      SELECT 1 FROM badge_crystals a WHERE a.badge_instance_id = b.id
        AND (a.id = b.active_crystal_id OR a.crystal_instance_id = b.active_crystal_id)
    )
  ) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Unresolved active_crystal_id: inspect attachments on the owning badge before migrating';
  END IF;
  IF old_fk IS NOT NULL THEN
    SET @ddl = CONCAT('ALTER TABLE badge_instances DROP FOREIGN KEY `', old_fk, '`');
    PREPARE stmt FROM @ddl;
    EXECUTE stmt;
    DEALLOCATE PREPARE stmt;
  END IF;
  UPDATE badge_instances b
    JOIN badge_crystals legacy ON legacy.badge_instance_id = b.id AND legacy.crystal_instance_id = b.active_crystal_id
    LEFT JOIN badge_crystals current_link ON current_link.id = b.active_crystal_id AND current_link.badge_instance_id = b.id
    SET b.active_crystal_id = legacy.id WHERE current_link.id IS NULL;
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.KEY_COLUMN_USAGE WHERE TABLE_SCHEMA = DATABASE()
      AND TABLE_NAME = 'badge_instances' AND COLUMN_NAME = 'active_crystal_id'
      AND REFERENCED_TABLE_NAME = 'badge_crystals'
  ) THEN
    ALTER TABLE badge_instances
  ADD CONSTRAINT fk_badge_active_attachment FOREIGN KEY (active_crystal_id)
  REFERENCES badge_crystals(id) ON DELETE SET NULL;
  END IF;
END//
DELIMITER ;
CALL migrate_auto_attach_pointer();
DROP PROCEDURE migrate_auto_attach_pointer;

CREATE TABLE IF NOT EXISTS crystal_auto_attach_rules (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_discord_id VARCHAR(64) NOT NULL,
  crystal_type_id INT NOT NULL,
  prestige_level INT NOT NULL,
  category ENUM('affiliation','franchise','time_period','type') NOT NULL,
  selection VARCHAR(128) NOT NULL,
  harmonize BOOLEAN NOT NULL,
  waiting BOOLEAN NOT NULL DEFAULT FALSE,
  enabled_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  UNIQUE KEY uq_auto_attach_destination (user_discord_id, crystal_type_id),
  FOREIGN KEY (user_discord_id) REFERENCES users(discord_id),
  FOREIGN KEY (crystal_type_id) REFERENCES crystal_types(id)
);

-- Inventory transactions append events without touching rule or worker locks.
CREATE TABLE IF NOT EXISTS crystal_auto_attach_events (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_discord_id VARCHAR(64) NOT NULL,
  kind ENUM('crystal','badge','refresh') NOT NULL,
  instance_id INT NOT NULL,
  occurred_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  KEY idx_auto_attach_owner (user_discord_id, id)
);

CREATE TABLE IF NOT EXISTS crystal_auto_attach_notices (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  rule_id BIGINT UNSIGNED NOT NULL,
  available_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_auto_attach_delivery (available_at, id),
  FOREIGN KEY (rule_id) REFERENCES crystal_auto_attach_rules(id) ON DELETE CASCADE
);

DROP TRIGGER IF EXISTS auto_attach_ci_insert;
DELIMITER //
CREATE TRIGGER auto_attach_ci_insert AFTER INSERT ON crystal_instances FOR EACH ROW
BEGIN
  IF NEW.owner_discord_id IS NOT NULL AND NEW.status = 'available' AND NEW.attached_to_instance_id IS NULL THEN
    INSERT INTO crystal_auto_attach_events (user_discord_id, kind, instance_id) VALUES (NEW.owner_discord_id, 'crystal', NEW.id);
  END IF;
END//
DELIMITER ;

DROP TRIGGER IF EXISTS auto_attach_ci_update;
DELIMITER //
CREATE TRIGGER auto_attach_ci_update AFTER UPDATE ON crystal_instances FOR EACH ROW
BEGIN
  IF NEW.owner_discord_id IS NOT NULL AND NEW.status = 'available' AND NEW.attached_to_instance_id IS NULL
     AND (NOT (NEW.owner_discord_id <=> OLD.owner_discord_id) OR OLD.status <> 'available' OR OLD.attached_to_instance_id IS NOT NULL) THEN
    INSERT INTO crystal_auto_attach_events (user_discord_id, kind, instance_id) VALUES (NEW.owner_discord_id, 'crystal', NEW.id);
  ELSEIF NEW.status = 'attuned' AND OLD.status <> 'attuned' AND NEW.owner_discord_id IS NOT NULL THEN
    INSERT INTO crystal_auto_attach_events (user_discord_id, kind, instance_id) VALUES (NEW.owner_discord_id, 'refresh', NEW.id);
  END IF;
END//
DELIMITER ;

DROP TRIGGER IF EXISTS auto_attach_bi_insert;
DELIMITER //
CREATE TRIGGER auto_attach_bi_insert AFTER INSERT ON badge_instances FOR EACH ROW
BEGIN
  IF NEW.owner_discord_id IS NOT NULL AND NEW.status = 'active' THEN
    INSERT INTO crystal_auto_attach_events (user_discord_id, kind, instance_id) VALUES (NEW.owner_discord_id, 'badge', NEW.id);
  END IF;
END//
DELIMITER ;

DROP TRIGGER IF EXISTS auto_attach_bi_update;
DELIMITER //
CREATE TRIGGER auto_attach_bi_update AFTER UPDATE ON badge_instances FOR EACH ROW
BEGIN
  IF NOT (NEW.owner_discord_id <=> OLD.owner_discord_id) OR NEW.status <> OLD.status
      OR NEW.prestige_level <> OLD.prestige_level OR NEW.badge_info_id <> OLD.badge_info_id THEN
    IF OLD.owner_discord_id IS NOT NULL AND OLD.status = 'active' THEN
      INSERT INTO crystal_auto_attach_events (user_discord_id, kind, instance_id) VALUES (OLD.owner_discord_id, 'refresh', OLD.id);
    END IF;
    IF NEW.owner_discord_id IS NOT NULL AND NEW.status = 'active' THEN
      INSERT INTO crystal_auto_attach_events (user_discord_id, kind, instance_id) VALUES (NEW.owner_discord_id, 'badge', NEW.id);
    END IF;
  END IF;
END//
DELIMITER ;

-- The three announcement columns are added together by one atomic ALTER.
SET @announcement_ddl = IF(
  EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema = DATABASE()
    AND table_name = 'badge_instance_trades' AND column_name = 'announcement_step'),
  'SELECT 1',
  'ALTER TABLE badge_instance_trades
  ADD COLUMN announcement_step TINYINT UNSIGNED NOT NULL DEFAULT 0,
  ADD COLUMN announcement_channel_id BIGINT UNSIGNED NULL,
  ADD COLUMN announcement_home_id BIGINT UNSIGNED NULL');
PREPARE announcement_stmt FROM @announcement_ddl;
EXECUTE announcement_stmt;
DEALLOCATE PREPARE announcement_stmt;
