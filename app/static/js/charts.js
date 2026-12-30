/**
 * Bộ vẽ biểu đồ nội bộ (Zero-CDN, HiDPI Canvas & HTML Timeline):
 * - Biểu đồ đường cong S-Curve (Kế hoạch vs Thực tế theo tuần) kèm tooltip tương tác.
 * - Thanh tiến độ kép theo hạng mục (WBS cấp 1).
 * - Biểu đồ thanh ngang Gantt có vạch ngày báo cáo và cảnh báo quá hạn.
 */
const Charts = (() => {
  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function parseIsoDate(iso) {
    const [y, m, d] = String(iso).slice(0, 10).split("-").map(Number);
    return new Date(Date.UTC(y, m - 1, d)).getTime();
  }

  function renderSCurveChart(canvas, tooltipEl, sCurve, asOfDate) {
    if (!canvas) return;
    const parent = canvas.parentElement;
    const rect = parent.getBoundingClientRect();
    const width = Math.max(rect.width || 640, 320);
    const height = Math.max(rect.height || 300, 220);
    const dpr = window.devicePixelRatio || 1;

    canvas.width = Math.floor(width * dpr);
    canvas.height = Math.floor(height * dpr);
    canvas.style.width = `${width}px`;
    canvas.style.height = `${height}px`;

    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);

    if (!sCurve || sCurve.length === 0) {
      ctx.fillStyle = "#64748b";
      ctx.font = "13px sans-serif";
      ctx.textAlign = "center";
      ctx.fillText("Chưa có dữ liệu đường cong S-Curve", width / 2, height / 2);
      return;
    }

    const pad = { top: 28, right: 20, bottom: 42, left: 46 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;

    const n = sCurve.length;
    const xAt = (idx) => (n === 1 ? pad.left + plotW / 2 : pad.left + (idx / (n - 1)) * plotW);
    const yAt = (pct) => pad.top + plotH - (Math.max(0, Math.min(100, pct)) / 100) * plotH;

    // Lưới ngang & nhãn trục Y
    ctx.strokeStyle = "#e2e8f0";
    ctx.lineWidth = 1;
    ctx.font = "11px sans-serif";
    ctx.fillStyle = "#64748b";
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (let v = 0; v <= 100; v += 20) {
      const y = yAt(v);
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(width - pad.right, y);
      ctx.stroke();
      ctx.fillText(`${v}%`, pad.left - 8, y);
    }

    // Nhãn trục X (giảm mật độ nếu nhiều tuần)
    const step = n > 14 ? Math.ceil(n / 10) : n > 9 ? 2 : 1;
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    for (let i = 0; i < n; i++) {
      if (i % step === 0 || i === n - 1) {
        ctx.fillStyle = "#64748b";
        ctx.fillText(sCurve[i].label, xAt(i), pad.top + plotH + 8);
      }
    }

    // Vạch ngày mốc báo cáo (as_of_date)
    const asOfIdx = sCurve.findIndex((pt) => pt.date === asOfDate);
    if (asOfIdx >= 0) {
      const xToday = xAt(asOfIdx);
      ctx.save();
      ctx.strokeStyle = "#dc2626";
      ctx.setLineDash([4, 4]);
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.moveTo(xToday, pad.top);
      ctx.lineTo(xToday, pad.top + plotH);
      ctx.stroke();
      ctx.restore();

      ctx.fillStyle = "#b91c1c";
      ctx.font = "600 10.5px sans-serif";
      ctx.textAlign = asOfIdx > n / 2 ? "right" : "left";
      ctx.textBaseline = "bottom";
      ctx.fillText(`Mốc ${sCurve[asOfIdx].label}`, xToday + (asOfIdx > n / 2 ? -5 : 5), pad.top + 12);
    }

    // Vùng tô dưới đường Kế hoạch
    ctx.beginPath();
    ctx.moveTo(xAt(0), yAt(0));
    sCurve.forEach((pt, i) => ctx.lineTo(xAt(i), yAt(pt.planned_pct)));
    ctx.lineTo(xAt(n - 1), yAt(0));
    ctx.closePath();
    ctx.fillStyle = "rgba(100, 116, 139, 0.08)";
    ctx.fill();

    // Đường Kế hoạch (nét đứt xám xanh)
    ctx.save();
    ctx.beginPath();
    ctx.strokeStyle = "#475569";
    ctx.lineWidth = 2.2;
    ctx.setLineDash([6, 4]);
    sCurve.forEach((pt, i) => {
      if (i === 0) ctx.moveTo(xAt(i), yAt(pt.planned_pct));
      else ctx.lineTo(xAt(i), yAt(pt.planned_pct));
    });
    ctx.stroke();
    ctx.restore();

    // Đường Thực tế (nét liền xanh đậm)
    const actualPts = sCurve
      .map((pt, i) => ({ pt, i }))
      .filter((item) => item.pt.actual_pct !== null && item.pt.actual_pct !== undefined);
    if (actualPts.length > 0) {
      ctx.beginPath();
      ctx.strokeStyle = "#1e3a8a";
      ctx.lineWidth = 2.6;
      actualPts.forEach(({ pt, i }, idx) => {
        if (idx === 0) ctx.moveTo(xAt(i), yAt(pt.actual_pct));
        else ctx.lineTo(xAt(i), yAt(pt.actual_pct));
      });
      ctx.stroke();

      actualPts.forEach(({ pt, i }) => {
        ctx.beginPath();
        ctx.fillStyle = "#1e3a8a";
        ctx.arc(xAt(i), yAt(pt.actual_pct), 3.3, 0, Math.PI * 2);
        ctx.fill();
        ctx.strokeStyle = "#ffffff";
        ctx.lineWidth = 1.2;
        ctx.stroke();
      });
    }

    // Chú thích legend ở góc trên trái
    ctx.font = "11.5px sans-serif";
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    ctx.save();
    ctx.strokeStyle = "#475569";
    ctx.lineWidth = 2;
    ctx.setLineDash([5, 3]);
    ctx.beginPath();
    ctx.moveTo(pad.left, 12);
    ctx.lineTo(pad.left + 22, 12);
    ctx.stroke();
    ctx.restore();
    ctx.fillStyle = "#334155";
    ctx.fillText("Kế hoạch (%)", pad.left + 28, 12);

    ctx.strokeStyle = "#1e3a8a";
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.moveTo(pad.left + 125, 12);
    ctx.lineTo(pad.left + 147, 12);
    ctx.stroke();
    ctx.fillStyle = "#1e3a8a";
    ctx.fillText("Thực tế (%)", pad.left + 153, 12);

    // Gắn tương tác hover tooltip
    canvas.onmousemove = (evt) => {
      if (!tooltipEl) return;
      const cRect = canvas.getBoundingClientRect();
      const mx = evt.clientX - cRect.left;
      const ratio = (mx - pad.left) / plotW;
      const idx = Math.max(0, Math.min(n - 1, Math.round(ratio * (n - 1))));
      const pt = sCurve[idx];
      if (mx < pad.left - 10 || mx > width - pad.right + 10) {
        tooltipEl.style.display = "none";
        return;
      }
      const actualStr =
        pt.actual_pct !== null && pt.actual_pct !== undefined
          ? `${pt.actual_pct.toFixed(2)}%`
          : "Chưa đến kỳ";
      const svStr =
        pt.actual_pct !== null && pt.actual_pct !== undefined
          ? `${(pt.actual_pct - pt.planned_pct >= 0 ? "+" : "")}${(pt.actual_pct - pt.planned_pct).toFixed(2)}%`
          : "—";

      tooltipEl.innerHTML = `
        <div style="font-weight:600;margin-bottom:3px;">Ngày ${esc(pt.date)}</div>
        <div>Kế hoạch: <b>${pt.planned_pct.toFixed(2)}%</b></div>
        <div>Thực tế: <b>${esc(actualStr)}</b></div>
        <div>Độ lệch SV: <b>${esc(svStr)}</b></div>
      `;
      tooltipEl.style.display = "block";
      const leftPos = Math.min(width - 175, Math.max(10, xAt(idx) + 12));
      tooltipEl.style.left = `${leftPos}px`;
      tooltipEl.style.top = `36px`;
    };
    canvas.onmouseleave = () => {
      if (tooltipEl) tooltipEl.style.display = "none";
    };
  }

  function renderWorkItemBars(container, workItems) {
    if (!container) return;
    if (!workItems || workItems.length === 0) {
      container.innerHTML = `<div class="empty-state">Dự án chưa có hạng mục WBS nào.</div>`;
      return;
    }

    container.innerHTML = workItems
      .map((wi) => {
        const tone = wi.sv_pct >= -5 ? "good" : wi.sv_pct >= -10 ? "warn" : "crit";
        const badgeCls = tone === "good" ? "badge-good" : tone === "warn" ? "badge-warn" : "badge-crit";
        return `
          <div class="wi-item">
            <div class="wi-head">
              <div class="wi-name">${esc(wi.code)} · ${esc(wi.name)}</div>
              <div class="wi-meta tabular">
                Tỷ trọng ${Number(wi.weight_pct).toFixed(0)}% ·
                <span class="badge ${badgeCls}">SV ${wi.sv_pct >= 0 ? "+" : ""}${Number(wi.sv_pct).toFixed(1)}% · SPI ${Number(wi.spi).toFixed(2)}</span>
              </div>
            </div>
            <div class="dual-bar-row tabular">
              <span>KH</span>
              <div class="bar-track"><div class="bar-fill-planned" style="width:${Math.min(100, Math.max(0, wi.planned_pct))}%"></div></div>
              <span>${Number(wi.planned_pct).toFixed(1)}%</span>
            </div>
            <div class="dual-bar-row tabular">
              <span>TT</span>
              <div class="bar-track"><div class="bar-fill-actual ${tone}" style="width:${Math.min(100, Math.max(0, wi.actual_pct))}%"></div></div>
              <span>${Number(wi.actual_pct).toFixed(1)}%</span>
            </div>
          </div>
        `;
      })
      .join("");
  }

  function renderGanttChart(container, tasks, asOfDate, onSelectTask) {
    if (!container) return;
    if (!tasks || tasks.length === 0) {
      container.innerHTML = `<div class="empty-state">Không có công việc khớp bộ lọc.</div>`;
      return;
    }

    let minT = Infinity;
    let maxT = -Infinity;
    tasks.forEach((t) => {
      minT = Math.min(minT, parseIsoDate(t.planned_start));
      maxT = Math.max(maxT, parseIsoDate(t.planned_end));
    });
    const asOfT = parseIsoDate(asOfDate);
    minT = Math.min(minT, asOfT);
    maxT = Math.max(maxT, asOfT);
    const totalSpan = Math.max(maxT - minT, 86400000);
    const pctPos = (ms) => Math.max(0, Math.min(100, ((ms - minT) / totalSpan) * 100));
    const todayPct = pctPos(asOfT);

    const statusMap = {
      COMPLETED: { label: "Hoàn thành", cls: "badge-good" },
      IN_PROGRESS: { label: "Đang làm", cls: "badge-info" },
      BLOCKED: { label: "Bị chặn", cls: "badge-warn" },
      NOT_STARTED: { label: "Chưa bắt đầu", cls: "badge-neutral" },
    };

    const rowsHtml = tasks
      .map((t) => {
        const startPct = pctPos(parseIsoDate(t.planned_start));
        const endPct = pctPos(parseIsoDate(t.planned_end));
        const barW = Math.max(2.2, endPct - startPct);
        const actualCls =
          t.actual_pct >= 100
            ? "completed"
            : t.is_overdue
            ? "overdue"
            : t.status === "BLOCKED"
            ? "blocked"
            : "";
        const stMeta = statusMap[t.status] || statusMap.NOT_STARTED;
        const ruleBadges = (t.triggered_rules || [])
          .map((r) => `<span class="badge badge-crit" style="margin-right:3px;">${esc(r)}</span>`)
          .join("");

        return `
          <tr>
            <td style="min-width:210px;">
              <div><strong>${esc(t.code)}</strong> · ${esc(t.name)}</div>
              <div style="font-size:11.5px;color:#64748b;">
                ${esc(t.work_item_code)} · ${esc(t.assignee_name)}
                ${t.predecessor_code ? ` · Tiền nhiệm: <b>${esc(t.predecessor_code)}</b>` : ""}
              </div>
              ${ruleBadges ? `<div style="margin-top:3px;">${ruleBadges}</div>` : ""}
            </td>
            <td class="tabular" style="white-space:nowrap;font-size:11.5px;color:#475569;">
              ${esc(t.planned_start)}<br>→ ${esc(t.planned_end)}
              ${t.is_overdue ? `<div class="tone-crit" style="font-weight:600;">Trễ ${t.overdue_days} ngày</div>` : ""}
            </td>
            <td style="min-width:320px;">
              <div class="gantt-track" title="${esc(t.code)}: KH ${t.planned_pct}% | TT ${t.actual_pct}%">
                <div class="gantt-today-line" style="left:${todayPct.toFixed(2)}%;"></div>
                <div class="gantt-bar-planned ${t.is_overdue ? "overdue" : ""}" style="left:${startPct.toFixed(2)}%;width:${barW.toFixed(2)}%;">
                  <div class="gantt-bar-actual ${actualCls}" style="width:${Math.min(100, Math.max(0, t.actual_pct))}%;"></div>
                </div>
              </div>
            </td>
            <td class="tabular" style="white-space:nowrap;text-align:right;">
              <div><b>${Number(t.actual_pct).toFixed(1)}%</b> / ${Number(t.planned_pct).toFixed(1)}%</div>
              <span class="badge ${stMeta.cls}">${esc(stMeta.label)}</span>
            </td>
            <td style="text-align:right;white-space:nowrap;">
              <button type="button" class="btn btn-sm btn-open-progress" data-task-id="${t.id}">Cập nhật %</button>
            </td>
          </tr>
        `;
      })
      .join("");

    container.innerHTML = `
      <div class="table-wrap">
        <table class="gantt-table">
          <thead>
            <tr>
              <th>Công việc & Phụ trách</th>
              <th>Kế hoạch</th>
              <th>Dòng thời gian (vạch đỏ: mốc ${esc(asOfDate)})</th>
              <th style="text-align:right;">TT / KH</th>
              <th style="text-align:right;">Thao tác</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    `;

    container.querySelectorAll(".btn-open-progress").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tid = Number(btn.getAttribute("data-task-id"));
        const task = tasks.find((x) => x.id === tid);
        if (task && typeof onSelectTask === "function") onSelectTask(task);
      });
    });
  }

  return {
    renderSCurveChart,
    renderWorkItemBars,
    renderGanttChart,
  };
})();
