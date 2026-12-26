/**
 * UHPPOTE Access Control Lovelace Card & Admin Console
 * Zero-dependency ES module bundled directly with the uhppote integration.
 *
 * Custom elements:
 *   - uhppote-door-card
 *   - uhppote-door-card-editor
 */

const CARD_TAG = "uhppote-door-card";
const EDITOR_TAG = "uhppote-door-card-editor";

const DOOR_MODES = [
  { value: "controlled", label: "Controlled" },
  { value: "normally_open", label: "Normally Open" },
  { value: "normally_closed", label: "Normally Closed" },
];

const DEFAULT_END_DATE = "2029-12-31";

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function todayIsoDate() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function formatTimestamp(ts) {
  if (!ts) return "Unknown time";
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return String(ts);
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function formatRelative(ts) {
  if (!ts) return "";
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return String(ts);
  const diffSec = Math.round((Date.now() - d.getTime()) / 1000);
  if (diffSec < 0) return formatTimestamp(ts);
  if (diffSec < 60) return `${diffSec}s ago`;
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m ago`;
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}h ago`;
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function modeLabel(mode) {
  const found = DOOR_MODES.find((m) => m.value === mode);
  return found ? found.label : mode || "Controlled";
}

function summarizeCardDoors(onControllers, controllersMeta) {
  const entries = Object.entries(onControllers || {});
  if (!entries.length) return `<span class="chip chip-warn">Not on any controller</span>`;
  const metaMap = new Map((controllersMeta || []).map((c) => [String(c.serial), c]));
  return entries
    .map(([serial, info]) => {
      const meta = metaMap.get(String(serial));
      const label = meta ? meta.name : `SN ${serial}`;
      const doors = Array.isArray(info.doors) ? info.doors : [];
      const enabled = meta && Array.isArray(meta.enabled_doors) ? meta.enabled_doors : [1, 2, 3, 4];
      const active = enabled
        .filter((d) => Number(doors[d - 1]) > 0)
        .map((d) => `D${d}`);
      if (!active.length) {
        return `<span class="chip chip-muted">${escapeHtml(label)}: none</span>`;
      }
      return `<span class="chip">${escapeHtml(label)}: ${escapeHtml(active.join(", "))}</span>`;
    })
    .join(" ");
}

function getCardStyles() {
  return `
    :host {
      display: block;
      --uh-accent: var(--primary-color, #03a9f4);
      --uh-bg: var(--card-background-color, #ffffff);
      --uh-surface: var(--secondary-background-color, #f4f6f8);
      --uh-border: var(--divider-color, rgba(127, 127, 127, 0.22));
      --uh-text: var(--primary-text-color, #212121);
      --uh-muted: var(--secondary-text-color, #6b7280);
      --uh-ok: var(--success-color, #2e7d32);
      --uh-ok-bg: rgba(46, 125, 50, 0.12);
      --uh-warn: var(--warning-color, #ed6c02);
      --uh-warn-bg: rgba(237, 108, 2, 0.14);
      --uh-err: var(--error-color, #d32f2f);
      --uh-err-bg: rgba(211, 47, 47, 0.12);
      --uh-info-bg: rgba(3, 169, 244, 0.12);
      --uh-radius: var(--ha-card-border-radius, 12px);
    }
    * { box-sizing: border-box; }
    ha-card {
      background: var(--uh-bg);
      color: var(--uh-text);
      overflow: hidden;
    }
    .card-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 16px 16px 12px;
      border-bottom: 1px solid var(--uh-border);
      flex-wrap: wrap;
    }
    .header-left {
      display: flex;
      align-items: center;
      gap: 10px;
      min-width: 0;
    }
    .header-icon {
      color: var(--uh-accent);
      --mdc-icon-size: 26px;
    }
    .header-title {
      font-size: 1.12rem;
      font-weight: 600;
      line-height: 1.2;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .header-meta {
      display: flex;
      align-items: center;
      gap: 6px;
      margin-top: 3px;
      flex-wrap: wrap;
    }
    .tab-bar {
      display: inline-flex;
      background: var(--uh-surface);
      border-radius: 10px;
      padding: 3px;
      border: 1px solid var(--uh-border);
      gap: 2px;
    }
    .tab-btn {
      appearance: none;
      border: none;
      background: transparent;
      color: var(--uh-muted);
      font: inherit;
      font-size: 0.85rem;
      font-weight: 500;
      padding: 6px 12px;
      border-radius: 8px;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      transition: background 0.15s, color 0.15s;
    }
    .tab-btn:hover { color: var(--uh-text); }
    .tab-btn.active {
      background: var(--uh-bg);
      color: var(--uh-accent);
      box-shadow: 0 1px 3px rgba(0, 0, 0, 0.14);
    }
    .tab-btn ha-icon { --mdc-icon-size: 17px; }
    .body {
      padding: 14px 16px 16px;
      display: flex;
      flex-direction: column;
      gap: 16px;
    }
    .hidden { display: none !important; }
    .toast {
      margin: 10px 16px 0;
      padding: 8px 12px;
      border-radius: 8px;
      font-size: 0.85rem;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      border: 1px solid transparent;
    }
    .toast-ok { background: var(--uh-ok-bg); color: var(--uh-ok); border-color: rgba(46,125,50,0.3); }
    .toast-warn { background: var(--uh-warn-bg); color: var(--uh-warn); border-color: rgba(237,108,2,0.35); }
    .toast-err { background: var(--uh-err-bg); color: var(--uh-err); border-color: rgba(211,47,47,0.3); }
    .toast-info { background: var(--uh-info-bg); color: var(--uh-accent); border-color: rgba(3,169,244,0.3); }
    .chip {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      font-size: 0.72rem;
      font-weight: 500;
      padding: 2px 8px;
      border-radius: 999px;
      background: var(--uh-surface);
      color: var(--uh-text);
      border: 1px solid var(--uh-border);
      white-space: nowrap;
    }
    .chip-ok { background: var(--uh-ok-bg); color: var(--uh-ok); border-color: transparent; }
    .chip-warn { background: var(--uh-warn-bg); color: var(--uh-warn); border-color: transparent; }
    .chip-err { background: var(--uh-err-bg); color: var(--uh-err); border-color: transparent; }
    .chip-info { background: var(--uh-info-bg); color: var(--uh-accent); border-color: transparent; }
    .chip-muted { color: var(--uh-muted); }
    .btn {
      appearance: none;
      border: 1px solid var(--uh-border);
      background: var(--uh-bg);
      color: var(--uh-text);
      font: inherit;
      font-size: 0.82rem;
      font-weight: 500;
      padding: 6px 10px;
      border-radius: 8px;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 5px;
      white-space: nowrap;
      transition: background 0.15s, border-color 0.15s, opacity 0.15s;
    }
    .btn:hover:not(:disabled) {
      border-color: var(--uh-accent);
      background: var(--uh-surface);
    }
    .btn:disabled { opacity: 0.55; cursor: not-allowed; }
    .btn ha-icon { --mdc-icon-size: 16px; }
    .btn-primary {
      background: var(--uh-accent);
      color: #ffffff;
      border-color: var(--uh-accent);
    }
    .btn-primary:hover:not(:disabled) {
      filter: brightness(0.92);
      background: var(--uh-accent);
    }
    .btn-danger {
      color: var(--uh-err);
      border-color: rgba(211, 47, 47, 0.35);
    }
    .btn-danger:hover:not(:disabled) {
      background: var(--uh-err-bg);
      border-color: var(--uh-err);
    }
    .btn-sm { padding: 4px 8px; font-size: 0.77rem; }
    input, select {
      font: inherit;
      font-size: 0.84rem;
      padding: 6px 8px;
      border-radius: 8px;
      border: 1px solid var(--uh-border);
      background: var(--uh-bg);
      color: var(--uh-text);
      outline: none;
    }
    input:focus, select:focus { border-color: var(--uh-accent); }
    .section-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      flex-wrap: wrap;
      margin-bottom: 10px;
    }
    .section-title {
      font-size: 0.95rem;
      font-weight: 600;
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .section-title ha-icon { --mdc-icon-size: 18px; color: var(--uh-accent); }
    .controller-group {
      border: 1px solid var(--uh-border);
      border-radius: 10px;
      padding: 10px;
      margin-bottom: 10px;
      background: var(--uh-surface);
    }
    .controller-group:last-child { margin-bottom: 0; }
    .controller-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      flex-wrap: wrap;
      margin-bottom: 8px;
      padding: 0 2px;
    }
    .controller-name {
      font-size: 0.9rem;
      font-weight: 600;
      display: flex;
      align-items: center;
      gap: 6px;
      flex-wrap: wrap;
    }
    .controller-sub { font-size: 0.75rem; color: var(--uh-muted); }
    .doors-grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(255px, 1fr));
      gap: 8px;
    }
    .door-card {
      background: var(--uh-bg);
      border: 1px solid var(--uh-border);
      border-radius: 10px;
      padding: 10px 12px;
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .door-card.is-open { border-color: rgba(237, 108, 2, 0.55); }
    .door-top {
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 8px;
    }
    .door-title-wrap {
      display: flex;
      align-items: center;
      gap: 8px;
      min-width: 0;
    }
    .door-icon {
      width: 34px;
      height: 34px;
      border-radius: 8px;
      display: flex;
      align-items: center;
      justify-content: center;
      background: var(--uh-ok-bg);
      color: var(--uh-ok);
      flex-shrink: 0;
    }
    .door-icon.unlocked { background: var(--uh-warn-bg); color: var(--uh-warn); }
    .door-icon.closed-mode { background: var(--uh-err-bg); color: var(--uh-err); }
    .door-icon ha-icon { --mdc-icon-size: 20px; }
    .door-name { font-size: 0.92rem; font-weight: 600; line-height: 1.2; }
    .door-sub { font-size: 0.74rem; color: var(--uh-muted); margin-top: 2px; }
    .door-last {
      font-size: 0.76rem;
      color: var(--uh-muted);
      background: var(--uh-surface);
      padding: 5px 8px;
      border-radius: 6px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
    }
    .door-last-main {
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .door-actions {
      display: flex;
      align-items: center;
      gap: 6px;
      flex-wrap: wrap;
    }
    .door-actions select {
      flex: 1;
      min-width: 110px;
      padding: 4px 6px;
      font-size: 0.78rem;
    }
    .toolbar {
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
      margin-bottom: 10px;
    }
    .toolbar input[type="search"], .toolbar input[type="text"] {
      flex: 1;
      min-width: 140px;
    }
    .pill-group {
      display: inline-flex;
      gap: 4px;
      flex-wrap: wrap;
    }
    .pill {
      appearance: none;
      border: 1px solid var(--uh-border);
      background: var(--uh-surface);
      color: var(--uh-muted);
      font: inherit;
      font-size: 0.76rem;
      font-weight: 500;
      padding: 4px 10px;
      border-radius: 999px;
      cursor: pointer;
    }
    .pill.active {
      background: var(--uh-info-bg);
      color: var(--uh-accent);
      border-color: var(--uh-accent);
    }
    .log-list {
      border: 1px solid var(--uh-border);
      border-radius: 10px;
      overflow: hidden;
      max-height: 430px;
      overflow-y: auto;
    }
    .log-row {
      display: grid;
      grid-template-columns: 30px minmax(0, 1fr) auto;
      gap: 10px;
      align-items: center;
      padding: 8px 12px;
      border-bottom: 1px solid var(--uh-border);
      font-size: 0.83rem;
    }
    .log-row:last-child { border-bottom: none; }
    .log-row:hover { background: var(--uh-surface); }
    .log-icon {
      width: 28px;
      height: 28px;
      border-radius: 7px;
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .log-icon ha-icon { --mdc-icon-size: 17px; }
    .log-icon.swipe_granted { background: var(--uh-ok-bg); color: var(--uh-ok); }
    .log-icon.swipe_denied { background: var(--uh-err-bg); color: var(--uh-err); }
    .log-icon.unlocked { background: var(--uh-warn-bg); color: var(--uh-warn); }
    .log-icon.locked { background: var(--uh-info-bg); color: var(--uh-accent); }
    .log-icon.door_event { background: var(--uh-surface); color: var(--uh-muted); }
    .log-main { min-width: 0; }
    .log-primary {
      display: flex;
      align-items: center;
      gap: 6px;
      flex-wrap: wrap;
      font-weight: 500;
    }
    .log-secondary {
      color: var(--uh-muted);
      font-size: 0.75rem;
      margin-top: 2px;
      display: flex;
      align-items: center;
      gap: 6px;
      flex-wrap: wrap;
    }
    .log-right {
      display: flex;
      flex-direction: column;
      align-items: flex-end;
      gap: 4px;
      text-align: right;
    }
    .log-time { font-size: 0.74rem; color: var(--uh-muted); white-space: nowrap; }
    .log-quick-actions { display: flex; gap: 4px; flex-wrap: wrap; justify-content: flex-end; }
    .subtab-bar {
      display: flex;
      gap: 8px;
      border-bottom: 1px solid var(--uh-border);
      padding-bottom: 10px;
      flex-wrap: wrap;
    }
    .table-wrap {
      border: 1px solid var(--uh-border);
      border-radius: 10px;
      overflow-x: auto;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.83rem;
    }
    th, td {
      padding: 8px 10px;
      text-align: left;
      border-bottom: 1px solid var(--uh-border);
      vertical-align: middle;
    }
    th {
      font-size: 0.74rem;
      text-transform: uppercase;
      letter-spacing: 0.03em;
      color: var(--uh-muted);
      background: var(--uh-surface);
      white-space: nowrap;
    }
    tr:last-child td { border-bottom: none; }
    .row-actions {
      display: flex;
      gap: 4px;
      flex-wrap: nowrap;
      white-space: nowrap;
    }
    .cards-chips {
      display: flex;
      gap: 4px;
      flex-wrap: wrap;
    }
    .empty {
      padding: 20px;
      text-align: center;
      color: var(--uh-muted);
      font-size: 0.86rem;
    }
    .ctrl-panel {
      border: 1px solid var(--uh-border);
      border-radius: 10px;
      padding: 12px;
      margin-bottom: 12px;
      background: var(--uh-surface);
    }
    .ctrl-panel-header {
      display: flex;
      align-items: flex-end;
      justify-content: space-between;
      gap: 10px;
      flex-wrap: wrap;
      margin-bottom: 10px;
    }
    .field {
      display: flex;
      flex-direction: column;
      gap: 4px;
      font-size: 0.78rem;
      color: var(--uh-muted);
    }
    .field label { font-weight: 500; }
    .add-door-bar {
      display: flex;
      align-items: flex-end;
      gap: 8px;
      flex-wrap: wrap;
      margin-top: 10px;
      padding-top: 10px;
      border-top: 1px dashed var(--uh-border);
    }
    .modal-backdrop {
      position: fixed;
      inset: 0;
      background: rgba(0, 0, 0, 0.5);
      display: flex;
      align-items: center;
      justify-content: center;
      z-index: 999;
      padding: 16px;
    }
    .modal {
      background: var(--uh-bg);
      color: var(--uh-text);
      border: 1px solid var(--uh-border);
      border-radius: 14px;
      width: 100%;
      max-width: 560px;
      max-height: 90vh;
      overflow-y: auto;
      box-shadow: 0 12px 36px rgba(0, 0, 0, 0.32);
      padding: 18px;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .modal-title {
      font-size: 1.05rem;
      font-weight: 600;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
    }
    .modal-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 10px;
    }
    .modal-footer {
      display: flex;
      justify-content: flex-end;
      gap: 8px;
      flex-wrap: wrap;
      padding-top: 6px;
      border-top: 1px solid var(--uh-border);
    }
    .perm-box {
      border: 1px solid var(--uh-border);
      border-radius: 8px;
      padding: 10px;
      background: var(--uh-surface);
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .perm-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      flex-wrap: wrap;
      font-weight: 600;
      font-size: 0.85rem;
    }
    .perm-doors {
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
      font-size: 0.82rem;
    }
    .checkbox-label {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      cursor: pointer;
    }
    .scan-list {
      display: flex;
      flex-direction: column;
      gap: 6px;
      max-height: 180px;
      overflow-y: auto;
    }
    .scan-item {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding: 8px 10px;
      border: 1px solid var(--uh-border);
      border-radius: 8px;
      background: var(--uh-surface);
      font-size: 0.82rem;
    }
    @media (max-width: 600px) {
      .log-row { grid-template-columns: 28px minmax(0, 1fr); }
      .log-right { grid-column: 2; align-items: flex-start; text-align: left; }
    }
  `;
}

class UhppoteDoorCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {
      title: "Door Access Control",
      show_admin_tab: true,
      log_limit: 50,
      group_by_controller: true,
      controller_filter: null,
    };
    this._hass = null;
    this._initialized = false;
    this._lastStateFingerprint = "";
    this._unsubs = [];
    this._subscribing = false;
    this._refreshTimer = null;
    this._toastTimer = null;

    this._activeTab = "doors";
    this._manageSubTab = "cards";

    this._overview = null;
    this._activity = [];
    this._logKindFilter = "all";
    this._logDoorFilter = "";
    this._logSearch = "";

    this._cardsData = null;
    this._cardsLoading = false;
    this._cardsFilter = "all";
    this._cardsSearch = "";

    this._modal = null;
    this._scanResults = null;
    this._scanning = false;
    this._busy = false;
  }

  static getConfigElement() {
    return document.createElement(EDITOR_TAG);
  }

  static getStubConfig() {
    return {
      title: "Door Access Control",
      show_admin_tab: true,
      log_limit: 50,
      group_by_controller: true,
    };
  }

  setConfig(config) {
    if (!config || typeof config !== "object") {
      throw new Error("Invalid configuration");
    }
    const filter = config.controller_filter;
    let normalizedFilter = null;
    if (Array.isArray(filter)) {
      normalizedFilter = filter.map((v) => String(v));
    } else if (filter !== undefined && filter !== null && String(filter).trim() !== "") {
      normalizedFilter = [String(filter).trim()];
    }
    this._config = {
      title: config.title || "Door Access Control",
      show_admin_tab: config.show_admin_tab !== false,
      log_limit: Math.max(10, Math.min(500, Number(config.log_limit) || 50)),
      group_by_controller: config.group_by_controller !== false,
      controller_filter: normalizedFilter,
    };
    if (this._initialized) {
      this._renderShell();
      this._updateDoorsSection();
      this._updateLogList();
    }
  }

  getCardSize() {
    return 8;
  }

  getGridOptions() {
    return {
      columns: 12,
      min_columns: 6,
      rows: "auto",
    };
  }

  connectedCallback() {
    if (!this._initialized) {
      this._buildBaseDom();
      this._initialized = true;
    }
    if (this._hass) {
      this._ensureSubscriptions();
      this._loadAll();
    }
  }

  disconnectedCallback() {
    this._clearSubscriptions();
    if (this._refreshTimer) {
      clearTimeout(this._refreshTimer);
      this._refreshTimer = null;
    }
    if (this._toastTimer) {
      clearTimeout(this._toastTimer);
      this._toastTimer = null;
    }
  }

  set hass(hass) {
    const prev = this._hass;
    this._hass = hass;
    if (!this._initialized) {
      this._buildBaseDom();
      this._initialized = true;
    }
    if (!prev) {
      this._ensureSubscriptions();
      this._loadAll();
      return;
    }
    const fp = this._computeFingerprint(hass);
    if (fp !== this._lastStateFingerprint) {
      this._lastStateFingerprint = fp;
      this._updateHeaderMeta();
      if (this._activeTab === "doors" && !this._modal) {
        this._updateDoorsSection();
      }
      this._scheduleOverviewRefresh();
    }
  }

  get _isAdmin() {
    if (this._overview && typeof this._overview.is_admin === "boolean") {
      return this._overview.is_admin;
    }
    return Boolean(this._hass && this._hass.user && this._hass.user.is_admin);
  }

  get _canShowManage() {
    return this._isAdmin && this._config.show_admin_tab;
  }

  _filteredControllers() {
    const list = (this._overview && this._overview.controllers) || [];
    if (!this._config.controller_filter) return list;
    const allowed = new Set(this._config.controller_filter);
    return list.filter((c) => allowed.has(String(c.serial)));
  }

  _computeFingerprint(hass) {
    const parts = [hass.user && hass.user.is_admin ? "1" : "0"];
    const controllers = (this._overview && this._overview.controllers) || [];
    if (controllers.length) {
      for (const ctrl of controllers) {
        for (const door of ctrl.doors || []) {
          if (!door.enabled) continue;
          for (const eid of [door.lock_entity_id, door.mode_entity_id, door.delay_entity_id]) {
            if (eid && hass.states[eid]) {
              const s = hass.states[eid];
              parts.push(`${eid}:${s.state}:${s.last_updated}`);
            }
          }
        }
      }
    } else {
      for (const eid of Object.keys(hass.states)) {
        if (eid.includes("uhppote")) {
          const s = hass.states[eid];
          parts.push(`${eid}:${s.state}`);
        }
      }
    }
    return parts.join("|");
  }

  async _ensureSubscriptions() {
    if (!this._hass || !this._hass.connection || this._subscribing || this._unsubs.length) {
      return;
    }
    this._subscribing = true;
    try {
      const unsubActivity = await this._hass.connection.subscribeEvents(
        () => {
          this._loadActivity();
        },
        "uhppote_activity"
      );
      const unsubSwipe = await this._hass.connection.subscribeEvents(
        () => {
          this._scheduleOverviewRefresh();
          this._loadActivity();
        },
        "uhppote_swipe"
      );
      this._unsubs.push(unsubActivity, unsubSwipe);
    } catch (_err) {
      // Non-fatal: polling/manual refresh still works
    } finally {
      this._subscribing = false;
    }
  }

  _clearSubscriptions() {
    for (const unsub of this._unsubs) {
      try {
        if (typeof unsub === "function") unsub();
      } catch (_err) {
        // ignore
      }
    }
    this._unsubs = [];
  }

  _scheduleOverviewRefresh() {
    if (this._refreshTimer) return;
    this._refreshTimer = setTimeout(() => {
      this._refreshTimer = null;
      if (this._activeTab === "doors" && !this._modal) {
        this._loadOverview();
      }
    }, 600);
  }

  async _loadAll() {
    await Promise.all([this._loadOverview(), this._loadActivity()]);
    if (this._activeTab === "manage" && this._manageSubTab === "cards") {
      await this._loadCards();
    }
  }

  async _callWS(msg) {
    if (!this._hass) throw new Error("Home Assistant connection not ready");
    return this._hass.callWS(msg);
  }

  async _loadOverview() {
    try {
      const data = await this._callWS({ type: "uhppote/get_overview" });
      this._overview = data;
      this._lastStateFingerprint = this._computeFingerprint(this._hass);
      this._updateHeaderMeta();
      this._updateTabVisibility();
      if (this._activeTab === "doors") {
        this._updateDoorsSection();
        this._updateDoorFilterOptions();
      } else if (this._activeTab === "manage" && this._manageSubTab === "doors") {
        this._renderDoorsManage();
      }
    } catch (err) {
      this._showToast(this._errText(err), "err");
    }
  }

  async _loadActivity() {
    try {
      const req = {
        type: "uhppote/get_activity",
        limit: this._config.log_limit,
        kind: this._logKindFilter,
      };
      if (this._logDoorFilter) {
        const [serial, door] = this._logDoorFilter.split(":");
        if (serial) req.controller_serial = Number(serial);
        if (door) req.door = Number(door);
      }
      const data = await this._callWS(req);
      this._activity = (data && data.events) || [];
      this._updateLogList();
    } catch (_err) {
      // keep prior log entries on transient failure
    }
  }

  async _loadCards() {
    if (!this._isAdmin) return;
    this._cardsLoading = true;
    this._renderCardsManage();
    try {
      this._cardsData = await this._callWS({ type: "uhppote/get_cards" });
    } catch (err) {
      this._showToast(`Failed loading cards: ${this._errText(err)}`, "err");
    } finally {
      this._cardsLoading = false;
      this._renderCardsManage();
    }
  }

  _errText(err) {
    if (!err) return "Unknown error";
    if (typeof err === "string") return err;
    return err.message || err.code || JSON.stringify(err);
  }

  _showToast(message, type = "info") {
    const el = this.shadowRoot.getElementById("toast");
    if (!el) return;
    el.className = `toast toast-${type}`;
    el.innerHTML = `<span>${escapeHtml(message)}</span><button class="btn btn-sm" data-action="dismiss-toast">✕</button>`;
    el.classList.remove("hidden");
    if (this._toastTimer) clearTimeout(this._toastTimer);
    if (type !== "err") {
      this._toastTimer = setTimeout(() => {
        el.classList.add("hidden");
      }, 4000);
    }
  }

  _buildBaseDom() {
    this.shadowRoot.innerHTML = `
      <style>${getCardStyles()}</style>
      <ha-card>
        <div class="card-header">
          <div class="header-left">
            <ha-icon class="header-icon" icon="mdi:shield-key-outline"></ha-icon>
            <div>
              <div class="header-title" id="card-title"></div>
              <div class="header-meta" id="header-meta"></div>
            </div>
          </div>
          <div class="tab-bar" id="tab-bar">
            <button class="tab-btn active" data-action="switch-tab" data-tab="doors">
              <ha-icon icon="mdi:door-closed-lock"></ha-icon>
              <span>Doors &amp; Log</span>
            </button>
            <button class="tab-btn hidden" id="manage-tab-btn" data-action="switch-tab" data-tab="manage">
              <ha-icon icon="mdi:cog-outline"></ha-icon>
              <span>Manage</span>
            </button>
          </div>
        </div>
        <div id="toast" class="toast hidden"></div>
        <div class="body">
          <div id="doors-pane">
            <div class="section-header">
              <div class="section-title"><ha-icon icon="mdi:door"></ha-icon>Doors</div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;">
                <button class="btn btn-sm" data-action="refresh-all">
                  <ha-icon icon="mdi:refresh"></ha-icon>Refresh
                </button>
              </div>
            </div>
            <div id="doors-container"><div class="empty">Loading doors…</div></div>

            <div style="margin-top:18px;">
              <div class="section-header">
                <div class="section-title"><ha-icon icon="mdi:history"></ha-icon>Activity Log</div>
                <div style="display:flex;gap:6px;flex-wrap:wrap;">
                  <button class="btn btn-sm hidden" id="load-history-btn" data-action="refresh-history">
                    <ha-icon icon="mdi:cloud-download-outline"></ha-icon>Load Board History
                  </button>
                  <button class="btn btn-sm" data-action="refresh-log">
                    <ha-icon icon="mdi:refresh"></ha-icon>Refresh Log
                  </button>
                </div>
              </div>
              <div class="toolbar">
                <div class="pill-group" id="log-kind-pills">
                  <button class="pill active" data-action="log-kind" data-kind="all">All</button>
                  <button class="pill" data-action="log-kind" data-kind="swipes">Swipes</button>
                  <button class="pill" data-action="log-kind" data-kind="locks">Locks</button>
                  <button class="pill" data-action="log-kind" data-kind="denied">Denied</button>
                </div>
                <select id="log-door-filter" aria-label="Filter by door">
                  <option value="">All Doors</option>
                </select>
                <input id="log-search" type="search" placeholder="Search person, card ID, door…" />
              </div>
              <div class="log-list" id="log-list"><div class="empty">No activity recorded yet.</div></div>
            </div>
          </div>

          <div id="manage-pane" class="hidden">
            <div class="subtab-bar">
              <button class="pill active" id="subtab-cards-btn" data-action="switch-subtab" data-subtab="cards">Cards &amp; People</button>
              <button class="pill" id="subtab-doors-btn" data-action="switch-subtab" data-subtab="doors">Doors &amp; Controllers</button>
            </div>
            <div id="manage-cards-pane" style="margin-top:12px;">
              <div class="toolbar">
                <input id="cards-search" type="search" placeholder="Search name or card ID…" />
                <div class="pill-group" id="cards-filter-pills">
                  <button class="pill active" data-action="cards-filter" data-filter="all">All</button>
                  <button class="pill" data-action="cards-filter" data-filter="named">Named</button>
                  <button class="pill" data-action="cards-filter" data-filter="unnamed">Unnamed</button>
                  <button class="pill" data-action="cards-filter" data-filter="unsynced">Out of Sync</button>
                </div>
                <button class="btn btn-primary btn-sm" data-action="open-add-card">
                  <ha-icon icon="mdi:plus"></ha-icon>Add Card
                </button>
                <button class="btn btn-sm" data-action="open-sync-cards">
                  <ha-icon icon="mdi:sync"></ha-icon>Sync Boards
                </button>
                <button class="btn btn-sm" data-action="refresh-cards">
                  <ha-icon icon="mdi:refresh"></ha-icon>Refresh
                </button>
              </div>
              <div id="cards-container"><div class="empty">Open this tab to load cards from controllers.</div></div>
            </div>
            <div id="manage-doors-pane" class="hidden" style="margin-top:12px;">
              <div class="toolbar">
                <button class="btn btn-primary btn-sm" data-action="open-add-controller">
                  <ha-icon icon="mdi:plus"></ha-icon>Add Controller
                </button>
                <button class="btn btn-sm" data-action="refresh-all">
                  <ha-icon icon="mdi:refresh"></ha-icon>Refresh
                </button>
              </div>
              <div id="controllers-manage-container"><div class="empty">No controllers configured.</div></div>
            </div>
          </div>
        </div>
      </ha-card>
      <div id="modal-root"></div>
    `;

    this._renderShell();
    this._bindEvents();
  }

  _bindEvents() {
    const root = this.shadowRoot;
    root.addEventListener("click", (ev) => this._handleClick(ev));
    root.addEventListener("change", (ev) => this._handleChange(ev));
    root.addEventListener("input", (ev) => this._handleInput(ev));
    root.addEventListener("submit", (ev) => this._handleSubmit(ev));
  }

  _renderShell() {
    const titleEl = this.shadowRoot.getElementById("card-title");
    if (titleEl) titleEl.textContent = this._config.title;
    this._updateTabVisibility();
    this._updateHeaderMeta();
  }

  _updateTabVisibility() {
    const manageBtn = this.shadowRoot.getElementById("manage-tab-btn");
    const histBtn = this.shadowRoot.getElementById("load-history-btn");
    if (manageBtn) manageBtn.classList.toggle("hidden", !this._canShowManage);
    if (histBtn) histBtn.classList.toggle("hidden", !this._isAdmin);
    if (!this._canShowManage && this._activeTab === "manage") {
      this._activeTab = "doors";
      this._syncTabClasses();
    }
  }

  _syncTabClasses() {
    const root = this.shadowRoot;
    for (const btn of root.querySelectorAll('[data-action="switch-tab"]')) {
      btn.classList.toggle("active", btn.dataset.tab === this._activeTab);
    }
    root.getElementById("doors-pane").classList.toggle("hidden", this._activeTab !== "doors");
    root.getElementById("manage-pane").classList.toggle("hidden", this._activeTab !== "manage");

    root.getElementById("subtab-cards-btn").classList.toggle("active", this._manageSubTab === "cards");
    root.getElementById("subtab-doors-btn").classList.toggle("active", this._manageSubTab === "doors");
    root.getElementById("manage-cards-pane").classList.toggle("hidden", this._manageSubTab !== "cards");
    root.getElementById("manage-doors-pane").classList.toggle("hidden", this._manageSubTab !== "doors");
  }

  _updateHeaderMeta() {
    const metaEl = this.shadowRoot.getElementById("header-meta");
    if (!metaEl) return;
    const ctrls = this._filteredControllers();
    const doorCount = ctrls.reduce((acc, c) => acc + (c.enabled_doors || []).length, 0);
    const offlineCount = ctrls.filter((c) => !c.online).length;
    const rtcFaultCount = ctrls.filter((c) => c.rtc_fault).length;
    const chips = [
      `<span class="chip">${doorCount} door${doorCount === 1 ? "" : "s"} &bull; ${ctrls.length} controller${ctrls.length === 1 ? "" : "s"}</span>`,
    ];
    if (offlineCount > 0) {
      chips.push(`<span class="chip chip-err">${offlineCount} offline</span>`);
    }
    if (rtcFaultCount > 0) {
      chips.push(`<span class="chip chip-warn">${rtcFaultCount} RTC fault</span>`);
    }
    metaEl.innerHTML = chips.join("");
  }

  _doorLiveState(door) {
    let isLocked = door.is_locked;
    let mode = door.mode || "controlled";
    let delay = door.delay_seconds ?? 3;
    let relayActive = Boolean(door.relay_active);
    if (this._hass) {
      if (door.lock_entity_id && this._hass.states[door.lock_entity_id]) {
        const s = this._hass.states[door.lock_entity_id];
        isLocked = s.state !== "unlocked";
        if (s.attributes && typeof s.attributes.relay_active === "boolean") {
          relayActive = s.attributes.relay_active;
        }
        if (s.attributes && s.attributes.mode) {
          mode = s.attributes.mode;
        }
        if (s.attributes && s.attributes.delay_seconds !== undefined) {
          delay = s.attributes.delay_seconds;
        }
      }
      if (door.mode_entity_id && this._hass.states[door.mode_entity_id]) {
        const ms = this._hass.states[door.mode_entity_id].state;
        if (DOOR_MODES.some((m) => m.value === ms)) mode = ms;
      }
      if (door.delay_entity_id && this._hass.states[door.delay_entity_id]) {
        const ds = Number(this._hass.states[door.delay_entity_id].state);
        if (!Number.isNaN(ds) && ds > 0) delay = ds;
      }
    }
    return { isLocked, mode, delay, relayActive };
  }

  _renderDoorTile(ctrl, door) {
    const live = this._doorLiveState(door);
    let badgeClass = "chip-ok";
    let badgeText = "Locked";
    let iconClass = "";
    let iconName = "mdi:door-closed-lock";
    let cardClass = "door-card";

    if (live.mode === "normally_open") {
      badgeClass = "chip-warn";
      badgeText = "Held Open";
      iconClass = "unlocked";
      iconName = "mdi:door-open";
      cardClass = "door-card is-open";
    } else if (live.mode === "normally_closed") {
      badgeClass = "chip-err";
      badgeText = "Locked Out";
      iconClass = "closed-mode";
      iconName = "mdi:door-closed-cancel";
    } else if (!live.isLocked || live.relayActive) {
      badgeClass = "chip-warn";
      badgeText = "Unlocked";
      iconClass = "unlocked";
      iconName = "mdi:lock-open-variant";
      cardClass = "door-card is-open";
    }

    const last = door.last_swipe;
    let lastHtml = `<span class="door-last-main">No recent swipe</span>`;
    if (last) {
      const who = last.cardholder
        ? escapeHtml(last.cardholder)
        : last.card_id > 0
          ? `Card ${escapeHtml(last.card_id)}`
          : escapeHtml(String(last.reason || "event").replace(/_/g, " "));
      const tag = last.granted === false
        ? `<span class="chip chip-err">Denied</span>`
        : last.granted === true
          ? `<span class="chip chip-ok">Granted</span>`
          : "";
      const rel = formatRelative(last.timestamp);
      lastHtml = `<span class="door-last-main">Last: <strong>${who}</strong> ${rel ? `&middot; ${escapeHtml(rel)}` : ""}</span>${tag}`;
    }

    const modeOptions = DOOR_MODES.map(
      (m) =>
        `<option value="${m.value}" ${m.value === live.mode ? "selected" : ""}>${escapeHtml(m.label)}</option>`
    ).join("");

    const holdBtn =
      live.mode === "normally_open"
        ? `<button class="btn btn-sm" data-action="door-mode-toggle" data-serial="${ctrl.serial}" data-door="${door.door}" data-mode="controlled"><ha-icon icon="mdi:lock"></ha-icon>Lock</button>`
        : `<button class="btn btn-sm" data-action="door-mode-toggle" data-serial="${ctrl.serial}" data-door="${door.door}" data-mode="normally_open"><ha-icon icon="mdi:lock-open-outline"></ha-icon>Hold Open</button>`;

    const subLabel = this._config.group_by_controller
      ? `Ch ${door.door} &middot; ${live.delay}s pulse`
      : `${escapeHtml(ctrl.name)} &middot; Ch ${door.door} &middot; ${live.delay}s`;

    return `
      <div class="${cardClass}">
        <div class="door-top">
          <div class="door-title-wrap">
            <div class="door-icon ${iconClass}"><ha-icon icon="${iconName}"></ha-icon></div>
            <div>
              <div class="door-name">${escapeHtml(door.name)}</div>
              <div class="door-sub">${subLabel}</div>
            </div>
          </div>
          <span class="chip ${badgeClass}">${badgeText}</span>
        </div>
        <div class="door-last">${lastHtml}</div>
        <div class="door-actions">
          <button class="btn btn-primary btn-sm" data-action="unlock-door" data-serial="${ctrl.serial}" data-door="${door.door}" ${!ctrl.online ? "disabled" : ""}>
            <ha-icon icon="mdi:lock-open-variant"></ha-icon>Unlock
          </button>
          ${holdBtn}
          <select data-action="door-mode-select" data-serial="${ctrl.serial}" data-door="${door.door}" aria-label="Door mode" ${!ctrl.online ? "disabled" : ""}>
            ${modeOptions}
          </select>
        </div>
      </div>
    `;
  }

  _updateDoorsSection() {
    const container = this.shadowRoot.getElementById("doors-container");
    if (!container) return;
    const ctrls = this._filteredControllers();
    if (!ctrls.length) {
      container.innerHTML = `<div class="empty">No UHPPOTE controllers configured yet.</div>`;
      return;
    }
    if (!this._config.group_by_controller) {
      const tiles = [];
      for (const ctrl of ctrls) {
        for (const door of ctrl.doors || []) {
          if (door.enabled) tiles.push(this._renderDoorTile(ctrl, door));
        }
      }
      container.innerHTML = tiles.length
        ? `<div class="doors-grid">${tiles.join("")}</div>`
        : `<div class="empty">No doors enabled. Use Manage &rarr; Doors &amp; Controllers to add doors.</div>`;
      return;
    }

    container.innerHTML = ctrls
      .map((ctrl) => {
        const enabledDoors = (ctrl.doors || []).filter((d) => d.enabled);
        const statusChip = ctrl.online
          ? `<span class="chip chip-ok">Online</span>`
          : `<span class="chip chip-err">Offline</span>`;
        const rtcChip = ctrl.rtc_fault
          ? `<span class="chip chip-warn">RTC Fault</span>`
          : "";
        const syncBtn =
          this._isAdmin && (ctrl.rtc_fault || Math.abs(ctrl.clock_drift_seconds || 0) > 30)
            ? `<button class="btn btn-sm" data-action="sync-clock" data-serial="${ctrl.serial}"><ha-icon icon="mdi:clock-check-outline"></ha-icon>Sync Clock</button>`
            : "";
        const body = enabledDoors.length
          ? `<div class="doors-grid">${enabledDoors.map((d) => this._renderDoorTile(ctrl, d)).join("")}</div>`
          : `<div class="empty" style="padding:10px;">No doors enabled on this controller.</div>`;
        return `
          <div class="controller-group">
            <div class="controller-header">
              <div>
                <div class="controller-name">
                  <span>${escapeHtml(ctrl.name)}</span>
                  ${statusChip}
                  ${rtcChip}
                </div>
                <div class="controller-sub">${escapeHtml(ctrl.host)} &middot; SN ${escapeHtml(ctrl.serial)} &middot; ${escapeHtml(ctrl.card_count)} cards</div>
              </div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;">${syncBtn}</div>
            </div>
            ${body}
          </div>
        `;
      })
      .join("");
  }

  _updateDoorFilterOptions() {
    const sel = this.shadowRoot.getElementById("log-door-filter");
    if (!sel) return;
    const current = this._logDoorFilter;
    const options = [`<option value="">All Doors</option>`];
    for (const ctrl of this._filteredControllers()) {
      for (const door of ctrl.doors || []) {
        if (!door.enabled) continue;
        const val = `${ctrl.serial}:${door.door}`;
        options.push(
          `<option value="${escapeHtml(val)}" ${val === current ? "selected" : ""}>${escapeHtml(ctrl.name)} — ${escapeHtml(door.name)}</option>`
        );
      }
    }
    sel.innerHTML = options.join("");
  }

  _updateLogList() {
    const listEl = this.shadowRoot.getElementById("log-list");
    if (!listEl) return;
    const q = this._logSearch.trim().toLowerCase();
    const allowedSerials = this._config.controller_filter
      ? new Set(this._config.controller_filter)
      : null;

    const filtered = (this._activity || []).filter((item) => {
      if (allowedSerials && !allowedSerials.has(String(item.controller_serial))) return false;
      if (!q) return true;
      const hay = [
        item.cardholder,
        item.card_id ? String(item.card_id) : "",
        item.door_name,
        item.controller_name,
        item.detail,
        item.reason,
        item.actor,
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return hay.includes(q);
    });

    if (!filtered.length) {
      listEl.innerHTML = `<div class="empty">No matching activity entries.</div>`;
      return;
    }

    const iconForKind = {
      swipe_granted: "mdi:check-circle-outline",
      swipe_denied: "mdi:close-circle-outline",
      unlocked: "mdi:lock-open-variant-outline",
      locked: "mdi:lock-outline",
      door_event: "mdi:door",
    };

    listEl.innerHTML = filtered
      .map((item) => {
        const kind = item.kind || "door_event";
        const icon = iconForKind[kind] || "mdi:information-outline";
        let primary = "";
        if (item.card_id > 0) {
          const person = item.cardholder
            ? `<strong>${escapeHtml(item.cardholder)}</strong> <span class="chip chip-muted">#${escapeHtml(item.card_id)}</span>`
            : `<strong>Card #${escapeHtml(item.card_id)}</strong> <span class="chip chip-warn">Unnamed</span>`;
          const badge =
            kind === "swipe_granted"
              ? `<span class="chip chip-ok">Granted</span>`
              : kind === "swipe_denied"
                ? `<span class="chip chip-err">Denied</span>`
                : "";
          primary = `${person} ${badge}`;
        } else {
          const badgeClass = kind === "unlocked" ? "chip-warn" : kind === "locked" ? "chip-info" : "";
          primary = `<strong>${escapeHtml(item.detail || item.reason)}</strong> <span class="chip ${badgeClass}">${escapeHtml(kind === "unlocked" ? "Unlocked" : kind === "locked" ? "Locked" : "Event")}</span>`;
        }

        const secondaryParts = [
          `${escapeHtml(item.door_name || `Door ${item.door}`)} (${escapeHtml(item.controller_name || item.controller_serial)})`,
        ];
        if (item.card_id > 0 && item.detail) {
          secondaryParts.push(escapeHtml(item.detail));
        }
        if (item.direction) {
          secondaryParts.push(`Dir: ${escapeHtml(item.direction.toUpperCase())}`);
        }
        if (item.actor) {
          secondaryParts.push(`By: ${escapeHtml(item.actor)}`);
        }

        const quickBtns = [];
        if (this._isAdmin && item.card_id > 0 && !item.cardholder) {
          quickBtns.push(
            `<button class="btn btn-sm" data-action="open-link-name" data-card-id="${escapeHtml(item.card_id)}" data-card-name="">Link Name</button>`
          );
        }
        if (this._isAdmin && item.card_id > 0 && kind === "swipe_denied") {
          quickBtns.push(
            `<button class="btn btn-sm" data-action="open-add-card" data-card-id="${escapeHtml(item.card_id)}">+ Add Card</button>`
          );
        }

        return `
          <div class="log-row">
            <div class="log-icon ${escapeHtml(kind)}"><ha-icon icon="${icon}"></ha-icon></div>
            <div class="log-main">
              <div class="log-primary">${primary}</div>
              <div class="log-secondary">${secondaryParts.join(" &middot; ")}</div>
            </div>
            <div class="log-right">
              <div class="log-time">${escapeHtml(formatTimestamp(item.timestamp))}</div>
              ${quickBtns.length ? `<div class="log-quick-actions">${quickBtns.join("")}</div>` : ""}
            </div>
          </div>
        `;
      })
      .join("");
  }

  _renderCardsManage() {
    const container = this.shadowRoot.getElementById("cards-container");
    if (!container) return;
    if (this._cardsLoading) {
      container.innerHTML = `<div class="empty">Reading cards from controllers…</div>`;
      return;
    }
    if (!this._cardsData) {
      container.innerHTML = `<div class="empty">Click Refresh to load cards.</div>`;
      return;
    }

    const q = this._cardsSearch.trim().toLowerCase();
    const filter = this._cardsFilter;
    const ctrlsMeta = this._cardsData.controllers || [];
    const offlineCtrls = ctrlsMeta.filter((c) => !c.online);
    const offlineBanner = offlineCtrls.length
      ? `<div class="toast toast-err" style="margin:0 0 10px;">Offline controllers: ${offlineCtrls.map((c) => escapeHtml(c.name)).join(", ")}</div>`
      : "";

    const rows = (this._cardsData.cards || []).filter((c) => {
      if (filter === "named" && !c.name) return false;
      if (filter === "unnamed" && c.name) return false;
      if (filter === "unsynced" && c.in_sync) return false;
      if (!q) return true;
      return `${c.name || ""} ${c.card_id}`.toLowerCase().includes(q);
    });

    if (!rows.length) {
      container.innerHTML = `${offlineBanner}<div class="empty">No cards match this filter.</div>`;
      return;
    }

    const bodyRows = rows
      .map((c) => {
        const nameHtml = c.name
          ? `<strong>${escapeHtml(c.name)}</strong>`
          : `<span class="chip chip-warn">Unnamed</span>`;
        const validity = c.named_only
          ? `<span class="chip chip-muted">YAML only</span>`
          : `${escapeHtml(c.start_date || "—")} &rarr; ${escapeHtml(c.end_date || "—")}`;
        const syncBadge = c.named_only
          ? ""
          : c.in_sync
            ? ""
            : ` <span class="chip chip-warn">Out of sync</span>`;
        return `
          <tr>
            <td>${nameHtml}${syncBadge}</td>
            <td><code>${escapeHtml(c.card_id)}</code></td>
            <td>${validity}</td>
            <td><div class="cards-chips">${summarizeCardDoors(c.on_controllers, ctrlsMeta)}</div></td>
            <td>
              <div class="row-actions">
                <button class="btn btn-sm" data-action="open-link-name" data-card-id="${escapeHtml(c.card_id)}" data-card-name="${escapeHtml(c.name || "")}" title="Link person name">
                  <ha-icon icon="mdi:account-edit-outline"></ha-icon>Name
                </button>
                <button class="btn btn-sm" data-action="open-edit-card" data-card-id="${escapeHtml(c.card_id)}" title="Edit card">
                  <ha-icon icon="mdi:pencil-outline"></ha-icon>Edit
                </button>
                <button class="btn btn-danger btn-sm" data-action="open-delete-card" data-card-id="${escapeHtml(c.card_id)}" title="Delete card">
                  <ha-icon icon="mdi:delete-outline"></ha-icon>
                </button>
              </div>
            </td>
          </tr>
        `;
      })
      .join("");

    container.innerHTML = `
      ${offlineBanner}
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Person</th>
              <th>Card ID</th>
              <th>Valid Dates</th>
              <th>Door Access</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>${bodyRows}</tbody>
        </table>
      </div>
    `;
  }

  _renderDoorsManage() {
    const container = this.shadowRoot.getElementById("controllers-manage-container");
    if (!container) return;
    const ctrls = (this._overview && this._overview.controllers) || [];
    if (!ctrls.length) {
      container.innerHTML = `<div class="empty">No UHPPOTE controllers configured. Click Add Controller to get started.</div>`;
      return;
    }

    container.innerHTML = ctrls
      .map((ctrl) => {
        const enabled = (ctrl.doors || []).filter((d) => d.enabled);
        const unused = (ctrl.doors || []).filter((d) => !d.enabled);

        const doorRows = enabled
          .map((d) => {
            const live = this._doorLiveState(d);
            const opts = DOOR_MODES.map(
              (m) => `<option value="${m.value}" ${m.value === live.mode ? "selected" : ""}>${escapeHtml(m.label)}</option>`
            ).join("");
            return `
              <tr data-ctrl-row="${ctrl.serial}" data-door-row="${d.door}">
                <td><strong>D${d.door}</strong></td>
                <td><input type="text" data-field="door-name" data-serial="${ctrl.serial}" data-door="${d.door}" value="${escapeHtml(d.name)}" style="width:100%;min-width:120px;" /></td>
                <td><select data-field="door-mode" data-serial="${ctrl.serial}" data-door="${d.door}">${opts}</select></td>
                <td><input type="number" min="1" max="60" data-field="door-delay" data-serial="${ctrl.serial}" data-door="${d.door}" value="${escapeHtml(live.delay)}" style="width:72px;" /> s</td>
                <td>
                  <div class="row-actions">
                    <button class="btn btn-sm" data-action="save-door-hw" data-serial="${ctrl.serial}" data-door="${d.door}" ${!ctrl.online ? "disabled" : ""}>Save Config</button>
                    <button class="btn btn-danger btn-sm" data-action="remove-door" data-serial="${ctrl.serial}" data-door="${d.door}">Remove</button>
                  </div>
                </td>
              </tr>
            `;
          })
          .join("");

        const addBar = unused.length
          ? `
            <div class="add-door-bar">
              <div class="field">
                <label>Channel</label>
                <select data-field="add-door-ch" data-serial="${ctrl.serial}">
                  ${unused.map((d) => `<option value="${d.door}">Door ${d.door}</option>`).join("")}
                </select>
              </div>
              <div class="field" style="flex:1;min-width:140px;">
                <label>Door Name</label>
                <input type="text" data-field="add-door-name" data-serial="${ctrl.serial}" placeholder="e.g. Side Entrance" />
              </div>
              <button class="btn btn-primary btn-sm" data-action="add-door" data-serial="${ctrl.serial}">
                <ha-icon icon="mdi:plus"></ha-icon>Add Door
              </button>
            </div>
          `
          : `<div class="controller-sub" style="margin-top:8px;">All 4 door channels are enabled.</div>`;

        const driftStr =
          ctrl.clock_drift_seconds !== null && ctrl.clock_drift_seconds !== undefined
            ? `Drift: ${ctrl.clock_drift_seconds}s`
            : "Clock invalid";

        return `
          <div class="ctrl-panel">
            <div class="ctrl-panel-header">
              <div style="display:flex;gap:10px;align-items:flex-end;flex-wrap:wrap;flex:1;">
                <div class="field" style="min-width:190px;">
                  <label>Controller Name</label>
                  <input type="text" data-field="ctrl-name" data-serial="${ctrl.serial}" value="${escapeHtml(ctrl.name)}" />
                </div>
                <div class="controller-sub" style="padding-bottom:6px;">
                  ${escapeHtml(ctrl.host)}:${escapeHtml(ctrl.port)} &middot; SN ${escapeHtml(ctrl.serial)} &middot; ${escapeHtml(ctrl.firmware || "—")} &middot; ${escapeHtml(driftStr)}
                </div>
              </div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;">
                <button class="btn btn-primary btn-sm" data-action="save-ctrl-names" data-serial="${ctrl.serial}">Save Names</button>
                <button class="btn btn-sm" data-action="sync-clock" data-serial="${ctrl.serial}" ${!ctrl.online ? "disabled" : ""}>Sync Clock</button>
                <button class="btn btn-danger btn-sm" data-action="open-remove-controller" data-serial="${ctrl.serial}">Remove</button>
              </div>
            </div>
            <div class="table-wrap" style="background:var(--uh-bg);">
              <table>
                <thead>
                  <tr>
                    <th>Ch</th>
                    <th>Door Name</th>
                    <th>Mode</th>
                    <th>Unlock Delay</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  ${doorRows || `<tr><td colspan="5" class="empty">No doors enabled on this controller.</td></tr>`}
                </tbody>
              </table>
            </div>
            ${addBar}
          </div>
        `;
      })
      .join("");
  }

  _openModal(modal) {
    this._modal = modal;
    this._renderModal();
  }

  _closeModal() {
    this._modal = null;
    this._scanResults = null;
    const root = this.shadowRoot.getElementById("modal-root");
    if (root) root.innerHTML = "";
  }

  _personDatalistHtml() {
    const persons = (this._cardsData && this._cardsData.persons) || [];
    if (!persons.length) return "";
    return `<datalist id="uh-person-list">${persons.map((p) => `<option value="${escapeHtml(p)}"></option>`).join("")}</datalist>`;
  }

  _renderModal() {
    const root = this.shadowRoot.getElementById("modal-root");
    if (!root) return;
    const m = this._modal;
    if (!m) {
      root.innerHTML = "";
      return;
    }

    if (m.type === "link-name") {
      root.innerHTML = `
        <div class="modal-backdrop" data-action="backdrop-close">
          <form class="modal" id="modal-form">
            <div class="modal-title">
              <span>Link Person to Card #${escapeHtml(m.cardId)}</span>
              <button type="button" class="btn btn-sm" data-action="close-modal">✕</button>
            </div>
            ${this._personDatalistHtml()}
            <div class="field">
              <label for="link-name-input">Person Name (saved to uhppote_cards.yaml)</label>
              <input id="link-name-input" name="name" type="text" list="uh-person-list" value="${escapeHtml(m.name || "")}" placeholder="Start typing or pick a Home Assistant person…" autofocus />
            </div>
            <div class="modal-footer">
              <button type="button" class="btn btn-danger" data-action="clear-link-name" data-card-id="${escapeHtml(m.cardId)}">Clear Name</button>
              <button type="button" class="btn" data-action="close-modal">Cancel</button>
              <button type="submit" class="btn btn-primary">Save Name</button>
            </div>
          </form>
        </div>
      `;
      return;
    }

    if (m.type === "card-form") {
      const isEdit = Boolean(m.isEdit);
      const ctrls = (this._cardsData && this._cardsData.controllers) || (this._overview && this._overview.controllers) || [];
      const permBoxes = ctrls
        .map((c) => {
          const sKey = String(c.serial);
          const existing = m.onControllers && m.onControllers[sKey];
          const checkedCtrl = isEdit ? Boolean(existing) : c.online !== false;
          const doors = existing && Array.isArray(existing.doors) ? existing.doors : [1, 1, 1, 1];
          const enabledDoors = Array.isArray(c.enabled_doors) ? c.enabled_doors : [1, 2, 3, 4];
          const doorNames = c.door_names || {};
          const getDName = (d) => {
            if (doorNames[String(d)]) return doorNames[String(d)];
            if (Array.isArray(c.doors)) {
              const found = c.doors.find((x) => x.door === d);
              if (found) return found.name;
            }
            return `Door ${d}`;
          };
          const checks = [1, 2, 3, 4]
            .map((d) => {
              const isEn = enabledDoors.includes(d);
              const val = Number(doors[d - 1]) > 0;
              return `
                <label class="checkbox-label" style="${isEn ? "" : "opacity:0.6;"}">
                  <input type="checkbox" name="perm_${sKey}_${d}" ${val ? "checked" : ""} />
                  <span>D${d}: ${escapeHtml(getDName(d))}${isEn ? "" : " (disabled)"}</span>
                </label>
              `;
            })
            .join("");
          return `
            <div class="perm-box">
              <div class="perm-head">
                <label class="checkbox-label">
                  <input type="checkbox" name="ctrl_on_${sKey}" ${checkedCtrl ? "checked" : ""} />
                  <span>${escapeHtml(c.name)} ${c.online === false ? "(offline)" : ""}</span>
                </label>
                <div style="display:flex;gap:4px;">
                  <button type="button" class="btn btn-sm" data-action="perm-all" data-serial="${sKey}">All</button>
                  <button type="button" class="btn btn-sm" data-action="perm-none" data-serial="${sKey}">None</button>
                </div>
              </div>
              <div class="perm-doors">${checks}</div>
            </div>
          `;
        })
        .join("");

      root.innerHTML = `
        <div class="modal-backdrop" data-action="backdrop-close">
          <form class="modal" id="modal-form">
            <div class="modal-title">
              <span>${isEdit ? `Edit Card #${escapeHtml(m.cardId)}` : "Add Access Card"}</span>
              <button type="button" class="btn btn-sm" data-action="close-modal">✕</button>
            </div>
            ${this._personDatalistHtml()}
            <div class="modal-grid">
              <div class="field">
                <label>Card ID (numeric)</label>
                <input name="card_id" type="number" min="1" max="4294967294" value="${escapeHtml(m.cardId || "")}" ${isEdit ? "readonly" : "required"} />
              </div>
              <div class="field">
                <label>Person Name</label>
                <input name="name" type="text" list="uh-person-list" value="${escapeHtml(m.name || "")}" placeholder="Optional display name" />
              </div>
              <div class="field">
                <label>Valid From</label>
                <input name="start_date" type="date" value="${escapeHtml(m.startDate || todayIsoDate())}" required />
              </div>
              <div class="field">
                <label>Valid Until</label>
                <input name="end_date" type="date" value="${escapeHtml(m.endDate || DEFAULT_END_DATE)}" required />
              </div>
              <div class="field">
                <label>Keypad PIN (0 = none)</label>
                <input name="pin" type="number" min="0" max="999999" value="${escapeHtml(m.pin ?? 0)}" />
              </div>
            </div>
            <div class="field">
              <label>Door Access per Controller</label>
              <div style="display:flex;flex-direction:column;gap:8px;margin-top:4px;">${permBoxes}</div>
            </div>
            <div class="modal-footer">
              <button type="button" class="btn" data-action="close-modal">Cancel</button>
              <button type="submit" class="btn btn-primary">${isEdit ? "Save Changes" : "Add Card"}</button>
            </div>
          </form>
        </div>
      `;
      return;
    }

    if (m.type === "delete-card") {
      const ctrls = (this._cardsData && this._cardsData.controllers) || [];
      const ctrlChecks = ctrls
        .map(
          (c) => `
            <label class="checkbox-label">
              <input type="checkbox" name="del_ctrl_${c.serial}" checked />
              <span>${escapeHtml(c.name)}</span>
            </label>
          `
        )
        .join("");
      root.innerHTML = `
        <div class="modal-backdrop" data-action="backdrop-close">
          <form class="modal" id="modal-form">
            <div class="modal-title">
              <span>Remove Card #${escapeHtml(m.cardId)}${m.name ? ` (${escapeHtml(m.name)})` : ""}</span>
              <button type="button" class="btn btn-sm" data-action="close-modal">✕</button>
            </div>
            <div class="field">
              <label>Delete from controllers:</label>
              <div class="perm-doors" style="margin-top:4px;">${ctrlChecks}</div>
            </div>
            <label class="checkbox-label" style="font-size:0.84rem;">
              <input type="checkbox" name="remove_name" />
              <span>Also remove name mapping from uhppote_cards.yaml</span>
            </label>
            <div class="modal-footer">
              <button type="button" class="btn" data-action="close-modal">Cancel</button>
              <button type="submit" class="btn btn-danger">Delete Card</button>
            </div>
          </form>
        </div>
      `;
      return;
    }

    if (m.type === "sync-cards") {
      const ctrls = (this._cardsData && this._cardsData.controllers) || [];
      const opts = ctrls
        .filter((c) => c.online)
        .map((c) => `<option value="${c.serial}">${escapeHtml(c.name)} (${escapeHtml(c.card_count)} cards)</option>`)
        .join("");
      root.innerHTML = `
        <div class="modal-backdrop" data-action="backdrop-close">
          <form class="modal" id="modal-form">
            <div class="modal-title">
              <span>Sync Cards Across Controllers</span>
              <button type="button" class="btn btn-sm" data-action="close-modal">✕</button>
            </div>
            <div class="field">
              <label>Authoritative Source Controller</label>
              <select name="source_serial" required>${opts}</select>
            </div>
            <label class="checkbox-label" style="font-size:0.84rem;">
              <input type="checkbox" name="delete_missing" />
              <span>Delete cards on other boards that are absent from the source</span>
            </label>
            <div class="modal-footer">
              <button type="button" class="btn" data-action="close-modal">Cancel</button>
              <button type="submit" class="btn btn-primary">Sync Now</button>
            </div>
          </form>
        </div>
      `;
      return;
    }

    if (m.type === "add-controller") {
      let scanHtml = "";
      if (this._scanning) {
        scanHtml = `<div class="controller-sub">Scanning LAN for controllers…</div>`;
      } else if (Array.isArray(this._scanResults)) {
        if (!this._scanResults.length) {
          scanHtml = `<div class="controller-sub">No controllers answered broadcast discovery.</div>`;
        } else {
          scanHtml = `<div class="scan-list">${this._scanResults
            .map((c) => {
              const btn = c.already_configured
                ? `<span class="chip chip-muted">Already added</span>`
                : `<button type="button" class="btn btn-sm" data-action="pick-discovered" data-ip="${escapeHtml(c.ip)}" data-serial="${escapeHtml(c.serial)}" data-doors="${escapeHtml((c.detected_doors || [1, 2, 3, 4]).join(","))}">Use</button>`;
              return `
                <div class="scan-item">
                  <div><strong>${escapeHtml(c.ip)}</strong> &middot; SN ${escapeHtml(c.serial)} &middot; ${escapeHtml(c.firmware)}</div>
                  ${btn}
                </div>
              `;
            })
            .join("")}</div>`;
        }
      }

      const dChecks = [1, 2, 3, 4]
        .map(
          (d) => `
            <label class="checkbox-label">
              <input type="checkbox" name="add_door_${d}" ${(m.enabledDoors || [1, 2, 3, 4]).includes(d) ? "checked" : ""} />
              <span>Door ${d}</span>
            </label>
          `
        )
        .join("");

      root.innerHTML = `
        <div class="modal-backdrop" data-action="backdrop-close">
          <form class="modal" id="modal-form">
            <div class="modal-title">
              <span>Add UHPPOTE Controller</span>
              <button type="button" class="btn btn-sm" data-action="close-modal">✕</button>
            </div>
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
              <button type="button" class="btn btn-sm" data-action="scan-lan" ${this._scanning ? "disabled" : ""}>
                <ha-icon icon="mdi:radar"></ha-icon>${this._scanning ? "Scanning…" : "Scan LAN"}
              </button>
              <span class="controller-sub">or enter IP address manually below</span>
            </div>
            ${scanHtml}
            <div class="modal-grid">
              <div class="field">
                <label>IP Address</label>
                <input name="host" type="text" placeholder="192.0.2.10" value="${escapeHtml(m.host || "")}" required />
              </div>
              <div class="field">
                <label>UDP Port</label>
                <input name="port" type="number" min="1" max="65535" value="${escapeHtml(m.port || 60000)}" required />
              </div>
              <div class="field" style="grid-column:1 / -1;">
                <label>Friendly Name</label>
                <input name="name" type="text" placeholder="e.g. Main Building" value="${escapeHtml(m.name || "")}" />
              </div>
            </div>
            <div class="field">
              <label>Enabled Doors</label>
              <div class="perm-doors" style="margin-top:4px;">${dChecks}</div>
            </div>
            <div class="modal-footer">
              <button type="button" class="btn" data-action="close-modal">Cancel</button>
              <button type="submit" class="btn btn-primary">Add Controller</button>
            </div>
          </form>
        </div>
      `;
      return;
    }

    if (m.type === "remove-controller") {
      root.innerHTML = `
        <div class="modal-backdrop" data-action="backdrop-close">
          <form class="modal" id="modal-form">
            <div class="modal-title">
              <span>Remove Controller</span>
              <button type="button" class="btn btn-sm" data-action="close-modal">✕</button>
            </div>
            <div style="font-size:0.88rem;">
              Remove <strong>${escapeHtml(m.name)}</strong> (SN ${escapeHtml(m.serial)}) from Home Assistant?
              This does not erase cards or settings stored on the physical board.
            </div>
            <div class="modal-footer">
              <button type="button" class="btn" data-action="close-modal">Cancel</button>
              <button type="submit" class="btn btn-danger">Remove Controller</button>
            </div>
          </form>
        </div>
      `;
    }
  }

  async _handleClick(ev) {
    const backdrop = ev.target.closest('[data-action="backdrop-close"]');
    if (backdrop && ev.target === backdrop) {
      this._closeModal();
      return;
    }
    const btn = ev.target.closest("[data-action]");
    if (!btn) return;
    const action = btn.dataset.action;

    if (action === "dismiss-toast") {
      this.shadowRoot.getElementById("toast").classList.add("hidden");
      return;
    }
    if (action === "close-modal") {
      this._closeModal();
      return;
    }
    if (action === "switch-tab") {
      const tab = btn.dataset.tab;
      if (tab === "manage" && !this._canShowManage) return;
      this._activeTab = tab;
      this._syncTabClasses();
      if (tab === "manage") {
        if (this._manageSubTab === "cards" && !this._cardsData) {
          this._loadCards();
        } else if (this._manageSubTab === "doors") {
          this._renderDoorsManage();
        }
      } else {
        this._updateDoorsSection();
        this._loadActivity();
      }
      return;
    }
    if (action === "switch-subtab") {
      this._manageSubTab = btn.dataset.subtab;
      this._syncTabClasses();
      if (this._manageSubTab === "cards") {
        if (!this._cardsData) this._loadCards();
        else this._renderCardsManage();
      } else {
        this._renderDoorsManage();
      }
      return;
    }
    if (action === "refresh-all") {
      await this._loadAll();
      if (this._activeTab === "manage" && this._manageSubTab === "doors") {
        this._renderDoorsManage();
      }
      this._showToast("Refreshed.", "ok");
      return;
    }
    if (action === "refresh-log") {
      await this._loadActivity();
      return;
    }
    if (action === "refresh-history") {
      btn.disabled = true;
      try {
        const res = await this._callWS({ type: "uhppote/refresh_history", count: 30 });
        this._activity = (res && res.events) || this._activity;
        this._updateLogList();
        this._showToast(`Imported ${res.added || 0} event(s) from controllers.`, "ok");
      } catch (err) {
        this._showToast(`History import failed: ${this._errText(err)}`, "err");
      } finally {
        btn.disabled = false;
      }
      return;
    }
    if (action === "log-kind") {
      this._logKindFilter = btn.dataset.kind;
      for (const p of this.shadowRoot.querySelectorAll('[data-action="log-kind"]')) {
        p.classList.toggle("active", p.dataset.kind === this._logKindFilter);
      }
      this._loadActivity();
      return;
    }
    if (action === "cards-filter") {
      this._cardsFilter = btn.dataset.filter;
      for (const p of this.shadowRoot.querySelectorAll('[data-action="cards-filter"]')) {
        p.classList.toggle("active", p.dataset.filter === this._cardsFilter);
      }
      this._renderCardsManage();
      return;
    }
    if (action === "refresh-cards") {
      await this._loadCards();
      return;
    }
    if (action === "unlock-door") {
      const serial = Number(btn.dataset.serial);
      const door = Number(btn.dataset.door);
      btn.disabled = true;
      try {
        await this._callWS({ type: "uhppote/open_door", controller_serial: serial, door });
        this._showToast(`Unlocked Door ${door}.`, "ok");
        await Promise.all([this._loadOverview(), this._loadActivity()]);
      } catch (err) {
        this._showToast(`Unlock failed: ${this._errText(err)}`, "err");
      } finally {
        btn.disabled = false;
      }
      return;
    }
    if (action === "door-mode-toggle") {
      const serial = Number(btn.dataset.serial);
      const door = Number(btn.dataset.door);
      const mode = btn.dataset.mode;
      btn.disabled = true;
      try {
        await this._callWS({
          type: "uhppote/set_door_mode",
          controller_serial: serial,
          door,
          mode,
        });
        this._showToast(`Door ${door} set to ${modeLabel(mode)}.`, "ok");
        await Promise.all([this._loadOverview(), this._loadActivity()]);
      } catch (err) {
        this._showToast(`Mode change failed: ${this._errText(err)}`, "err");
      } finally {
        btn.disabled = false;
      }
      return;
    }
    if (action === "sync-clock") {
      const serial = Number(btn.dataset.serial);
      btn.disabled = true;
      try {
        await this._callWS({ type: "uhppote/sync_clock", controller_serial: serial });
        this._showToast("Clock synchronized.", "ok");
        await this._loadOverview();
      } catch (err) {
        this._showToast(`Clock sync failed: ${this._errText(err)}`, "err");
      } finally {
        btn.disabled = false;
      }
      return;
    }
    if (action === "open-link-name") {
      const cardId = Number(btn.dataset.cardId);
      const name = btn.dataset.cardName || "";
      if (!this._cardsData && this._isAdmin) {
        await this._loadCards();
      }
      this._openModal({ type: "link-name", cardId, name });
      return;
    }
    if (action === "clear-link-name") {
      const cardId = Number(btn.dataset.cardId);
      try {
        await this._callWS({ type: "uhppote/set_card_name", card_id: cardId, name: "" });
        this._closeModal();
        this._showToast(`Cleared name for card #${cardId}.`, "ok");
        await this._loadActivity();
        if (this._cardsData) await this._loadCards();
      } catch (err) {
        this._showToast(`Failed clearing name: ${this._errText(err)}`, "err");
      }
      return;
    }
    if (action === "open-add-card") {
      if (!this._cardsData && this._isAdmin) {
        await this._loadCards();
      }
      const prefillId = btn.dataset.cardId ? Number(btn.dataset.cardId) : "";
      this._openModal({
        type: "card-form",
        isEdit: false,
        cardId: prefillId,
        name: "",
        startDate: todayIsoDate(),
        endDate: DEFAULT_END_DATE,
        pin: 0,
        onControllers: {},
      });
      return;
    }
    if (action === "open-edit-card") {
      const cardId = Number(btn.dataset.cardId);
      const card = (this._cardsData && this._cardsData.cards || []).find((c) => c.card_id === cardId);
      if (!card) return;
      this._openModal({
        type: "card-form",
        isEdit: true,
        cardId: card.card_id,
        name: card.name || "",
        startDate: card.start_date || todayIsoDate(),
        endDate: card.end_date || DEFAULT_END_DATE,
        pin: card.pin ?? 0,
        onControllers: card.on_controllers || {},
      });
      return;
    }
    if (action === "perm-all" || action === "perm-none") {
      const serial = btn.dataset.serial;
      const form = this.shadowRoot.getElementById("modal-form");
      if (!form) return;
      const val = action === "perm-all";
      const ctrlBox = form.querySelector(`[name="ctrl_on_${serial}"]`);
      if (ctrlBox && val) ctrlBox.checked = true;
      for (let d = 1; d <= 4; d++) {
        const box = form.querySelector(`[name="perm_${serial}_${d}"]`);
        if (box) box.checked = val;
      }
      return;
    }
    if (action === "open-delete-card") {
      const cardId = Number(btn.dataset.cardId);
      const card = (this._cardsData && this._cardsData.cards || []).find((c) => c.card_id === cardId);
      this._openModal({
        type: "delete-card",
        cardId,
        name: card ? card.name : "",
      });
      return;
    }
    if (action === "open-sync-cards") {
      this._openModal({ type: "sync-cards" });
      return;
    }
    if (action === "save-door-hw") {
      const serial = Number(btn.dataset.serial);
      const door = Number(btn.dataset.door);
      const modeEl = this.shadowRoot.querySelector(`[data-field="door-mode"][data-serial="${serial}"][data-door="${door}"]`);
      const delayEl = this.shadowRoot.querySelector(`[data-field="door-delay"][data-serial="${serial}"][data-door="${door}"]`);
      const mode = modeEl ? modeEl.value : "controlled";
      const delay = delayEl ? Number(delayEl.value) : 3;
      btn.disabled = true;
      try {
        await this._callWS({ type: "uhppote/set_door_mode", controller_serial: serial, door, mode });
        await this._callWS({ type: "uhppote/set_door_delay", controller_serial: serial, door, delay_seconds: delay });
        this._showToast(`Saved Door ${door} config (${modeLabel(mode)}, ${delay}s).`, "ok");
        await this._loadOverview();
      } catch (err) {
        this._showToast(`Failed saving door config: ${this._errText(err)}`, "err");
      } finally {
        btn.disabled = false;
      }
      return;
    }
    if (action === "save-ctrl-names") {
      const serial = Number(btn.dataset.serial);
      const nameEl = this.shadowRoot.querySelector(`[data-field="ctrl-name"][data-serial="${serial}"]`);
      const doorNames = {};
      for (const el of this.shadowRoot.querySelectorAll(`[data-field="door-name"][data-serial="${serial}"]`)) {
        doorNames[el.dataset.door] = el.value.trim();
      }
      btn.disabled = true;
      try {
        await this._callWS({
          type: "uhppote/update_controller_doors",
          controller_serial: serial,
          name: nameEl ? nameEl.value.trim() : undefined,
          door_names: doorNames,
        });
        this._showToast("Updated names and reloaded controller.", "ok");
        await this._loadOverview();
        this._loadActivity();
      } catch (err) {
        this._showToast(`Failed updating names: ${this._errText(err)}`, "err");
      } finally {
        btn.disabled = false;
      }
      return;
    }
    if (action === "add-door") {
      const serial = Number(btn.dataset.serial);
      const chEl = this.shadowRoot.querySelector(`[data-field="add-door-ch"][data-serial="${serial}"]`);
      const nameEl = this.shadowRoot.querySelector(`[data-field="add-door-name"][data-serial="${serial}"]`);
      const ctrl = ((this._overview && this._overview.controllers) || []).find((c) => c.serial === serial);
      if (!ctrl || !chEl) return;
      const newCh = Number(chEl.value);
      const newName = nameEl && nameEl.value.trim() ? nameEl.value.trim() : `Door ${newCh}`;
      const enabled = Array.from(new Set([...(ctrl.enabled_doors || []), newCh])).sort((a, b) => a - b);
      btn.disabled = true;
      try {
        await this._callWS({
          type: "uhppote/update_controller_doors",
          controller_serial: serial,
          enabled_doors: enabled,
          door_names: { [String(newCh)]: newName },
        });
        this._showToast(`Added ${newName} (Door ${newCh}).`, "ok");
        await this._loadOverview();
      } catch (err) {
        this._showToast(`Failed adding door: ${this._errText(err)}`, "err");
      } finally {
        btn.disabled = false;
      }
      return;
    }
    if (action === "remove-door") {
      const serial = Number(btn.dataset.serial);
      const door = Number(btn.dataset.door);
      const ctrl = ((this._overview && this._overview.controllers) || []).find((c) => c.serial === serial);
      if (!ctrl) return;
      const enabled = (ctrl.enabled_doors || []).filter((d) => d !== door);
      btn.disabled = true;
      try {
        await this._callWS({
          type: "uhppote/update_controller_doors",
          controller_serial: serial,
          enabled_doors: enabled,
        });
        this._showToast(`Removed Door ${door} from Home Assistant.`, "ok");
        await this._loadOverview();
      } catch (err) {
        this._showToast(`Failed removing door: ${this._errText(err)}`, "err");
      } finally {
        btn.disabled = false;
      }
      return;
    }
    if (action === "open-add-controller") {
      this._scanResults = null;
      this._scanning = false;
      this._openModal({ type: "add-controller", host: "", port: 60000, name: "", enabledDoors: [1, 2, 3, 4] });
      return;
    }
    if (action === "scan-lan") {
      this._scanning = true;
      this._renderModal();
      try {
        const res = await this._callWS({ type: "uhppote/discover_controllers", timeout: 1.5 });
        this._scanResults = (res && res.controllers) || [];
      } catch (err) {
        this._scanResults = [];
        this._showToast(`LAN scan failed: ${this._errText(err)}`, "err");
      } finally {
        this._scanning = false;
        this._renderModal();
      }
      return;
    }
    if (action === "pick-discovered") {
      const doors = (btn.dataset.doors || "1,2,3,4").split(",").map(Number).filter((n) => n >= 1 && n <= 4);
      this._modal = {
        type: "add-controller",
        host: btn.dataset.ip || "",
        port: 60000,
        name: `UHPPOTE ${btn.dataset.serial || ""}`.trim(),
        enabledDoors: doors.length ? doors : [1, 2, 3, 4],
      };
      this._renderModal();
      return;
    }
    if (action === "open-remove-controller") {
      const serial = Number(btn.dataset.serial);
      const ctrl = ((this._overview && this._overview.controllers) || []).find((c) => c.serial === serial);
      if (!ctrl) return;
      this._openModal({ type: "remove-controller", serial, name: ctrl.name });
    }
  }

  async _handleChange(ev) {
    const el = ev.target;
    if (el.id === "log-door-filter") {
      this._logDoorFilter = el.value;
      await this._loadActivity();
      return;
    }
    if (el.dataset && el.dataset.action === "door-mode-select") {
      const serial = Number(el.dataset.serial);
      const door = Number(el.dataset.door);
      const mode = el.value;
      el.disabled = true;
      try {
        await this._callWS({
          type: "uhppote/set_door_mode",
          controller_serial: serial,
          door,
          mode,
        });
        this._showToast(`Door ${door} set to ${modeLabel(mode)}.`, "ok");
        await Promise.all([this._loadOverview(), this._loadActivity()]);
      } catch (err) {
        this._showToast(`Mode change failed: ${this._errText(err)}`, "err");
      } finally {
        el.disabled = false;
      }
    }
  }

  _handleInput(ev) {
    const el = ev.target;
    if (el.id === "log-search") {
      this._logSearch = el.value;
      this._updateLogList();
      return;
    }
    if (el.id === "cards-search") {
      this._cardsSearch = el.value;
      this._renderCardsManage();
    }
  }

  async _handleSubmit(ev) {
    ev.preventDefault();
    const form = ev.target;
    const m = this._modal;
    if (!m || !form) return;
    const fd = new FormData(form);

    try {
      if (m.type === "link-name") {
        const name = String(fd.get("name") || "").trim();
        await this._callWS({ type: "uhppote/set_card_name", card_id: m.cardId, name });
        this._closeModal();
        this._showToast(name ? `Linked "${name}" to card #${m.cardId}.` : `Cleared name for card #${m.cardId}.`, "ok");
        await this._loadActivity();
        if (this._cardsData) await this._loadCards();
        return;
      }

      if (m.type === "card-form") {
        const cardId = Number(fd.get("card_id"));
        const name = String(fd.get("name") || "").trim();
        const startDate = String(fd.get("start_date") || "").trim();
        const endDate = String(fd.get("end_date") || DEFAULT_END_DATE).trim();
        const pin = Number(fd.get("pin") || 0);
        const ctrls = (this._cardsData && this._cardsData.controllers) || (this._overview && this._overview.controllers) || [];
        const controllerDoors = {};
        const removeFrom = [];

        for (const c of ctrls) {
          const sKey = String(c.serial);
          const enabledOnCtrl = fd.get(`ctrl_on_${sKey}`) !== null;
          if (enabledOnCtrl) {
            controllerDoors[sKey] = [1, 2, 3, 4].map((d) => (fd.get(`perm_${sKey}_${d}`) !== null ? 1 : 0));
          } else if (m.isEdit && m.onControllers && m.onControllers[sKey]) {
            removeFrom.push(Number(c.serial));
          }
        }

        await this._callWS({
          type: "uhppote/put_card",
          card_id: cardId,
          name,
          start_date: startDate,
          end_date: endDate,
          pin,
          controller_doors: controllerDoors,
          remove_from_controllers: removeFrom,
        });
        this._closeModal();
        this._showToast(`Saved card #${cardId}.`, "ok");
        await this._loadCards();
        await this._loadActivity();
        return;
      }

      if (m.type === "delete-card") {
        const ctrls = (this._cardsData && this._cardsData.controllers) || [];
        const selected = ctrls
          .filter((c) => fd.get(`del_ctrl_${c.serial}`) !== null)
          .map((c) => Number(c.serial));
        const removeName = fd.get("remove_name") !== null;
        if (!selected.length && !removeName) {
          this._showToast("Select at least one controller or remove name option.", "warn");
          return;
        }
        await this._callWS({
          type: "uhppote/delete_card",
          card_id: m.cardId,
          controllers: selected,
          remove_name: removeName,
        });
        this._closeModal();
        this._showToast(`Deleted card #${m.cardId}.`, "ok");
        await this._loadCards();
        await this._loadActivity();
        return;
      }

      if (m.type === "sync-cards") {
        const sourceSerial = Number(fd.get("source_serial"));
        const deleteMissing = fd.get("delete_missing") !== null;
        const res = await this._callWS({
          type: "uhppote/sync_cards",
          source_serial: sourceSerial,
          delete_missing: deleteMissing,
        });
        this._closeModal();
        this._showToast(`Synced ${res.card_count} card(s) to ${(res.targets || []).length} controller(s).`, "ok");
        await this._loadCards();
        return;
      }

      if (m.type === "add-controller") {
        const host = String(fd.get("host") || "").trim();
        const port = Number(fd.get("port") || 60000);
        const name = String(fd.get("name") || "").trim();
        const enabledDoors = [1, 2, 3, 4].filter((d) => fd.get(`add_door_${d}`) !== null);
        const res = await this._callWS({
          type: "uhppote/add_controller",
          host,
          port,
          name,
          enabled_doors: enabledDoors,
        });
        this._closeModal();
        this._showToast(`Added controller ${res.name} (SN ${res.serial}).`, "ok");
        await this._loadOverview();
        return;
      }

      if (m.type === "remove-controller") {
        await this._callWS({ type: "uhppote/remove_controller", controller_serial: m.serial });
        this._closeModal();
        this._showToast(`Removed controller ${m.name}.`, "ok");
        await this._loadOverview();
      }
    } catch (err) {
      this._showToast(this._errText(err), "err");
    }
  }
}

class UhppoteDoorCardEditor extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._rendered = false;
  }

  setConfig(config) {
    this._config = { ...(config || {}) };
    if (!this._rendered) {
      this._render();
      this._rendered = true;
    } else {
      this._syncValues();
    }
  }

  set hass(_hass) {
    // Editor does not require live entity lookups
  }

  _render() {
    this.shadowRoot.innerHTML = `
      <style>
        .editor { display: flex; flex-direction: column; gap: 12px; padding: 8px 0; }
        .row { display: flex; flex-direction: column; gap: 4px; font-size: 0.9rem; }
        .check { display: flex; align-items: center; gap: 8px; font-size: 0.9rem; cursor: pointer; }
        input[type="text"], input[type="number"] {
          font: inherit;
          padding: 6px 8px;
          border-radius: 6px;
          border: 1px solid var(--divider-color, #ccc);
          background: var(--card-background-color, #fff);
          color: var(--primary-text-color, #212121);
        }
      </style>
      <div class="editor">
        <div class="row">
          <label for="ed-title">Card Title</label>
          <input id="ed-title" type="text" />
        </div>
        <div class="row">
          <label for="ed-log-limit">Activity Log Limit (10–500)</label>
          <input id="ed-log-limit" type="number" min="10" max="500" />
        </div>
        <label class="check">
          <input id="ed-show-admin" type="checkbox" />
          <span>Show Manage tab to admins</span>
        </label>
        <label class="check">
          <input id="ed-group" type="checkbox" />
          <span>Group doors by controller</span>
        </label>
      </div>
    `;
    this._syncValues();
    this.shadowRoot.addEventListener("input", () => this._emit());
    this.shadowRoot.addEventListener("change", () => this._emit());
  }

  _syncValues() {
    const r = this.shadowRoot;
    const t = r.getElementById("ed-title");
    const l = r.getElementById("ed-log-limit");
    const a = r.getElementById("ed-show-admin");
    const g = r.getElementById("ed-group");
    if (t) t.value = this._config.title ?? "Door Access Control";
    if (l) l.value = this._config.log_limit ?? 50;
    if (a) a.checked = this._config.show_admin_tab !== false;
    if (g) g.checked = this._config.group_by_controller !== false;
  }

  _emit() {
    const r = this.shadowRoot;
    const newConfig = {
      ...this._config,
      type: `custom:${CARD_TAG}`,
      title: r.getElementById("ed-title").value.trim() || "Door Access Control",
      log_limit: Math.max(10, Math.min(500, Number(r.getElementById("ed-log-limit").value) || 50)),
      show_admin_tab: r.getElementById("ed-show-admin").checked,
      group_by_controller: r.getElementById("ed-group").checked,
    };
    this._config = newConfig;
    this.dispatchEvent(
      new CustomEvent("config-changed", {
        detail: { config: newConfig },
        bubbles: true,
        composed: true,
      })
    );
  }
}

if (!customElements.get(CARD_TAG)) {
  customElements.define(CARD_TAG, UhppoteDoorCard);
}
if (!customElements.get(EDITOR_TAG)) {
  customElements.define(EDITOR_TAG, UhppoteDoorCardEditor);
}

window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === CARD_TAG)) {
  window.customCards.push({
    type: CARD_TAG,
    name: "UHPPOTE Door Control",
    description: "Control UHPPOTE doors, view swipe/lock activity logs, and manage cards, people, and doors.",
    preview: true,
  });
}
