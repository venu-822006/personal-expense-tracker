/* ==========================================================================
   LedgerFlow SPA Controller
   Manages Auth, Overview, Transactions, Budgets, Categories, Settings
   ========================================================================== */

(() => {
  const {
    ICON_NAMES,
    PAYMENT_LABELS,
    COLOR_SWATCHES,
    apiRequest,
    escapeHtml,
    iconSvg,
    formatMoney,
    formatDate,
    formatMonthLabel,
    formatMonthLong,
    shiftMonth,
    currentMonthKey,
    todayIso,
  } = window.LF;
  const { renderCashflowChart, renderDonutChart, hideTooltip } = window.LFCharts;

  const state = {
    user: null,
    demoEnabled: true,
    view: "overview",
    month: currentMonthKey(),
    categories: [],
    categoryTab: "expense",
    editingTxId: null,
    txModalType: "expense",
    editingBudgetId: null,
    editingCatId: null,
    selectedColor: COLOR_SWATCHES[0],
    selectedIcon: "tag",
    txFilters: {
      search: "",
      type: "all",
      category_id: "",
      payment_method: "all",
      date_from: "",
      date_to: "",
      sort: "date_desc",
      page: 1,
    },
    confirmCallback: null,
    lastOverview: null,
    aiStatus: null,
    chatHistory: [],
  };

  const VIEW_META = {
    overview: ["Overview", "Monthly financial snapshot"],
    transactions: ["Transactions", "Search, filter, edit, and export entries"],
    budgets: ["Budgets", "Track monthly spending limits by category"],
    categories: ["Categories", "Organize income and expense buckets"],
    ai: ["AI Assistant", "Smart insights, quick-add parsing & budget Q&A"],
  };

  const $ = (id) => document.getElementById(id);

  function currency() {
    return (state.user && state.user.currency) || "INR";
  }

  function toast(message, isError = false) {
    const container = $("toast-container");
    const el = document.createElement("div");
    el.className = `toast ${isError ? "toast--error" : ""}`;
    el.textContent = message;
    container.appendChild(el);
    setTimeout(() => {
      el.remove();
    }, 3400);
  }

  function showFormError(elId, message) {
    const el = $(elId);
    if (!el) return;
    if (!message) {
      el.classList.add("hidden");
      el.textContent = "";
      return;
    }
    el.textContent = message;
    el.classList.remove("hidden");
  }

  /* ============================ THEME ============================ */
  function applyTheme(theme) {
    const mode = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", mode);
    localStorage.setItem("ledgerflow-theme", mode);
    $("theme-icon-moon").classList.toggle("hidden", mode === "dark");
    $("theme-icon-sun").classList.toggle("hidden", mode !== "dark");
    $("theme-label").textContent = mode === "dark" ? "Light mode" : "Dark mode";
  }

  /* ============================ MODALS ============================ */
  function openModal(modalId) {
    $("modal-backdrop").classList.remove("hidden");
    document.querySelectorAll(".modal").forEach((m) => m.classList.add("hidden"));
    const target = $(modalId);
    if (target) target.classList.remove("hidden");
    hideTooltip();
  }

  function closeModals() {
    $("modal-backdrop").classList.add("hidden");
    document.querySelectorAll(".modal").forEach((m) => m.classList.add("hidden"));
    state.confirmCallback = null;
  }

  function openConfirm(title, message, onConfirm) {
    $("confirm-title").textContent = title;
    $("confirm-message").textContent = message;
    state.confirmCallback = onConfirm;
    openModal("confirm-modal");
  }

  /* ============================ SIDEBAR (MOBILE) ============================ */
  function setSidebarOpen(open) {
    $("sidebar").classList.toggle("is-open", open);
    $("sidebar-backdrop").classList.toggle("hidden", !open);
  }

  /* ============================ HEALTH PILL ============================ */
  async function checkHealth() {
    const pill = $("db-status-pill");
    const label = $("db-status-text");
    try {
      const res = await fetch("/api/health", { credentials: "same-origin" });
      const data = await res.json();
      pill.classList.toggle("is-error", !res.ok);
      label.textContent = data.database === "mysql" ? "MySQL" : data.database || "DB";
      pill.title = data.connected
        ? `Connected to ${data.database}`
        : `Database error (${data.database})`;
    } catch {
      pill.classList.add("is-error");
      label.textContent = "Offline";
    }
  }

  /* ============================ AUTH ============================ */
  function switchAuthTab(mode) {
    const isLogin = mode === "login";
    $("tab-login").classList.toggle("is-active", isLogin);
    $("tab-login").setAttribute("aria-selected", String(isLogin));
    $("tab-register").classList.toggle("is-active", !isLogin);
    $("tab-register").setAttribute("aria-selected", String(!isLogin));
    $("login-form").classList.toggle("hidden", !isLogin);
    $("register-form").classList.toggle("hidden", isLogin);
    $("auth-heading").textContent = isLogin ? "Welcome back" : "Create your account";
    $("auth-subheading").textContent = isLogin
      ? "Sign in to manage your personal finances."
      : "Set up a private workspace with starter categories.";
    showFormError("auth-error", "");
  }

  function showAuthScreen() {
    state.user = null;
    $("app-view").classList.add("hidden");
    $("auth-view").classList.remove("hidden");
    $("demo-divider").classList.toggle("hidden", !state.demoEnabled);
    $("demo-login-btn").classList.toggle("hidden", !state.demoEnabled);
  }

  async function enterApp(user) {
    state.user = user;
    $("auth-view").classList.add("hidden");
    $("app-view").classList.remove("hidden");
    updateProfileUi();
    updateMonthUi();
    await loadCategories();
    checkHealth();
    switchView(state.view);
  }

  function updateProfileUi() {
    if (!state.user) return;
    $("user-name").textContent = state.user.name;
    $("user-sub").textContent = state.user.is_demo
      ? `${state.user.currency} • Demo`
      : state.user.currency;
    const initials = state.user.name
      .split(/\s+/)
      .slice(0, 2)
      .map((s) => s[0] || "")
      .join("")
      .toUpperCase();
    $("user-avatar").textContent = initials || "U";
    $("demo-banner").classList.toggle("hidden", !state.user.is_demo);
  }

  function updateMonthUi() {
    $("month-label").textContent = formatMonthLabel(state.month);
    $("budget-month-hint").textContent = formatMonthLong(state.month);
  }

  /* ============================ NAVIGATION ============================ */
  function switchView(viewName) {
    state.view = viewName;
    setSidebarOpen(false);
    hideTooltip();

    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.classList.toggle("is-active", btn.getAttribute("data-view") === viewName);
    });
    document.querySelectorAll(".view-section").forEach((sec) => {
      sec.classList.toggle("hidden", sec.id !== `view-${viewName}`);
    });

    const [title, sub] = VIEW_META[viewName] || VIEW_META.overview;
    $("page-title").textContent = title;
    $("page-subtitle").textContent = sub;
    $("month-switcher").classList.toggle(
      "hidden",
      viewName === "transactions" || viewName === "categories"
    );

    refreshActiveView();
  }

  async function refreshActiveView() {
    if (!state.user) return;
    if (state.view === "overview") return loadOverview();
    if (state.view === "transactions") return loadTransactions();
    if (state.view === "budgets") return loadBudgets();
    if (state.view === "categories") return renderCategories();
    if (state.view === "ai") return loadAiStatus();
  }

  /* ============================ CATEGORIES DATA ============================ */
  async function loadCategories() {
    try {
      const data = await apiRequest("/api/categories");
      state.categories = data.categories || [];
      populateFilterCategories();
      if (state.view === "categories") renderCategories();
    } catch (err) {
      toast(err.message, true);
    }
  }

  function populateFilterCategories() {
    const select = $("tx-filter-category");
    const prev = select.value;
    const opts = ['<option value="">All categories</option>'];
    const expenseCats = state.categories.filter((c) => c.type === "expense");
    const incomeCats = state.categories.filter((c) => c.type === "income");
    if (expenseCats.length) {
      opts.push('<optgroup label="Expenses">');
      expenseCats.forEach((c) => {
        opts.push(`<option value="${c.id}">${escapeHtml(c.name)}</option>`);
      });
      opts.push("</optgroup>");
    }
    if (incomeCats.length) {
      opts.push('<optgroup label="Income">');
      incomeCats.forEach((c) => {
        opts.push(`<option value="${c.id}">${escapeHtml(c.name)}</option>`);
      });
      opts.push("</optgroup>");
    }
    select.innerHTML = opts.join("");
    if ([...select.options].some((o) => o.value === prev)) {
      select.value = prev;
    }
  }

  /* ============================ OVERVIEW ============================ */
  function setDeltaPill(elId, pct, lowerIsBetter = false) {
    const el = $(elId);
    if (pct === null || pct === undefined) {
      el.className = "delta-pill";
      el.textContent = "No prior month data";
      return;
    }
    const sign = pct > 0 ? "+" : "";
    const isPositiveGood = lowerIsBetter ? pct <= 0 : pct >= 0;
    el.className = `delta-pill ${pct === 0 ? "" : isPositiveGood ? "is-good" : "is-bad"}`;
    el.textContent = `${sign}${pct}% vs last month`;
  }

  async function loadOverview() {
    try {
      const data = await apiRequest(`/api/analytics/overview?month=${encodeURIComponent(state.month)}`);
      state.lastOverview = data;
      const cur = currency();
      const k = data.kpis;

      $("kpi-balance").textContent = formatMoney(k.total_balance, cur);
      $("kpi-income").textContent = formatMoney(k.monthly_income, cur);
      $("kpi-expense").textContent = formatMoney(k.monthly_expense, cur);
      $("kpi-savings-rate").textContent = `${k.savings_rate}%`;
      $("kpi-net-caption").textContent = `Net this month: ${k.monthly_net >= 0 ? "+" : ""}${formatMoney(k.monthly_net, cur)}`;

      setDeltaPill("kpi-income-delta", k.income_delta_pct, false);
      setDeltaPill("kpi-expense-delta", k.expense_delta_pct, true);

      renderCashflowChart($("cashflow-chart"), data.trend, cur);
      renderDonutChart($("expense-donut"), data.expense_breakdown, cur);

      // Budget Watch
      const bwEl = $("overview-budgets");
      if (!data.budget_watch || data.budget_watch.length === 0) {
        bwEl.innerHTML = `
          <div class="empty-state" style="padding:20px 10px;">
            <h3>No budgets set for ${escapeHtml(formatMonthLabel(state.month))}</h3>
            <p>Set monthly category limits to track your spending pace.</p>
            <button type="button" class="btn btn--secondary btn--sm" id="ov-set-budget-cta">Set first budget</button>
          </div>`;
        const cta = $("ov-set-budget-cta");
        if (cta) cta.addEventListener("click", () => switchView("budgets"));
      } else {
        bwEl.innerHTML = data.budget_watch
          .map((b) => {
            const width = Math.min(100, Math.max(0, b.percent));
            const statusClass = b.status === "exceeded" ? "is-exceeded" : b.status === "warning" ? "is-warning" : "";
            return `
              <div class="bw-item">
                <div class="bw-top">
                  <span class="bw-title">
                    <span class="donut-swatch" style="background:${escapeHtml(b.category_color)}"></span>
                    <span>${escapeHtml(b.category_name)}</span>
                  </span>
                  <span class="bw-nums"><strong>${escapeHtml(formatMoney(b.spent, cur))}</strong> / ${escapeHtml(formatMoney(b.monthly_limit, cur))}</span>
                </div>
                <div class="progress-track">
                  <div class="progress-fill ${statusClass}" style="width:${width}%"></div>
                </div>
              </div>`;
          })
          .join("");
      }

      // Recent Transactions
      const recEl = $("overview-recent");
      if (!data.recent_transactions || data.recent_transactions.length === 0) {
        recEl.innerHTML = `
          <div class="empty-state" style="padding:20px 10px;">
            <h3>No transactions in ${escapeHtml(formatMonthLabel(state.month))}</h3>
            <p>Click "Add Transaction" to record an expense or income entry.</p>
          </div>`;
      } else {
        recEl.innerHTML = data.recent_transactions
          .map((tx) => {
            const isInc = tx.type === "income";
            const signed = `${isInc ? "+" : "-"}${formatMoney(tx.amount, cur)}`;
            return `
              <div class="recent-row" data-tx-id="${tx.id}" style="cursor:pointer" title="Click to edit">
                <div class="cat-badge-icon" style="background:${escapeHtml(tx.category_color)}">
                  ${iconSvg(tx.category_icon)}
                </div>
                <div class="recent-info">
                  <div class="recent-title">${escapeHtml(tx.title)}</div>
                  <div class="recent-sub">${escapeHtml(tx.category_name || "Uncategorized")} &bull; ${escapeHtml(formatDate(tx.transaction_date))}</div>
                </div>
                <div class="recent-amount ${isInc ? "amt-income" : "amt-expense"}">${escapeHtml(signed)}</div>
              </div>`;
          })
          .join("");
        recEl.querySelectorAll(".recent-row").forEach((row) => {
          const id = Number(row.getAttribute("data-tx-id"));
          const tx = data.recent_transactions.find((item) => item.id === id);
          if (tx) row.addEventListener("click", () => openTxModal(tx));
        });
      }
    } catch (err) {
      toast(err.message, true);
    }
  }

  /* ============================ TRANSACTIONS VIEW ============================ */
  function buildTxQueryParams(includePaging = true) {
    const f = state.txFilters;
    const params = new URLSearchParams();
    if (f.search.trim()) params.set("search", f.search.trim());
    if (f.type && f.type !== "all") params.set("type", f.type);
    if (f.category_id) params.set("category_id", f.category_id);
    if (f.payment_method && f.payment_method !== "all") params.set("payment_method", f.payment_method);
    if (f.date_from) params.set("date_from", f.date_from);
    if (f.date_to) params.set("date_to", f.date_to);
    if (f.sort) params.set("sort", f.sort);
    if (includePaging) {
      params.set("page", String(f.page));
      params.set("per_page", "12");
    }
    return params.toString();
  }

  async function loadTransactions() {
    try {
      const qs = buildTxQueryParams(true);
      const data = await apiRequest(`/api/transactions?${qs}`);
      const cur = currency();
      const s = data.summary;

      $("tx-sum-count").textContent = String(s.count);
      $("tx-sum-income").textContent = formatMoney(s.income, cur);
      $("tx-sum-expense").textContent = formatMoney(s.expense, cur);
      $("tx-sum-net").textContent = `${s.net >= 0 ? "+" : ""}${formatMoney(s.net, cur)}`;

      const tbody = $("tx-table-body");
      const empty = $("tx-empty-state");
      const rows = data.transactions || [];

      if (rows.length === 0) {
        tbody.innerHTML = "";
        empty.classList.remove("hidden");
        empty.innerHTML = `
          <h3>No matching transactions</h3>
          <p>Try adjusting your search filters or add a new entry.</p>
          <button type="button" class="btn btn--primary btn--sm" id="tx-empty-add">+ Add Transaction</button>`;
        $("tx-empty-add").addEventListener("click", () => openTxModal(null));
      } else {
        empty.classList.add("hidden");
        tbody.innerHTML = rows
          .map((tx) => {
            const isInc = tx.type === "income";
            const signed = `${isInc ? "+" : "-"}${formatMoney(tx.amount, cur)}`;
            const method = PAYMENT_LABELS[tx.payment_method] || tx.payment_method;
            return `
              <tr>
                <td>
                  <div class="entry-cell">
                    <div class="cat-badge-icon" style="background:${escapeHtml(tx.category_color)}">
                      ${iconSvg(tx.category_icon)}
                    </div>
                    <div>
                      <div class="entry-title">${escapeHtml(tx.title)}</div>
                      ${tx.notes ? `<div class="entry-notes">${escapeHtml(tx.notes)}</div>` : ""}
                    </div>
                  </div>
                </td>
                <td>
                  <span class="cat-pill">
                    <span class="cat-pill__dot" style="background:${escapeHtml(tx.category_color)}"></span>
                    ${escapeHtml(tx.category_name || "Category")}
                  </span>
                </td>
                <td class="tabular">${escapeHtml(formatDate(tx.transaction_date))}</td>
                <td><span class="method-pill">${escapeHtml(method)}</span></td>
                <td class="num-col ${isInc ? "amt-income" : "amt-expense"}" style="font-weight:700">${escapeHtml(signed)}</td>
                <td class="actions-col">
                  <div class="row-actions">
                    <button type="button" class="icon-btn tx-edit-btn" data-id="${tx.id}" aria-label="Edit transaction">
                      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>
                    </button>
                    <button type="button" class="icon-btn icon-btn--danger tx-del-btn" data-id="${tx.id}" data-title="${escapeHtml(tx.title)}" aria-label="Delete transaction">
                      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/></svg>
                    </button>
                  </div>
                </td>
              </tr>`;
          })
          .join("");

        tbody.querySelectorAll(".tx-edit-btn").forEach((btn) => {
          const tx = rows.find((item) => item.id === Number(btn.getAttribute("data-id")));
          if (tx) btn.addEventListener("click", () => openTxModal(tx));
        });
        tbody.querySelectorAll(".tx-del-btn").forEach((btn) => {
          const id = Number(btn.getAttribute("data-id"));
          const title = btn.getAttribute("data-title");
          btn.addEventListener("click", () => {
            openConfirm(
              "Delete Transaction",
              `Remove "${title}" from your ledger? This cannot be undone.`,
              async () => {
                await apiRequest(`/api/transactions/${id}`, { method: "DELETE" });
                toast("Transaction deleted");
                await loadTransactions();
                await loadCategories();
              }
            );
          });
        });
      }

      // Pagination
      const pg = data.pagination;
      const pgEl = $("tx-pagination");
      pgEl.innerHTML = `
        <span>Page ${pg.page} of ${pg.total_pages} (${pg.total} total)</span>
        <div class="pagination-btns">
          <button type="button" class="btn btn--ghost btn--sm" id="pg-prev" ${pg.page <= 1 ? "disabled" : ""}>Previous</button>
          <button type="button" class="btn btn--ghost btn--sm" id="pg-next" ${pg.page >= pg.total_pages ? "disabled" : ""}>Next</button>
        </div>`;
      $("pg-prev").addEventListener("click", () => {
        if (state.txFilters.page > 1) {
          state.txFilters.page -= 1;
          loadTransactions();
        }
      });
      $("pg-next").addEventListener("click", () => {
        if (pg.page < pg.total_pages) {
          state.txFilters.page += 1;
          loadTransactions();
        }
      });
    } catch (err) {
      toast(err.message, true);
    }
  }

  function exportCsv() {
    const qs =
      state.view === "transactions"
        ? buildTxQueryParams(false)
        : `month=${encodeURIComponent(state.month)}`;
    window.location.href = `/api/transactions/export?${qs}`;
  }

  /* ============================ TRANSACTION MODAL ============================ */
  function setTxModalType(txType, selectedCatId = null) {
    state.txModalType = txType;
    $("tx-type-expense").classList.toggle("is-active", txType === "expense");
    $("tx-type-income").classList.toggle("is-active", txType === "income");

    const select = $("tx-category");
    const matching = state.categories.filter((c) => c.type === txType);
    if (matching.length === 0) {
      select.innerHTML = '<option value="">No categories — create one first</option>';
      return;
    }
    select.innerHTML = matching
      .map((c) => `<option value="${c.id}">${escapeHtml(c.name)}</option>`)
      .join("");
    if (selectedCatId && matching.some((c) => c.id === Number(selectedCatId))) {
      select.value = String(selectedCatId);
    }
  }

  function openTxModal(tx = null, isPrefill = false) {
    state.editingTxId = tx && !isPrefill ? tx.id : null;
    showFormError("tx-form-error", "");
    $("tx-modal-title").textContent =
      tx && !isPrefill
        ? "Edit Transaction"
        : isPrefill
        ? "Review AI-Parsed Entry"
        : "Add Transaction";
    $("tx-save-btn").textContent = tx && !isPrefill ? "Save Changes" : "Save Transaction";

    if (tx) {
      $("tx-amount").value = Number(tx.amount).toFixed(2);
      $("tx-date").value = tx.transaction_date;
      $("tx-title").value = tx.title;
      $("tx-method").value = tx.payment_method;
      $("tx-notes").value = tx.notes || "";
      setTxModalType(tx.type, tx.category_id);
    } else {
      $("tx-amount").value = "";
      $("tx-date").value = todayIso();
      $("tx-title").value = "";
      $("tx-method").value = "card";
      $("tx-notes").value = "";
      setTxModalType("expense");
    }

    openModal("tx-modal");
    setTimeout(() => $("tx-amount").focus(), 40);
  }

  /* ============================ BUDGETS VIEW ============================ */
  async function loadBudgets() {
    try {
      const data = await apiRequest(`/api/budgets?month=${encodeURIComponent(state.month)}`);
      const cur = currency();
      const s = data.summary;

      $("budget-sum-limit").textContent = formatMoney(s.total_limit, cur);
      $("budget-sum-spent").textContent = formatMoney(s.total_spent, cur);
      $("budget-sum-remaining").textContent = formatMoney(s.total_remaining, cur);
      $("budget-sum-remaining").style.color = s.total_remaining < 0 ? "var(--danger)" : "";
      $("budget-sum-pct").textContent = `${s.percent}%`;

      const grid = $("budgets-grid");
      const empty = $("budgets-empty");
      const rows = data.budgets || [];

      if (rows.length === 0) {
        grid.innerHTML = "";
        empty.classList.remove("hidden");
        empty.innerHTML = `
          <h3>No budgets for ${escapeHtml(formatMonthLong(state.month))}</h3>
          <p>Set a monthly spending limit for any expense category, or copy last month's plan.</p>
          <button type="button" class="btn btn--primary btn--sm" id="budget-empty-add">+ Set First Budget</button>`;
        $("budget-empty-add").addEventListener("click", () => openBudgetModal(null));
        return;
      }

      empty.classList.add("hidden");
      grid.innerHTML = rows
        .map((b) => {
          const width = Math.min(100, Math.max(0, b.percent));
          const statusClass = b.status === "exceeded" ? "is-exceeded" : b.status === "warning" ? "is-warning" : "";
          const badgeLabel = b.status === "exceeded" ? "Over budget" : b.status === "warning" ? "Watch" : "On track";
          const remText =
            b.remaining >= 0
              ? `${formatMoney(b.remaining, cur)} left`
              : `${formatMoney(Math.abs(b.remaining), cur)} over`;
          return `
            <article class="budget-card">
              <div class="budget-card__head">
                <div class="budget-card__title">
                  <div class="cat-badge-icon" style="background:${escapeHtml(b.category_color)}">
                    ${iconSvg(b.category_icon)}
                  </div>
                  <span>${escapeHtml(b.category_name)}</span>
                </div>
                <div class="row-actions">
                  <button type="button" class="icon-btn budget-edit-btn" data-id="${b.id}" aria-label="Edit budget">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>
                  </button>
                  <button type="button" class="icon-btn icon-btn--danger budget-del-btn" data-id="${b.id}" data-name="${escapeHtml(b.category_name)}" aria-label="Delete budget">
                    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/></svg>
                  </button>
                </div>
              </div>
              <div class="budget-figures">
                <span class="budget-spent">${escapeHtml(formatMoney(b.spent, cur))}</span>
                <span class="budget-limit">of ${escapeHtml(formatMoney(b.monthly_limit, cur))}</span>
              </div>
              <div class="progress-track">
                <div class="progress-fill ${statusClass}" style="width:${width}%"></div>
              </div>
              <div class="budget-foot">
                <span class="status-tag status-tag--${b.status}">${badgeLabel} (${b.percent}%)</span>
                <span style="color:${b.remaining < 0 ? "var(--danger)" : "var(--text-muted)"};font-weight:600">${escapeHtml(remText)}</span>
              </div>
            </article>`;
        })
        .join("");

      grid.querySelectorAll(".budget-edit-btn").forEach((btn) => {
        const b = rows.find((item) => item.id === Number(btn.getAttribute("data-id")));
        if (b) btn.addEventListener("click", () => openBudgetModal(b));
      });
      grid.querySelectorAll(".budget-del-btn").forEach((btn) => {
        const id = Number(btn.getAttribute("data-id"));
        const name = btn.getAttribute("data-name");
        btn.addEventListener("click", () => {
          openConfirm(
            "Delete Budget",
            `Remove the monthly budget for "${name}" in ${formatMonthLong(state.month)}?`,
            async () => {
              await apiRequest(`/api/budgets/${id}`, { method: "DELETE" });
              toast("Budget removed");
              loadBudgets();
            }
          );
        });
      });
    } catch (err) {
      toast(err.message, true);
    }
  }

  function openBudgetModal(budget = null) {
    state.editingBudgetId = budget ? budget.id : null;
    showFormError("budget-form-error", "");
    $("budget-modal-title").textContent = budget ? "Edit Budget Limit" : "Set Monthly Budget";
    $("budget-month-hint").textContent = formatMonthLong(state.month);

    const select = $("budget-category");
    const expenseCats = state.categories.filter((c) => c.type === "expense");
    select.innerHTML = expenseCats
      .map((c) => `<option value="${c.id}">${escapeHtml(c.name)}</option>`)
      .join("");
    select.disabled = Boolean(budget);

    if (budget) {
      select.value = String(budget.category_id);
      $("budget-limit").value = Number(budget.monthly_limit).toFixed(2);
    } else {
      $("budget-limit").value = "";
    }
    openModal("budget-modal");
  }

  /* ============================ CATEGORIES VIEW ============================ */
  function renderCategories() {
    const isExp = state.categoryTab === "expense";
    $("cat-tab-expense").classList.toggle("is-active", isExp);
    $("cat-tab-income").classList.toggle("is-active", !isExp);

    const list = state.categories.filter((c) => c.type === state.categoryTab);
    const grid = $("categories-grid");
    const empty = $("categories-empty");

    if (list.length === 0) {
      grid.innerHTML = "";
      empty.classList.remove("hidden");
      empty.innerHTML = `
        <h3>No ${escapeHtml(state.categoryTab)} categories</h3>
        <p>Create a custom category to organize your entries.</p>`;
      return;
    }

    empty.classList.add("hidden");
    grid.innerHTML = list
      .map(
        (c) => `
          <article class="cat-card">
            <div class="cat-card__left">
              <div class="cat-badge-icon" style="background:${escapeHtml(c.color)}">
                ${iconSvg(c.icon)}
              </div>
              <div style="min-width:0">
                <div class="cat-card__name">${escapeHtml(c.name)}</div>
                <div class="cat-card__count">${c.transaction_count || 0} transaction(s)</div>
              </div>
            </div>
            <div class="row-actions">
              <button type="button" class="icon-btn cat-edit-btn" data-id="${c.id}" aria-label="Edit category">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>
              </button>
              <button type="button" class="icon-btn icon-btn--danger cat-del-btn" data-id="${c.id}" data-name="${escapeHtml(c.name)}" aria-label="Delete category">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/></svg>
              </button>
            </div>
          </article>`
      )
      .join("");

    grid.querySelectorAll(".cat-edit-btn").forEach((btn) => {
      const cat = list.find((c) => c.id === Number(btn.getAttribute("data-id")));
      if (cat) btn.addEventListener("click", () => openCategoryModal(cat));
    });
    grid.querySelectorAll(".cat-del-btn").forEach((btn) => {
      const id = Number(btn.getAttribute("data-id"));
      const name = btn.getAttribute("data-name");
      btn.addEventListener("click", () => {
        openConfirm(
          "Delete Category",
          `Delete "${name}"? Categories with existing transactions cannot be removed.`,
          async () => {
            await apiRequest(`/api/categories/${id}`, { method: "DELETE" });
            toast("Category deleted");
            await loadCategories();
          }
        );
      });
    });
  }

  function renderCategoryPickers() {
    $("cat-color-picker").innerHTML = COLOR_SWATCHES.map(
      (hex) =>
        `<button type="button" class="swatch-btn ${state.selectedColor === hex ? "is-selected" : ""}" data-color="${hex}" style="background:${hex}" aria-label="Color ${hex}"></button>`
    ).join("");
    $("cat-color-picker")
      .querySelectorAll(".swatch-btn")
      .forEach((btn) => {
        btn.addEventListener("click", () => {
          state.selectedColor = btn.getAttribute("data-color");
          renderCategoryPickers();
        });
      });

    $("cat-icon-picker").innerHTML = ICON_NAMES.map(
      (name) =>
        `<button type="button" class="icon-choice-btn ${state.selectedIcon === name ? "is-selected" : ""}" data-icon="${name}" aria-label="Icon ${name}">${iconSvg(name)}</button>`
    ).join("");
    $("cat-icon-picker")
      .querySelectorAll(".icon-choice-btn")
      .forEach((btn) => {
        btn.addEventListener("click", () => {
          state.selectedIcon = btn.getAttribute("data-icon");
          renderCategoryPickers();
        });
      });
  }

  function openCategoryModal(cat = null) {
    state.editingCatId = cat ? cat.id : null;
    showFormError("cat-form-error", "");
    $("cat-modal-title").textContent = cat ? "Edit Category" : "New Category";
    $("cat-type-field").classList.toggle("hidden", Boolean(cat));
    if (cat) {
      $("cat-name").value = cat.name;
      $("cat-type").value = cat.type;
      state.selectedColor = cat.color;
      state.selectedIcon = cat.icon;
    } else {
      $("cat-name").value = "";
      $("cat-type").value = state.categoryTab;
      state.selectedColor = COLOR_SWATCHES[0];
      state.selectedIcon = state.categoryTab === "income" ? "briefcase" : "tag";
    }
    renderCategoryPickers();
    openModal("category-modal");
  }

  /* ============================ AI ASSISTANT ============================ */
  async function loadAiStatus() {
    try {
      const status = await apiRequest("/api/ai/status");
      state.aiStatus = status;
      const textEl = $("ai-mode-text");
      const pill = $("ai-mode-pill");
      if (status.active_mode === "gemini") {
        textEl.innerHTML = `Connected to <strong>Google Gemini</strong> (<code>${escapeHtml(status.model)}</code>) with <code>store=False</code> privacy.`;
        pill.className = "delta-pill is-good";
        pill.textContent = "Gemini Live";
      } else if (status.active_mode === "unavailable") {
        textEl.innerHTML = `AI is disabled until <code>GEMINI_API_KEY</code> is added to <code>.env</code>.`;
        pill.className = "delta-pill is-bad";
        pill.textContent = "Key Required";
      } else {
        textEl.innerHTML = `Running <strong>Local Smart Mode</strong> (add <code>GEMINI_API_KEY</code> in <code>.env</code> to enable live Gemini <code>${escapeHtml(status.model)}</code>).`;
        pill.className = "delta-pill";
        pill.textContent = "Local Fallback";
      }
    } catch (err) {
      toast(err.message, true);
    }
  }

  function renderAiInsights(data) {
    const ins = data.insights;
    const scoreClass =
      ins.health_score >= 75 ? "" : ins.health_score >= 50 ? "is-warning" : "is-bad";
    const engineLabel = data.mode === "gemini" ? "Gemini AI" : "Local Analytics";
    const alertsHtml =
      ins.alerts && ins.alerts.length
        ? `<div class="ai-section-block">
             <h3>Budget Alerts</h3>
             <ul class="ai-bullet-list ai-bullet-list--alert">
               ${ins.alerts.map((a) => `<li>${escapeHtml(a)}</li>`).join("")}
             </ul>
           </div>`
        : "";
    $("ai-insights-body").innerHTML = `
      <div class="ai-score-card">
        <div class="ai-score-circle ${scoreClass}">${ins.health_score}</div>
        <div>
          <div class="ai-headline">${escapeHtml(ins.headline)}</div>
          <div class="kpi-muted" style="margin-top:4px">Engine: ${escapeHtml(engineLabel)} &bull; ${escapeHtml(formatMonthLabel(data.month))}</div>
        </div>
      </div>
      <div class="ai-section-block">
        <h3>Key Observations</h3>
        <ul class="ai-bullet-list">
          ${(ins.highlights || []).map((h) => `<li>${escapeHtml(h)}</li>`).join("")}
        </ul>
      </div>
      ${alertsHtml}
      <div class="ai-section-block">
        <h3>Saving Tips</h3>
        <ul class="ai-bullet-list ai-bullet-list--tip">
          ${(ins.tips || []).map((t) => `<li>${escapeHtml(t)}</li>`).join("")}
        </ul>
      </div>`;
  }

  function appendChatBubble(role, text) {
    const log = $("ai-chat-log");
    const div = document.createElement("div");
    div.className = `chat-msg chat-msg--${role === "user" ? "user" : "assistant"}`;
    div.textContent = text;
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
  }

  async function sendAiChat(message) {
    const trimmed = message.trim();
    if (!trimmed) return;
    appendChatBubble("user", trimmed);
    $("ai-chat-input").value = "";
    const sendBtn = $("ai-chat-send");
    sendBtn.disabled = true;

    try {
      const res = await apiRequest("/api/ai/chat", {
        method: "POST",
        body: {
          message: trimmed,
          month: state.month,
          history: state.chatHistory,
        },
      });
      const tag = res.mode === "gemini" ? "" : "\n\n[Local analytics mode]";
      appendChatBubble("assistant", res.reply + tag);
      state.chatHistory.push({ role: "user", content: trimmed });
      state.chatHistory.push({ role: "assistant", content: res.reply });
      if (state.chatHistory.length > 10) state.chatHistory = state.chatHistory.slice(-10);
      if (res.warning) toast(res.warning, true);
    } catch (err) {
      appendChatBubble("assistant", `Error: ${err.message}`);
      toast(err.message, true);
    } finally {
      sendBtn.disabled = false;
    }
  }

  /* ============================ SETTINGS MODAL ============================ */
  function openSettingsModal() {
    if (!state.user) return;
    showFormError("settings-form-error", "");
    $("settings-name").value = state.user.name;
    $("settings-email").value = state.user.email;
    $("settings-currency").value = state.user.currency;
    openModal("settings-modal");
  }

  /* ============================ EVENT WIRING ============================ */
  function wireEvents() {
    // Theme
    $("theme-toggle-btn").addEventListener("click", () => {
      const current = document.documentElement.getAttribute("data-theme") || "light";
      applyTheme(current === "dark" ? "light" : "dark");
    });

    // Mobile sidebar
    $("sidebar-open-btn").addEventListener("click", () => setSidebarOpen(true));
    $("sidebar-close-btn").addEventListener("click", () => setSidebarOpen(false));
    $("sidebar-backdrop").addEventListener("click", () => setSidebarOpen(false));

    // Auth tabs & forms
    $("tab-login").addEventListener("click", () => switchAuthTab("login"));
    $("tab-register").addEventListener("click", () => switchAuthTab("register"));

    $("login-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      showFormError("auth-error", "");
      const btn = $("login-submit");
      btn.disabled = true;
      try {
        const data = await apiRequest("/api/auth/login", {
          method: "POST",
          body: {
            email: $("login-email").value,
            password: $("login-password").value,
          },
        });
        toast(`Welcome back, ${data.user.name}`);
        await enterApp(data.user);
      } catch (err) {
        showFormError("auth-error", err.message);
      } finally {
        btn.disabled = false;
      }
    });

    $("register-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      showFormError("auth-error", "");
      const btn = $("reg-submit");
      btn.disabled = true;
      try {
        const data = await apiRequest("/api/auth/register", {
          method: "POST",
          body: {
            name: $("reg-name").value,
            email: $("reg-email").value,
            password: $("reg-password").value,
            currency: $("reg-currency").value,
          },
        });
        toast("Account created with starter categories");
        await enterApp(data.user);
      } catch (err) {
        showFormError("auth-error", err.message);
      } finally {
        btn.disabled = false;
      }
    });

    $("demo-login-btn").addEventListener("click", async () => {
      showFormError("auth-error", "");
      const btn = $("demo-login-btn");
      btn.disabled = true;
      try {
        const data = await apiRequest("/api/auth/demo", { method: "POST", body: {} });
        toast("Loaded demo workspace");
        await enterApp(data.user);
      } catch (err) {
        showFormError("auth-error", err.message);
      } finally {
        btn.disabled = false;
      }
    });

    $("logout-btn").addEventListener("click", async () => {
      try {
        await apiRequest("/api/auth/logout", { method: "POST", body: {} });
      } catch {
        // Proceed cleanly to sign-in screen
      }
      state.view = "overview";
      state.chatHistory = [];
      $("ai-chat-log").innerHTML =
        '<div class="chat-msg chat-msg--assistant">Hi! Ask me anything about your selected month\'s income, categories, or budgets.</div>';
      $("ai-insights-body").innerHTML =
        '<div class="empty-state" style="padding:26px 12px;"><h3>Ready to review this month</h3><p>Click <strong>Generate Insights</strong> for a health score, budget alerts, and student-friendly saving tips.</p></div>';
      showAuthScreen();
      toast("Signed out");
    });

    // Navigation
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.getAttribute("data-view")));
    });
    document.querySelectorAll("[data-goto]").forEach((btn) => {
      btn.addEventListener("click", () => switchView(btn.getAttribute("data-goto")));
    });

    // Month switcher
    $("month-prev-btn").addEventListener("click", () => {
      state.month = shiftMonth(state.month, -1);
      updateMonthUi();
      refreshActiveView();
    });
    $("month-next-btn").addEventListener("click", () => {
      state.month = shiftMonth(state.month, 1);
      updateMonthUi();
      refreshActiveView();
    });

    // Quick actions
    $("sidebar-add-btn").addEventListener("click", () => openTxModal(null));
    $("topbar-add-btn").addEventListener("click", () => openTxModal(null));
    $("topbar-export-btn").addEventListener("click", exportCsv);
    $("profile-btn").addEventListener("click", openSettingsModal);

    // AI Quick-Add bar on Overview
    $("ai-quickadd-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const input = $("ai-quickadd-input");
      const text = input.value.trim();
      if (text.length < 3) {
        toast("Describe an expense or income first (e.g. 'Spent 120 on canteen UPI')", true);
        return;
      }
      const btn = $("ai-quickadd-btn");
      btn.disabled = true;
      btn.textContent = "Parsing...";
      try {
        const res = await apiRequest("/api/ai/parse-expense", {
          method: "POST",
          body: { text },
        });
        input.value = "";
        openTxModal(res.transaction, true);
        const label = res.mode === "gemini" ? "Parsed with Gemini AI" : "Parsed with local smart rules";
        toast(res.warning ? `${label} (fallback)` : label);
      } catch (err) {
        toast(err.message, true);
      } finally {
        btn.disabled = false;
        btn.textContent = "Parse & Add";
      }
    });

    // AI Assistant view actions
    $("ai-insights-btn").addEventListener("click", async () => {
      const btn = $("ai-insights-btn");
      btn.disabled = true;
      btn.textContent = "Analyzing...";
      try {
        const data = await apiRequest("/api/ai/insights", {
          method: "POST",
          body: { month: state.month },
        });
        renderAiInsights(data);
        toast(data.mode === "gemini" ? "Gemini insights ready" : "Local insights ready");
      } catch (err) {
        toast(err.message, true);
      } finally {
        btn.disabled = false;
        btn.textContent = "Generate Insights";
      }
    });

    $("ai-chat-form").addEventListener("submit", (e) => {
      e.preventDefault();
      sendAiChat($("ai-chat-input").value);
    });

    document.querySelectorAll(".ai-chip").forEach((chip) => {
      chip.addEventListener("click", () => sendAiChat(chip.getAttribute("data-prompt") || ""));
    });

    // Transaction type toggle in modal
    $("tx-type-expense").addEventListener("click", () => setTxModalType("expense"));
    $("tx-type-income").addEventListener("click", () => setTxModalType("income"));

    // Transaction form submit
    $("tx-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      showFormError("tx-form-error", "");
      const payload = {
        type: state.txModalType,
        amount: $("tx-amount").value,
        transaction_date: $("tx-date").value,
        title: $("tx-title").value,
        category_id: Number($("tx-category").value),
        payment_method: $("tx-method").value,
        notes: $("tx-notes").value,
      };
      try {
        if (state.editingTxId) {
          await apiRequest(`/api/transactions/${state.editingTxId}`, {
            method: "PUT",
            body: payload,
          });
          toast("Transaction updated");
        } else {
          await apiRequest("/api/transactions", { method: "POST", body: payload });
          toast("Transaction saved");
        }
        closeModals();
        await loadCategories();
        await refreshActiveView();
      } catch (err) {
        showFormError("tx-form-error", err.message);
      }
    });

    // Transaction filters
    let searchTimer = null;
    $("tx-search").addEventListener("input", () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => {
        state.txFilters.search = $("tx-search").value;
        state.txFilters.page = 1;
        loadTransactions();
      }, 240);
    });
    const filterBindings = [
      ["tx-filter-type", "type"],
      ["tx-filter-category", "category_id"],
      ["tx-filter-method", "payment_method"],
      ["tx-filter-from", "date_from"],
      ["tx-filter-to", "date_to"],
      ["tx-sort", "sort"],
    ];
    filterBindings.forEach(([id, key]) => {
      $(id).addEventListener("change", () => {
        state.txFilters[key] = $(id).value;
        state.txFilters.page = 1;
        loadTransactions();
      });
    });
    $("tx-reset-filters").addEventListener("click", () => {
      state.txFilters = {
        search: "",
        type: "all",
        category_id: "",
        payment_method: "all",
        date_from: "",
        date_to: "",
        sort: "date_desc",
        page: 1,
      };
      $("tx-search").value = "";
      $("tx-filter-type").value = "all";
      $("tx-filter-category").value = "";
      $("tx-filter-method").value = "all";
      $("tx-filter-from").value = "";
      $("tx-filter-to").value = "";
      $("tx-sort").value = "date_desc";
      loadTransactions();
    });

    // Budgets
    $("budget-add-btn").addEventListener("click", () => openBudgetModal(null));
    $("budget-copy-btn").addEventListener("click", async () => {
      try {
        const res = await apiRequest("/api/budgets/copy-previous", {
          method: "POST",
          body: { month_key: state.month },
        });
        toast(`Copied ${res.copied} budget(s) from ${formatMonthLabel(res.source_month)}`);
        loadBudgets();
      } catch (err) {
        toast(err.message, true);
      }
    });
    $("budget-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      showFormError("budget-form-error", "");
      try {
        if (state.editingBudgetId) {
          await apiRequest(`/api/budgets/${state.editingBudgetId}`, {
            method: "PUT",
            body: { monthly_limit: $("budget-limit").value },
          });
          toast("Budget updated");
        } else {
          await apiRequest("/api/budgets", {
            method: "POST",
            body: {
              category_id: Number($("budget-category").value),
              month_key: state.month,
              monthly_limit: $("budget-limit").value,
            },
          });
          toast("Budget saved");
        }
        closeModals();
        loadBudgets();
      } catch (err) {
        showFormError("budget-form-error", err.message);
      }
    });

    // Categories
    $("cat-tab-expense").addEventListener("click", () => {
      state.categoryTab = "expense";
      renderCategories();
    });
    $("cat-tab-income").addEventListener("click", () => {
      state.categoryTab = "income";
      renderCategories();
    });
    $("cat-add-btn").addEventListener("click", () => openCategoryModal(null));
    $("category-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      showFormError("cat-form-error", "");
      const body = {
        name: $("cat-name").value,
        color: state.selectedColor,
        icon: state.selectedIcon,
      };
      try {
        if (state.editingCatId) {
          await apiRequest(`/api/categories/${state.editingCatId}`, { method: "PUT", body });
          toast("Category updated");
        } else {
          body.type = $("cat-type").value;
          await apiRequest("/api/categories", { method: "POST", body });
          state.categoryTab = body.type;
          toast("Category created");
        }
        closeModals();
        await loadCategories();
        renderCategories();
      } catch (err) {
        showFormError("cat-form-error", err.message);
      }
    });

    // Settings
    $("settings-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      showFormError("settings-form-error", "");
      try {
        const data = await apiRequest("/api/auth/profile", {
          method: "PATCH",
          body: {
            name: $("settings-name").value,
            currency: $("settings-currency").value,
          },
        });
        state.user = data.user;
        updateProfileUi();
        closeModals();
        toast("Settings saved");
        refreshActiveView();
      } catch (err) {
        showFormError("settings-form-error", err.message);
      }
    });

    // Confirm modal
    $("confirm-ok-btn").addEventListener("click", async () => {
      const fn = state.confirmCallback;
      closeModals();
      if (fn) {
        try {
          await fn();
        } catch (err) {
          toast(err.message, true);
        }
      }
    });

    // Close modals
    document.querySelectorAll(".modal-close").forEach((btn) => {
      btn.addEventListener("click", closeModals);
    });
    $("modal-backdrop").addEventListener("click", (e) => {
      if (e.target === $("modal-backdrop")) closeModals();
    });

    // Keyboard shortcuts
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        closeModals();
        setSidebarOpen(false);
        return;
      }
      if (!state.user) return;
      const tag = (e.target && e.target.tagName) || "";
      const typing = ["INPUT", "TEXTAREA", "SELECT"].includes(tag);
      const modalOpen = !$("modal-backdrop").classList.contains("hidden");
      if (!typing && !modalOpen && e.key.toLowerCase() === "n" && !e.ctrlKey && !e.metaKey) {
        e.preventDefault();
        openTxModal(null);
      }
    });
  }

  /* ============================ BOOTSTRAP ============================ */
  async function init() {
    applyTheme(localStorage.getItem("ledgerflow-theme") || "light");
    wireEvents();
    try {
      const data = await apiRequest("/api/auth/me");
      state.demoEnabled = data.demo_enabled !== false;
      if (data.authenticated && data.user) {
        await enterApp(data.user);
      } else {
        showAuthScreen();
      }
    } catch {
      showAuthScreen();
    } finally {
      $("boot-loader").classList.add("hidden");
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
