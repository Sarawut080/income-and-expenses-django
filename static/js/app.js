/* Global App Helpers: Toast Notifications, Lucide Refresh, Chart.js Rendering */

(function () {
  "use strict";

  // Refresh Lucide icons cleanly
  function refreshLucide() {
    if (window.lucide && typeof window.lucide.createIcons === "function") {
      window.lucide.createIcons();
    }
  }

  window.refreshLucide = refreshLucide;

  document.addEventListener("DOMContentLoaded", function () {
    refreshLucide();
    renderDashboardCharts();
  });

  document.body.addEventListener("htmx:afterSwap", function (event) {
    refreshLucide();
    const target = event.detail && event.detail.target;
    if (target && (target.id === "dashboard-content" || target.querySelector("#dashboard-chart-data"))) {
      renderDashboardCharts();
    }
  });

  document.body.addEventListener("htmx:afterSettle", function () {
    refreshLucide();
  });

  // Visual confirmation flash on 1-Tap Quick Add buttons
  document.body.addEventListener("htmx:afterRequest", function (event) {
    const detail = event.detail || {};
    const elt = detail.elt;
    if (elt && elt.hasAttribute && elt.hasAttribute("data-quick-add") && detail.successful) {
      elt.classList.add("quick-add-saved");
      if (elt.__quickResetTimer) {
        window.clearTimeout(elt.__quickResetTimer);
      }
      elt.__quickResetTimer = window.setTimeout(() => {
        elt.classList.remove("quick-add-saved");
      }, 1400);
    }

    // Fallback error toast if server returned an HTTP error without HX-Trigger showToast
    if (detail.failed && detail.xhr) {
      const trig = detail.xhr.getResponseHeader("HX-Trigger") || "";
      if (!trig.includes("showToast") && typeof window.pushToast === "function") {
        window.pushToast("ดำเนินการไม่สำเร็จ กรุณาลองใหม่", "error");
      }
    }
  });

  document.body.addEventListener("htmx:sendError", function () {
    if (typeof window.pushToast === "function") {
      window.pushToast("เชื่อมต่อเซิร์ฟเวอร์ไม่สำเร็จ", "error");
    }
  });

  // Global Alpine Toast component
  window.toastManager = function toastManager(initialMessages) {
    return {
      toasts: [],
      nextId: 1,

      init() {
        window.pushToast = (message, level) => this.push(message, level);

        if (Array.isArray(initialMessages) && initialMessages.length > 0) {
          initialMessages.forEach((item) => {
            this.push(item.message, item.level || "success");
          });
        }

        // Canonical HTMX HX-Trigger bubbling target is document.body
        document.body.addEventListener("showToast", (evt) => {
          const detail = evt.detail || {};
          if (detail.message) {
            this.push(detail.message, detail.level || "success");
          } else if (typeof detail.value === "string") {
            this.push(detail.value, "success");
          }
        });
      },

      push(message, level) {
        const normalized = level === "danger" ? "error" : (level || "success");
        const id = this.nextId;
        this.nextId += 1;
        this.toasts.push({ id: id, message: message, level: normalized, visible: true });

        const duration = normalized === "error" ? 5000 : 3500;
        window.setTimeout(() => {
          this.dismiss(id);
        }, duration);
      },

      dismiss(id) {
        const toast = this.toasts.find((t) => t.id === id);
        if (toast) {
          toast.visible = false;
          window.setTimeout(() => {
            this.toasts = this.toasts.filter((t) => t.id !== id);
          }, 200);
        }
      },
    };
  };

  // Global Chart.js registry so re-renders never leak canvas instances
  window.__expenseCharts = window.__expenseCharts || {
    donut: null,
    trend: null,
  };

  function destroyChart(key) {
    const existing = window.__expenseCharts[key];
    if (existing && typeof existing.destroy === "function") {
      existing.destroy();
    }
    window.__expenseCharts[key] = null;
  }

  function formatTHB(value) {
    const num = Number(value) || 0;
    return num.toLocaleString("en-US", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }) + " ฿";
  }

  function renderDashboardCharts() {
    if (typeof window.Chart === "undefined") {
      return;
    }

    function readJsonScript(id, fallback) {
      const el = document.getElementById(id);
      if (!el) return fallback;
      try {
        return JSON.parse(el.textContent || "null") ?? fallback;
      } catch (_err) {
        return fallback;
      }
    }

    let payload = null;
    const dataEl = document.getElementById("dashboard-chart-data");
    if (dataEl) {
      try {
        payload = JSON.parse(dataEl.textContent || "{}");
      } catch (_err) {
        payload = null;
      }
    }
    if (!payload) {
      if (!document.getElementById("chart-donut-values") && !document.getElementById("chart-trend-labels")) {
        return;
      }
      payload = {
        donut_labels: readJsonScript("chart-donut-labels", []),
        donut_values: readJsonScript("chart-donut-values", []),
        donut_colors: readJsonScript("chart-donut-colors", []),
        trend_labels: readJsonScript("chart-trend-labels", []),
        trend_income: readJsonScript("chart-trend-income", []),
        trend_expense: readJsonScript("chart-trend-expense", []),
      };
    }

    // 1. Donut Chart - Expense Breakdown
    destroyChart("donut");
    const donutCanvas = document.getElementById("expense-donut-chart");
    if (donutCanvas && Array.isArray(payload.donut_values) && payload.donut_values.length > 0) {
      window.__expenseCharts.donut = new window.Chart(donutCanvas, {
        type: "doughnut",
        data: {
          labels: payload.donut_labels || [],
          datasets: [
            {
              data: payload.donut_values,
              backgroundColor: payload.donut_colors || [
                "#0F766E",
                "#0284C7",
                "#D97706",
                "#DC2626",
                "#475569",
                "#059669",
                "#64748B",
              ],
              borderWidth: 2,
              borderColor: "#FFFFFF",
              hoverOffset: 4,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: "66%",
          plugins: {
            legend: {
              position: "bottom",
              labels: {
                boxWidth: 10,
                boxHeight: 10,
                usePointStyle: true,
                pointStyle: "circle",
                padding: 12,
                color: "#475569",
                font: {
                  family: "IBM Plex Sans Thai, sans-serif",
                  size: 12,
                },
              },
            },
            tooltip: {
              backgroundColor: "#0F172A",
              padding: 10,
              titleFont: { family: "IBM Plex Sans Thai, sans-serif", size: 12 },
              bodyFont: { family: "IBM Plex Sans Thai, sans-serif", size: 12 },
              callbacks: {
                label: function (ctx) {
                  return " " + ctx.label + ": " + formatTHB(ctx.raw);
                },
              },
            },
          },
        },
      });
    }

    // 2. Bar Chart - 6-Month Income vs Expense Trend
    destroyChart("trend");
    const trendCanvas = document.getElementById("trend-bar-chart");
    if (trendCanvas && Array.isArray(payload.trend_labels) && payload.trend_labels.length > 0) {
      window.__expenseCharts.trend = new window.Chart(trendCanvas, {
        type: "bar",
        data: {
          labels: payload.trend_labels,
          datasets: [
            {
              label: "รายรับ",
              data: payload.trend_income || [],
              backgroundColor: "#059669",
              borderRadius: 6,
              maxBarThickness: 28,
            },
            {
              label: "รายจ่าย",
              data: payload.trend_expense || [],
              backgroundColor: "#DC2626",
              borderRadius: 6,
              maxBarThickness: 28,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: {
            mode: "index",
            intersect: false,
          },
          scales: {
            x: {
              grid: { display: false },
              ticks: {
                color: "#64748B",
                font: { family: "IBM Plex Sans Thai, sans-serif", size: 11 },
              },
            },
            y: {
              beginAtZero: true,
              grid: {
                color: "#E2E8F0",
              },
              border: { display: false },
              ticks: {
                color: "#64748B",
                font: { family: "IBM Plex Sans Thai, sans-serif", size: 11 },
                callback: function (value) {
                  if (value >= 1000) {
                    return (value / 1000).toFixed(value % 1000 === 0 ? 0 : 1) + "k";
                  }
                  return value;
                },
              },
            },
          },
          plugins: {
            legend: {
              position: "top",
              align: "end",
              labels: {
                boxWidth: 10,
                boxHeight: 10,
                usePointStyle: true,
                pointStyle: "circle",
                padding: 14,
                color: "#475569",
                font: { family: "IBM Plex Sans Thai, sans-serif", size: 12 },
              },
            },
            tooltip: {
              backgroundColor: "#0F172A",
              padding: 10,
              titleFont: { family: "IBM Plex Sans Thai, sans-serif", size: 12 },
              bodyFont: { family: "IBM Plex Sans Thai, sans-serif", size: 12 },
              callbacks: {
                label: function (ctx) {
                  return " " + ctx.dataset.label + ": " + formatTHB(ctx.raw);
                },
              },
            },
          },
        },
      });
    }
  }

  window.renderDashboardCharts = renderDashboardCharts;
})();
