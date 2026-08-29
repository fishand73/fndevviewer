"use strict";

const configuredBase = document.documentElement.getAttribute("data-app-base");
const BASE_PATH = configuredBase === null ? "/app/fndevviewer" : configuredBase.replace(/\/$/, "");

const state = {
  snapshot: null,
  mode: "usb",
  selectedId: null,
  expanded: new Set(),
  query: "",
};

const $ = (id) => document.getElementById(id);
const elements = {
  tree: $("deviceTree"),
  treeScroll: $("treeScroll"),
  loading: $("loadingState"),
  liveStatus: $("liveStatus"),
  refresh: $("refreshButton"),
  search: $("searchInput"),
  warnings: $("warnings"),
  emptyDetail: $("emptyDetail"),
  detailContent: $("detailContent"),
  toast: $("toast"),
};

const detailLabels = {
  usb: {
    identity: [
      ["位置", "location"], ["厂商 ID", "vendorId"], ["产品 ID", "productId"],
      ["设备类别", "className"], ["类别代码", "deviceClass"], ["制造商", "manufacturer"],
      ["产品名称", "product"], ["序列号", "serial", true],
    ],
    connection: [
      ["USB 版本", "usbVersion"], ["当前速度", "speed", false, " Mbps"],
      ["总线号", "busNumber"], ["设备号", "deviceNumber"], ["最大功耗", "maxPower"],
      ["可移除", "removable"], ["已授权", "authorized"], ["内核驱动", "driver"],
    ],
  },
  pci: {
    identity: [
      ["PCI 地址", "location"], ["厂商 ID", "vendorId"], ["设备 ID", "deviceId"],
      ["设备类别", "className"], ["类别代码", "classCode"], ["修订版本", "revision"],
      ["子系统厂商", "subsystemVendorId"], ["子系统设备", "subsystemDeviceId"],
    ],
    connection: [
      ["当前链路速率", "currentLinkSpeed"], ["当前链路宽度", "currentLinkWidth", false, " lanes"],
      ["最大链路速率", "maxLinkSpeed"], ["最大链路宽度", "maxLinkWidth", false, " lanes"],
      ["内核驱动", "driver"], ["IRQ", "irq"], ["NUMA 节点", "numaNode"],
      ["IOMMU 组", "iommuGroup"], ["电源状态", "powerState"],
    ],
  },
};

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>'"]/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;",
  })[char]);
}

function highlight(value, query) {
  const text = String(value ?? "");
  if (!query) return escapeHtml(text);
  const index = text.toLocaleLowerCase().indexOf(query.toLocaleLowerCase());
  if (index < 0) return escapeHtml(text);
  return `${escapeHtml(text.slice(0, index))}<mark>${escapeHtml(text.slice(index, index + query.length))}</mark>${escapeHtml(text.slice(index + query.length))}`;
}

function flatten(nodes, output = []) {
  for (const node of nodes || []) {
    output.push(node);
    flatten(node.children, output);
  }
  return output;
}

function findNode(nodes, id) {
  for (const node of nodes || []) {
    if (node.id === id) return node;
    const child = findNode(node.children, id);
    if (child) return child;
  }
  return null;
}

function searchableText(node) {
  const values = [node.label, node.subtitle, node.location, node.vendorId, node.productId,
    node.deviceId, node.driver, node.className, node.serial];
  return values.filter(Boolean).join(" ").toLocaleLowerCase();
}

function filteredTree(nodes, query) {
  if (!query) return nodes || [];
  const normalized = query.toLocaleLowerCase();
  return (nodes || []).flatMap((node) => {
    const children = filteredTree(node.children, query);
    if (searchableText(node).includes(normalized) || children.length) {
      state.expanded.add(node.id);
      return [{ ...node, children }];
    }
    return [];
  });
}

function nodeIcon(node) {
  if (node.nodeType === "root-hub") return "⌘";
  if (node.nodeType === "bridge") return "⇥";
  if (state.mode === "usb") {
    if (node.deviceClass === "08") return "▰";
    if (node.deviceClass === "09") return "⌘";
    return "⌯";
  }
  if ((node.classCode || "").startsWith("02")) return "⌁";
  if ((node.classCode || "").startsWith("03")) return "◫";
  if ((node.classCode || "").startsWith("01")) return "▰";
  return "▦";
}

function renderNode(node) {
  const li = document.createElement("li");
  li.className = `tree-node ${node.nodeType || "device"}${state.expanded.has(node.id) ? " expanded" : ""}`;
  li.dataset.id = node.id;
  li.setAttribute("role", "treeitem");
  li.setAttribute("aria-expanded", node.children?.length ? String(state.expanded.has(node.id)) : "false");

  const row = document.createElement("button");
  row.type = "button";
  row.className = `node-row${state.selectedId === node.id ? " selected" : ""}`;
  row.innerHTML = `
    <span class="disclosure ${node.children?.length ? "" : "leaf"}" aria-hidden="true">▶</span>
    <span class="node-icon" aria-hidden="true">${nodeIcon(node)}</span>
    <span class="node-copy"><strong>${highlight(node.label, state.query)}</strong><span>${highlight(node.subtitle || node.className || "未知设备", state.query)}</span></span>
    <code class="node-location">${highlight(node.location, state.query)}</code>`;
  row.addEventListener("click", (event) => {
    if (event.target.closest(".disclosure") && node.children?.length) {
      toggleExpanded(node.id);
      return;
    }
    state.selectedId = node.id;
    if (node.children?.length) state.expanded.add(node.id);
    renderTree();
    renderDetails(node);
  });
  row.addEventListener("dblclick", () => node.children?.length && toggleExpanded(node.id));
  li.appendChild(row);

  if (node.children?.length) {
    const childList = document.createElement("ul");
    childList.setAttribute("role", "group");
    node.children.forEach((child) => childList.appendChild(renderNode(child)));
    li.appendChild(childList);
  }
  return li;
}

function toggleExpanded(id) {
  state.expanded.has(id) ? state.expanded.delete(id) : state.expanded.add(id);
  renderTree();
}

function renderTree() {
  if (!state.snapshot) return;
  elements.tree.innerHTML = "";
  elements.tree.className = `device-tree mode-${state.mode}`;
  const nodes = filteredTree(state.snapshot[state.mode], state.query);
  nodes.forEach((node) => elements.tree.appendChild(renderNode(node)));
  const count = flatten(nodes).length;
  $("visibleCount").textContent = `${count} 个节点`;
  $("treeTitle").textContent = state.mode === "usb" ? "USB 拓扑" : "PCI / PCIe 拓扑";
  if (!count) {
    const empty = document.createElement("div");
    empty.className = "empty-tree";
    empty.innerHTML = `<p>没有找到匹配的硬件</p><span>请尝试其他关键词或刷新设备列表</span>`;
    elements.tree.appendChild(empty);
  }
}

function propertyGrid(items) {
  const available = items.filter(([, key]) => {
    const node = currentNode();
    return node && node[key] !== "" && node[key] !== null && node[key] !== undefined;
  });
  if (!available.length) return "";
  const node = currentNode();
  return `<div class="property-grid">${available.map(([label, key, wide, suffix = ""]) => `
    <div class="property${wide ? " wide" : ""}">
      <span>${escapeHtml(label)}</span><strong>${escapeHtml(node[key])}${escapeHtml(suffix)}</strong>
    </div>`).join("")}</div>`;
}

function currentNode() {
  if (!state.snapshot || !state.selectedId) return null;
  return findNode(state.snapshot[state.mode], state.selectedId);
}

function renderDetails(node) {
  if (!node) {
    elements.emptyDetail.classList.remove("hidden");
    elements.detailContent.classList.add("hidden");
    return;
  }
  elements.emptyDetail.classList.add("hidden");
  elements.detailContent.classList.remove("hidden");
  $("detailAvatar").textContent = nodeIcon(node);
  $("detailKind").textContent = state.mode === "usb" ? (node.nodeType === "root-hub" ? "USB ROOT HUB" : "USB DEVICE") : (node.nodeType === "bridge" ? "PCIe BRIDGE" : "PCI / PCIe DEVICE");
  $("detailName").textContent = node.label || "未知设备";
  $("detailSubtitle").textContent = node.subtitle || node.className || node.location;

  const badges = [node.location, node.driver ? `驱动 ${node.driver}` : "未绑定驱动"];
  if (state.mode === "usb" && node.speed) badges.push(`${node.speed} Mbps`);
  if (state.mode === "pci" && node.currentLinkSpeed) badges.push(`${node.currentLinkSpeed}${node.currentLinkWidth ? ` ×${node.currentLinkWidth}` : ""}`);
  $("detailBadges").innerHTML = badges.map((badge, index) => `<span class="badge${index === 1 && node.driver ? " driver" : ""}">${escapeHtml(badge)}</span>`).join("");

  const labels = detailLabels[state.mode];
  let sections = `<section class="detail-section"><h3 class="section-title">设备标识</h3>${propertyGrid(labels.identity)}</section>`;
  sections += `<section class="detail-section"><h3 class="section-title">连接与驱动</h3>${propertyGrid(labels.connection)}</section>`;
  if (node.interfaces?.length) {
    sections += `<section class="detail-section"><h3 class="section-title">USB 接口 · ${node.interfaces.length}</h3><div class="interface-list">${node.interfaces.map((item) => `
      <div class="interface-card"><div class="interface-top"><strong>${escapeHtml(item.name || item.className)}</strong><code>${escapeHtml(item.location)}</code></div>
      <div class="interface-meta">Class ${escapeHtml(item.classCode)} · Sub ${escapeHtml(item.subclass)} · Protocol ${escapeHtml(item.protocol)}${item.driver ? ` · ${escapeHtml(item.driver)}` : ""}</div></div>`).join("")}</div></section>`;
  }
  if (node.sysfsPath || node.modalias) {
    const advanced = [];
    if (node.sysfsPath) advanced.push(["sysfs 路径", "sysfsPath", true]);
    if (node.modalias) advanced.push(["模块别名", "modalias", true]);
    sections += `<section class="detail-section"><h3 class="section-title">高级信息</h3>${propertyGrid(advanced)}</section>`;
  }
  $("detailSections").innerHTML = sections;
}

function renderSummary(snapshot) {
  $("hostname").textContent = snapshot.system.hostname || "fnOS";
  $("systemMeta").textContent = `${snapshot.system.architecture || "—"} · Linux ${snapshot.system.kernel || "—"} · ${snapshot.system.cpuCount || "—"} 线程`;
  $("usbCount").textContent = snapshot.summary.usbDevices;
  $("pciCount").textContent = snapshot.summary.pciDevices;
  $("driverCount").textContent = snapshot.summary.drivers;
  $("usbBadge").textContent = snapshot.summary.usbDevices;
  $("pciBadge").textContent = snapshot.summary.pciDevices;
  const date = new Date(snapshot.generatedAt);
  $("scanTime").textContent = Number.isNaN(date.getTime()) ? "刚刚" : date.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  elements.warnings.innerHTML = (snapshot.warnings || []).map((message) => `<div class="warning">⚠ ${escapeHtml(message)}</div>`).join("");
}

function setStatus(kind, text) {
  elements.liveStatus.className = `live-status ${kind}`;
  elements.liveStatus.querySelector("span").textContent = text;
}

async function loadHardware(force = false) {
  elements.refresh.disabled = true;
  elements.refresh.classList.add("loading");
  setStatus("", "正在读取");
  if (!state.snapshot) elements.loading.classList.remove("hidden");
  try {
    const response = await fetch(`${BASE_PATH}/api/hardware${force ? "?refresh=1" : ""}`, {
      headers: { "Accept": "application/json" }, cache: "no-store",
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(payload.message || `请求失败 (${response.status})`);
    state.snapshot = payload;
    state.expanded.clear();
    [payload.usb, payload.pci].forEach((roots) => (roots || []).forEach((node) => {
      state.expanded.add(node.id);
      (node.children || []).filter((child) => child.nodeType === "bridge" || child.nodeType === "root-hub").forEach((child) => state.expanded.add(child.id));
    }));
    elements.loading.classList.add("hidden");
    renderSummary(payload);
    renderTree();
    const selected = currentNode();
    selected ? renderDetails(selected) : renderDetails(null);
    setStatus("ready", "读取完成");
    if (force) showToast("硬件信息已刷新");
  } catch (error) {
    elements.loading.innerHTML = `<div class="empty-tree"><p>无法读取硬件信息</p><span>${escapeHtml(error.message)}</span></div>`;
    elements.loading.classList.remove("hidden");
    setStatus("error", "读取失败");
  } finally {
    elements.refresh.disabled = false;
    elements.refresh.classList.remove("loading");
  }
}

function switchMode(mode) {
  if (state.mode === mode) return;
  state.mode = mode;
  state.selectedId = null;
  document.querySelectorAll(".tab").forEach((tab) => {
    const active = tab.dataset.mode === mode;
    tab.classList.toggle("active", active);
    tab.setAttribute("aria-selected", String(active));
  });
  renderDetails(null);
  renderTree();
}

function showToast(message) {
  elements.toast.textContent = message;
  elements.toast.classList.add("show");
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => elements.toast.classList.remove("show"), 1800);
}

document.querySelectorAll(".tab").forEach((tab) => tab.addEventListener("click", () => switchMode(tab.dataset.mode)));
document.querySelector(".tree-panel").addEventListener("wheel", (event) => {
  const scroller = elements.treeScroll;
  if (scroller.scrollHeight <= scroller.clientHeight || event.deltaY === 0) return;
  const previous = scroller.scrollTop;
  scroller.scrollTop += event.deltaY;
  if (scroller.scrollTop !== previous) event.preventDefault();
}, { passive: false });
elements.refresh.addEventListener("click", () => loadHardware(true));
elements.search.addEventListener("input", (event) => { state.query = event.target.value.trim(); renderTree(); });
$("expandButton").addEventListener("click", () => {
  flatten(state.snapshot?.[state.mode] || []).forEach((node) => node.children?.length && state.expanded.add(node.id));
  renderTree();
});
$("collapseButton").addEventListener("click", () => { state.expanded.clear(); renderTree(); });
$("exportButton").addEventListener("click", () => {
  if (!state.snapshot) return;
  const blob = new Blob([JSON.stringify(state.snapshot, null, 2)], { type: "application/json" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = `fndevviewer-${new Date().toISOString().replace(/[:.]/g, "-")}.json`;
  link.click();
  URL.revokeObjectURL(link.href);
  showToast("硬件快照已导出");
});
$("copyButton").addEventListener("click", async () => {
  const node = currentNode();
  if (!node) return;
  try {
    await navigator.clipboard.writeText(JSON.stringify(node, null, 2));
    showToast("设备信息已复制");
  } catch (_) {
    showToast("浏览器未允许访问剪贴板");
  }
});
document.addEventListener("keydown", (event) => {
  if (event.key === "/" && document.activeElement !== elements.search) {
    event.preventDefault(); elements.search.focus();
  }
  if (event.key === "Escape" && document.activeElement === elements.search) {
    elements.search.value = ""; state.query = ""; elements.search.blur(); renderTree();
  }
});

loadHardware();
