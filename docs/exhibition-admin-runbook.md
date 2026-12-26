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

1. 以审核员登录，在“资料来源”中创建一条已审核来源。
2. 切换到编辑账号，在“新建展项草稿”中填写展区 ID、slug 和标题。
3. 用返回的版本 ID 在“内容版本”中填写四个模式的标题和正文，绑定来源 ID，保存草稿。
4. 点击“提交审核”。
5. 切换到审核员账号，在“审核发布”中填写版本 ID 和审核意见，点击“审核发布”。

## 5. 撤回与恢复

- 审核员只能撤回当前发布版本，并填写撤回原因。
- 编辑可以把已发布、已被替代或已撤回版本恢复为新草稿；恢复操作不会修改历史版本。

## 6. 备份

使用数据库自己的备份命令。SQLite 可直接复制 `data/platform.db`，PostgreSQL 使用管理平台的定时备份和恢复能力。恢复后重新执行 `alembic upgrade head` 检查结构一致。
