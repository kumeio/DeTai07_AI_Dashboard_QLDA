/**
 * Tầng giao tiếp REST API nội bộ cho Web Dashboard Đề tài 07.
 */
const API = (() => {
  async function request(url, options = {}) {
    const resp = await fetch(url, options);
    if (!resp.ok) {
      let detail = `HTTP ${resp.status}`;
      try {
        const err = await resp.json();
        detail = err.detail || JSON.stringify(err);
      } catch (_e) {
        try {
          detail = await resp.text();
        } catch (_e2) {
          /* ignore */
        }
      }
      throw new Error(detail);
    }
    if (resp.status === 204) return null;
    return resp.json();
  }

  return {
    getHealth: () => request("/api/health"),
    getUsers: () => request("/api/users"),
    getAIStatus: () => request("/api/ai/status"),

    getPortfolio: (asOfDate) => {
      const q = asOfDate ? `?as_of_date=${encodeURIComponent(asOfDate)}` : "";
      return request(`/api/dashboard/portfolio${q}`);
    },

    getProjectDashboard: (projectId, asOfDate) => {
      const q = asOfDate ? `?as_of_date=${encodeURIComponent(asOfDate)}` : "";
      return request(`/api/dashboard/projects/${projectId}${q}`);
    },

    runDiagnostics: (projectId, asOfDate, userId) =>
      request(`/api/projects/${projectId}/diagnostics/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ as_of_date: asOfDate || null, user_id: userId || null }),
      }),

    acknowledgeAlert: (alertId, ackStatus, ackNote, userId) =>
      request(`/api/diagnostics/alerts/${alertId}/ack`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ack_status: ackStatus,
          ack_note: ackNote || null,
          user_id: userId || null,
        }),
      }),

    updateTaskProgress: (taskId, payload) =>
      request(`/api/tasks/${taskId}/progress`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),

    generateAISummary: (projectId, mode, asOfDate, userId) =>
      request(`/api/projects/${projectId}/ai-summary`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode: mode || "auto",
          as_of_date: asOfDate || null,
          user_id: userId || null,
        }),
      }),

    listProjectAIReports: (projectId) => request(`/api/projects/${projectId}/ai-reports`),

    getAIReportDetail: (reportId) => request(`/api/ai-reports/${reportId}`),

    reviewAIReport: (reportId, payload) =>
      request(`/api/ai-reports/${reportId}/review`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }),

    importExcel: (projectId, file, dryRun, reportDate, userId) => {
      const fd = new FormData();
      fd.append("file", file);
      const params = new URLSearchParams();
      params.set("dry_run", dryRun ? "true" : "false");
      if (reportDate) params.set("report_date", reportDate);
      if (userId) params.set("user_id", String(userId));
      return request(`/api/projects/${projectId}/import/excel?${params.toString()}`, {
        method: "POST",
        body: fd,
      });
    },

    getAuditLogs: (limit = 40) => request(`/api/system/history?limit=${limit}`),
  };
})();
