const form = document.querySelector("#teacher-register-form");
const emailInput = document.querySelector("#register-email");
const inviteCodeInput = document.querySelector("#register-invite-code");
const passwordInput = document.querySelector("#register-password");
const confirmInput = document.querySelector("#register-password-confirm");
const submitButton = document.querySelector("#register-submit");
const statusLine = document.querySelector("#register-status");
const organizationLine = document.querySelector("#registration-org");

function setStatus(message, tone = "") {
  statusLine.textContent = message;
  if (tone) statusLine.dataset.tone = tone;
  else delete statusLine.dataset.tone;
}

async function readJson(response) {
  const payload = await response.json();
  if (!response.ok) {
    const detail = typeof payload.detail === "string"
      ? payload.detail
      : payload.detail?.[0]?.msg || `请求失败 ${response.status}`;
    throw new Error(detail);
  }
  return payload;
}

async function loadRegistrationInfo() {
  try {
    const response = await fetch("/api/staff/auth/registration-info", {
      headers: { Accept: "application/json" },
    });
    const info = await readJson(response);
    if (!info.enabled) {
      organizationLine.textContent = "当前暂未开放教师自助注册";
      form.querySelectorAll("input, button").forEach((control) => {
        control.disabled = true;
      });
      setStatus("请联系机构负责人创建账号或稍后再试。", "error");
      return;
    }
    organizationLine.textContent = `注册后加入：${info.org_name} · 需要学校邀请码`;
  } catch (error) {
    organizationLine.textContent = "无法读取注册配置";
    submitButton.disabled = true;
    setStatus(error.message, "error");
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (passwordInput.value !== confirmInput.value) {
    setStatus("两次输入的密码不一致", "error");
    confirmInput.focus();
    return;
  }

  submitButton.disabled = true;
  setStatus("正在创建教师账号…");
  try {
    const response = await fetch("/api/staff/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({
        email: emailInput.value,
        invite_code: inviteCodeInput.value,
        password: passwordInput.value,
      }),
    });
    const result = await readJson(response);
    form.reset();
    setStatus(`${result.message}。初始角色：${result.role}。`, "success");
  } catch (error) {
    setStatus(error.message, "error");
  } finally {
    submitButton.disabled = false;
  }
});

loadRegistrationInfo();
