# 疫苗接种登记管理系统

这是课程演示用的 **SQLite** 本地看板。实际数据库含 **5 张中文表**：`接种人`、`疫苗`、`接种点`、`工作人员`、`接种记录`。其中 `接种记录` 是业务流水表。每表 5～8 个字段，共 34 个字段、4 条 1:n 外键联系。所有测试数据均为模拟信息。

## 启动与登录

下载仓库 ZIP 或离线压缩包后，先解压，再确保电脑已安装 **Python 3.10 或更新版本**并已加入 PATH。在 Windows 中双击 `start_system.bat`，或在本目录执行 `python main.py`。本项目只使用 Python 标准库，不需要 `pip install`。浏览器会打开本地看板；服务只监听 `127.0.0.1`，关闭命令窗口或按 `Ctrl+C` 即停止。仓库 ZIP 首次启动时会从模拟数据在本机创建 `vaccination_registration.sqlite`；离线压缩包则带有构建时的 SQLite 快照。已有的本机数据库不会被覆盖，无需 Navicat。**仅双击 `dashboard/index.html` 无法运行**，因为登录、增删改查依赖本地 Python 后台。

GitHub Pages 的 `docs/` 使用与本地版相同的看板页面、样式和交互，可用演示账号登录，展示搜索、增删改查和统计。Pages 无法运行 Python 与 SQLite，因此在线操作只修改**当前浏览器的演示数据**，不会同步到其他人或本地数据库，也不能用来保存真实接种信息。完整 SQLite 功能须在本地运行。公开的初始演示数据由 `build_pages_demo.py` 生成；脚本会拒绝导出非模拟数据，避免误公开真实资料。

代码仓库：[violetseya/vaccination-registration-system](https://github.com/violetseya/vaccination-registration-system)。进入仓库点击 **Code → Download ZIP**，解压后按上面的启动步骤运行。公开仓库不包含 SQLite 文件或工作人员密码摘要；`initialize_demo_db.py` 会在首次本机启动时为公开演示账号生成新的密码摘要。

发布到 GitHub 后，在仓库的 **Settings → Pages** 中选择 **Deploy from a branch**，分支选 `main`，目录选 `/docs`。发布成功后，Pages 地址通常为 `https://<GitHub 用户名>.github.io/<仓库名>/`。`python build_release.py` 会生成 `release/vaccination-registration-system-offline.zip`，可直接发给需要在自己电脑上运行完整系统的人。

程序启动后首先进入工作人员登录页。课程演示账号如下，密码仅用于本地模拟数据：

| 角色 | 登录账号 | 演示密码 |
| --- | --- | --- |
| 管理员 | `admin` | `AdminDemo2026!` |
| 登记员 | `registrar` | `RegisterDemo2026!` |
| 接种员 | `vax01` 至 `vax10` | `VaxDemo01!` 至 `VaxDemo10!`，数字与账号对应 |

管理员可在“工作人员管理”中新增、查询、修改、删除账号以及重设密码。登录密码至少 10 个字符，数据库只保存带随机盐的 PBKDF2 密码摘要，列表和详情均不返回摘要。停用账号不能登录；系统阻止停用或删除最后一个启用的管理员。已经关联接种记录的工作人员不能删除。

| 角色 | 可操作的数据 |
| --- | --- |
| 管理员 | 查看所有业务数据；维护接种人、疫苗、接种点和工作人员 |
| 登记员 | 查看所有业务数据；维护接种人、疫苗、接种点 |
| 接种员 | 查看所有业务数据；新增接种记录；仅修改、删除由本人账号确认的接种记录 |

接种记录的“接种人员”由后台根据登录会话写入 `vaccinator_id`，前台显示姓名和编号供核对，不能手动填入或改成其他人。后台拒绝客户端伪造接种员编号；数据库也要求新记录对应启用的接种员。实际使用中每人应持有独立账号和密码，不能共用。此项目是本机课程演示，不具备医院生产系统所需的集中身份认证、完整审计、加密部署及个人信息保护措施。

## 看板功能

首页显示接种人、疫苗、接种点、接种记录概况，以及最近记录和疫苗接种排行。五张表的管理页面均可搜索、分页、查看详情；有权限的角色可新增、编辑、删除。管理列表的搜索与分页由 SQLite 后台执行。接种记录表单中的接种人、疫苗、接种点既能展开列表选择，也能按姓名、证件号、电话、名称、地址等关键词搜索；候选结果分批返回。接种员缺少基础资料时，可请管理员或登记员补录。

“第几剂”按同一接种人、同一疫苗的现有记录自动计算，前台不可手动修改，后台拒绝错误剂次；删除只能从该组的最后一剂开始。疫苗批号可以从该疫苗的历史批号中选择，也能手工输入新批号。统计汇总按疫苗计算接种剂次数、去重接种人数，并按剂次数排序，包含尚无接种记录的疫苗。剂次序号仅表示数据库中的登记顺序，不能判断医学上的接种时机、方案或禁忌。

## 数据库设计

表名和 ER 图实体名均使用中文；字段名保留英文，以便 Python 后台和网页接口使用稳定的字段键。ER 图每个属性旁标有中文含义。

| SQLite 表名 | 字段数 | 主键 | 重要约束 |
| --- | ---: | --- | --- |
| `接种人` | 7 | `recipient_id` | `document_type, document_no` 组合唯一 |
| `疫苗` | 7 | `vaccine_id` | `approval_no` 唯一 |
| `接种点` | 6 | `site_id` | `site_name, address` 组合唯一 |
| `工作人员` | 6 | `staff_id` | `username` 唯一；密码存摘要 |
| `接种记录` | 8 | `record_id` | `recipient_id, vaccine_id, dose_no` 组合唯一 |

| 父表主键 | 接种记录外键 | 联系类型 |
| --- | --- | --- |
| `接种人.recipient_id` | `接种记录.recipient_id` | 1:n |
| `疫苗.vaccine_id` | `接种记录.vaccine_id` | 1:n |
| `接种点.site_id` | `接种记录.site_id` | 1:n |
| `工作人员.staff_id` | `接种记录.vaccinator_id` | 1:n |

四个外键均非空。每条接种记录必须引用真实存在的四个父表行；已被引用的父表行不能删除。`schema.sql` 是完整建表语句，`ER图.md` 是可编辑 Mermaid 图，`ER图.svg` 是可打开或插入报告的矢量图，二者与实际建库结构相符。

示例数据库初始包含接种人 10 行、疫苗 10 行、接种点 10 行、工作人员 12 行、接种记录 21 行；后续在看板中新增的数据会使当前行数增加。原四表数据库在迁移前已备份为 `backups/before_staff_2026-12-08.sqlite`；21 条原记录完整保留。公开版用 `initialize_demo_db.py` 和 `docs/demo_data.json` 生成模拟数据库。`migrate_to_chinese_staff.py` 仅用于旧四表数据库的一次性迁移，不要对当前五表数据库再运行。

## 验证与程序结构

在本目录执行：

```powershell
python verify_db.py
python -m unittest -v test_system.py test_web.py
node test_frontend.cjs
node test_pages_demo.cjs
```

`verify_db.py` 检查中文表名、字段、主键、外键、行数、ER 图和完整性约束。两个 Python 测试脚本在临时数据库副本上验证五表 CRUD、统计、登录、角色权限和接种员身份绑定，不修改当前数据库。首次运行测试前先启动一次系统以创建本机 SQLite。Node 前台检查脚本验证身份字段只读与操作按钮权限，Pages 检查脚本验证在线演示接口和页面一致性。`python generate_er.py` 可按实际数据库结构重新生成 SVG。

网页前台在 `dashboard/`，由 `web_server.py` 提供本地页面和 JSON 接口；`backend.py` 负责 SQLite 连接、数据校验、五表增删改查和统计。网页不能直接下载数据库文件。每次 SQLite 连接都会启用 `PRAGMA foreign_keys = ON`。
