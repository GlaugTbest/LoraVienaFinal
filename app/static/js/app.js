const el = (id) => document.getElementById(id);
const qs = (selector) => document.querySelector(selector);
const qsa = (selector) => Array.from(document.querySelectorAll(selector));

const state = {
  chartRange: 30,
  chartBuffer: { labels: [], temps: [] },
  chartCanvas: null,
  chartContext: null,
  alertCount: 0,
  toastTimer: null,
  sse: null,
  bootstrap: readBootstrap(),
  activeView: "dashboard",
};

function readBootstrap() {
  const node = el("bootstrap-data");
  if (!node) return {};
  try {
    return JSON.parse(node.textContent || "{}");
  } catch (_) {
    return {};
  }
}

const api = {
  async get(url) {
    const response = await fetch(url, {
      cache: "no-store",
      headers: { "X-Requested-With": "LoRaDash" },
    });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    return response.json();
  },

  async send(url, method, body) {
    const response = await fetch(url, {
      method,
      cache: "no-store",
      headers: { "Content-Type": "application/json", "X-Requested-With": "LoRaDash" },
      body: body ? JSON.stringify(body) : undefined,
    });
    if (!response.ok) {
      const text = await response.text();
      throw new Error(text || `HTTP ${response.status}`);
    }
    return response.status === 204 ? {} : response.json();
  },
};

function tsLabel(value) {
  if (!value) return new Date().toLocaleTimeString("pt-BR");
  const parts = value.split(" ");
  return parts[1] || value;
}

function setText(id, value) {
  const node = el(id);
  if (node) node.textContent = value;
}

function setSerialStatus(serial) {
  const card = el("serial-status");
  if (!card) return;

  const connected = !!serial?.connected;
  card.classList.toggle("connected", connected);
  card.classList.toggle("error", !connected);

  const text = connected ? serial.port : serial?.error || "Desconectado";
  const textNode = card.querySelector(".status-text");
  if (textNode) textNode.textContent = text;
}

function updateCards(record) {
  if (record.temp != null) {
    setText("card-temp", Number(record.temp).toFixed(1));
    setText("card-temp-sub", tsLabel(record.timestamp));
  }

  if (record.rssi != null) {
    setText("card-rssi", `${record.rssi}`);
    const fill = el("rssi-fill");
    if (fill) {
      const pct = Math.max(0, Math.min(100, ((record.rssi + 120) / 70) * 100));
      fill.style.width = `${pct}%`;
    }
  }
}

function updateStats(stats) {
  setText("stat-max", stats?.temp_max ?? "--.-");
  setText("stat-min", stats?.temp_min ?? "--.-");
  setText("stat-avg", stats?.temp_avg ?? "--.-");
  setText("stat-total", stats?.total ?? "--");
}

function updateStatus(status) {
  if (!status) return;
  setSerialStatus(status.serial);
  setText("uptime-display", status.uptime || "--:--:--");
}

function openModal(id) {
  el(id)?.classList.remove("hidden");
}

function closeModal(id) {
  el(id)?.classList.add("hidden");
}

function initChart() {
  state.chartCanvas = el("tempChart");
  if (!state.chartCanvas) return;
  state.chartContext = state.chartCanvas.getContext("2d");
  renderChart();

  const resize = () => {
    const ratio = window.devicePixelRatio || 1;
    const width = state.chartCanvas.clientWidth || 640;
    const height = 280;
    state.chartCanvas.width = Math.round(width * ratio);
    state.chartCanvas.height = Math.round(height * ratio);
    state.chartCanvas.style.height = `${height}px`;
    state.chartContext.setTransform(ratio, 0, 0, ratio, 0, 0);
    renderChart();
  };

  resize();
  window.addEventListener("resize", resize);
}

function renderChart() {
  const canvas = state.chartCanvas;
  const ctx = state.chartContext;
  if (!canvas || !ctx) return;

  const width = canvas.clientWidth || 640;
  const height = 280;
  const padding = { top: 18, right: 18, bottom: 28, left: 42 };
  const chartWidth = width - padding.left - padding.right;
  const chartHeight = height - padding.top - padding.bottom;
  const values = state.chartBuffer.temps;
  const labels = state.chartBuffer.labels;

  ctx.clearRect(0, 0, width, height);
  ctx.fillStyle = "#10141d";
  ctx.fillRect(0, 0, width, height);

  ctx.strokeStyle = "#202735";
  ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i += 1) {
    const y = padding.top + (chartHeight / 4) * i;
    ctx.beginPath();
    ctx.moveTo(padding.left, y);
    ctx.lineTo(width - padding.right, y);
    ctx.stroke();
  }

  if (!values.length) {
    ctx.fillStyle = "#73809b";
    ctx.font = "13px sans-serif";
    ctx.fillText("Aguardando dados...", padding.left, padding.top + 24);
    return;
  }

  const min = Math.min(...values);
  const max = Math.max(...values);
  const spread = Math.max(1, max - min);

  ctx.strokeStyle = "#00d4ff";
  ctx.lineWidth = 2;
  ctx.beginPath();

  values.forEach((value, index) => {
    const x = padding.left + (chartWidth * index) / Math.max(values.length - 1, 1);
    const y = padding.top + chartHeight - ((value - min) / spread) * chartHeight;
    if (index === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.stroke();

  ctx.strokeStyle = "rgba(0, 212, 255, 0.18)";
  ctx.beginPath();
  values.forEach((value, index) => {
    const x = padding.left + (chartWidth * index) / Math.max(values.length - 1, 1);
    const y = padding.top + chartHeight - ((value - min) / spread) * chartHeight;
    if (index === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.lineTo(padding.left + chartWidth, padding.top + chartHeight);
  ctx.lineTo(padding.left, padding.top + chartHeight);
  ctx.closePath();
  ctx.fillStyle = "rgba(0, 212, 255, 0.08)";
  ctx.fill();

  ctx.fillStyle = "#8f9ab2";
  ctx.font = "11px sans-serif";
  ctx.fillText(`${max.toFixed(1)} C`, 8, padding.top + 4);
  ctx.fillText(`${min.toFixed(1)} C`, 8, padding.top + chartHeight);

  const lastLabel = labels[labels.length - 1];
  const firstLabel = labels[0];
  ctx.fillText(firstLabel, padding.left, height - 8);
  const labelWidth = ctx.measureText(lastLabel).width;
  ctx.fillText(lastLabel, width - padding.right - labelWidth, height - 8);
}

function replaceChartData(rows) {
  state.chartBuffer.labels = rows.map((row) => tsLabel(row.timestamp));
  state.chartBuffer.temps = rows.map((row) => Number(row.temp));
  renderChart();
}

function pushPoint(record) {
  const maxPoints = Math.max(20, state.chartRange * 12);
  state.chartBuffer.labels.push(tsLabel(record.timestamp));
  state.chartBuffer.temps.push(Number(record.temp));

  while (state.chartBuffer.labels.length > maxPoints) {
    state.chartBuffer.labels.shift();
    state.chartBuffer.temps.shift();
  }

  renderChart();
}

function showToast(alerts) {
  if (!alerts?.length) return;
  state.alertCount += alerts.length;
  const badge = el("alert-badge");
  if (badge) {
    badge.style.display = "inline";
    badge.textContent = `${state.alertCount}`;
  }

  const toast = el("alert-toast");
  if (!toast) return;
  toast.textContent = alerts.map((alert) => alert.mensagem).join(" | ");
  toast.classList.remove("hidden");
  clearTimeout(state.toastTimer);
  state.toastTimer = window.setTimeout(() => toast.classList.add("hidden"), 5500);
}

async function loadBootstrap() {
  if (Object.keys(state.bootstrap || {}).length) {
    hydrateBootstrap(state.bootstrap);
    return;
  }

  try {
    state.bootstrap = await api.get("/api/bootstrap");
    hydrateBootstrap(state.bootstrap);
  } catch (_) {
    updateStatus({ serial: { connected: false, error: "Falha ao carregar" } });
  }
}

function hydrateBootstrap(payload) {
  updateCards(payload.latest || {});
  updateStats(payload.stats || {});
  updateStatus(payload.status || {});

  const config = payload.alert_config || {};
  if (el("cfg-temp-min")) el("cfg-temp-min").value = config.temp_min ?? "";
  if (el("cfg-temp-max")) el("cfg-temp-max").value = config.temp_max ?? "";
  if (el("cfg-ph-min")) el("cfg-ph-min").value = config.ph_min ?? "";
  if (el("cfg-ph-max")) el("cfg-ph-max").value = config.ph_max ?? "";
  if (el("cfg-enabled")) el("cfg-enabled").checked = !!config.enabled;
}

async function loadChartHistory() {
  try {
    const hours = Math.max(1, Math.ceil(state.chartRange / 60));
    const response = await api.get(`/api/history?limit=${state.chartRange * 12}&hours=${hours}`);
    replaceChartData(response.data || []);
  } catch (_) {
    replaceChartData([]);
  }
}

async function loadStats() {
  try {
    const stats = await api.get("/api/stats?hours=24");
    updateStats(stats);
  } catch (_) {}
}

async function pollStatus() {
  try {
    updateStatus(await api.get("/api/status"));
  } catch (_) {}
}

async function loadHistory() {
  const body = el("history-body");
  if (!body) return;
  body.innerHTML = '<tr><td colspan="5" class="loading-cell">Carregando...</td></tr>';

  try {
    const response = await api.get("/api/history?limit=100");
    const rows = response.data || [];

    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="5" class="loading-cell">Nenhuma leitura ainda.</td></tr>';
      setText("history-count", "0 registros");
      return;
    }

    body.innerHTML = rows
      .slice()
      .reverse()
      .map(
        (row) => `
          <tr>
            <td>${row.id}</td>
            <td>${row.timestamp}</td>
            <td>${Number(row.temp).toFixed(2)}</td>
            <td>${Number(row.ph).toFixed(4)}</td>
            <td>${row.rssi}</td>
          </tr>
        `
      )
      .join("");
    setText("history-count", `${rows.length} registros`);
  } catch (error) {
    body.innerHTML = `<tr><td colspan="5" class="loading-cell">${error.message}</td></tr>`;
  }
}

async function loadAlertHistory() {
  const list = el("alert-list");
  if (!list) return;
  list.innerHTML = '<div class="loading-cell">Carregando...</div>';

  try {
    const response = await api.get("/api/alerts/history?limit=50");
    const rows = response.data || [];
    state.alertCount = rows.length;
    const badge = el("alert-badge");
    if (badge) {
      badge.style.display = rows.length ? "inline" : "none";
      badge.textContent = `${rows.length}`;
    }
    if (!rows.length) {
      list.innerHTML = '<div class="loading-cell">Nenhum alerta registrado.</div>';
      return;
    }

    list.innerHTML = rows
      .map(
        (row) => `
          <div class="alert-item">
            <div class="alert-item-time">${row.timestamp}</div>
            <div class="alert-item-msg">${row.mensagem}</div>
            <div class="alert-item-tipo">${row.tipo}</div>
          </div>
        `
      )
      .join("");
  } catch (error) {
    list.innerHTML = `<div class="loading-cell">${error.message}</div>`;
  }
}

async function loadConfig() {
  try {
    hydrateBootstrap({ alert_config: await api.get("/api/alerts/config") });
  } catch (_) {}
}

function buildRegistrosMarkup(registros) {
  if (!registros.length) {
    return '<div class="loading-cell">Nenhum registro ainda.</div>';
  }

  return registros
    .map((registro) => {
      const valores = (registro.valores || [])
        .map(
          (item) => `
            <div class="reg-valor-item">
              <div class="reg-valor-nome">${item.nome}</div>
              <div>
                <span class="reg-valor-num">${Number(item.valor).toLocaleString("pt-BR", { maximumFractionDigits: 4 })}</span>
                <span class="reg-valor-unit">${item.unidade || ""}</span>
              </div>
            </div>
          `
        )
        .join("");

      return `
        <div class="reg-card" data-id="${registro.id}">
          <div class="reg-card-header">
            <div class="reg-card-meta">
              <span class="reg-card-ts">${registro.timestamp}</span>
              ${registro.responsavel ? `<span class="reg-card-resp">${registro.responsavel}</span>` : ""}
              ${registro.observacao ? `<span class="reg-card-obs">${registro.observacao}</span>` : ""}
            </div>
            <div class="reg-card-actions">
              <span class="reg-card-count">${(registro.valores || []).length} parametro(s)</span>
              <button class="btn-delete" title="Excluir">X</button>
              <span class="reg-toggle-icon">v</span>
            </div>
          </div>
          <div class="reg-card-body">
            <div class="reg-valores-grid">${valores || '<em style="color:var(--text3)">Sem valores</em>'}</div>
          </div>
        </div>
      `;
    })
    .join("");
}

async function loadRegistros() {
  const list = el("reg-list");
  if (!list) return;

  list.innerHTML = '<div class="loading-cell">Carregando...</div>';
  const hours = el("reg-filter-range")?.value || "";

  try {
    const query = hours ? `&hours=${hours}` : "";
    const response = await api.get(`/api/registros?limit=100${query}`);
    list.innerHTML = buildRegistrosMarkup(response.data || []);

    qsa(".reg-card").forEach((card) => {
      card.querySelector(".reg-card-header")?.addEventListener("click", (event) => {
        if (event.target.closest(".btn-delete")) return;
        card.classList.toggle("open");
      });

      card.querySelector(".btn-delete")?.addEventListener("click", async () => {
        if (!window.confirm("Excluir este registro?")) return;
        try {
          await api.send(`/api/registros/${card.dataset.id}`, "DELETE");
          card.remove();
        } catch (error) {
          window.alert(error.message);
        }
      });
    });
  } catch (error) {
    list.innerHTML = `<div class="loading-cell">${error.message}</div>`;
  }
}

async function loadParametros() {
  const list = el("param-list");
  if (!list) return;

  list.innerHTML = '<div class="loading-cell">Carregando...</div>';
  try {
    const response = await api.get("/api/parametros");
    const rows = response.data || [];
    if (!rows.length) {
      list.innerHTML = '<div class="loading-cell">Nenhum parametro cadastrado.</div>';
      return;
    }

    list.innerHTML = rows
      .map(
        (row) => `
          <div class="param-item ${row.ativo ? "" : "inativo"}">
            <div class="param-item-info">
              <span class="param-item-nome">${row.nome}</span>
              <span class="param-item-meta">
                ${row.unidade ? `Unidade: <strong>${row.unidade}</strong>` : "Sem unidade"}
                ${row.descricao ? ` | ${row.descricao}` : ""}
                ${row.ativo ? "" : " | inativo"}
              </span>
            </div>
            <div class="param-item-actions">
              <button class="btn-edit" data-id="${row.id}">Editar</button>
              <button class="btn-delete" data-id="${row.id}" ${row.ativo ? "" : "disabled"}>X</button>
            </div>
          </div>
        `
      )
      .join("");

    rows.forEach((row) => {
      qs(`.btn-edit[data-id="${row.id}"]`)?.addEventListener("click", () => {
        setText("modal-param-title", "Editar Parametro");
        el("param-edit-id").value = row.id;
        el("param-nome").value = row.nome;
        el("param-unidade").value = row.unidade || "";
        el("param-descricao").value = row.descricao || "";
        openModal("modal-parametro");
      });

      qs(`.btn-delete[data-id="${row.id}"]`)?.addEventListener("click", async () => {
        if (!window.confirm(`Desativar "${row.nome}"?`)) return;
        await api.send(`/api/parametros/${row.id}`, "DELETE");
        loadParametros();
      });
    });
  } catch (error) {
    list.innerHTML = `<div class="loading-cell">${error.message}</div>`;
  }
}

async function openNovoRegistro() {
  el("reg-responsavel").value = "";
  el("reg-observacao").value = "";
  el("reg-campos").innerHTML = '<div class="loading-cell">Carregando parametros...</div>';
  openModal("modal-registro");

  try {
    const response = await api.get("/api/parametros?ativos=true");
    const rows = response.data || [];
    if (!rows.length) {
      el("reg-campos").innerHTML = '<div class="loading-cell">Nenhum parametro ativo.</div>';
      return;
    }

    el("reg-campos").innerHTML = rows
      .map(
        (row) => `
          <div class="param-row">
            <div>
              <div class="param-row-name">${row.nome}</div>
              <div class="param-row-unit">${row.unidade || "-"}</div>
            </div>
            <input type="number" step="any" placeholder="-" id="pval-${row.id}" autocomplete="off" />
            <input type="checkbox" id="pchk-${row.id}" data-pid="${row.id}" />
          </div>
        `
      )
      .join("");

    rows.forEach((row) => {
      el(`pval-${row.id}`)?.addEventListener("input", (event) => {
        const checkbox = el(`pchk-${row.id}`);
        if (checkbox) checkbox.checked = !!event.target.value.trim();
      });
    });
  } catch (error) {
    el("reg-campos").innerHTML = `<div class="loading-cell">${error.message}</div>`;
  }
}

async function saveRegistro() {
  const valores = qsa('#reg-campos input[type="checkbox"]:checked')
    .map((checkbox) => {
      const input = el(`pval-${checkbox.dataset.pid}`);
      const value = Number.parseFloat(input?.value ?? "");
      if (Number.isNaN(value)) return null;
      return { parametro_id: Number.parseInt(checkbox.dataset.pid, 10), valor: value };
    })
    .filter(Boolean);

  if (!valores.length) {
    window.alert("Preencha pelo menos um valor.");
    return;
  }

  const button = el("btn-salvar-registro");
  button.disabled = true;
  button.textContent = "Salvando...";

  try {
    await api.send("/api/registros", "POST", {
      responsavel: el("reg-responsavel").value.trim(),
      observacao: el("reg-observacao").value.trim(),
      valores,
    });
    closeModal("modal-registro");
    loadRegistros();
  } catch (error) {
    window.alert(error.message);
  } finally {
    button.disabled = false;
    button.textContent = "Salvar Registro";
  }
}

async function saveParametro() {
  const nome = el("param-nome").value.trim();
  if (!nome) {
    window.alert("O nome e obrigatorio.");
    return;
  }

  const id = el("param-edit-id").value;
  const button = el("btn-salvar-parametro");
  button.disabled = true;
  button.textContent = "Salvando...";

  try {
    await api.send(id ? `/api/parametros/${id}` : "/api/parametros", id ? "PUT" : "POST", {
      nome,
      unidade: el("param-unidade").value.trim(),
      descricao: el("param-descricao").value.trim(),
      ativo: true,
    });
    closeModal("modal-parametro");
    loadParametros();
  } catch (error) {
    window.alert(error.message);
  } finally {
    button.disabled = false;
    button.textContent = "Salvar";
  }
}

async function saveConfig() {
  const parseNumber = (id) => {
    const value = Number.parseFloat(el(id).value);
    return Number.isNaN(value) ? null : value;
  };

  const indicator = el("save-status");
  try {
    await api.send("/api/alerts/config", "POST", {
      temp_min: parseNumber("cfg-temp-min"),
      temp_max: parseNumber("cfg-temp-max"),
      ph_min: parseNumber("cfg-ph-min"),
      ph_max: parseNumber("cfg-ph-max"),
      enabled: !!el("cfg-enabled").checked,
    });
    indicator.textContent = "Salvo com sucesso";
  } catch (error) {
    indicator.textContent = error.message;
  }

  window.setTimeout(() => {
    indicator.textContent = "";
  }, 2500);
}

function injectClearAlertsButton() {
  const header = qs("#view-alertas .view-header");
  if (!header || el("btn-clear-alerts")) return;

  const button = document.createElement("button");
  button.id = "btn-clear-alerts";
  button.className = "btn btn--ghost";
  button.textContent = "Limpar alertas";
  button.addEventListener("click", async () => {
    if (!window.confirm("Apagar o historico de alertas?")) return;
    await api.send("/api/alerts/history", "DELETE");
    state.alertCount = 0;
    const badge = el("alert-badge");
    if (badge) {
      badge.style.display = "none";
      badge.textContent = "0";
    }
    loadAlertHistory();
  });
  header.appendChild(button);
}

function setupNavigation() {
  qsa(".nav-item").forEach((item) => {
    item.addEventListener("click", (event) => {
      event.preventDefault();
      const view = item.dataset.view;
      state.activeView = view;
      qsa(".nav-item").forEach((node) => node.classList.remove("active"));
      qsa(".view").forEach((node) => node.classList.remove("active"));
      item.classList.add("active");
      el(`view-${view}`)?.classList.add("active");

      if (view === "historico") loadHistory();
      if (view === "alertas") {
        injectClearAlertsButton();
        loadAlertHistory();
      }
      if (view === "config") loadConfig();
      if (view === "registros") loadRegistros();
    });
  });

  qsa(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      qsa(".tab").forEach((node) => node.classList.remove("active"));
      qsa(".tab-content").forEach((node) => node.classList.remove("active"));
      tab.classList.add("active");
      el(tab.dataset.tab)?.classList.add("active");

      if (tab.dataset.tab === "tab-registros") loadRegistros();
      if (tab.dataset.tab === "tab-parametros") loadParametros();
    });
  });
}

function setupActions() {
  qsa(".btn-range").forEach((button) => {
    button.addEventListener("click", () => {
      qsa(".btn-range").forEach((node) => node.classList.remove("active"));
      button.classList.add("active");
      state.chartRange = Number.parseInt(button.dataset.range, 10);
      loadChartHistory();
    });
  });

  el("btn-load-more")?.addEventListener("click", loadHistory);
  el("btn-export")?.addEventListener("click", () => {
    const hours = el("export-range").value;
    window.location.href = `/api/export/csv${hours ? `?hours=${hours}` : ""}`;
  });

  el("btn-export-registros")?.addEventListener("click", () => {
    const hours = el("reg-filter-range").value;
    window.location.href = `/api/registros/export/csv${hours ? `?hours=${hours}` : ""}`;
  });

  el("reg-filter-range")?.addEventListener("change", loadRegistros);
  el("btn-save-config")?.addEventListener("click", saveConfig);
  el("btn-novo-registro")?.addEventListener("click", openNovoRegistro);
  el("btn-salvar-registro")?.addEventListener("click", saveRegistro);
  el("btn-close-registro")?.addEventListener("click", () => closeModal("modal-registro"));
  el("btn-cancel-registro")?.addEventListener("click", () => closeModal("modal-registro"));
  el("modal-registro")?.addEventListener("click", (event) => {
    if (event.target === el("modal-registro")) closeModal("modal-registro");
  });

  el("btn-novo-parametro")?.addEventListener("click", () => {
    setText("modal-param-title", "Novo Parametro");
    el("param-edit-id").value = "";
    el("param-nome").value = "";
    el("param-unidade").value = "";
    el("param-descricao").value = "";
    openModal("modal-parametro");
  });

  el("btn-salvar-parametro")?.addEventListener("click", saveParametro);
  el("btn-close-parametro")?.addEventListener("click", () => closeModal("modal-parametro"));
  el("btn-cancel-parametro")?.addEventListener("click", () => closeModal("modal-parametro"));
  el("modal-parametro")?.addEventListener("click", (event) => {
    if (event.target === el("modal-parametro")) closeModal("modal-parametro");
  });
}

function startSSE() {
  if (state.sse) {
    state.sse.close();
  }

  state.sse = new EventSource("/api/stream");
  state.sse.onmessage = (event) => {
    try {
      const payload = JSON.parse(event.data);
      updateCards(payload);
      if (payload.temp != null) pushPoint(payload);
      if (payload.alerts?.length) showToast(payload.alerts);
      if (state.activeView === "historico") loadHistory();
      if (state.activeView === "alertas" || payload.alerts?.length) loadAlertHistory();
      loadStats();
    } catch (_) {}
  };

  state.sse.onerror = () => {
    updateStatus({ serial: { connected: false, error: "Reconectando..." } });
    state.sse?.close();
    state.sse = null;
    window.setTimeout(startSSE, 4000);
  };
}

document.addEventListener("DOMContentLoaded", async () => {
  setupNavigation();
  setupActions();
  initChart();
  await loadBootstrap();
  await loadChartHistory();
  startSSE();
  window.setInterval(loadStats, 30000);
  window.setInterval(pollStatus, 10000);
});
