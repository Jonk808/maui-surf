CREATE TABLE IF NOT EXISTS report (
  id TEXT PRIMARY KEY, spot TEXT NOT NULL, time TEXT NOT NULL, face_ft REAL NOT NULL,
  label TEXT, quality INTEGER, note TEXT, received TEXT NOT NULL, ip_hash TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS report_ip ON report(ip_hash, received);
CREATE TABLE IF NOT EXISTS submission (url TEXT PRIMARY KEY, spot TEXT, received TEXT NOT NULL, ip_hash TEXT NOT NULL);
