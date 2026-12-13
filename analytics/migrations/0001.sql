-- Only keyed hashes and aggregate counts are stored. No IPs, URLs, or memo data.
CREATE TABLE visitors (
  visitor_hash TEXT PRIMARY KEY,
  first_day TEXT NOT NULL,
  last_seen TEXT NOT NULL
);
CREATE INDEX visitors_expiry ON visitors(last_seen);
CREATE TABLE events (
  event_hash TEXT PRIMARY KEY,
  received_at TEXT NOT NULL,
  processed INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX events_expiry ON events(received_at);
CREATE TABLE period_totals (
  period TEXT PRIMARY KEY,
  start_day TEXT NOT NULL,
  end_day TEXT NOT NULL,
  opens INTEGER NOT NULL DEFAULT 0,
  browsers INTEGER NOT NULL DEFAULT 0,
  new_browsers INTEGER NOT NULL DEFAULT 0,
  returning_browsers INTEGER NOT NULL DEFAULT 0,
  last_event_at TEXT NOT NULL
);
CREATE TABLE period_members (
  period TEXT NOT NULL,
  visitor_hash TEXT NOT NULL,
  is_new INTEGER NOT NULL CHECK(is_new IN (0, 1)),
  expires_day TEXT NOT NULL,
  PRIMARY KEY (period, visitor_hash)
);
CREATE INDEX members_expiry ON period_members(expires_day);
CREATE TRIGGER count_new_member AFTER INSERT ON period_members BEGIN
  UPDATE period_totals SET browsers = browsers + 1,
    new_browsers = new_browsers + NEW.is_new,
    returning_browsers = returning_browsers + 1 - NEW.is_new
  WHERE period = NEW.period;
END;
