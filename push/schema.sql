CREATE TABLE IF NOT EXISTS subs (
  endpoint TEXT PRIMARY KEY,
  p256dh   TEXT NOT NULL,
  auth     TEXT NOT NULL,
  ids      TEXT NOT NULL,   -- JSON com os produtos favoritos
  notified TEXT NOT NULL    -- última coleta já avisada (ou já vista na inscrição)
);
