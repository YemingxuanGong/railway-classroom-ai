"""读取第一阶段健康接口，并把服务状态显示在首页。"""

const statusPill = document.querySelector("#service-status");
const serviceDetail = document.querySelector("#service-detail");
const documentTitle = document.querySelector("#document-title");

function setOffline(message) {
  statusPill.textContent = "连接失败";
  statusPill.className = "status-pill offline";
  serviceDetail.textContent = message;
  documentTitle.textContent = "未能确认";
}

async function refreshHealth() {
  try {
    const response = await fetch("/api/health", { headers: { Accept: "application/json" } });
    if (!response.ok) {
      throw new Error(`服务返回 ${response.status}`);
    }

    const health = await response.json();
    if (health.status !== "ok" || !health.demo_document?.loaded) {
      throw new Error("返回内容不完整");
    }

    statusPill.textContent = "运行正常";
    statusPill.className = "status-pill online";
    serviceDetail.textContent = "/api/health 已响应";
    documentTitle.textContent = `${health.demo_document.title}（已载入）`;
  } catch (error) {
    const reason = error instanceof Error ? error.message : "未知错误";
    setOffline(`请确认后端已经启动：${reason}`);
  }
}

refreshHealth();
