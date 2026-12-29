# 铁路小课堂 Android 应用

这是“铁路小课堂”的 Android WebView 客户端，直接连接已部署的线上系统：

- 学生与访客入口：`https://railway-classroom-ai.onrender.com/`
- 教师入口：`https://railway-classroom-ai.onrender.com/admin`

## 已实现

- 独立应用图标与 Android 12+ 系统启动页。
- 品牌启动画面及学生、教师两个入口。
- 教师登录、注册与内容管理统一进入 `/admin`。
- Render 冷启动提示：首次连接时显示服务唤醒说明，18 秒后更新等待提示，120 秒后提供重新加载建议。
- 网络错误、HTTP 错误和证书错误时显示可重试页面。
- WebView 在点击入口后按需创建；腾讯应用宝 Androws 等缺少系统 WebView 的兼容容器不会在启动阶段崩溃，会改为调用可用浏览器。
- HTTPS 固定为线上域名；其他外部链接交给系统浏览器。
- 仅申请 `INTERNET` 和 `ACCESS_NETWORK_STATE` 权限，不读取通讯录、位置、相机或存储。
- 不包含模型密钥、教师邀请码或 Render 密钥。
- 保留网页端 Cookie 和本地存储，使教师登录和研学任务功能可以正常使用。

## 构建

需要 JDK 17 和 Android SDK 35。在 Windows PowerShell 中进入本目录：

```powershell
$env:JAVA_HOME = "JDK 17 路径"
$env:ANDROID_HOME = "Android SDK 路径"
.\gradlew.bat assembleDebug
```

生成的安装包位于：

```text
app/build/outputs/apk/debug/app-debug.apk
```

当前 `1.0.2` 演示包使用 Android Debug 签名，可以直接安装测试。正式应用商店发布前，应创建并妥善保存自己的发布密钥，再生成签名的 AAB/APK。
