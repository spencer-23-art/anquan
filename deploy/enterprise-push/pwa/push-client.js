const api = "/push/v1";

export async function request(method, path, body) {
  const response = await fetch(api + path, {
    method, cache: "no-store", credentials: "same-origin",
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    const error = new Error(response.status === 401 ? "设备未绑定或凭据已失效" : "请求未完成，请重试");
    error.status = response.status;
    throw error;
  }
  return response.json();
}

function applicationServerKey(value) {
  const base64 = value.replace(/-/g, "+").replace(/_/g, "/");
  const padded = base64.padEnd(Math.ceil(base64.length / 4) * 4, "=");
  return Uint8Array.from(atob(padded), (char) => char.charCodeAt(0));
}

export class PushClient {
  constructor(registration, session) {
    this.registration = registration;
    this.session = session;
  }

  async enable() {
    if (Notification.permission === "denied") throw new Error("请在系统或浏览器设置中启用通知");
    const manager = this.registration.pushManager;
    const current = this.subscription;
    const subscription = current || await manager.subscribe({
      userVisibleOnly: true, applicationServerKey: applicationServerKey(this.session.vapidPublicKey),
    });
    try {
      await request("POST", "/subscription", subscription.toJSON());
      this.subscription = subscription;
    } catch (error) {
      if (!current) await subscription.unsubscribe().catch(() => {});
      throw error;
    }
  }

  async renew() {
    const subscription = await this.registration.pushManager.getSubscription();
    this.subscription = subscription;
    if (subscription && Notification.permission === "granted") {
      await request("POST", "/subscription", subscription.toJSON());
    }
  }

  async disable() {
    await request("DELETE", "/subscription");
    const current = await this.registration.pushManager.getSubscription();
    if (current) await current.unsubscribe().catch(() => {});
    this.subscription = null;
  }
}

export async function setBadge(unread) {
  if (typeof navigator.setAppBadge === "function") await navigator.setAppBadge(unread).catch(() => {});
}

export async function demoWorker() {
  const base = new URL("/enterprise-push/", location.origin);
  const workerUrl = new URL("sw.js", base);
  const existing = await navigator.serviceWorker.getRegistration(base.href);
  let registration = existing?.scope === base.href ? existing : null;
  if (registration && [registration.active, registration.waiting, registration.installing]
    .some((worker) => worker && worker.scriptURL !== workerUrl.href)) {
    throw new Error("已有不同的 Service Worker，请在原脚本内接入推送处理器。");
  }
  registration ||= await navigator.serviceWorker.register(workerUrl, {
    scope: base.pathname, updateViaCache: "none",
  });
  for (let attempt = 0; attempt < 80; attempt++) {
    if (registration.active?.state === "activated") return registration;
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  throw new Error("Service Worker 启动超时");
}
