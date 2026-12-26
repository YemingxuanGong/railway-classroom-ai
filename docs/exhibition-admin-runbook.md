# 展馆内容工作区运行手册

## 1. 初始化数据库

在项目根目录执行：

```powershell
python -m alembic upgrade head
```

如果本地没有 `DATABASE_URL`，默认使用 SQLite 文件 `data/platform.db`。生产环境必须设置 PostgreSQL 连接字符串。

## 2. 创建机构和工作人员

下面的命令会通过交互提示输入密码，密码不会出现在命令行或日志中。

```powershell
python -m app.platform.cli create-org --slug hunan-demo --name "湖南铁路装备科普虚拟展"
python -m app.platform.cli create-staff --email editor@example.invalid
python -m app.platform.cli create-staff --email reviewer@example.invalid
python -m app.platform.cli assign-role --email editor@example.invalid --org hunan-demo --role editor
python -m app.platform.cli assign-role --email reviewer@example.invalid --org hunan-demo --role reviewer
```

## 3. 打开工作区

启动服务后访问 `http://127.0.0.1:8000/admin`。工作区只调用 `/api/staff/*`，不包含模型密钥。

## 4. 发布一条展项讲解

1. 以审核员登录，在“资料来源”中录入来源标题、发布机构、链接、日期和权利依据，新增一条已审核来源。
2. 切换到编辑账号，在“展馆与展区”中先创建或选择展馆，再创建或选择所属展区。
3. 在“展项”中选择所属展区，填写展项标识和名称，点击“创建展项草稿”。
4. 在“内容版本”的当前展项选择器中选择刚创建的展项，再从**内容版本选择器**中选择草稿。
5. 填写大众速览、学生学习、深入学习和教师版四个模式的标题、正文与推荐问题。
6. 在“已审核来源”区域勾选已审核来源，点击保存草稿，再点击“提交审核”。
7. 切换到审核员账号，依次选择展馆、展区、展项，并在内容版本选择器中选择待审核版本。
8. 填写审核意见，点击“审核发布”。编辑账号不能批准自己提交的版本。

## 5. 撤回与恢复

- 审核员选择展馆、展区、展项后，在内容版本选择器中选中当前发布版本，填写撤回原因并点击“撤回”。
- 编辑可以在内容版本选择器中选择已发布、已被替代或已撤回版本，再点击“恢复为新草稿”；恢复操作不会修改历史版本。

## 6. 备份

使用数据库自己的备份命令。SQLite 可直接复制 `data/platform.db`，PostgreSQL 使用管理平台的定时备份和恢复能力。恢复后重新执行 `alembic upgrade head` 检查结构一致。
