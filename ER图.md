# 疫苗接种登记管理系统 ER 图

以下实体名与 SQLite 数据表名完全相同。英文属性名是数据库实际字段名，双引号中的中文是字段含义。`接种记录` 是业务流水表。`||--o{` 表示父表一行对应零至多条接种记录，接种记录必须对应父表恰好一行，即 **1:n**。

```mermaid
erDiagram
    接种人 ||--o{ 接种记录 : "接受接种 (1:n)"
    疫苗 ||--o{ 接种记录 : "用于接种 (1:n)"
    接种点 ||--o{ 接种记录 : "实施地点 (1:n)"
    工作人员 ||--o{ 接种记录 : "接种员确认 (1:n)"

    接种人 {
        INTEGER recipient_id PK "接种人编号"
        TEXT full_name "姓名"
        TEXT document_type "证件类型"
        TEXT document_no "证件号码"
        TEXT birth_date "出生日期"
        TEXT gender "性别"
        TEXT contact_phone "联系电话"
    }

    疫苗 {
        INTEGER vaccine_id PK "疫苗编号"
        TEXT vaccine_name "疫苗名称"
        TEXT manufacturer "生产企业"
        TEXT vaccine_type "疫苗类型"
        TEXT approval_no "批准文号"
        INTEGER standard_doses "标准剂次数"
        TEXT status "状态"
    }

    接种点 {
        INTEGER site_id PK "接种点编号"
        TEXT site_name "接种点名称"
        TEXT district "所属区县"
        TEXT address "详细地址"
        TEXT contact_phone "联系电话"
        TEXT status "状态"
    }

    工作人员 {
        INTEGER staff_id PK "工作人员编号"
        TEXT username "登录账号"
        TEXT full_name "姓名"
        TEXT role "角色：管理员/接种员"
        TEXT status "状态"
    }

    接种记录 {
        INTEGER record_id PK "记录编号"
        INTEGER recipient_id FK "接种人编号"
        INTEGER vaccine_id FK "疫苗编号"
        INTEGER site_id FK "接种点编号"
        INTEGER dose_no "第几剂"
        TEXT batch_no "疫苗批号"
        TEXT vaccinated_at "接种时间"
        INTEGER vaccinator_id FK "接种人员编号"
    }
```

`工作人员.role` 只允许“管理员”或“接种员”。管理员维护疫苗、接种点和工作人员；两类账号都可维护接种人。只有角色为“接种员”且状态为“启用”的账号能写入新的接种记录。登录账号由工作人员编号补足三位生成，如编号 1 对应 `001`。`vaccinator_id` 由当前演示登录账号确定，不允许在表单中手工指定；演示登录不校验密码，不能证明操作者本人身份。
