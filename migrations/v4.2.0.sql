SET NAMES utf8mb4;
START TRANSACTION;

-- AGIMUS symbol {"source_id": "c7b8745f-91ef-4137-afb4-1abc8ae20c64", "title": "M'talas Prime Sign A", "filename": "Matalas-Prime-Sign-A.png", "url": "https://www.startrekdesignproject.com/symbols/matalas-prime-sign-a"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'M''talas Prime Sign A'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/matalas-prime-sign-a', '://www.', '://'))
)
SET badge.badge_name = 'M''talas Prime Sign A', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/matalas-prime-sign-a'
WHERE badge.badge_filename = 'Matalas-Prime-Sign-A.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Matalas Prime Sign A' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/matalas-prime-sign-a', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "367c7efa-a412-48e9-a882-d5c4c5567c36", "title": "Slug-o Cola 2370s", "filename": "Slug-o-Cola-2370s.png", "url": "https://www.startrekdesignproject.com/symbols/slug-o-cola-2370s"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Slug-o Cola 2370s'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/slug-o-cola-2370s', '://www.', '://'))
)
SET badge.badge_name = 'Slug-o Cola 2370s', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/slug-o-cola-2370s'
WHERE badge.badge_filename = 'Slug-o-Cola-2370s.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Slug-o-Cola-2370s' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/slug-o-cola-2370s', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "651bc24c-5a88-4e65-a3f0-691e392efaaa", "title": "Slug-o Cola 2380s", "filename": "Slug-o-Cola-2300s.png", "url": "https://www.startrekdesignproject.com/symbols/slug-o-cola-2380s"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Slug-o Cola 2380s'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/slug-o-cola-2380s', '://www.', '://'))
)
SET badge.badge_name = 'Slug-o Cola 2380s', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/slug-o-cola-2380s'
WHERE badge.badge_filename = 'Slug-o-Cola-2300s.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Slug-o Cola 2300s' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/slug-o-cola-2300s', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "755a1cfb-a558-4225-be74-9a0d87b3fe62", "title": "AGIMUS Banner C", "filename": "AGIMUS-Banner-C.png", "url": "https://www.startrekdesignproject.com/symbols/agimus-bannner-c"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'AGIMUS Banner C'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/agimus-bannner-c', '://www.', '://'))
)
SET badge.badge_name = 'AGIMUS Banner C', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/agimus-bannner-c'
WHERE badge.badge_filename = 'AGIMUS-Banner-C.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('AGIMUS Banner C' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/agimus-banner-c', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "b72041c4-6b53-4398-bffe-460a308a87c8", "title": "Ferengi Sign A (M'talas Prime)", "filename": "Ferengi-Sign-(M'talas-Prime).png", "url": "https://www.startrekdesignproject.com/symbols/ferengi-sign-a-(m%27talas-prime)"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Ferengi Sign A (M''talas Prime)'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/ferengi-sign-a-(m%27talas-prime)', '://www.', '://'))
)
SET badge.badge_name = 'Ferengi Sign A (M''talas Prime)', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/ferengi-sign-a-(m%27talas-prime)'
WHERE badge.badge_filename = 'Ferengi-Sign-(M''talas-Prime).png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Ferengi Sign (M''talas Prime)' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/ferengi-sign-(m''talas-prime)', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "e6b29bd3-7d97-4026-8b4e-9db20e10accf", "title": "Protostar Class", "filename": "Protostar-Helm-Control.png", "url": "https://www.startrekdesignproject.com/symbols/protostar-class"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Protostar Class'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/protostar-class', '://www.', '://'))
)
SET badge.badge_name = 'Protostar Class', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/protostar-class'
WHERE badge.badge_filename = 'Protostar-Helm-Control.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Protostar Helm Control' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/protostar-helm-control/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "1ea9b200-4102-4e6e-9bf4-43db8e31e3f5", "title": "Retail Sign A (Qualor II)", "filename": "Shop-Sign-A-_Qualor-II.png", "url": "https://www.startrekdesignproject.com/symbols/retail-sign-a-(qualor-ii)"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Retail Sign A (Qualor II)'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/retail-sign-a-(qualor-ii)', '://www.', '://'))
)
SET badge.badge_name = 'Retail Sign A (Qualor II)', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/retail-sign-a-(qualor-ii)'
WHERE badge.badge_filename = 'Shop-Sign-A-_Qualor-II.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Retail Sign A (Qualor II)' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/shop-sign-a-qualor-ii/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "28fe5e95-90cb-4dae-8067-d67535869608", "title": "USS Enterprise Seal 2250s B", "filename": "Enterprise-Seal-2250s.png", "url": "https://www.startrekdesignproject.com/symbols/uss-enterprise-seal-2250s-b"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'USS Enterprise Seal 2250s B'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/uss-enterprise-seal-2250s-b', '://www.', '://'))
)
SET badge.badge_name = 'USS Enterprise Seal 2250s B', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/uss-enterprise-seal-2250s-b'
WHERE badge.badge_filename = 'Enterprise-Seal-2250s.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('USS Enterprise Seal 2250s' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/uss-enterprise-seal-2250s/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "1affa1f0-8c2c-4318-850b-d6e48c993a26", "title": "Crass: Anti-War", "filename": "Crass-_Anti-War.png", "url": "https://www.startrekdesignproject.com/symbols/crass%3A-anti-war"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Crass: Anti-War'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/crass%3A-anti-war', '://www.', '://'))
)
SET badge.badge_name = 'Crass: Anti-War', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/crass%3A-anti-war'
WHERE badge.badge_filename = 'Crass-_Anti-War.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Crass: Anti-War' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/crass-anti-war/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "4db20002-aecf-4d50-a731-f0c8900eb170", "title": "Starfleet Informal 2280s", "filename": "Starfleet_2280s_(Informal).png", "url": "https://www.startrekdesignproject.com/symbols/starfleet-informal-2280s"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Starfleet Informal 2280s'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/starfleet-informal-2280s', '://www.', '://'))
)
SET badge.badge_name = 'Starfleet Informal 2280s', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/starfleet-informal-2280s'
WHERE badge.badge_filename = 'Starfleet_2280s_(Informal).png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Starfleet 2280s (Informal)' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/starfleet-informal-2280s', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "92047bc4-8b03-434f-8dfc-23d1eb1aaab7", "title": "Risian 3100s", "filename": "Risa_3100s.png", "url": "https://startrekdesignproject.com/symbols/risian-3100s/"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Risian 3100s'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/risian-3100s/', '://www.', '://'))
)
SET badge.badge_name = 'Risian 3100s', badge.badge_url = 'https://startrekdesignproject.com/symbols/risian-3100s/'
WHERE badge.badge_filename = 'Risa_3100s.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Risa 3100s' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/risian-3100s/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "ccb04b3d-f54c-4b7f-a959-a034f5bbff08", "title": "Collectors Guild 2380s", "filename": "Collector's_Guild_2380s.png", "url": "https://www.startrekdesignproject.com/symbols/collectors-guild-2380s"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Collectors Guild 2380s'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/collectors-guild-2380s', '://www.', '://'))
)
SET badge.badge_name = 'Collectors Guild 2380s', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/collectors-guild-2380s'
WHERE badge.badge_filename = 'Collector''s_Guild_2380s.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Collector''s Guild 2380s' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/collectors-guild-2380s', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "68f9f07b-2d4d-4218-88bb-b7c56628abab", "title": "Terran Empire 2380s A", "filename": "Terran_Empire_2380s.png", "url": "https://www.startrekdesignproject.com/symbols/terran-empire-2380s-a"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Terran Empire 2380s A'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/terran-empire-2380s-a', '://www.', '://'))
)
SET badge.badge_name = 'Terran Empire 2380s A', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/terran-empire-2380s-a'
WHERE badge.badge_filename = 'Terran_Empire_2380s.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Terran Empire 2380s' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/terran-empire-2380s/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "6bcdae33-4349-4f11-b29c-6df820a98b11", "title": "Q French Revolution", "filename": "Q_(French_Revolution).png", "url": "https://startrekdesignproject.com/symbols/q-french-revolution/"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Q French Revolution'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/q-french-revolution/', '://www.', '://'))
)
SET badge.badge_name = 'Q French Revolution', badge.badge_url = 'https://startrekdesignproject.com/symbols/q-french-revolution/'
WHERE badge.badge_filename = 'Q_(French_Revolution).png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Q (French Revolution)' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/q-french-revolution/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "609f553c-d542-4033-83b3-8943164a750f", "title": "Saurian Brandy 2370s", "filename": "Saurian_Brandy.png", "url": "https://www.startrekdesignproject.com/symbols/saurian-brandy-2370s"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Saurian Brandy 2370s'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/saurian-brandy-2370s', '://www.', '://'))
)
SET badge.badge_name = 'Saurian Brandy 2370s', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/saurian-brandy-2370s'
WHERE badge.badge_filename = 'Saurian_Brandy.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Saurian Brandy' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/saurian-brandy/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "9221b1fb-ce92-445c-9a28-b088fe52100a", "title": "Starfleet Informal 3100s", "filename": "Starfleet_3100s_(Informal).png", "url": "https://www.startrekdesignproject.com/symbols/starfleet-informal-3100s"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Starfleet Informal 3100s'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/starfleet-informal-3100s', '://www.', '://'))
)
SET badge.badge_name = 'Starfleet Informal 3100s', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/starfleet-informal-3100s'
WHERE badge.badge_filename = 'Starfleet_3100s_(Informal).png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Starfleet 3100s (Informal)' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/starfleet-informal-3100s', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "71e43221-8120-405c-9a1d-4766b223f636", "title": "Vulcan Khitomer Flag A", "filename": "Vulcan_Khitomer_Flag.png", "url": "https://www.startrekdesignproject.com/symbols/vulcan-khitomer-flag-a"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Vulcan Khitomer Flag A'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/vulcan-khitomer-flag-a', '://www.', '://'))
)
SET badge.badge_name = 'Vulcan Khitomer Flag A', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/vulcan-khitomer-flag-a'
WHERE badge.badge_filename = 'Vulcan_Khitomer_Flag.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Vulcan Khitomer Flag' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/vulcan-khitomer-flag/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "c61be268-b6bb-44ec-8b57-9ddfd352b967", "title": "Orion Syndicate 2260s", "filename": "Orion_Syndicate.png", "url": "https://startrekdesignproject.com/symbols/orion-syndicate-2260s/"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Orion Syndicate 2260s'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/orion-syndicate-2260s/', '://www.', '://'))
)
SET badge.badge_name = 'Orion Syndicate 2260s', badge.badge_url = 'https://startrekdesignproject.com/symbols/orion-syndicate-2260s/'
WHERE badge.badge_filename = 'Orion_Syndicate.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Orion Syndicate' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/orion-syndicate-2260s/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "22a757da-e108-4414-917d-33c6169ccd58", "title": "Sisko's Creole Kitchen 2370s", "filename": "Sisko's_Creole_Kitchen.png", "url": "https://www.startrekdesignproject.com/symbols/sisko's-creole-kitchen-2370s"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Sisko''s Creole Kitchen 2370s'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/sisko''s-creole-kitchen-2370s', '://www.', '://'))
)
SET badge.badge_name = 'Sisko''s Creole Kitchen 2370s', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/sisko''s-creole-kitchen-2370s'
WHERE badge.badge_filename = 'Sisko''s_Creole_Kitchen.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Sisko''s Creole Kitchen' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/sisko''s-creole-kitchen-2370s', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "446fd0a2-2eaf-4ddb-bd10-1d188b0252cb", "title": "Daystrom Institute Formal", "filename": "Daystrom_Institute.png", "url": "https://www.startrekdesignproject.com/symbols/daystrom-institute-formal"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Daystrom Institute Formal'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/daystrom-institute-formal', '://www.', '://'))
)
SET badge.badge_name = 'Daystrom Institute Formal', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/daystrom-institute-formal'
WHERE badge.badge_filename = 'Daystrom_Institute.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Daystrom Institute' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/daystrom-institute/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "3f92246f-2b8d-41c2-8e01-4bdf025fb3bd", "title": "Cryotherm Systems 2360s", "filename": "Cryotherm_Systems.png", "url": "https://www.startrekdesignproject.com/symbols/cryotherm-systems-2360s"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Cryotherm Systems 2360s'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/cryotherm-systems-2360s', '://www.', '://'))
)
SET badge.badge_name = 'Cryotherm Systems 2360s', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/cryotherm-systems-2360s'
WHERE badge.badge_filename = 'Cryotherm_Systems.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Cryotherm Systems' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/cryotherm-systems/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "b179ed80-2dc2-481b-808e-1dc41a58808b", "title": "Turbolift 2270s", "filename": "Turbolift.png", "url": "https://www.startrekdesignproject.com/symbols/turbolift-2270s"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Turbolift 2270s'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/turbolift-2270s', '://www.', '://'))
)
SET badge.badge_name = 'Turbolift 2270s', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/turbolift-2270s'
WHERE badge.badge_filename = 'Turbolift.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Turbolift' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/turbolift', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "a1d27ea4-5945-42a9-8628-1f538389888d", "title": "Terran Banner 2250s", "filename": "Terran_Banner.png", "url": "https://www.startrekdesignproject.com/symbols/terran-banner-2250s"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Terran Banner 2250s'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/terran-banner-2250s', '://www.', '://'))
)
SET badge.badge_name = 'Terran Banner 2250s', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/terran-banner-2250s'
WHERE badge.badge_filename = 'Terran_Banner.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Terran Banner' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/terran-banner/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "dc13651e-d83d-49cb-8f09-ebcfbab49aaa", "title": "Triskelion Cargo Label A", "filename": "Triskelion_Cargo_Label.png", "url": "https://www.startrekdesignproject.com/symbols/triskelion-cargo-label-a"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Triskelion Cargo Label A'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/triskelion-cargo-label-a', '://www.', '://'))
)
SET badge.badge_name = 'Triskelion Cargo Label A', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/triskelion-cargo-label-a'
WHERE badge.badge_filename = 'Triskelion_Cargo_Label.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Triskelion Cargo Label' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/triskelion-cargo-label/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "6a260b76-bde6-4670-bb7f-8f07e945039b", "title": "Valakian A", "filename": "Valakian.png", "url": "https://www.startrekdesignproject.com/symbols/valakian%20a"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Valakian A'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/valakian%20a', '://www.', '://'))
)
SET badge.badge_name = 'Valakian A', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/valakian%20a'
WHERE badge.badge_filename = 'Valakian.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Valakian' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/valakian/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "dabd1ef7-978a-4865-a424-6199856e4b19", "title": "NCC-1031 Discovery Informal", "filename": "NCC-1031_Discovery_(Informal).png", "url": "https://www.startrekdesignproject.com/symbols/ncc-1031-discovery-informal"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'NCC-1031 Discovery Informal'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/ncc-1031-discovery-informal', '://www.', '://'))
)
SET badge.badge_name = 'NCC-1031 Discovery Informal', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/ncc-1031-discovery-informal'
WHERE badge.badge_filename = 'NCC-1031_Discovery_(Informal).png'
  AND CAST(badge.badge_name AS BINARY) = CAST('NCC-1031 Discovery (Informal)' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/ncc-1031-discovery-informal', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "348edc9c-17ab-41c0-94f0-b778051631d6", "title": "Angel 1 2360s", "filename": "Angel_1.png", "url": "https://www.startrekdesignproject.com/symbols/angel-1-2360s"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Angel 1 2360s'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/angel-1-2360s', '://www.', '://'))
)
SET badge.badge_name = 'Angel 1 2360s', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/angel-1-2360s'
WHERE badge.badge_filename = 'Angel_1.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Angel 1' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/angel-1/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "7c6cc88b-80a5-4ccc-b5be-0bd9a41816fa", "title": "Reman 2370s", "filename": "Reman.png", "url": "https://www.startrekdesignproject.com/symbols/reman-2370s"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Reman 2370s'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/reman-2370s', '://www.', '://'))
)
SET badge.badge_name = 'Reman 2370s', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/reman-2370s'
WHERE badge.badge_filename = 'Reman.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Reman' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/reman/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "c4b8e07b-f1e6-4d0c-a131-3ae8cdc24a6b", "title": "Tellarite 2250s", "filename": "Tellarite.png", "url": "https://www.startrekdesignproject.com/symbols/tellarite-2250s"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Tellarite 2250s'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/tellarite-2250s', '://www.', '://'))
)
SET badge.badge_name = 'Tellarite 2250s', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/tellarite-2250s'
WHERE badge.badge_filename = 'Tellarite.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Tellarite' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/tellarite/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "dfd245e6-d4d2-450c-a983-3ee25b1930ed", "title": "Starfleet Medical Technician/Scrubs", "filename": "Starfleet_Medical_Technician-Scrubs.png", "url": "https://www.startrekdesignproject.com/symbols/starfleet-medical-technicianscrubs"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Starfleet Medical Technician/Scrubs'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/starfleet-medical-technicianscrubs', '://www.', '://'))
)
SET badge.badge_name = 'Starfleet Medical Technician/Scrubs', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/starfleet-medical-technicianscrubs'
WHERE badge.badge_filename = 'Starfleet_Medical_Technician-Scrubs.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Starfleet Medical Technician/Scrubs' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/starfleet-general-ship-medical/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "483213c2-5897-41f2-a0a5-ab2ca93b8548", "title": "Andorian 2150s", "filename": "Andorian.png", "url": "https://www.startrekdesignproject.com/symbols/andorian-2150s"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Andorian 2150s'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/andorian-2150s', '://www.', '://'))
)
SET badge.badge_name = 'Andorian 2150s', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/andorian-2150s'
WHERE badge.badge_filename = 'Andorian.png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Andorian' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://startrekdesignproject.com/symbols/andorian/', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "babbc51f-a40f-4012-b7c6-003bda73f62b", "title": "Orpheus Mining Authority Informal", "filename": "Orpheus_Mining_Authority_(Informal).png", "url": "https://www.startrekdesignproject.com/symbols/orpheus-mining-authority-informal"}
UPDATE badge_info AS badge
LEFT JOIN badge_info AS other ON other.id <> badge.id AND (
  other.badge_name = 'Orpheus Mining Authority Informal'
  OR TRIM(TRAILING '/' FROM REPLACE(TRIM(other.badge_url), '://www.', '://')) =
     TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/orpheus-mining-authority-informal', '://www.', '://'))
)
SET badge.badge_name = 'Orpheus Mining Authority Informal', badge.badge_url = 'https://www.startrekdesignproject.com/symbols/orpheus-mining-authority-informal'
WHERE badge.badge_filename = 'Orpheus_Mining_Authority_(Informal).png'
  AND CAST(badge.badge_name AS BINARY) = CAST('Orpheus Mining Authority (Informal)' AS BINARY)
  AND TRIM(TRAILING '/' FROM REPLACE(TRIM(badge.badge_url), '://www.', '://')) =
      TRIM(TRAILING '/' FROM REPLACE('https://www.startrekdesignproject.com/symbols/orpheus-mining-authority-informal', '://www.', '://'))
  AND badge.special = 0 AND other.id IS NULL;

-- AGIMUS symbol {"source_id": "66a2227c-7a5f-457f-a3bd-5d3433e20c06", "title": "Storage Label", "filename": "Storage-Label.png", "url": "https://www.startrekdesignproject.com/symbols/storage-label"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Storage-Label.png' OR badge_name = 'Storage Label' OR badge_url = 'https://www.startrekdesignproject.com/symbols/storage-label'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Storage Label', 'Storage-Label.png', 'https://www.startrekdesignproject.com/symbols/storage-label', 'Alpha', '2200s', 'Strange New Worlds', 'S03E07 What Is Starfleet?', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Storage-Label.png', 'Starfleet' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Storage-Label.png', 'Pictogram' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Storage-Label.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "3ff0632a-9acc-436e-b1b8-393cbdff08be", "title": "The Ox and Lamb", "filename": "The-Ox-and-Lamb.png", "url": "https://www.startrekdesignproject.com/symbols/the-ox-and-lamb"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'The-Ox-and-Lamb.png' OR badge_name = 'The Ox and Lamb' OR badge_url = 'https://www.startrekdesignproject.com/symbols/the-ox-and-lamb'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'The Ox and Lamb', 'The-Ox-and-Lamb.png', 'https://www.startrekdesignproject.com/symbols/the-ox-and-lamb', 'Alpha', '2300s', 'Voyager', 'S06E11 Fair Haven', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'The-Ox-and-Lamb.png', 'Holodeck' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'The-Ox-and-Lamb.png', 'Fair Haven' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'The-Ox-and-Lamb.png', 'Sign/Poster' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'The-Ox-and-Lamb.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "d9b1c04b-c215-4522-a2bb-f3ec399991c8", "title": "Romulan Figurehead", "filename": "Romulan-Figurehead.png", "url": "https://www.startrekdesignproject.com/symbols/romulan-figurehead"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Romulan-Figurehead.png' OR badge_name = 'Romulan Figurehead' OR badge_url = 'https://www.startrekdesignproject.com/symbols/romulan-figurehead'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Romulan Figurehead', 'Romulan-Figurehead.png', 'https://www.startrekdesignproject.com/symbols/romulan-figurehead', 'Alpha', '2300s', 'Movies', 'Star Trek Nemesis', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Romulan-Figurehead.png', 'Romulan Star Empire' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Romulan-Figurehead.png', 'Species/Civilization' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Romulan-Figurehead.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "bf55ee72-3477-45e4-ab67-2ca529bbea8d", "title": "Starfleet Informal 2250s", "filename": "Starfleet-Informal-2250s.png", "url": "https://www.startrekdesignproject.com/symbols/starfleet-informal-2250s"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Starfleet-Informal-2250s.png' OR badge_name = 'Starfleet Informal 2250s' OR badge_url = 'https://www.startrekdesignproject.com/symbols/starfleet-informal-2250s'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Starfleet Informal 2250s', 'Starfleet-Informal-2250s.png', 'https://www.startrekdesignproject.com/symbols/starfleet-informal-2250s', 'Alpha', '2200s', 'Strange New Worlds', 'S02E02 Ad Astra per Aspera', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Starfleet-Informal-2250s.png', 'Starfleet' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Starfleet-Informal-2250s.png', 'Insignia' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Starfleet-Informal-2250s.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "6dbec96d-3bb7-46cb-8d9d-c8298dfab61a", "title": "Vulcan IDIC 2250s", "filename": "Vulcan-IDIC-2250s.png", "url": "https://www.startrekdesignproject.com/symbols/vulcan-idic-2250s"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Vulcan-IDIC-2250s.png' OR badge_name = 'Vulcan IDIC 2250s' OR badge_url = 'https://www.startrekdesignproject.com/symbols/vulcan-idic-2250s'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Vulcan IDIC 2250s', 'Vulcan-IDIC-2250s.png', 'https://www.startrekdesignproject.com/symbols/vulcan-idic-2250s', 'Alpha', '2200s', 'Strange New Worlds', 'S01E05 Spock Amok', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Vulcan-IDIC-2250s.png', 'Vulcan' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Vulcan-IDIC-2250s.png', 'Insignia' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Vulcan-IDIC-2250s.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "715bb842-534a-4db7-8bab-1cdc351265f2", "title": "Butcher Shop", "filename": "Butcher-Shop.png", "url": "https://www.startrekdesignproject.com/symbols/butcher-shop"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Butcher-Shop.png' OR badge_name = 'Butcher Shop' OR badge_url = 'https://www.startrekdesignproject.com/symbols/butcher-shop'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Butcher Shop', 'Butcher-Shop.png', 'https://www.startrekdesignproject.com/symbols/butcher-shop', 'Alpha', '2300s', 'Voyager', 'S06E11 Fair Haven', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Butcher-Shop.png', 'Holodeck' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Butcher-Shop.png', 'Fair Haven' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Butcher-Shop.png', 'Sign/Poster' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Butcher-Shop.png', 'Commerce' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Butcher-Shop.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "f1f7c06d-be24-4328-9e27-241457d1b5a0", "title": "O'Rourke's", "filename": "O'Rourke's.png", "url": "https://www.startrekdesignproject.com/symbols/o-rourke-s"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'O''Rourke''s.png' OR badge_name = 'O''Rourke''s' OR badge_url = 'https://www.startrekdesignproject.com/symbols/o-rourke-s'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'O''Rourke''s', 'O''Rourke''s.png', 'https://www.startrekdesignproject.com/symbols/o-rourke-s', 'Alpha', '2300s', 'Voyager', 'S06E11 Fair Haven', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'O''Rourke''s.png', 'Holodeck' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'O''Rourke''s.png', 'Fair Haven' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'O''Rourke''s.png', 'Sign/Poster' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'O''Rourke''s.png', 'Commerce' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'O''Rourke''s.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "d861c167-e981-4c09-a7f1-c7059cc42d02", "title": "Turbolift Access (Sample)", "filename": "Turbolift-Access-(Sample).png", "url": "https://www.startrekdesignproject.com/symbols/turbolift-access-sample"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Turbolift-Access-(Sample).png' OR badge_name = 'Turbolift Access (Sample)' OR badge_url = 'https://www.startrekdesignproject.com/symbols/turbolift-access-sample'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Turbolift Access (Sample)', 'Turbolift-Access-(Sample).png', 'https://www.startrekdesignproject.com/symbols/turbolift-access-sample', 'Alpha', '2100s', 'Enterprise', 'S04E19 In A Mirror, Darkly, Part II', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Turbolift-Access-(Sample).png', 'Starfleet' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Turbolift-Access-(Sample).png', 'Advisory' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Turbolift-Access-(Sample).png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "086588ea-9638-4487-9466-1f9fa464ea1c", "title": "House of Noggra Insignia", "filename": "House-of-Noggra-Insignia.png", "url": "https://www.startrekdesignproject.com/symbols/house-of-noggra-insignia"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'House-of-Noggra-Insignia.png' OR badge_name = 'House of Noggra Insignia' OR badge_url = 'https://www.startrekdesignproject.com/symbols/house-of-noggra-insignia'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'House of Noggra Insignia', 'House-of-Noggra-Insignia.png', 'https://www.startrekdesignproject.com/symbols/house-of-noggra-insignia', 'Beta', '2300s', 'Deep Space 9', 'S05E01 Apocalypse Rising', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'House-of-Noggra-Insignia.png', 'Klingon Empire' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'House-of-Noggra-Insignia.png', 'Insignia' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'House-of-Noggra-Insignia.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "531968b9-6d4d-4651-a9f7-ff77b2f3b0d9", "title": "Cafe Des Artistes", "filename": "Cafe-Des-Artistes.png", "url": "https://www.startrekdesignproject.com/symbols/cafe-des-artistes"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Cafe-Des-Artistes.png' OR badge_name = 'Cafe Des Artistes' OR badge_url = 'https://www.startrekdesignproject.com/symbols/cafe-des-artistes'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Cafe Des Artistes', 'Cafe-Des-Artistes.png', 'https://www.startrekdesignproject.com/symbols/cafe-des-artistes', 'Alpha', '2300s', 'The Next Generation', 'S01E24 We''ll Always Have Paris', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Cafe-Des-Artistes.png', 'Earth' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Cafe-Des-Artistes.png', 'Commerce' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Cafe-Des-Artistes.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "a72f10d3-b584-4a75-809e-b6af559bee2c", "title": "Environmental Warning", "filename": "Environmental-Warning.png", "url": "https://www.startrekdesignproject.com/symbols/environmental-warning"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Environmental-Warning.png' OR badge_name = 'Environmental Warning' OR badge_url = 'https://www.startrekdesignproject.com/symbols/environmental-warning'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Environmental Warning', 'Environmental-Warning.png', 'https://www.startrekdesignproject.com/symbols/environmental-warning', 'Alpha', '2200s', 'Strange New Worlds', 'S03E06 The Sehlat Who Ate Its Tail', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Environmental-Warning.png', 'Starfleet' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Environmental-Warning.png', 'Advisory' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Environmental-Warning.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "d92695d0-7938-4121-a1ad-f2fbbe5d29c2", "title": "Retail Sign K (Qualor II)", "filename": "Retail-Sign-K-(Qualor-II).png", "url": "https://www.startrekdesignproject.com/symbols/retail-sign-k-qualor-ii"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Retail-Sign-K-(Qualor-II).png' OR badge_name = 'Retail Sign K (Qualor II)' OR badge_url = 'https://www.startrekdesignproject.com/symbols/retail-sign-k-qualor-ii'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Retail Sign K (Qualor II)', 'Retail-Sign-K-(Qualor-II).png', 'https://www.startrekdesignproject.com/symbols/retail-sign-k-qualor-ii', 'Beta', '2300s', 'Lower Decks', 'S02E05 An Embarrassment Of Dooplers', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Retail-Sign-K-(Qualor-II).png', 'Qualor II' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Retail-Sign-K-(Qualor-II).png', 'Sign/Poster' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Retail-Sign-K-(Qualor-II).png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "76e8c563-e880-4cc5-a6cc-1f6ddb9e8f59", "title": "Shuttle Bay Locator (Sample)", "filename": "Shuttle-Bay-Locator-(Sample).png", "url": "https://www.startrekdesignproject.com/symbols/shuttle-bay-locator-sample"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Shuttle-Bay-Locator-(Sample).png' OR badge_name = 'Shuttle Bay Locator (Sample)' OR badge_url = 'https://www.startrekdesignproject.com/symbols/shuttle-bay-locator-sample'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Shuttle Bay Locator (Sample)', 'Shuttle-Bay-Locator-(Sample).png', 'https://www.startrekdesignproject.com/symbols/shuttle-bay-locator-sample', 'Alpha', '2200s', 'Strange New Worlds', 'S03E09 Terrarium', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Shuttle-Bay-Locator-(Sample).png', 'Starfleet' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Shuttle-Bay-Locator-(Sample).png', 'Advisory' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Shuttle-Bay-Locator-(Sample).png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "0f473fd4-128f-423e-9572-b673c474c198", "title": "USS Frontier Crew C", "filename": "USS-Frontier-Crew-C.png", "url": "https://www.startrekdesignproject.com/symbols/uss-frontier-crew-c"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'USS-Frontier-Crew-C.png' OR badge_name = 'USS Frontier Crew C' OR badge_url = 'https://www.startrekdesignproject.com/symbols/uss-frontier-crew-c'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'USS Frontier Crew C', 'USS-Frontier-Crew-C.png', 'https://www.startrekdesignproject.com/symbols/uss-frontier-crew-c', 'Alpha', '2200s', 'Strange New Worlds', 'S03E04 A Space Adventure Hour', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'USS-Frontier-Crew-C.png', 'Earth' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'USS-Frontier-Crew-C.png', 'Media' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'USS-Frontier-Crew-C.png', 'Insignia' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'USS-Frontier-Crew-C.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "5ba92029-b809-4b9c-8b7f-1da90bfe0412", "title": "USS Frontier Crew B", "filename": "USS-Frontier-Crew-B.png", "url": "https://www.startrekdesignproject.com/symbols/uss-frontier-crew-b"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'USS-Frontier-Crew-B.png' OR badge_name = 'USS Frontier Crew B' OR badge_url = 'https://www.startrekdesignproject.com/symbols/uss-frontier-crew-b'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'USS Frontier Crew B', 'USS-Frontier-Crew-B.png', 'https://www.startrekdesignproject.com/symbols/uss-frontier-crew-b', 'Alpha', '2200s', 'Strange New Worlds', 'S03E04 A Space Adventure Hour', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'USS-Frontier-Crew-B.png', 'Earth' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'USS-Frontier-Crew-B.png', 'Media' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'USS-Frontier-Crew-B.png', 'Insignia' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'USS-Frontier-Crew-B.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "766f6448-0cbb-4421-b0c3-ecf877020941", "title": "USS Frontier Crew A", "filename": "USS-Frontier-Crew-A.png", "url": "https://www.startrekdesignproject.com/symbols/uss-frontier-crew-a"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'USS-Frontier-Crew-A.png' OR badge_name = 'USS Frontier Crew A' OR badge_url = 'https://www.startrekdesignproject.com/symbols/uss-frontier-crew-a'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'USS Frontier Crew A', 'USS-Frontier-Crew-A.png', 'https://www.startrekdesignproject.com/symbols/uss-frontier-crew-a', 'Alpha', '2200s', 'Strange New Worlds', 'S03E04 A Space Adventure Hour', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'USS-Frontier-Crew-A.png', 'Earth' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'USS-Frontier-Crew-A.png', 'Media' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'USS-Frontier-Crew-A.png', 'Insignia' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'USS-Frontier-Crew-A.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "a95b1369-c0e1-4307-a34e-8c9dce28f26c", "title": "Scotch Whisky", "filename": "Scotch-Whisky.png", "url": "https://www.startrekdesignproject.com/symbols/scotch-whisky"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Scotch-Whisky.png' OR badge_name = 'Scotch Whisky' OR badge_url = 'https://www.startrekdesignproject.com/symbols/scotch-whisky'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Scotch Whisky', 'Scotch-Whisky.png', 'https://www.startrekdesignproject.com/symbols/scotch-whisky', 'Alpha', '2200s', 'Strange New Worlds', 'S02E06 Lost in Translation', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Scotch-Whisky.png', 'Earth' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Scotch-Whisky.png', 'Product' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Scotch-Whisky.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "955a527d-04db-4823-a1c1-2c9a5d9c1732", "title": "Shuttle Yosemite", "filename": "Shuttle-Yosemite.png", "url": "https://www.startrekdesignproject.com/symbols/shuttle-yosemite"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Shuttle-Yosemite.png' OR badge_name = 'Shuttle Yosemite' OR badge_url = 'https://www.startrekdesignproject.com/symbols/shuttle-yosemite'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Shuttle Yosemite', 'Shuttle-Yosemite.png', 'https://www.startrekdesignproject.com/symbols/shuttle-yosemite', 'Alpha', '2300s', 'Lower Decks', 'S02E03 We''ll Always Have Tom Paris', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Shuttle-Yosemite.png', 'Starfleet' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Shuttle-Yosemite.png', 'Starship' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Shuttle-Yosemite.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "ac6b3a5b-59c2-4091-9d54-36d7a7bb31bb", "title": "Vulcan Ceremonial Gong", "filename": "Vulcan-Ceremonial-Gong.png", "url": "https://www.startrekdesignproject.com/symbols/vulcan-ceremonial-gong"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Vulcan-Ceremonial-Gong.png' OR badge_name = 'Vulcan Ceremonial Gong' OR badge_url = 'https://www.startrekdesignproject.com/symbols/vulcan-ceremonial-gong'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Vulcan Ceremonial Gong', 'Vulcan-Ceremonial-Gong.png', 'https://www.startrekdesignproject.com/symbols/vulcan-ceremonial-gong', 'Alpha', '2200s', 'Strange New Worlds', 'S01E05 Spock Amok', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Vulcan-Ceremonial-Gong.png', 'Vulcan' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Vulcan-Ceremonial-Gong.png', 'Religious' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Vulcan-Ceremonial-Gong.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "83fd84df-79d5-466b-ba2c-cbd8226f6e24", "title": "DS9 Advisory Sign G (Sample)", "filename": "DS9-Advisory-Sign-G-(Sample).png", "url": "https://www.startrekdesignproject.com/symbols/ds9-advisory-sign-g-sample"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'DS9-Advisory-Sign-G-(Sample).png' OR badge_name = 'DS9 Advisory Sign G (Sample)' OR badge_url = 'https://www.startrekdesignproject.com/symbols/ds9-advisory-sign-g-sample'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'DS9 Advisory Sign G (Sample)', 'DS9-Advisory-Sign-G-(Sample).png', 'https://www.startrekdesignproject.com/symbols/ds9-advisory-sign-g-sample', 'Alpha', '2300s', 'Deep Space 9', 'S03E21 The Die is Cast', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'DS9-Advisory-Sign-G-(Sample).png', 'Pictogram' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'DS9-Advisory-Sign-G-(Sample).png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "1962fe7b-c4ce-4926-9ddf-1dbb8b0da218", "title": "Wee Bairns", "filename": "Wee-Bairns.png", "url": "https://www.startrekdesignproject.com/symbols/wee-bairns"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Wee-Bairns.png' OR badge_name = 'Wee Bairns' OR badge_url = 'https://www.startrekdesignproject.com/symbols/wee-bairns'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Wee Bairns', 'Wee-Bairns.png', 'https://www.startrekdesignproject.com/symbols/wee-bairns', 'Alpha', '2300s', 'Deep Space 9', 'S03E21 The Die is Cast', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Wee-Bairns.png', 'Earth' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Wee-Bairns.png', 'Product' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Wee-Bairns.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "12f602ad-23cd-4bcf-acd8-4656e8b4d22d", "title": "Floyds Barber Shop", "filename": "Floyds-Barber-Shop.png", "url": "https://www.startrekdesignproject.com/symbols/floyds-barber-shop"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Floyds-Barber-Shop.png' OR badge_name = 'Floyds Barber Shop' OR badge_url = 'https://www.startrekdesignproject.com/symbols/floyds-barber-shop'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Floyds Barber Shop', 'Floyds-Barber-Shop.png', 'https://www.startrekdesignproject.com/symbols/floyds-barber-shop', 'Alpha', '1900s', 'TOS', 'S01E28 The City on the Edge of Forever', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Floyds-Barber-Shop.png', 'Earth' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Floyds-Barber-Shop.png', 'Sign/Poster' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Floyds-Barber-Shop.png', 'Commerce' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Floyds-Barber-Shop.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "986ff363-b9fc-4fcf-88cb-203c24a7fd28", "title": "Emerald Chain Insignia", "filename": "Emerald-Chain-Insignia.png", "url": "https://www.startrekdesignproject.com/symbols/emerald-chain-insignia"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Emerald-Chain-Insignia.png' OR badge_name = 'Emerald Chain Insignia' OR badge_url = 'https://www.startrekdesignproject.com/symbols/emerald-chain-insignia'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Emerald Chain Insignia', 'Emerald-Chain-Insignia.png', 'https://www.startrekdesignproject.com/symbols/emerald-chain-insignia', 'Alpha', '3100s', 'Discovery', 'S03E13 That Hope Is You, Part 2', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Emerald-Chain-Insignia.png', 'Emerald Chain' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Emerald-Chain-Insignia.png', 'Insignia' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Emerald-Chain-Insignia.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "7fa85c97-995b-406a-8abc-c8ef64df284d", "title": "Romulan Ale O'Clock", "filename": "Romulan-Ale-O'Clock.png", "url": "https://www.startrekdesignproject.com/symbols/romulan-ale-o-clock"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Romulan-Ale-O''Clock.png' OR badge_name = 'Romulan Ale O''Clock' OR badge_url = 'https://www.startrekdesignproject.com/symbols/romulan-ale-o-clock'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Romulan Ale O''Clock', 'Romulan-Ale-O''Clock.png', 'https://www.startrekdesignproject.com/symbols/romulan-ale-o-clock', 'Alpha', '2300s', 'Lower Decks', 'S04E05 Empathological Fallacies', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Romulan-Ale-O''Clock.png', 'Commerce' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Romulan-Ale-O''Clock.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "3fd85097-9243-4df8-a670-a163b1ff42ac", "title": "Klingon Torcherbearer", "filename": "Klingon-Torcherbearer.png", "url": "https://www.startrekdesignproject.com/symbols/klingon-torcherbearer"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Klingon-Torcherbearer.png' OR badge_name = 'Klingon Torcherbearer' OR badge_url = 'https://www.startrekdesignproject.com/symbols/klingon-torcherbearer'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Klingon Torcherbearer', 'Klingon-Torcherbearer.png', 'https://www.startrekdesignproject.com/symbols/klingon-torcherbearer', 'Beta', '2000s', 'Discovery', 'S02E03 Point of Light', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Klingon-Torcherbearer.png', 'Klingon Empire' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Klingon-Torcherbearer.png', 'Insignia' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Klingon-Torcherbearer.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "394ab379-f021-4730-8b16-452226a043e5", "title": "XCV 100 Crew", "filename": "XCV-100-Crew.png", "url": "https://www.startrekdesignproject.com/symbols/xcv-100-crew"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'XCV-100-Crew.png' OR badge_name = 'XCV 100 Crew' OR badge_url = 'https://www.startrekdesignproject.com/symbols/xcv-100-crew'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'XCV 100 Crew', 'XCV-100-Crew.png', 'https://www.startrekdesignproject.com/symbols/xcv-100-crew', 'Alpha', '2000s', 'Strange New Worlds', 'S03E06 The Sehlat Who Ate Its Tail', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'XCV-100-Crew.png', 'Earth' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'XCV-100-Crew.png', 'Mission Patch' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'XCV-100-Crew.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "0b4ae478-c6c8-4ba3-894a-5942fbb059a8", "title": "Klingon Menu", "filename": "Klingon-Menu.png", "url": "https://www.startrekdesignproject.com/symbols/klingon-menu"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Klingon-Menu.png' OR badge_name = 'Klingon Menu' OR badge_url = 'https://www.startrekdesignproject.com/symbols/klingon-menu'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Klingon Menu', 'Klingon-Menu.png', 'https://www.startrekdesignproject.com/symbols/klingon-menu', 'Alpha', '2300s', 'Deep Space 9', 'S02E06 Melora', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Klingon-Menu.png', 'Klingon Empire' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Klingon-Menu.png', 'Commerce' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Klingon-Menu.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "07ddb4b2-eabb-47e1-ae7d-abbe9031be0b", "title": "XXX Club", "filename": "XXX-Club.png", "url": "https://www.startrekdesignproject.com/symbols/xxx-club"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'XXX-Club.png' OR badge_name = 'XXX Club' OR badge_url = 'https://www.startrekdesignproject.com/symbols/xxx-club'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'XXX Club', 'XXX-Club.png', 'https://www.startrekdesignproject.com/symbols/xxx-club', 'Beta', '2300s', 'Lower Decks', 'S05E05 Starbase 80?!', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'XXX-Club.png', 'Starbase 80' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'XXX-Club.png', 'Sign/Poster' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'XXX-Club.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "a09bd4d0-1e04-4aa4-a60c-932c768360e8", "title": "Vulcan Science Advisory", "filename": "Vulcan-Science-Advisory.png", "url": "https://www.startrekdesignproject.com/symbols/vulcan-science-advisory"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Vulcan-Science-Advisory.png' OR badge_name = 'Vulcan Science Advisory' OR badge_url = 'https://www.startrekdesignproject.com/symbols/vulcan-science-advisory'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Vulcan Science Advisory', 'Vulcan-Science-Advisory.png', 'https://www.startrekdesignproject.com/symbols/vulcan-science-advisory', 'Alpha', '2300s', 'Picard', 'S02E08 Mercy', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Vulcan-Science-Advisory.png', 'Vulcan' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Vulcan-Science-Advisory.png', 'Advisory' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Vulcan-Science-Advisory.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "38e919f0-31cb-464d-8a13-d4e6cba38825", "title": "Currency Disposal and Recycling Center", "filename": "Currency-Disposal-and-Recycling-Center.png", "url": "https://www.startrekdesignproject.com/symbols/currency-disposal-and-recycling-center"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Currency-Disposal-and-Recycling-Center.png' OR badge_name = 'Currency Disposal and Recycling Center' OR badge_url = 'https://www.startrekdesignproject.com/symbols/currency-disposal-and-recycling-center'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Currency Disposal and Recycling Center', 'Currency-Disposal-and-Recycling-Center.png', 'https://www.startrekdesignproject.com/symbols/currency-disposal-and-recycling-center', 'Beta', '2300s', 'Lower Decks', 'S05E02 Shades of Green', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Currency-Disposal-and-Recycling-Center.png', 'Targalus IX' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Currency-Disposal-and-Recycling-Center.png', 'Sign/Poster' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Currency-Disposal-and-Recycling-Center.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "018df2bb-be3b-48c2-9609-efbe329afb6e", "title": "Orion Sign J", "filename": "Orion-Sign-J.png", "url": "https://www.startrekdesignproject.com/symbols/orion-sign-j"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Orion-Sign-J.png' OR badge_name = 'Orion Sign J' OR badge_url = 'https://www.startrekdesignproject.com/symbols/orion-sign-j'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Orion Sign J', 'Orion-Sign-J.png', 'https://www.startrekdesignproject.com/symbols/orion-sign-j', 'Alpha', '2300s', 'Lower Decks', 'S02E03 We''ll Always Have Tom Paris', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Orion-Sign-J.png', 'Orion' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Orion-Sign-J.png', 'Sign/Poster' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Orion-Sign-J.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "f73eae69-f0c9-4b57-bee1-03eaa61ba112", "title": "Orion Sign I", "filename": "Orion-Sign-I.png", "url": "https://www.startrekdesignproject.com/symbols/orion-sign-i"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Orion-Sign-I.png' OR badge_name = 'Orion Sign I' OR badge_url = 'https://www.startrekdesignproject.com/symbols/orion-sign-i'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Orion Sign I', 'Orion-Sign-I.png', 'https://www.startrekdesignproject.com/symbols/orion-sign-i', 'Alpha', '2300s', 'Lower Decks', 'S02E03 We''ll Always Have Tom Paris', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Orion-Sign-I.png', 'Orion' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Orion-Sign-I.png', 'Sign/Poster' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Orion-Sign-I.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "aabfd3c0-ff75-4de8-a326-b98af1922f91", "title": "Orion Sign H", "filename": "Orion-Sign-H.png", "url": "https://www.startrekdesignproject.com/symbols/orion-sign-h"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Orion-Sign-H.png' OR badge_name = 'Orion Sign H' OR badge_url = 'https://www.startrekdesignproject.com/symbols/orion-sign-h'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Orion Sign H', 'Orion-Sign-H.png', 'https://www.startrekdesignproject.com/symbols/orion-sign-h', 'Alpha', '2300s', 'Lower Decks', 'S02E03 We''ll Always Have Tom Paris', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Orion-Sign-H.png', 'Orion' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Orion-Sign-H.png', 'Sign/Poster' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Orion-Sign-H.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "32327921-0f70-4f3f-a023-e437d55bd436", "title": "SS La Sirena Cargo Label", "filename": "SS-La-Sirena-Cargo-Label.png", "url": "https://www.startrekdesignproject.com/symbols/la-sirena-cargo-label"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'SS-La-Sirena-Cargo-Label.png' OR badge_name = 'SS La Sirena Cargo Label' OR badge_url = 'https://www.startrekdesignproject.com/symbols/la-sirena-cargo-label'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'SS La Sirena Cargo Label', 'SS-La-Sirena-Cargo-Label.png', 'https://www.startrekdesignproject.com/symbols/la-sirena-cargo-label', 'Alpha', '2400s', 'Picard', 'S03E03 Seventeen Seconds', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'SS-La-Sirena-Cargo-Label.png', 'Transport' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'SS-La-Sirena-Cargo-Label.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "ee1da88f-7253-4ef0-9e8a-985984c71b3d", "title": "M'talas Prime Sign C", "filename": "M'talas-Prime-Sign-C.png", "url": "https://www.startrekdesignproject.com/symbols/m-talas-prime-sign-c"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'M''talas-Prime-Sign-C.png' OR badge_name = 'M''talas Prime Sign C' OR badge_url = 'https://www.startrekdesignproject.com/symbols/m-talas-prime-sign-c'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'M''talas Prime Sign C', 'M''talas-Prime-Sign-C.png', 'https://www.startrekdesignproject.com/symbols/m-talas-prime-sign-c', 'Alpha', '2400s', 'Picard', 'S03E01 The Next Generation', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'M''talas-Prime-Sign-C.png', 'M''talas Prime' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'M''talas-Prime-Sign-C.png', 'Sign/Poster' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'M''talas-Prime-Sign-C.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "8df59471-9c9a-4fe4-a060-2beba799fce6", "title": "Collected Stories", "filename": "Collected-Stories.png", "url": "https://www.startrekdesignproject.com/symbols/collected-stories"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Collected-Stories.png' OR badge_name = 'Collected Stories' OR badge_url = 'https://www.startrekdesignproject.com/symbols/collected-stories'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Collected Stories', 'Collected-Stories.png', 'https://www.startrekdesignproject.com/symbols/collected-stories', 'Alpha', '2300s', 'Deep Space 9', 'S04E03 The Visitor', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Collected-Stories.png', 'Media' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Collected-Stories.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "aa95beb6-e889-4688-a8db-3d09f993f3ee", "title": "Anslem", "filename": "Anslem.png", "url": "https://www.startrekdesignproject.com/symbols/anslem"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Anslem.png' OR badge_name = 'Anslem' OR badge_url = 'https://www.startrekdesignproject.com/symbols/anslem'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Anslem', 'Anslem.png', 'https://www.startrekdesignproject.com/symbols/anslem', 'Alpha', '2300s', 'Deep Space 9', 'S04E03 The Visitor', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Anslem.png', 'Media' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Anslem.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "204c852b-bfa7-4e87-bbf1-47a5d625cd36", "title": "First Targalan Bank", "filename": "First-Targalan-Bank.png", "url": "https://www.startrekdesignproject.com/symbols/first-targalan-bank"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'First-Targalan-Bank.png' OR badge_name = 'First Targalan Bank' OR badge_url = 'https://www.startrekdesignproject.com/symbols/first-targalan-bank'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'First Targalan Bank', 'First-Targalan-Bank.png', 'https://www.startrekdesignproject.com/symbols/first-targalan-bank', 'Beta', '2300s', 'Lower Decks', 'S05E02 Shades of Green', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'First-Targalan-Bank.png', 'Targalus IX' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'First-Targalan-Bank.png', 'Sign/Poster' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'First-Targalan-Bank.png', 'Commerce' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'First-Targalan-Bank.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "3b9af482-fe77-4427-873f-61bf609ae395", "title": "Dilmer III Sign A", "filename": "Dilmer-III-Sign-A.png", "url": "https://www.startrekdesignproject.com/symbols/dilmer-iii-sign-a"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Dilmer-III-Sign-A.png' OR badge_name = 'Dilmer III Sign A' OR badge_url = 'https://www.startrekdesignproject.com/symbols/dilmer-iii-sign-a'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Dilmer III Sign A', 'Dilmer-III-Sign-A.png', 'https://www.startrekdesignproject.com/symbols/dilmer-iii-sign-a', 'Beta', '2300s', 'Lower Decks', 'S05E07 Fully Dilated', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Dilmer-III-Sign-A.png', 'Dilmer III' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Dilmer-III-Sign-A.png', 'Sign/Poster' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "3bd034e0-81dd-4620-b15e-6b958ee94706", "title": "Bajoran Tarot Card F", "filename": "Bajoran-Tarot-Card-F.png", "url": "https://www.startrekdesignproject.com/symbols/bajoran-tarot-card-f"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Bajoran-Tarot-Card-F.png' OR badge_name = 'Bajoran Tarot Card F' OR badge_url = 'https://www.startrekdesignproject.com/symbols/bajoran-tarot-card-f'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Bajoran Tarot Card F', 'Bajoran-Tarot-Card-F.png', 'https://www.startrekdesignproject.com/symbols/bajoran-tarot-card-f', 'Alpha', '2300s', 'Lower Decks', 'E04E05 Empathological Fallacies', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Bajoran-Tarot-Card-F.png', 'Bajor' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Bajoran-Tarot-Card-F.png', 'Product' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Bajoran-Tarot-Card-F.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "fbb1fbce-a98c-4769-9180-51cf6aa0b810", "title": "Bajoran Tarot Card E", "filename": "Bajoran-Tarot-Card-E.png", "url": "https://www.startrekdesignproject.com/symbols/bajoran-tarot-card-e"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Bajoran-Tarot-Card-E.png' OR badge_name = 'Bajoran Tarot Card E' OR badge_url = 'https://www.startrekdesignproject.com/symbols/bajoran-tarot-card-e'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Bajoran Tarot Card E', 'Bajoran-Tarot-Card-E.png', 'https://www.startrekdesignproject.com/symbols/bajoran-tarot-card-e', 'Alpha', '2300s', 'Lower Decks', 'E04E05 Empathological Fallacies', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Bajoran-Tarot-Card-E.png', 'Bajor' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Bajoran-Tarot-Card-E.png', 'Product' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Bajoran-Tarot-Card-E.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "3bdb9937-485b-48d0-b919-3819f988de43", "title": "Bajoran Tarot Card D", "filename": "Bajoran-Tarot-Card-D.png", "url": "https://www.startrekdesignproject.com/symbols/bajoran-tarot-card-d"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Bajoran-Tarot-Card-D.png' OR badge_name = 'Bajoran Tarot Card D' OR badge_url = 'https://www.startrekdesignproject.com/symbols/bajoran-tarot-card-d'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Bajoran Tarot Card D', 'Bajoran-Tarot-Card-D.png', 'https://www.startrekdesignproject.com/symbols/bajoran-tarot-card-d', 'Alpha', '2300s', 'Lower Decks', 'E04E05 Empathological Fallacies', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Bajoran-Tarot-Card-D.png', 'Bajor' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Bajoran-Tarot-Card-D.png', 'Product' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Bajoran-Tarot-Card-D.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "e4059260-0cc0-4a50-a78c-967ef750bd04", "title": "Bajoran Tarot Card C", "filename": "Bajoran-Tarot-Card-C.png", "url": "https://www.startrekdesignproject.com/symbols/bajoran-tarot-card-c"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Bajoran-Tarot-Card-C.png' OR badge_name = 'Bajoran Tarot Card C' OR badge_url = 'https://www.startrekdesignproject.com/symbols/bajoran-tarot-card-c'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Bajoran Tarot Card C', 'Bajoran-Tarot-Card-C.png', 'https://www.startrekdesignproject.com/symbols/bajoran-tarot-card-c', 'Alpha', '2300s', 'Lower Decks', 'E04E05 Empathological Fallacies', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Bajoran-Tarot-Card-C.png', 'Bajor' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Bajoran-Tarot-Card-C.png', 'Product' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Bajoran-Tarot-Card-C.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "98ee19bd-e8ba-452a-8206-e8a9d6f17313", "title": "Bajoran Tarot Card B", "filename": "Bajoran-Tarot-Card-B.png", "url": "https://www.startrekdesignproject.com/symbols/bajoran-tarot-card-b-sample"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Bajoran-Tarot-Card-B.png' OR badge_name = 'Bajoran Tarot Card B' OR badge_url = 'https://www.startrekdesignproject.com/symbols/bajoran-tarot-card-b-sample'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Bajoran Tarot Card B', 'Bajoran-Tarot-Card-B.png', 'https://www.startrekdesignproject.com/symbols/bajoran-tarot-card-b-sample', 'Alpha', '2300s', 'Lower Decks', 'E04E05 Empathological Fallacies', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Bajoran-Tarot-Card-B.png', 'Bajor' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Bajoran-Tarot-Card-B.png', 'Product' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Bajoran-Tarot-Card-B.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "f5c783e7-bc75-4dbe-9cad-f8ac498b201a", "title": "Bajoran Tarot Card A", "filename": "Bajoran-Tarot-Card-A.png", "url": "https://www.startrekdesignproject.com/symbols/bajoran-tarot-card-a-sample"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Bajoran-Tarot-Card-A.png' OR badge_name = 'Bajoran Tarot Card A' OR badge_url = 'https://www.startrekdesignproject.com/symbols/bajoran-tarot-card-a-sample'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Bajoran Tarot Card A', 'Bajoran-Tarot-Card-A.png', 'https://www.startrekdesignproject.com/symbols/bajoran-tarot-card-a-sample', 'Alpha', '2300s', 'Lower Decks', 'E04E05 Empathological Fallacies', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Bajoran-Tarot-Card-A.png', 'Bajor' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Bajoran-Tarot-Card-A.png', 'Product' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Bajoran-Tarot-Card-A.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "f320a5ce-19c4-4a49-816a-d1fbf7beebfd", "title": "Seal of the Divine Treasury", "filename": "Seal-of-the-Divine-Treasury.png", "url": "https://www.startrekdesignproject.com/symbols/seal-of-the-divine-treasury"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Seal-of-the-Divine-Treasury.png' OR badge_name = 'Seal of the Divine Treasury' OR badge_url = 'https://www.startrekdesignproject.com/symbols/seal-of-the-divine-treasury'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Seal of the Divine Treasury', 'Seal-of-the-Divine-Treasury.png', 'https://www.startrekdesignproject.com/symbols/seal-of-the-divine-treasury', 'Alpha', '2300s', 'Deep Space 9', 'S04E25 "Body Parts', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Seal-of-the-Divine-Treasury.png', 'Ferengi Alliance' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Seal-of-the-Divine-Treasury.png', 'Religious' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Seal-of-the-Divine-Treasury.png', 'Seal/Shield' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Seal-of-the-Divine-Treasury.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "85129087-92bd-4064-b3ba-7423c9e7d938", "title": "USS Relativity Environmental Systems", "filename": "USS-Relativity-Environmental-Systems.png", "url": "https://www.startrekdesignproject.com/symbols/uss-relativity-environmental-systems"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'USS-Relativity-Environmental-Systems.png' OR badge_name = 'USS Relativity Environmental Systems' OR badge_url = 'https://www.startrekdesignproject.com/symbols/uss-relativity-environmental-systems'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'USS Relativity Environmental Systems', 'USS-Relativity-Environmental-Systems.png', 'https://www.startrekdesignproject.com/symbols/uss-relativity-environmental-systems', NULL, '2800s', 'Voyager', 'S05E24 Relativity', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'USS-Relativity-Environmental-Systems.png', 'Starfleet' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'USS-Relativity-Environmental-Systems.png', 'Advisory' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'USS-Relativity-Environmental-Systems.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "4c679147-f0bd-4921-840e-db82c330ebb0", "title": "Palace Kalar Banner", "filename": "Palace-Kalar-Banner.png", "url": "https://www.startrekdesignproject.com/symbols/palace-kalar-banner"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Palace-Kalar-Banner.png' OR badge_name = 'Palace Kalar Banner' OR badge_url = 'https://www.startrekdesignproject.com/symbols/palace-kalar-banner'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Palace Kalar Banner', 'Palace-Kalar-Banner.png', 'https://www.startrekdesignproject.com/symbols/palace-kalar-banner', 'Alpha', '2200s', 'Strange New Worlds', 'S02E04 Among the Lotus Eaters"', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Palace-Kalar-Banner.png', 'Flag/Banner' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Palace-Kalar-Banner.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "d53297c9-d2dc-4c30-9b78-d9642a8d2b8d", "title": "Replication Station", "filename": "Replication-Station.png", "url": "https://www.startrekdesignproject.com/symbols/replication-station"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Replication-Station.png' OR badge_name = 'Replication Station' OR badge_url = 'https://www.startrekdesignproject.com/symbols/replication-station'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Replication Station', 'Replication-Station.png', 'https://www.startrekdesignproject.com/symbols/replication-station', 'Beta', '2300s', 'Lower Decks', 'S05E02 Shades of Green', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Replication-Station.png', 'Targalus IX' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Replication-Station.png', 'Commerce' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Replication-Station.png', 'Sign/Poster' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Replication-Station.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "e818fa78-0647-410f-b487-3726b7260fcf", "title": "First Global Bank of Targalus IX", "filename": "First-Global-Bank-of-Targalus-IX.png", "url": "https://www.startrekdesignproject.com/symbols/first-global-bank-of-targalus-ix"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'First-Global-Bank-of-Targalus-IX.png' OR badge_name = 'First Global Bank of Targalus IX' OR badge_url = 'https://www.startrekdesignproject.com/symbols/first-global-bank-of-targalus-ix'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'First Global Bank of Targalus IX', 'First-Global-Bank-of-Targalus-IX.png', 'https://www.startrekdesignproject.com/symbols/first-global-bank-of-targalus-ix', 'Beta', '2300s', 'Lower Decks', 'S05E02 Shades of Green', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'First-Global-Bank-of-Targalus-IX.png', 'Targalus IX' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'First-Global-Bank-of-Targalus-IX.png', 'Commerce' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'First-Global-Bank-of-Targalus-IX.png', 'Sign/Poster' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'First-Global-Bank-of-Targalus-IX.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "1cf3d47f-dda4-445f-86f8-e253bcf6dd52", "title": "Starbase 80 Sign B", "filename": "Starbase-80-Sign-B.png", "url": "https://www.startrekdesignproject.com/symbols/starbase-80-sign-b"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Starbase-80-Sign-B.png' OR badge_name = 'Starbase 80 Sign B' OR badge_url = 'https://www.startrekdesignproject.com/symbols/starbase-80-sign-b'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Starbase 80 Sign B', 'Starbase-80-Sign-B.png', 'https://www.startrekdesignproject.com/symbols/starbase-80-sign-b', 'Beta', '2300s', 'Lower Decks', 'S05E05 Starbase 80?!', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Starbase-80-Sign-B.png', 'Starbase 80' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Starbase-80-Sign-B.png', 'Sign/Poster' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Starbase-80-Sign-B.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "f2c9622f-149d-4d84-bccc-985407ea0e86", "title": "Eternal Gallery and Archive Banner B", "filename": "Eternal-Gallery-and-Archive-Banner-B.png", "url": "https://www.startrekdesignproject.com/symbols/the-archive-banner-b"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Eternal-Gallery-and-Archive-Banner-B.png' OR badge_name = 'Eternal Gallery and Archive Banner B' OR badge_url = 'https://www.startrekdesignproject.com/symbols/the-archive-banner-b'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Eternal Gallery and Archive Banner B', 'Eternal-Gallery-and-Archive-Banner-B.png', 'https://www.startrekdesignproject.com/symbols/the-archive-banner-b', 'Alpha', '3100s', 'Discovery', 'S05E08 Labyrinths', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Eternal-Gallery-and-Archive-Banner-B.png', 'The Archive' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Eternal-Gallery-and-Archive-Banner-B.png', 'Flag/Banner' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Eternal-Gallery-and-Archive-Banner-B.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "e9fd850d-780f-4b5c-a492-acbeb8feb346", "title": "Eternal Gallery and Archive Banner A", "filename": "Eternal-Gallery-and-Archive-Banner-A.png", "url": "https://www.startrekdesignproject.com/symbols/the-archive-banner-a"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Eternal-Gallery-and-Archive-Banner-A.png' OR badge_name = 'Eternal Gallery and Archive Banner A' OR badge_url = 'https://www.startrekdesignproject.com/symbols/the-archive-banner-a'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Eternal Gallery and Archive Banner A', 'Eternal-Gallery-and-Archive-Banner-A.png', 'https://www.startrekdesignproject.com/symbols/the-archive-banner-a', 'Alpha', '3100s', 'Discovery', 'S05E08 Labyrinths', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Eternal-Gallery-and-Archive-Banner-A.png', 'The Archive' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Eternal-Gallery-and-Archive-Banner-A.png', 'Flag/Banner' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Eternal-Gallery-and-Archive-Banner-A.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "69acefa3-3af8-43dc-a7f5-e649a5eca940", "title": "Europa Mission Billboard", "filename": "Europa-Mission-Billboard.png", "url": "https://www.startrekdesignproject.com/symbols/europa-mission-billboard"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Europa-Mission-Billboard.png' OR badge_name = 'Europa Mission Billboard' OR badge_url = 'https://www.startrekdesignproject.com/symbols/europa-mission-billboard'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Europa Mission Billboard', 'Europa-Mission-Billboard.png', 'https://www.startrekdesignproject.com/symbols/europa-mission-billboard', 'Alpha', '2000s', 'Picard', 'S02E04 Watcher', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Europa-Mission-Billboard.png', 'Earth' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Europa-Mission-Billboard.png', 'Europa Mission' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Europa-Mission-Billboard.png', 'Sign/Poster' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Europa-Mission-Billboard.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "2a54ad13-fece-4bfc-8bd3-5f928ac7afb6", "title": "Breen Death Shroud", "filename": "Breen-Death-Shroud.png", "url": "https://www.startrekdesignproject.com/symbols/breen-death-shroud"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Breen-Death-Shroud.png' OR badge_name = 'Breen Death Shroud' OR badge_url = 'https://www.startrekdesignproject.com/symbols/breen-death-shroud'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Breen Death Shroud', 'Breen-Death-Shroud.png', 'https://www.startrekdesignproject.com/symbols/breen-death-shroud', 'Alpha', '2400s', 'Discovery', 'S05E08 Labyrinths', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Breen-Death-Shroud.png', 'Breen' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Breen-Death-Shroud.png', 'Religious' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Breen-Death-Shroud.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "1502834f-20b1-44a7-8304-8a1a01e55b74", "title": "Ferengi Sign B M'talas Prime", "filename": "Ferengi-Sign-B-M'talas-Prime.png", "url": "https://www.startrekdesignproject.com/symbols/ferengi-sign-b-m-talas-prime"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'Ferengi-Sign-B-M''talas-Prime.png' OR badge_name = 'Ferengi Sign B M''talas Prime' OR badge_url = 'https://www.startrekdesignproject.com/symbols/ferengi-sign-b-m-talas-prime'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'Ferengi Sign B M''talas Prime', 'Ferengi-Sign-B-M''talas-Prime.png', 'https://www.startrekdesignproject.com/symbols/ferengi-sign-b-m-talas-prime', 'Alpha', '2400s', 'Picard', 'S03E01 The Next Generation', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Ferengi-Sign-B-M''talas-Prime.png', 'M''talas Prime' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'Ferengi-Sign-B-M''talas-Prime.png', 'Ferengi Alliance' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'Ferengi-Sign-B-M''talas-Prime.png', 'Sign/Poster' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'Ferengi-Sign-B-M''talas-Prime.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

-- AGIMUS symbol {"source_id": "fe5e4bac-9504-47c0-88e7-689951d5191b", "title": "M'talas Prime Sign B", "filename": "M'talas-Prime-Sign-B.png", "url": "https://www.startrekdesignproject.com/symbols/matalas-prime-sign-b"}
SET @new_badge = NOT EXISTS (
  SELECT 1 FROM badge_info
  WHERE badge_filename = 'M''talas-Prime-Sign-B.png' OR badge_name = 'M''talas Prime Sign B' OR badge_url = 'https://www.startrekdesignproject.com/symbols/matalas-prime-sign-b'
);
INSERT INTO badge_info
  (badge_name, badge_filename, badge_url, quadrant, time_period, franchise, reference, special)
SELECT 'M''talas Prime Sign B', 'M''talas-Prime-Sign-B.png', 'https://www.startrekdesignproject.com/symbols/matalas-prime-sign-b', 'Alpha', '2400s', 'Picard', 'S03E01 The Next Generation', 0
FROM DUAL WHERE @new_badge = 1;
SET @added_badge = ROW_COUNT();
INSERT INTO badge_affiliation (badge_filename, affiliation_name)
SELECT 'M''talas-Prime-Sign-B.png', 'M''talas Prime' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_type (badge_filename, type_name)
SELECT 'M''talas-Prime-Sign-B.png', 'Sign/Poster' FROM DUAL WHERE @added_badge = 1;
INSERT INTO badge_universe (badge_filename, universe_name)
SELECT 'M''talas-Prime-Sign-B.png', 'Prime' FROM DUAL WHERE @added_badge = 1;

COMMIT;


SELECT expected.filename AS skipped_badge, expected.title AS expected_title
FROM (
  SELECT 'Matalas-Prime-Sign-A.png' AS filename, 'M''talas Prime Sign A' AS title, 'https://www.startrekdesignproject.com/symbols/matalas-prime-sign-a' AS url
  UNION ALL SELECT 'Slug-o-Cola-2370s.png' AS filename, 'Slug-o Cola 2370s' AS title, 'https://www.startrekdesignproject.com/symbols/slug-o-cola-2370s' AS url
  UNION ALL SELECT 'Slug-o-Cola-2300s.png' AS filename, 'Slug-o Cola 2380s' AS title, 'https://www.startrekdesignproject.com/symbols/slug-o-cola-2380s' AS url
  UNION ALL SELECT 'AGIMUS-Banner-C.png' AS filename, 'AGIMUS Banner C' AS title, 'https://www.startrekdesignproject.com/symbols/agimus-bannner-c' AS url
  UNION ALL SELECT 'Ferengi-Sign-(M''talas-Prime).png' AS filename, 'Ferengi Sign A (M''talas Prime)' AS title, 'https://www.startrekdesignproject.com/symbols/ferengi-sign-a-(m%27talas-prime)' AS url
  UNION ALL SELECT 'Protostar-Helm-Control.png' AS filename, 'Protostar Class' AS title, 'https://www.startrekdesignproject.com/symbols/protostar-class' AS url
  UNION ALL SELECT 'Shop-Sign-A-_Qualor-II.png' AS filename, 'Retail Sign A (Qualor II)' AS title, 'https://www.startrekdesignproject.com/symbols/retail-sign-a-(qualor-ii)' AS url
  UNION ALL SELECT 'Enterprise-Seal-2250s.png' AS filename, 'USS Enterprise Seal 2250s B' AS title, 'https://www.startrekdesignproject.com/symbols/uss-enterprise-seal-2250s-b' AS url
  UNION ALL SELECT 'Crass-_Anti-War.png' AS filename, 'Crass: Anti-War' AS title, 'https://www.startrekdesignproject.com/symbols/crass%3A-anti-war' AS url
  UNION ALL SELECT 'Starfleet_2280s_(Informal).png' AS filename, 'Starfleet Informal 2280s' AS title, 'https://www.startrekdesignproject.com/symbols/starfleet-informal-2280s' AS url
  UNION ALL SELECT 'Risa_3100s.png' AS filename, 'Risian 3100s' AS title, 'https://startrekdesignproject.com/symbols/risian-3100s/' AS url
  UNION ALL SELECT 'Collector''s_Guild_2380s.png' AS filename, 'Collectors Guild 2380s' AS title, 'https://www.startrekdesignproject.com/symbols/collectors-guild-2380s' AS url
  UNION ALL SELECT 'Terran_Empire_2380s.png' AS filename, 'Terran Empire 2380s A' AS title, 'https://www.startrekdesignproject.com/symbols/terran-empire-2380s-a' AS url
  UNION ALL SELECT 'Q_(French_Revolution).png' AS filename, 'Q French Revolution' AS title, 'https://startrekdesignproject.com/symbols/q-french-revolution/' AS url
  UNION ALL SELECT 'Saurian_Brandy.png' AS filename, 'Saurian Brandy 2370s' AS title, 'https://www.startrekdesignproject.com/symbols/saurian-brandy-2370s' AS url
  UNION ALL SELECT 'Starfleet_3100s_(Informal).png' AS filename, 'Starfleet Informal 3100s' AS title, 'https://www.startrekdesignproject.com/symbols/starfleet-informal-3100s' AS url
  UNION ALL SELECT 'Vulcan_Khitomer_Flag.png' AS filename, 'Vulcan Khitomer Flag A' AS title, 'https://www.startrekdesignproject.com/symbols/vulcan-khitomer-flag-a' AS url
  UNION ALL SELECT 'Orion_Syndicate.png' AS filename, 'Orion Syndicate 2260s' AS title, 'https://startrekdesignproject.com/symbols/orion-syndicate-2260s/' AS url
  UNION ALL SELECT 'Sisko''s_Creole_Kitchen.png' AS filename, 'Sisko''s Creole Kitchen 2370s' AS title, 'https://www.startrekdesignproject.com/symbols/sisko''s-creole-kitchen-2370s' AS url
  UNION ALL SELECT 'Daystrom_Institute.png' AS filename, 'Daystrom Institute Formal' AS title, 'https://www.startrekdesignproject.com/symbols/daystrom-institute-formal' AS url
  UNION ALL SELECT 'Cryotherm_Systems.png' AS filename, 'Cryotherm Systems 2360s' AS title, 'https://www.startrekdesignproject.com/symbols/cryotherm-systems-2360s' AS url
  UNION ALL SELECT 'Turbolift.png' AS filename, 'Turbolift 2270s' AS title, 'https://www.startrekdesignproject.com/symbols/turbolift-2270s' AS url
  UNION ALL SELECT 'Terran_Banner.png' AS filename, 'Terran Banner 2250s' AS title, 'https://www.startrekdesignproject.com/symbols/terran-banner-2250s' AS url
  UNION ALL SELECT 'Triskelion_Cargo_Label.png' AS filename, 'Triskelion Cargo Label A' AS title, 'https://www.startrekdesignproject.com/symbols/triskelion-cargo-label-a' AS url
  UNION ALL SELECT 'Valakian.png' AS filename, 'Valakian A' AS title, 'https://www.startrekdesignproject.com/symbols/valakian%20a' AS url
  UNION ALL SELECT 'NCC-1031_Discovery_(Informal).png' AS filename, 'NCC-1031 Discovery Informal' AS title, 'https://www.startrekdesignproject.com/symbols/ncc-1031-discovery-informal' AS url
  UNION ALL SELECT 'Angel_1.png' AS filename, 'Angel 1 2360s' AS title, 'https://www.startrekdesignproject.com/symbols/angel-1-2360s' AS url
  UNION ALL SELECT 'Reman.png' AS filename, 'Reman 2370s' AS title, 'https://www.startrekdesignproject.com/symbols/reman-2370s' AS url
  UNION ALL SELECT 'Tellarite.png' AS filename, 'Tellarite 2250s' AS title, 'https://www.startrekdesignproject.com/symbols/tellarite-2250s' AS url
  UNION ALL SELECT 'Starfleet_Medical_Technician-Scrubs.png' AS filename, 'Starfleet Medical Technician/Scrubs' AS title, 'https://www.startrekdesignproject.com/symbols/starfleet-medical-technicianscrubs' AS url
  UNION ALL SELECT 'Andorian.png' AS filename, 'Andorian 2150s' AS title, 'https://www.startrekdesignproject.com/symbols/andorian-2150s' AS url
  UNION ALL SELECT 'Orpheus_Mining_Authority_(Informal).png' AS filename, 'Orpheus Mining Authority Informal' AS title, 'https://www.startrekdesignproject.com/symbols/orpheus-mining-authority-informal' AS url
) AS expected
LEFT JOIN badge_info AS actual ON actual.badge_filename = expected.filename
WHERE actual.id IS NULL OR CAST(actual.badge_name AS BINARY) <> CAST(expected.title AS BINARY)
  OR actual.badge_url <> expected.url;
