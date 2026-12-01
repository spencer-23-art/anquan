import { demoWorker, PushClient, request, setBadge } from "./push-client.js";

const byId = (id) => document.getElementById(id);
const login = byId("login");
const controls = byId("controls");
const subscribe = byId("subscribe");
const unsubscribe = byId("unsubscribe");
const status = byId("status");
const native = window.EnterpriseNative;
const appleMobile = /iPhone|iPad|iPod/.test(navigator.userAgent) ||
  (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const standalone = navigator.standalone === true || matchMedia("(display-mode: standalone)").matches;
const installRequired = appleMobile && !standalone;
const selected = new URL(location.href).searchParams.get("message");
const selectedTask = new URL(location.href).searchParams.get("task");
let webClient;
let refreshing = false;
let operation = false;

function taskLink(click) {
  try {
    if (typeof click !== "string" || !click.startsWith("/enterprise-push/")) return;
    const url = new URL(click, location.origin);
    const ids = url.searchParams.getAll("task");
    if (url.origin !== location.origin || url.pathname !== "/enterprise-push/" ||
        ids.length !== 1 || !/^[1-9][0-9]{0,15}$/.test(ids[0]) || !Number.isSafeInteger(Number(ids[0]))) return;
    const link = document.createElement("a");
    link.href = "/anquan/dashboard?task=" + ids[0];
    link.textContent = "打开任务";
    return { id: ids[0], link };
  } catch {
    return;
  }
}

function render(inbox) {
  if (!inbox || !Array.isArray(inbox.messages)) return;
  byId("inbox").hidden = false;
  byId("unread").textContent = inbox.unread + " 未读";
  byId("empty").hidden = inbox.messages.length !== 0;
  const items = inbox.messages.map((message) => {
    const item = document.createElement("li");
    const title = document.createElement("strong");
    const body = document.createElement("p");
    title.textContent = message.title || "企业通知";
    body.textContent = message.message;
    item.append(title, body);
    const task = taskLink(message.click);
    if (message.id === selected || (task && task.id === selectedTask)) item.dataset.selected = "";
    if (task) item.append(task.link);
    if (message.unread) {
      item.dataset.unread = "";
      const button = document.createElement("button");
      button.type = "button";
      button.className = "secondary";
      button.textContent = "标为已读";
      button.setAttribute("aria-label", "标为已读：" + title.textContent);
      button.addEventListener("click", () => run(async () => {
        if (native) native.postMessage(JSON.stringify({ op: "read", id: message.id }));
        else {
          await request("POST", "/read", { ids: [message.id] });
          await refresh();
          byId("refresh").focus();
        }
      }));
      item.append(button);
    }
    return item;
  });
  byId("messages").replaceChildren(...items);
}

async function refresh() {
  if (native) {
    native.postMessage(JSON.stringify({ op: "inbox" }));
    return;
  }
  if (refreshing || controls.hidden) return;
  refreshing = true;
  try {
    const data = await request("GET", "/inbox");
    render(data);
    await setBadge(data.unread);
  } finally {
    refreshing = false;
  }
}

async function run(action) {
  if (operation) return;
  operation = true;
  try {
    await action();
  } catch (error) {
    if (error.status === 401) {
      webClient = undefined;
      controls.hidden = true;
      byId("inbox").hidden = true;
      byId("messages").replaceChildren();
      login.hidden = installRequired;
      await setBadge(0);
    }
    status.textContent = error.message;
  } finally {
    operation = false;
  }
}

async function session() {
  const sessionInfo = await request("GET", "/session");
  login.hidden = true;
  controls.hidden = false;
  byId("logout").hidden = false;
  status.textContent = "设备已绑定";
  await refresh();

  const workerSupported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  if (!workerSupported || installRequired) {
    status.textContent = "此窗口可阅读消息。请在支持 Web Push 的应用窗口中开启通知。";
    return;
  }
  webClient = new PushClient(await demoWorker(), sessionInfo);
  subscribe.hidden = false;
  unsubscribe.hidden = false;
  await webClient.renew();
}

login.addEventListener("submit", (event) => {
  event.preventDefault();
  run(async () => {
    const field = byId("device-key");
    const deviceKey = field.value.trim();
    field.value = "";
    await request("POST", "/login", { deviceKey });
    await session();
  });
});
subscribe.addEventListener("click", () => run(async () => {
  await webClient.enable();
  status.textContent = "通知已开启";
}));
unsubscribe.addEventListener("click", () => run(async () => {
  await webClient.disable();
  status.textContent = "通知已关闭";
}));
byId("logout").addEventListener("click", () => run(async () => {
  if (webClient) await webClient.disable();
  else await request("DELETE", "/subscription");
  await request("POST", "/logout", {});
  await setBadge(0);
  location.reload();
}));
byId("refresh").addEventListener("click", () => run(refresh));
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") run(refresh);
});

if (native) {
  login.hidden = true;
  controls.hidden = false;
  byId("install-help").hidden = true;
  native.onmessage = (event) => {
    const reply = JSON.parse(event.data);
    if (reply.error) status.textContent = reply.error;
    else if (reply.inbox) {
      render(reply.inbox);
      status.textContent = reply.inbox.offline ? "当前显示本机缓存" : "";
    }
  };
  run(refresh);
} else {
  byId("install-help").hidden = !installRequired;
  navigator.serviceWorker?.addEventListener("message", (event) => {
    if (event.data?.type === "enterprise-push") run(refresh);
  });
  run(async () => {
    try {
      await session();
    } catch (error) {
      if (error.status !== 401) throw error;
      login.hidden = installRequired;
      await setBadge(0);
    }
  });
}
