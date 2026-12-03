-- WL10: each frame's Layout on Wall frames: 'portrait' or 'landscape' holds that layout
-- whatever the screen says; NULL follows the screen's shape (the default).
ALTER TABLE wall_devices ADD COLUMN layout TEXT;
