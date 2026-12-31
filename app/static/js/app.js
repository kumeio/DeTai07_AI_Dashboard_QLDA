/**
 * Bộ điều khiển chính của Web Dashboard Quản lý & Chẩn đoán Tiến độ Dự án (Đề tài 07).
 */
(() => {
  const state = {
    users: [],
    activeUserId: 2, // Mặc định: Nguyễn Hoàng Nam (MANAGER)
    portfolio: null,
    dashboard: null,
    selectedProjectId: null,
    asOfDate: "2026-04-20",
    editingTaskId: null,
  };

  const el = (id) => document.getElementById(id);

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(message, type = "info") {
    const container = el("toast-container");
    if (!container) return;
    const node = document.createElement("div");
    node.className = `toast ${type}`;
    node.textContent = message;
    container.appendChild(node);
    setTimeout(() => node.remove(), 4200);
  }

  function formatVnd(amount) {
    const billions = Number(amount || 0) / 1e9;
    return `${billions.toFixed(2)} tỷ`;
  }

  function healthBadge(status) {
    if (status === "GOOD") return `<span class="badge badge-good">Ổn định (GOOD)</span>`;
    if (status === "WARNING") return `<span class="badge badge-warn">Cảnh báo (WARNING)</span>`;
    return `<span class="badge badge-crit">Nguy cấp (CRITICAL)</span>`;
  }

  function severityBadge(sev) {
    if (sev === "CRITICAL") return `<span class="badge badge-crit">CRITICAL</span>`;
    if (sev === "HIGH") return `<span class="badge badge-warn">HIGH</span>`;
    if (sev === "MEDIUM") return `<span class="badge badge-info">MEDIUM</span>`;
    return `<span class="badge badge-neutral">${esc(sev)}</span>`;
  }

  function factCheckBadge(status) {
    if (status === "VERIFIED") return `<span class="badge badge-good">Hậu kiểm: VERIFIED</span>`;
    if (status === "NEEDS_REVIEW") return `<span class="badge badge-warn">Hậu kiểm: NEEDS_REVIEW</span>`;
    return `<span class="badge badge-crit">Hậu kiểm: FAILED</span>`;
  }

  function approvalBadge(status) {
    if (status === "APPROVED") return `<span class="badge badge-good">Đã phê duyệt (APPROVED)</span>`;
    if (status === "REJECTED") return `<span class="badge badge-crit">Đã từ chối (REJECTED)</span>`;
    return `<span class="badge badge-warn">Bản nháp (DRAFT)</span>`;
  }

  function renderMarkdownSafe(md) {
    const lines = String(md || "").split(/\r?\n/);
    const out = [];
    let inList = false;

    const inlineFormat = (txt) =>
      esc(txt)
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
        .replace(/\*([^*]+)\*/g, "<em>$1</em>")
        .replace(/`([^`]+)`/g, "<code>$1</code>");

    for (const raw of lines) {
      const line = raw.trim();
      if (!line) {
        if (inList) {
          out.push("</ul>");
          inList = false;
        }
        continue;
      }
      if (line.startsWith("### ")) {
        if (inList) { out.push("</ul>"); inList = false; }
        out.push(`<h3>${inlineFormat(line.slice(4))}</h3>`);
      } else if (line.startsWith("#### ")) {
        if (inList) { out.push("</ul>"); inList = false; }
        out.push(`<h4>${inlineFormat(line.slice(5))}</h4>`);
      } else if (line.startsWith("> ")) {
        if (inList) { out.push("</ul>"); inList = false; }
        out.push(`<blockquote>${inlineFormat(line.slice(2))}</blockquote>`);
      } else if (line.startsWith("- ")) {
        if (!inList) { out.push("<ul>"); inList = true; }
        out.push(`<li>${inlineFormat(line.slice(2))}</li>`);
      } else {
        if (inList) { out.push("</ul>"); inList = false; }
        out.push(`<p style="margin:4px 0;">${inlineFormat(line)}</p>`);
      }
    }
    if (inList) out.push("</ul>");
    return out.join("");
  }

  /* ---------- Tabs ---------- */
  function activateTab(tabKey) {
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.tab === tabKey);
    });
    document.querySelectorAll(".tab-panel").forEach((panel) => {
      panel.classList.toggle("active", panel.id === `tab-${tabKey}`);
    });
    if (tabKey === "overview" && state.dashboard) {
      requestAnimationFrame(() =>
        Charts.renderSCurveChart(
          el("scurve-canvas"),
          el("scurve-tooltip"),
          state.dashboard.s_curve,
          state.dashboard.as_of_date
        )
      );
    }
    if (tabKey === "io") {
      loadAuditLogs();
    }
  }

  /* ---------- Render Portfolio ---------- */
  function renderPortfolio() {
    const grid = el("portfolio-grid");
    const select = el("project-select");
    if (!state.portfolio || !grid || !select) return;

    select.innerHTML = state.portfolio.projects
      .map((p) => `<option value="${p.id}" ${p.id === state.selectedProjectId ? "selected" : ""}>${esc(p.code)} — ${esc(p.name)}</option>`)
      .join("");

    grid.innerHTML = state.portfolio.projects
      .map((p) => {
        const isActive = p.id === state.selectedProjectId;
        const svTone = p.schedule_variance_pct >= 0 ? "tone-good" : p.schedule_variance_pct >= -10 ? "tone-warn" : "tone-crit";
        return `
          <button type="button" class="portfolio-card ${isActive ? "active" : ""}" data-project-id="${p.id}">
            <div class="portfolio-card-top">
              <span class="project-code">${esc(p.code)}</span>
              ${healthBadge(p.health_status)}
            </div>
            <div class="portfolio-card-title">${esc(p.name)}</div>
            <div class="portfolio-metrics tabular">
              <div><span>Thực tế / KH</span><strong>${p.actual_pct.toFixed(1)}% / ${p.planned_pct.toFixed(1)}%</strong></div>
              <div><span>Độ lệch SV</span><strong class="${svTone}">${p.schedule_variance_pct >= 0 ? "+" : ""}${p.schedule_variance_pct.toFixed(1)}%</strong></div>
              <div><span>SPI</span><strong>${p.spi.toFixed(2)}</strong></div>
              <div><span>Cảnh báo</span><strong>${p.total_alerts}</strong></div>
            </div>
          </button>
        `;
      })
      .join("");

    grid.querySelectorAll(".portfolio-card").forEach((card) => {
      card.addEventListener("click", () => {
        const pid = Number(card.getAttribute("data-project-id"));
        if (pid !== state.selectedProjectId) {
          state.selectedProjectId = pid;
          refreshAll();
        }
      });
    });
  }

  /* ---------- Render KPI ---------- */
  function renderKPIs(d) {
    el("kpi-planned").textContent = `${d.planned_pct.toFixed(2)}%`;
    el("kpi-planned-sub").textContent = `Mốc ngày ${d.as_of_date}`;

    el("kpi-actual").textContent = `${d.actual_pct.toFixed(2)}%`;
    el("kpi-actual-sub").textContent = `Ngân sách ${formatVnd(d.budget_vnd)}`;

    const svEl = el("kpi-sv");
    svEl.textContent = `${d.schedule_variance_pct >= 0 ? "+" : ""}${d.schedule_variance_pct.toFixed(2)}%`;
    svEl.className = `kpi-value tabular ${d.schedule_variance_pct >= 0 ? "tone-good" : d.schedule_variance_pct >= -10 ? "tone-warn" : "tone-crit"}`;
    el("kpi-sv-sub").textContent = d.schedule_variance_pct >= 0 ? "Đúng / vượt kế hoạch" : "Chậm so với kế hoạch";

    el("kpi-spi").textContent = d.spi.toFixed(2);
    el("kpi-spi-sub").textContent = d.spi >= 1.0 ? "Hiệu suất tốt" : d.spi >= 0.85 ? "Cần theo dõi sát" : "Chậm nghiêm trọng";

    const hEl = el("kpi-health");
    hEl.textContent = `${d.health_score.toFixed(1)}`;
    hEl.className = `kpi-value tabular ${d.health_status === "GOOD" ? "tone-good" : d.health_status === "WARNING" ? "tone-warn" : "tone-crit"}`;
    el("kpi-health-sub").textContent = `DQ Score: ${d.data_quality_score.toFixed(0)}/100 · ${d.health_status}`;

    el("kpi-alerts").textContent = String(d.total_alerts);
    el("kpi-alerts-sub").textContent = `CRIT ${d.critical_count} · HIGH ${d.high_count} · MED ${d.medium_count}`;
  }

  /* ---------- Render Overview & Workload ---------- */
  function renderOverview(d) {
    Charts.renderSCurveChart(el("scurve-canvas"), el("scurve-tooltip"), d.s_curve, d.as_of_date);
    Charts.renderWorkItemBars(el("wi-bars-container"), d.work_items);

    const strip = el("task-breakdown-strip");
    const bd = d.task_status_breakdown;
    if (strip && bd) {
      strip.innerHTML = `
        <span class="badge badge-good" style="font-size:12.5px;padding:6px 10px;">Đúng hạn: <strong>${bd.on_track_count}/${bd.total_tasks}</strong></span>
        <span class="badge badge-crit" style="font-size:12.5px;padding:6px 10px;">Trễ hạn / Rủi ro: <strong>${bd.delayed_count}</strong></span>
        <span class="badge badge-warn" style="font-size:12.5px;padding:6px 10px;">Chưa cập nhật (R05): <strong>${bd.stale_unupdated_count}</strong></span>
        <span class="badge badge-info" style="font-size:12.5px;padding:6px 10px;">Mốc sắp đến (≤ 14 ngày): <strong>${bd.upcoming_milestones_count}</strong></span>
        <span class="badge badge-neutral" style="font-size:12.5px;padding:6px 10px;">Hoàn thành: <strong>${bd.completed_count}</strong> · Chưa bắt đầu: <strong>${bd.not_started_count}</strong></span>
      `;
    }

    const msBody = el("upcoming-milestones-tbody");
    if (msBody) {
      const milestones = d.upcoming_milestones || [];
      if (!milestones.length) {
        msBody.innerHTML = `<tr><td colspan="8" class="empty-state">Không có công việc nào đến hạn trong 14 ngày tới kể từ mốc ${esc(d.as_of_date)}.</td></tr>`;
      } else {
        msBody.innerHTML = milestones
          .map((m) => {
            const rulesHtml = (m.triggered_rules || []).length
              ? m.triggered_rules.map((r) => `<span class="badge badge-warn" style="margin-right:3px;">${esc(r)}</span>`).join("")
              : `<span class="badge badge-good">Ổn định</span>`;
            const daysCls = m.days_remaining <= 5 ? "tone-crit" : m.days_remaining <= 10 ? "tone-warn" : "";
            return `
              <tr>
                <td style="white-space:nowrap;"><strong>${esc(m.code)}</strong></td>
                <td>${esc(m.name)}</td>
                <td style="white-space:nowrap;">${esc(m.work_item_code)}</td>
                <td>${esc(m.assignee_name)}</td>
                <td class="tabular" style="white-space:nowrap;">${esc(m.planned_end)}</td>
                <td class="tabular ${daysCls}" style="white-space:nowrap;"><strong>${m.days_remaining} ngày</strong></td>
                <td class="tabular" style="white-space:nowrap;">${m.actual_pct.toFixed(1)}% / ${m.planned_pct.toFixed(1)}%</td>
                <td style="white-space:nowrap;">${rulesHtml}</td>
              </tr>
            `;
          })
          .join("");
      }
    }

    const wlBody = el("workload-tbody");
    if (!wlBody) return;
    if (!d.assignee_workload.length) {
      wlBody.innerHTML = `<tr><td colspan="6" class="empty-state">Chưa có dữ liệu phân tải nhân sự.</td></tr>`;
      return;
    }
    wlBody.innerHTML = d.assignee_workload
      .map((w) => {
        const overload = w.delayed_or_blocked_tasks >= 3;
        return `
          <tr>
            <td><strong>${esc(w.assignee_name)}</strong> ${overload ? `<span class="badge badge-crit">Quá tải R08</span>` : ""}</td>
            <td class="tabular">${w.total_tasks}</td>
            <td class="tabular">${w.completed_tasks}</td>
            <td class="tabular">${w.in_progress_tasks}</td>
            <td class="tabular ${w.delayed_or_blocked_tasks > 0 ? "tone-crit" : "tone-good"}"><strong>${w.delayed_or_blocked_tasks}</strong></td>
            <td class="tabular">${w.avg_actual_pct.toFixed(1)}%</td>
          </tr>
        `;
      })
      .join("");
  }

  /* ---------- Render Gantt ---------- */
  function renderGanttSection(d) {
    const wiSelect = el("gantt-wi-filter");
    const prevWi = wiSelect.value;
    wiSelect.innerHTML = `<option value="">Tất cả hạng mục</option>` +
      d.work_items.map((w) => `<option value="${esc(w.code)}">${esc(w.code)} — ${esc(w.name)}</option>`).join("");
    if ([...wiSelect.options].some((o) => o.value === prevWi)) wiSelect.value = prevWi;

    applyGanttFilters();
  }

  function applyGanttFilters() {
    if (!state.dashboard) return;
    const wiVal = el("gantt-wi-filter").value;
    const stVal = el("gantt-status-filter").value;
    const filtered = state.dashboard.gantt_tasks.filter((t) => {
      if (wiVal && t.work_item_code !== wiVal) return false;
      if (stVal && t.status !== stVal) return false;
      return true;
    });
    Charts.renderGanttChart(el("gantt-container"), filtered, state.dashboard.as_of_date, openProgressModal);
  }

  /* ---------- Render Alerts ---------- */
  function renderAlertsSection(d) {
    const ruleSelect = el("alert-rule-filter");
    const prevRule = ruleSelect.value;
    const rules = Object.keys(d.rule_counts || {}).sort();
    ruleSelect.innerHTML = `<option value="">Tất cả quy tắc</option>` +
      rules.map((r) => `<option value="${esc(r)}">${esc(r)} (${d.rule_counts[r]})</option>`).join("");
    if ([...ruleSelect.options].some((o) => o.value === prevRule)) ruleSelect.value = prevRule;

    const hint = el("alerts-sync-hint");
    if (d.latest_run_id) {
      hint.innerHTML = `Đang đồng bộ với phiên chẩn đoán đã lưu <strong>#${d.latest_run_id}</strong>.`;
    } else {
      hint.textContent = "Chưa lưu phiên chẩn đoán cho mốc ngày này — bấm 'Chạy Chẩn Đoán' để lưu & xác nhận cảnh báo.";
    }
    applyAlertsFilters();
  }

  function applyAlertsFilters() {
    if (!state.dashboard) return;
    const sevVal = el("alert-sev-filter").value;
    const ruleVal = el("alert-rule-filter").value;
    const tbody = el("alerts-tbody");

    const filtered = state.dashboard.alerts.filter((a) => {
      if (sevVal && a.severity !== sevVal) return false;
      if (ruleVal && a.rule_code !== ruleVal) return false;
      return true;
    });

    if (!filtered.length) {
      tbody.innerHTML = `<tr><td colspan="6" class="empty-state">Không có cảnh báo nào khớp bộ lọc.</td></tr>`;
      return;
    }

    tbody.innerHTML = filtered
      .map((a, idx) => {
        const ackCls =
          a.ack_status === "RESOLVED"
            ? "badge-good"
            : a.ack_status === "ACKNOWLEDGED"
            ? "badge-info"
            : "badge-neutral";
        const canAck = Boolean(a.alert_id);
        return `
          <tr>
            <td><strong>${esc(a.rule_code)}</strong></td>
            <td>${severityBadge(a.severity)}</td>
            <td>
              <strong>${esc(a.entity_code)}</strong>
              <div style="font-size:11px;color:#64748b;">${esc(a.entity_type)}</div>
            </td>
            <td style="font-size:12px;">
              <div><strong>TT:</strong> ${esc(a.actual_value)}</div>
              <div style="color:#64748b;"><strong>Ngưỡng:</strong> ${esc(a.threshold_value)}</div>
            </td>
            <td style="max-width:440px;">
              <div>${esc(a.message)}</div>
              <div style="font-size:12px;color:#475569;margin-top:3px;">→ ${esc(a.recommendation)}</div>
              <button type="button" class="btn btn-sm btn-toggle-ev" data-idx="${idx}" style="margin-top:6px;">Xem bằng chứng nguồn</button>
              <div class="evidence-box" id="ev-box-${idx}" style="display:none;">${esc(JSON.stringify(a.evidence, null, 2))}</div>
            </td>
            <td style="white-space:nowrap;">
              <div><span class="badge ${ackCls}">${esc(a.ack_status)}</span></div>
              ${
                a.ack_note
                  ? `<div style="font-size:11px;color:#64748b;margin-top:3px;max-width:150px;white-space:normal;">${esc(a.ack_note)}</div>`
                  : ""
              }
              <div style="display:flex;gap:4px;margin-top:6px;">
                <button type="button" class="btn btn-sm btn-ack-alert" data-alert-id="${a.alert_id || ""}" data-status="ACKNOWLEDGED" ${canAck ? "" : "disabled"}>Tiếp nhận</button>
                <button type="button" class="btn btn-sm btn-ack-alert" data-alert-id="${a.alert_id || ""}" data-status="RESOLVED" ${canAck ? "" : "disabled"}>Đã xử lý</button>
              </div>
            </td>
          </tr>
        `;
      })
      .join("");

    tbody.querySelectorAll(".btn-toggle-ev").forEach((btn) => {
      btn.addEventListener("click", () => {
        const box = el(`ev-box-${btn.dataset.idx}`);
        if (box) box.style.display = box.style.display === "none" ? "block" : "none";
      });
    });

    tbody.querySelectorAll(".btn-ack-alert").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const alertId = Number(btn.dataset.alertId);
        const status = btn.dataset.status;
        if (!alertId) return;
        const note = window.prompt(
          `Nhập ghi chú xử lý cho cảnh báo #${alertId} (${status}):`,
          status === "RESOLVED" ? "Đã khắc phục tại hiện trường." : "Đã tiếp nhận và giao kỹ sư xử lý."
        );
        if (note === null) return;
        try {
          await API.acknowledgeAlert(alertId, status, note, state.activeUserId);
          showToast(`Đã cập nhật cảnh báo #${alertId} → ${status}.`, "success");
          await refreshAll();
        } catch (err) {
          showToast(`Lỗi cập nhật cảnh báo: ${err.message}`, "error");
        }
      });
    });
  }

  /* ---------- Render AI & Approval ---------- */
  function renderAISection(d) {
    const rep = d.latest_ai_report;
    const container = el("ai-content-area");
    if (!rep) {
      container.innerHTML = `
        <div class="empty-state">
          Chưa có bản tóm tắt AI nào cho dự án <strong>${esc(d.project_code)}</strong>.
          Hãy chọn chế độ AI (Auto / Ollama / Offline) và nhấn <strong>"Sinh Tóm tắt AI"</strong>.
        </div>`;
      return;
    }

    const fc = rep.fact_check_details || {};
    const citationsRows = (rep.citations || [])
      .map(
        (c) => `
        <tr>
          <td style="white-space:nowrap;">${esc(c.entity_type)}</td>
          <td style="white-space:nowrap;"><strong>${esc(c.entity_code)}</strong></td>
          <td style="white-space:nowrap;"><span class="badge badge-neutral">${esc(c.rule_code)}</span></td>
          <td style="font-size:12px;">${esc(c.metric_evidence)}</td>
        </tr>`
      )
      .join("");

    const attentionHtml = (rep.attention_points || [])
      .map(
        (pt) => `
        <div class="attention-card">
          ${severityBadge(pt.priority)}
          <strong>${esc(pt.title)}</strong>
          <p>${esc(pt.detail)}</p>
          <p style="margin-top:4px;color:#1e3a8a;"><strong>Hành động:</strong> ${esc(pt.action)}</p>
        </div>`
      )
      .join("");

    container.innerHTML = `
      <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:14px;">
        <span class="badge badge-info">Nguồn: ${esc(rep.provider)}</span>
        <span class="badge badge-neutral">Model: ${esc(rep.model_name)}</span>
        <span class="badge badge-neutral">Prompt: ${esc(rep.prompt_version)}</span>
        <span class="badge badge-neutral">PII đã ẩn danh: ${rep.redaction_count}</span>
        ${factCheckBadge(rep.fact_check_status)}
        ${approvalBadge(rep.approval_status)}
        ${fc.fallback_used ? `<span class="badge badge-warn">Đang dùng Offline Fallback</span>` : ""}
      </div>

      <div class="grid-split-ai">
        <div>
          <h4 style="margin:0 0 8px;">Nội dung tóm tắt AI (Báo cáo #${rep.id})</h4>
          <div class="ai-summary-body">${renderMarkdownSafe(rep.summary_md)}</div>

          <h4 style="margin:14px 0 8px;">Điểm cần chú ý ưu tiên</h4>
          ${attentionHtml || `<div class="empty-state">Không có điểm cảnh báo nổi bật.</div>`}
        </div>

        <div>
          <h4 style="margin:0 0 8px;">Bảng đối chiếu dữ liệu nguồn (${(rep.citations || []).length} trích dẫn)</h4>
          <div class="table-wrap" style="border:1px solid var(--border);border-radius:var(--radius-sm);">
            <table class="data-table">
              <thead>
                <tr><th>Loại</th><th>Mã</th><th>Quy tắc</th><th>Bằng chứng</th></tr>
              </thead>
              <tbody>
                ${citationsRows || `<tr><td colspan="4" class="empty-state">Không có trích dẫn.</td></tr>`}
              </tbody>
            </table>
          </div>

          <div class="evidence-box" style="margin-top:10px;">
Kiểm tra hậu kiểm (Fact-Check):
- Số mục số liệu đã đối chiếu: ${fc.checked_numeric_items ?? 0}
- Mã thực thể lạ (ảo giác): ${(fc.unknown_entities || []).join(", ") || "Không có"}
- Cặp [Mã | Quy tắc] sai nguồn: ${(fc.ungrounded_rule_pairs || []).join(", ") || "Không có"}
- Sai lệch số liệu: ${(fc.numeric_mismatches || []).length}
          </div>

          <div class="review-box">
            <div style="font-weight:600;font-size:13px;">Khu vực Người quản lý Phê duyệt (RBAC)</div>
            <div style="font-size:12px;color:#475569;margin-top:2px;">
              ${
                rep.approved_by_name
                  ? `Xử lý bởi <strong>${esc(rep.approved_by_name)}</strong> · Ghi chú: ${esc(rep.manager_comment || "—")}`
                  : "Chỉ vai trò MANAGER hoặc ADMIN được phép phê duyệt báo cáo AI trước khi ban hành Word/PDF chính thức."
              }
            </div>
            <textarea id="ai-manager-comment" placeholder="Nhập nhận xét chuyên môn của Người quản lý...">${esc(rep.manager_comment || "")}</textarea>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button type="button" class="btn btn-success" id="btn-approve-ai" data-report-id="${rep.id}">Phê duyệt (APPROVE)</button>
              <button type="button" class="btn btn-danger" id="btn-reject-ai" data-report-id="${rep.id}">Từ chối (REJECT)</button>
            </div>
          </div>
        </div>
      </div>
    `;

    el("btn-approve-ai").addEventListener("click", () => handleReviewAI(rep.id, "APPROVED"));
    el("btn-reject-ai").addEventListener("click", () => handleReviewAI(rep.id, "REJECTED"));
  }

  async function handleReviewAI(reportId, status) {
    const comment = (el("ai-manager-comment")?.value || "").trim();
    try {
      await API.reviewAIReport(reportId, {
        approval_status: status,
        reviewer_user_id: state.activeUserId,
        manager_comment: comment || (status === "APPROVED" ? "Đồng ý thông qua sau đối chiếu nguồn." : "Chưa đạt yêu cầu."),
        override_failed_fact_check: false,
      });
      showToast(`Đã cập nhật báo cáo AI #${reportId} → ${status}.`, "success");
      await refreshAll();
    } catch (err) {
      showToast(`Không thể phê duyệt: ${err.message}`, "error");
    }
  }

  /* ---------- Update Export Links ---------- */
  function updateExportLinks(d) {
    const params = new URLSearchParams();
    params.set("as_of_date", d.as_of_date);
    if (state.activeUserId) params.set("user_id", String(state.activeUserId));
    const q = params.toString();

    el("btn-export-excel").href = `/api/projects/${d.project_id}/export/excel?${q}`;
    el("btn-export-docx").href = `/api/projects/${d.project_id}/export/docx?${q}`;
    el("btn-export-pdf").href = `/api/projects/${d.project_id}/export/pdf?${q}`;
    el("btn-download-template").href = `/api/templates/excel?project_code=${encodeURIComponent(d.project_code)}`;
  }

  async function loadAuditLogs() {
    try {
      const logs = await API.getAuditLogs(30);
      const tbody = el("audit-tbody");
      if (!logs.length) {
        tbody.innerHTML = `<tr><td colspan="4" class="empty-state">Chưa có nhật ký kiểm toán.</td></tr>`;
        return;
      }
      tbody.innerHTML = logs
        .map(
          (l) => `
          <tr>
            <td class="tabular" style="white-space:nowrap;font-size:11.5px;">${esc(String(l.created_at).slice(0, 19).replace("T", " "))}</td>
            <td style="white-space:nowrap;"><span class="badge badge-neutral">${esc(l.action)}</span></td>
            <td style="white-space:nowrap;">${esc(l.target_type)} #${esc(l.target_id ?? "—")}</td>
            <td style="font-size:11.5px;font-family:monospace;word-break:break-word;overflow-wrap:anywhere;">${esc(JSON.stringify(l.detail))}</td>
          </tr>`
        )
        .join("");
    } catch (err) {
      showToast(`Không tải được nhật ký kiểm toán: ${err.message}`, "error");
    }
  }

  /* ---------- Progress Modal ---------- */
  function openProgressModal(task) {
    state.editingTaskId = task.id;
    el("modal-task-title").textContent = `Cập nhật tiến độ: ${task.code} — ${task.name}`;
    el("prog-date").value = state.asOfDate;
    el("prog-pct").value = task.actual_pct;
    el("prog-status").value = task.status;
    el("prog-weather").value = "";
    el("prog-note").value = task.issue_note || "";
    el("progress-modal").classList.add("open");
  }

  function closeProgressModal() {
    state.editingTaskId = null;
    el("progress-modal").classList.remove("open");
  }

  /* ---------- Refresh Loop ---------- */
  async function refreshAll() {
    try {
      const [portfolio, aiSt] = await Promise.all([
        API.getPortfolio(state.asOfDate),
        API.getAIStatus(),
      ]);
      state.portfolio = portfolio;

      const aiBadge = el("ollama-status-badge");
      if (aiSt.provider === "gemini") {
        if (aiSt.service_online) {
          aiBadge.classList.add("online");
          aiBadge.innerHTML = `<span class="ollama-dot"></span>Gemini Sẵn sàng (${esc(aiSt.configured_model)})`;
        } else {
          aiBadge.classList.remove("online");
          aiBadge.innerHTML = `<span class="ollama-dot"></span>Gemini Chưa cấu hình · Fallback sẵn sàng`;
        }
      } else if (aiSt.provider === "offline") {
        aiBadge.classList.add("online");
        aiBadge.innerHTML = `<span class="ollama-dot"></span>Offline Rule-Narrative`;
      } else if (aiSt.service_online) {
        aiBadge.classList.add("online");
        aiBadge.innerHTML = `<span class="ollama-dot"></span>Ollama Online (${esc(aiSt.configured_model)})`;
      } else {
        aiBadge.classList.remove("online");
        aiBadge.innerHTML = `<span class="ollama-dot"></span>Ollama Offline · Fallback sẵn sàng`;
      }

      if (!state.selectedProjectId && portfolio.projects.length > 0) {
        state.selectedProjectId = portfolio.projects[0].id;
      }

      renderPortfolio();

      if (state.selectedProjectId) {
        const dash = await API.getProjectDashboard(state.selectedProjectId, state.asOfDate);
        state.dashboard = dash;
        renderKPIs(dash);
        renderOverview(dash);
        renderGanttSection(dash);
        renderAlertsSection(dash);
        renderAISection(dash);
        updateExportLinks(dash);
      }
    } catch (err) {
      showToast(`Lỗi tải dữ liệu Dashboard: ${err.message}`, "error");
    }
  }

  /* ---------- Wire Events ---------- */
  async function init() {
    el("as-of-date-input").value = state.asOfDate;

    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => activateTab(btn.dataset.tab));
    });

    el("project-select").addEventListener("change", (e) => {
      state.selectedProjectId = Number(e.target.value);
      refreshAll();
    });

    el("as-of-date-input").addEventListener("change", (e) => {
      if (e.target.value) {
        state.asOfDate = e.target.value;
        refreshAll();
      }
    });

    el("active-user-select").addEventListener("change", (e) => {
      state.activeUserId = Number(e.target.value);
      if (state.dashboard) updateExportLinks(state.dashboard);
      showToast(`Đã chuyển phiên người dùng sang ID=${state.activeUserId}.`, "info");
    });

    el("btn-run-diagnostics").addEventListener("click", async () => {
      if (!state.selectedProjectId) return;
      const btn = el("btn-run-diagnostics");
      btn.disabled = true;
      try {
        const res = await API.runDiagnostics(state.selectedProjectId, state.asOfDate, state.activeUserId);
        showToast(
          `Chẩn đoán hoàn tất (Phiên #${res.id}): ${res.total_alerts} cảnh báo · Health ${res.health_score.toFixed(1)}`,
          "success"
        );
        await refreshAll();
      } catch (err) {
        showToast(`Lỗi chạy chẩn đoán: ${err.message}`, "error");
      } finally {
        btn.disabled = false;
      }
    });

    el("gantt-wi-filter").addEventListener("change", applyGanttFilters);
    el("gantt-status-filter").addEventListener("change", applyGanttFilters);
    el("alert-sev-filter").addEventListener("change", applyAlertsFilters);
    el("alert-rule-filter").addEventListener("change", applyAlertsFilters);

    el("btn-generate-ai").addEventListener("click", async () => {
      if (!state.selectedProjectId) return;
      const mode = el("ai-mode-select").value;
      const btn = el("btn-generate-ai");
      btn.disabled = true;
      btn.textContent = "Đang sinh tóm tắt...";
      try {
        const rep = await API.generateAISummary(
          state.selectedProjectId,
          mode,
          state.asOfDate,
          state.activeUserId
        );
        showToast(
          `Đã sinh báo cáo AI #${rep.id} (${rep.provider} · ${rep.fact_check_status}).`,
          rep.fact_check_status === "VERIFIED" ? "success" : "warn"
        );
        await refreshAll();
      } catch (err) {
        showToast(`Lỗi sinh báo cáo AI: ${err.message}`, "error");
      } finally {
        btn.disabled = false;
        btn.textContent = "Sinh Tóm tắt AI";
      }
    });

    el("btn-close-modal").addEventListener("click", closeProgressModal);
    el("btn-cancel-modal").addEventListener("click", closeProgressModal);
    el("progress-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!state.editingTaskId) return;
      try {
        await API.updateTaskProgress(state.editingTaskId, {
          report_date: el("prog-date").value,
          reported_pct: Number(el("prog-pct").value),
          status: el("prog-status").value,
          weather_note: el("prog-weather").value || null,
          issue_note: el("prog-note").value || null,
          user_id: state.activeUserId,
        });
        showToast("Đã cập nhật tiến độ công việc & ghi Audit Log.", "success");
        closeProgressModal();
        await refreshAll();
      } catch (err) {
        showToast(`Lỗi lưu tiến độ: ${err.message}`, "error");
      }
    });

    el("excel-import-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const fileInput = el("excel-file-input");
      const file = fileInput.files?.[0];
      if (!file) {
        showToast("Vui lòng chọn một tệp Excel (.xlsx) trước khi tải lên.", "warn");
        return;
      }
      const dryRun = el("excel-dry-run").checked;
      try {
        const res = await API.importExcel(
          state.selectedProjectId,
          file,
          dryRun,
          state.asOfDate,
          state.activeUserId
        );
        const out = el("excel-import-result");
        const dq = res.dq_report;
        const issueRows = (dq.issues || [])
          .map(
            (i) => `
            <tr>
              <td><strong>${esc(i.rule_code)}</strong></td>
              <td>${severityBadge(i.severity)}</td>
              <td>${esc(i.row_number ?? "—")}</td>
              <td>${esc(i.entity_code)}</td>
              <td>${esc(i.message)}</td>
            </tr>`
          )
          .join("");

        out.innerHTML = `
          <div style="margin-top:12px;padding:12px;border:1px solid var(--border);border-radius:6px;background:var(--surface-subtle);">
            <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
              <span class="badge ${dq.passed_gate ? "badge-good" : "badge-crit"}">
                ${dq.passed_gate ? "Đạt cổng DQ" : "Chặn do lỗi nghiêm trọng DQ"}
              </span>
              <strong>DQ Score: ${dq.score.toFixed(1)}/100</strong>
              <span>· Tổng dòng: ${res.total_rows}</span>
              <span>· Đã ghi DB: ${res.imported ? `Có (Cập nhật ${res.updated_tasks}, Thêm ${res.created_tasks})` : "Không"}</span>
            </div>
            ${
              issueRows
                ? `<div class="table-wrap" style="margin-top:10px;"><table class="data-table"><thead><tr><th>Mã</th><th>Mức</th><th>Dòng</th><th>Thực thể</th><th>Chi tiết</th></tr></thead><tbody>${issueRows}</tbody></table></div>`
                : `<p style="margin:8px 0 0;color:var(--good);font-size:12.5px;">Không phát hiện lỗi chất lượng dữ liệu nào.</p>`
            }
          </div>
        `;
        showToast(
          res.imported
            ? `Import thành công: cập nhật ${res.updated_tasks} công việc.`
            : dq.passed_gate
            ? "Kiểm tra thử (Dry-run) ĐẠT chuẩn DQ."
            : `Chặn import do có ${dq.blocking_count} lỗi nghiêm trọng.`,
          res.imported || dq.passed_gate ? "success" : "error"
        );
        await refreshAll();
        await loadAuditLogs();
      } catch (err) {
        showToast(`Lỗi import Excel: ${err.message}`, "error");
      }
    });

    el("btn-refresh-audit").addEventListener("click", loadAuditLogs);

    window.addEventListener("resize", () => {
      if (state.dashboard && el("tab-overview").classList.contains("active")) {
        Charts.renderSCurveChart(
          el("scurve-canvas"),
          el("scurve-tooltip"),
          state.dashboard.s_curve,
          state.dashboard.as_of_date
        );
      }
    });

    // Tải danh sách người dùng để hỗ trợ chuyển vai trò kiểm thử RBAC ngay trên UI
    try {
      const users = await API.getUsers();
      state.users = users;
      const mgr = users.find((u) => u.role === "MANAGER");
      if (mgr) state.activeUserId = mgr.id;
      el("active-user-select").innerHTML = users
        .map(
          (u) =>
            `<option value="${u.id}" ${u.id === state.activeUserId ? "selected" : ""}>${esc(u.full_name)} (${esc(u.role)})</option>`
        )
        .join("");
    } catch (_e) {
      /* ignore */
    }

    await refreshAll();
    await loadAuditLogs();
  }

  document.addEventListener("DOMContentLoaded", init);
})();
