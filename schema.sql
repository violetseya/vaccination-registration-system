-- SQLite 3：五张数据表和全部字段均使用中文名称。
PRAGMA foreign_keys = ON;
BEGIN TRANSACTION;

CREATE TABLE "接种人" (
    "接种人ID" INTEGER PRIMARY KEY,
    "姓名" TEXT NOT NULL CHECK (length(trim("姓名")) > 0),
    "证件类型" TEXT NOT NULL CHECK ("证件类型" IN ('居民身份证', '护照', '其他证件')),
    "证件号码" TEXT NOT NULL CHECK (length(trim("证件号码")) > 0),
    "出生日期" TEXT NOT NULL,
    "性别" TEXT NOT NULL CHECK ("性别" IN ('男', '女', '其他', '未说明')),
    "联系电话" TEXT NOT NULL CHECK (length(trim("联系电话")) > 0),
    UNIQUE ("证件类型", "证件号码")
);

CREATE TABLE "疫苗" (
    "疫苗ID" INTEGER PRIMARY KEY,
    "疫苗名称" TEXT NOT NULL CHECK (length(trim("疫苗名称")) > 0),
    "生产企业" TEXT NOT NULL CHECK (length(trim("生产企业")) > 0),
    "疫苗类型" TEXT NOT NULL CHECK (length(trim("疫苗类型")) > 0),
    "批准文号" TEXT NOT NULL UNIQUE,
    "标准剂次" INTEGER NOT NULL CHECK ("标准剂次" >= 1),
    "状态" TEXT NOT NULL DEFAULT '启用' CHECK ("状态" IN ('启用', '停用'))
);

CREATE TABLE "接种点" (
    "接种点ID" INTEGER PRIMARY KEY,
    "接种点名称" TEXT NOT NULL CHECK (length(trim("接种点名称")) > 0),
    "所属区县" TEXT NOT NULL CHECK (length(trim("所属区县")) > 0),
    "详细地址" TEXT NOT NULL CHECK (length(trim("详细地址")) > 0),
    "联系电话" TEXT NOT NULL CHECK (length(trim("联系电话")) > 0),
    "状态" TEXT NOT NULL DEFAULT '启用' CHECK ("状态" IN ('启用', '停用')),
    UNIQUE ("接种点名称", "详细地址")
);

CREATE TABLE "工作人员" (
    "工作人员ID" INTEGER PRIMARY KEY AUTOINCREMENT,
    "登录账号" TEXT NOT NULL UNIQUE CHECK ("登录账号" = printf('%03d', "工作人员ID")),
    "姓名" TEXT NOT NULL CHECK (length(trim("姓名")) > 0),
    "角色" TEXT NOT NULL CHECK ("角色" IN ('管理员', '接种员')),
    "状态" TEXT NOT NULL DEFAULT '启用' CHECK ("状态" IN ('启用', '停用'))
);

CREATE TABLE "接种记录" (
    "接种记录ID" INTEGER PRIMARY KEY,
    "接种人ID" INTEGER NOT NULL,
    "疫苗ID" INTEGER NOT NULL,
    "接种点ID" INTEGER NOT NULL,
    "剂次" INTEGER NOT NULL CHECK ("剂次" >= 1),
    "疫苗批号" TEXT NOT NULL CHECK (length(trim("疫苗批号")) > 0),
    "接种时间" TEXT NOT NULL,
    "接种人员ID" INTEGER NOT NULL,
    FOREIGN KEY ("接种人ID") REFERENCES "接种人"("接种人ID")
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY ("疫苗ID") REFERENCES "疫苗"("疫苗ID")
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY ("接种点ID") REFERENCES "接种点"("接种点ID")
        ON UPDATE CASCADE ON DELETE RESTRICT,
    FOREIGN KEY ("接种人员ID") REFERENCES "工作人员"("工作人员ID")
        ON UPDATE CASCADE ON DELETE RESTRICT
);

CREATE INDEX idx_records_recipient_time ON "接种记录" ("接种人ID", "接种时间");
CREATE UNIQUE INDEX idx_records_recipient_vaccine_dose ON "接种记录" ("接种人ID", "疫苗ID", "剂次");
CREATE INDEX idx_records_vaccine ON "接种记录" ("疫苗ID");
CREATE INDEX idx_records_site_time ON "接种记录" ("接种点ID", "接种时间");
CREATE INDEX idx_records_vaccinator ON "接种记录" ("接种人员ID");

CREATE TRIGGER validate_vaccinator_insert BEFORE INSERT ON "接种记录"
BEGIN
    SELECT CASE WHEN NOT EXISTS (
        SELECT 1 FROM "工作人员" WHERE "工作人员ID" = NEW."接种人员ID"
          AND "角色" = '接种员' AND "状态" = '启用'
    ) THEN RAISE(ABORT, '接种人员账号无效或未启用') END;
END;

CREATE TRIGGER validate_vaccinator_change BEFORE UPDATE OF "接种人员ID" ON "接种记录"
WHEN NEW."接种人员ID" <> OLD."接种人员ID"
BEGIN
    SELECT RAISE(ABORT, '接种人员身份不可更改');
END;

COMMIT;
