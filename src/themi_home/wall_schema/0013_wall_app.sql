-- AP2: which version of the Themi app a frame shows the wall in; NULL in a browser.
ALTER TABLE wall_devices ADD COLUMN app_version TEXT;
