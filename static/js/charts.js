/* ==========================================================================
   Pure SVG Interactive Charts (Cashflow Bar Chart + Category Donut Chart)
   Zero external CDN dependencies.
   ========================================================================== */

(() => {
  const { escapeHtml, formatMoney, formatCompactMoney } = window.LF;

  function getTooltipEl() {
    return document.getElementById("chart-tooltip");
  }

  function showTooltip(evt, html) {
    const el = getTooltipEl();
    if (!el) return;
    el.innerHTML = html;
    el.classList.remove("hidden");
    positionTooltip(evt);
  }

  function positionTooltip(evt) {
    const el = getTooltipEl();
    if (!el || el.classList.contains("hidden")) return;
    const pad = 14;
    const rect = el.getBoundingClientRect();
    let x = evt.clientX + pad;
    let y = evt.clientY - rect.height - 10;
    if (x + rect.width > window.innerWidth - 10) {
      x = evt.clientX - rect.width - pad;
    }
    if (y < 10) {
      y = evt.clientY + pad;
    }
    el.style.left = `${x}px`;
    el.style.top = `${y}px`;
  }

  function hideTooltip() {
    const el = getTooltipEl();
    if (el) el.classList.add("hidden");
  }

  function niceMax(value) {
    if (value <= 0) return 100;
    const magnitude = Math.pow(10, Math.floor(Math.log10(value)));
    const scaled = value / magnitude;
    if (scaled <= 1.2) return 1.2 * magnitude;
    if (scaled <= 2) return 2 * magnitude;
    if (scaled <= 4) return 4 * magnitude;
    if (scaled <= 6) return 6 * magnitude;
    if (scaled <= 8) return 8 * magnitude;
    return 10 * magnitude;
  }

  function renderCashflowChart(container, trend, currency) {
    if (!container) return;
    hideTooltip();

    const hasData = trend && trend.some((pt) => pt.income > 0 || pt.expense > 0);
    if (!hasData) {
      container.innerHTML = `
        <div class="empty-state">
          <h3>No cashflow history yet</h3>
          <p>Add your first income or expense transaction to see monthly trends.</p>
        </div>`;
      return;
    }

    const W = 640;
    const H = 250;
    const m = { top: 18, right: 16, bottom: 34, left: 58 };
    const cw = W - m.left - m.right;
    const ch = H - m.top - m.bottom;

    const rawMax = Math.max(...trend.map((pt) => Math.max(pt.income, pt.expense)), 0);
    const maxVal = niceMax(rawMax);
    const ticks = 4;

    let gridSvg = "";
    for (let i = 0; i <= ticks; i++) {
      const val = (maxVal / ticks) * i;
      const y = m.top + ch - (val / maxVal) * ch;
      gridSvg += `
        <line x1="${m.left}" y1="${y.toFixed(1)}" x2="${W - m.right}" y2="${y.toFixed(1)}"
              stroke="var(--border)" stroke-width="1" ${i === 0 ? "" : 'stroke-dasharray="4 4"'} />
        <text x="${m.left - 10}" y="${(y + 4).toFixed(1)}" text-anchor="end"
              fill="var(--text-muted)" font-size="11" font-variant-numeric="tabular-nums">
          ${escapeHtml(formatCompactMoney(val, currency))}
        </text>`;
    }

    const groupW = cw / trend.length;
    const barW = Math.min(24, groupW * 0.28);
    const gap = 6;

    const barsSvg = trend
      .map((pt, idx) => {
        const cx = m.left + groupW * idx + groupW / 2;
        const incH = Math.max(pt.income > 0 ? 3 : 0, (pt.income / maxVal) * ch);
        const expH = Math.max(pt.expense > 0 ? 3 : 0, (pt.expense / maxVal) * ch);
        const incY = m.top + ch - incH;
        const expY = m.top + ch - expH;
        return `
          <g class="cf-group" data-idx="${idx}" style="cursor:pointer;">
            <rect x="${(cx - groupW * 0.45).toFixed(1)}" y="${m.top}" width="${(groupW * 0.9).toFixed(1)}" height="${ch}"
                  rx="8" fill="transparent" class="cf-hit" />
            <rect x="${(cx - barW - gap / 2).toFixed(1)}" y="${incY.toFixed(1)}" width="${barW.toFixed(1)}" height="${incH.toFixed(1)}"
                  rx="4" fill="var(--accent)" />
            <rect x="${(cx + gap / 2).toFixed(1)}" y="${expY.toFixed(1)}" width="${barW.toFixed(1)}" height="${expH.toFixed(1)}"
                  rx="4" fill="var(--danger)" />
            <text x="${cx.toFixed(1)}" y="${H - 10}" text-anchor="middle"
                  fill="var(--text-muted)" font-size="11.5" font-weight="500">
              ${escapeHtml(pt.label)}
            </text>
          </g>`;
      })
      .join("");

    container.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="6-month cashflow bar chart">${gridSvg}${barsSvg}</svg>`;

    container.querySelectorAll(".cf-group").forEach((group) => {
      const idx = Number(group.getAttribute("data-idx"));
      const pt = trend[idx];
      const hit = group.querySelector(".cf-hit");
      group.addEventListener("mouseenter", (evt) => {
        if (hit) hit.setAttribute("fill", "var(--surface-hover)");
        const netPrefix = pt.net >= 0 ? "+" : "";
        showTooltip(
          evt,
          `<div class="tooltip-title">${escapeHtml(pt.label)}</div>
           <div class="tooltip-row"><span>Income</span><strong style="color:#34d399">${escapeHtml(formatMoney(pt.income, currency))}</strong></div>
           <div class="tooltip-row"><span>Expenses</span><strong style="color:#fb7185">${escapeHtml(formatMoney(pt.expense, currency))}</strong></div>
           <div class="tooltip-row" style="border-top:1px solid rgba(255,255,255,.15);margin-top:4px;padding-top:4px">
             <span>Net</span><strong>${escapeHtml(netPrefix + formatMoney(pt.net, currency))}</strong>
           </div>`
        );
      });
      group.addEventListener("mousemove", positionTooltip);
      group.addEventListener("mouseleave", () => {
        if (hit) hit.setAttribute("fill", "transparent");
        hideTooltip();
      });
    });
  }

  function renderDonutChart(container, breakdown, currency) {
    if (!container) return;
    hideTooltip();

    const total = (breakdown || []).reduce((acc, item) => acc + Number(item.amount || 0), 0);
    if (!breakdown || breakdown.length === 0 || total <= 0) {
      container.innerHTML = `
        <div class="empty-state" style="grid-column:1/-1;padding:24px 12px;">
          <h3>No expenses this month</h3>
          <p>Log an expense to see how your spending breaks down by category.</p>
        </div>`;
      return;
    }

    const size = 185;
    const cx = size / 2;
    const cy = size / 2;
    const r = 68;
    const stroke = 24;
    const circ = 2 * Math.PI * r;

    let offset = 0;
    const segmentsSvg = breakdown
      .map((item, idx) => {
        const frac = item.amount / total;
        const dash = frac * circ;
        const gap = breakdown.length > 1 ? 2.5 : 0;
        const visibleDash = Math.max(0.5, dash - gap);
        const seg = `<circle class="donut-seg" data-idx="${idx}" cx="${cx}" cy="${cy}" r="${r}"
                      fill="none" stroke="${escapeHtml(item.color)}" stroke-width="${stroke}"
                      stroke-dasharray="${visibleDash.toFixed(2)} ${circ.toFixed(2)}"
                      stroke-dashoffset="${(-offset).toFixed(2)}"
                      transform="rotate(-90 ${cx} ${cy})"
                      style="cursor:pointer;transition:opacity 0.15s ease,stroke-width 0.15s ease;" />`;
        offset += dash;
        return seg;
      })
      .join("");

    const legendHtml = breakdown
      .map(
        (item, idx) => `
          <div class="donut-legend__item" data-idx="${idx}" style="cursor:pointer;">
            <span class="donut-swatch" style="background:${escapeHtml(item.color)}"></span>
            <span class="donut-name">${escapeHtml(item.name)}</span>
            <span class="donut-val">${escapeHtml(formatCompactMoney(item.amount, currency))}<small>${item.percent}%</small></span>
          </div>`
      )
      .join("");

    container.innerHTML = `
      <div class="donut-svg-wrap">
        <svg viewBox="0 0 ${size} ${size}" role="img" aria-label="Expense breakdown donut chart">
          <circle cx="${cx}" cy="${cy}" r="${r}" fill="none" stroke="var(--surface-hover)" stroke-width="${stroke}" />
          ${segmentsSvg}
          <text id="donut-center-label" x="${cx}" y="${cy - 8}" text-anchor="middle" fill="var(--text-muted)" font-size="11" font-weight="600">TOTAL SPENT</text>
          <text id="donut-center-val" x="${cx}" y="${cy + 14}" text-anchor="middle" fill="var(--text)" font-size="15" font-weight="700" font-variant-numeric="tabular-nums">${escapeHtml(formatCompactMoney(total, currency))}</text>
        </svg>
      </div>
      <div class="donut-legend">${legendHtml}</div>`;

    const segs = container.querySelectorAll(".donut-seg");
    const items = container.querySelectorAll(".donut-legend__item");
    const centerLabel = container.querySelector("#donut-center-label");
    const centerVal = container.querySelector("#donut-center-val");

    function highlight(idx) {
      const entry = breakdown[idx];
      segs.forEach((s, i) => {
        s.style.opacity = i === idx ? "1" : "0.28";
        s.setAttribute("stroke-width", i === idx ? String(stroke + 4) : String(stroke));
      });
      if (centerLabel && centerVal && entry) {
        centerLabel.textContent = entry.name.length > 14 ? entry.name.slice(0, 13) + "…" : entry.name.toUpperCase();
        centerVal.textContent = `${entry.percent}%`;
      }
    }

    function clearHighlight() {
      segs.forEach((s) => {
        s.style.opacity = "1";
        s.setAttribute("stroke-width", String(stroke));
      });
      if (centerLabel && centerVal) {
        centerLabel.textContent = "TOTAL SPENT";
        centerVal.textContent = formatCompactMoney(total, currency);
      }
      hideTooltip();
    }

    segs.forEach((seg) => {
      const idx = Number(seg.getAttribute("data-idx"));
      const entry = breakdown[idx];
      seg.addEventListener("mouseenter", (evt) => {
        highlight(idx);
        showTooltip(
          evt,
          `<div class="tooltip-title">${escapeHtml(entry.name)}</div>
           <div class="tooltip-row"><span>Spent</span><strong>${escapeHtml(formatMoney(entry.amount, currency))}</strong></div>
           <div class="tooltip-row"><span>Share</span><strong>${entry.percent}%</strong></div>`
        );
      });
      seg.addEventListener("mousemove", positionTooltip);
      seg.addEventListener("mouseleave", clearHighlight);
    });

    items.forEach((row) => {
      const idx = Number(row.getAttribute("data-idx"));
      row.addEventListener("mouseenter", () => highlight(idx));
      row.addEventListener("mouseleave", clearHighlight);
    });
  }

  window.LFCharts = { renderCashflowChart, renderDonutChart, hideTooltip };
})();
