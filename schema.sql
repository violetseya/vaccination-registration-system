-- SQLite 3：五张中文名称的数据表；字段名保留稳定的程序接口名称。
PRAGMA foreign_keys = ON;
BEGIN TRANSACTION;

CREATE TABLE "接种人" (
    recipient_id  INTEGER PRIMARY KEY,
    full_name     TEXT NOT NULL CHECK (length(trim(full_name)) > 0),
    document_type TEXT NOT NULL CHECK (document_type IN ('居民身份证', '护照', '其他证件')),
    document_no   TEXT NOT NULL CHECK (length(trim(document_no)) > 0),
    birth_date    TEXT NOT NULL,
    gender        TEXT NOT NULL CHECK (gender IN ('男', '女', '其他', '未说明')),
    contact_phone TEXT NOT NULL CHECK (length(trim(contact_phone)) > 0),
    UNIQUE (document_type, document_no)
);

CREATE TABLE "疫苗" (
    vaccine_id     INTEGER PRIMARY KEY,
    vaccine_name   TEXT NOT NULL CHECK (length(trim(vaccine_name)) > 0),
    manufacturer   TEXT NOT NULL CHECK (length(trim(manufacturer)) > 0),
    vaccine_type   TEXT NOT NULL CHECK (length(trim(vaccine_type)) > 0),
    approval_no    TEXT NOT NULL UNIQUE,
    standard_doses INTEGER NOT NULL CHECK (standard_doses >= 1),
    status         TEXT NOT NULL DEFAULT '启用' CHECK (status IN ('启用', '停用'))
);

CREATE TABLE "接种点" (
    site_id       INTEGER PRIMARY KEY,
    site_name     TEXT NOT NULL CHECK (length(trim(site_name)) > 0),
    district      TEXT NOT NULL CHECK (length(trim(district)) > 0),
    address       TEXT NOT NULL CHECK (length(trim(address)) > 0),
    contact_phone TEXT NOT NULL CHECK (length(trim(contact_phone)) > 0),
    status        TEXT NOT NULL DEFAULT '启用' CHECK (status IN ('启用', '停用')),
    UNIQUE (site_name, address)
);

CREATE TABLE "工作人员" (
    staff_id      INTEGER PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE CHECK (length(trim(username)) >= 3),
    full_name     TEXT NOT NULL CHECK (length(trim(full_name)) > 0),
    role          TEXT NOT NULL CHECK (role IN ('管理员', '登记员', '接种员')),
    password_hash TEXT NOT NULL CHECK (length(password_hash) > 20),
    status        TEXT NOT NULL DEFAULT '启用' CHECK (status IN ('启用', '停用'))
);

CREATE TABLE "接种记录" (
    record_id       INTEGER PRIMARY KEY,
    recipient_id    INTEGER NOT NULL,
    vaccine_id      INTEGER NOT NULL,
    site_id         INTEGER NOT NULL,
    dose_no         INTEGER NOT NULL CHECK (dose_no >= 1),
    batch_no        TEXT NOT NULL CHECK (length(trim(batch_no)) > 0),
    vaccinated_at   TEXT NOT NULL,
    vaccinator_id   INTEGER NOT NULL,
    FOREIGN KEY (recipient_id) REFERENCES "接种人"(recipient_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (vaccine_id) REFERENCES "疫苗"(vaccine_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (site_id) REFERENCES "接种点"(site_id)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY (vaccinator_id) REFERENCES "工作人员"(staff_id)
        ON UPDATE CASCADE ON DELETE RESTRICT
);

CREATE INDEX idx_records_recipient_time ON "接种记录" (recipient_id, vaccinated_at);
CREATE UNIQUE INDEX idx_records_recipient_vaccine_dose ON "接种记录" (recipient_id, vaccine_id, dose_no);
CREATE INDEX idx_records_vaccine ON "接种记录" (vaccine_id);
CREATE INDEX idx_records_site_time ON "接种记录" (site_id, vaccinated_at);
CREATE INDEX idx_records_vaccinator ON "接种记录" (vaccinator_id);

CREATE TRIGGER validate_vaccinator_insert BEFORE INSERT ON "接种记录"
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM "工作人员" WHERE staff_id = NEW.vaccinator_id
          AND role = '接种员' AND status = '启用'
    ) THEN RAISE(ABORT, '接种人员账号无效或未启用') END;
END;

CREATE TRIGGER validate_vaccinator_change BEFORE UPDATE OF vaccinator_id ON "接种记录"
WHEN NEW.vaccinator_id <> OLD.vaccinator_id
BEGIN
    SELECT RAISE(ABORT, '接种人员身份不可更改');
END;

COMMIT;
