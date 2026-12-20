App.ready(() => {
  if (!App.requireRole(App.ROLES.MANAGER)) return;

  const $ = App.$;
  const form = $("#report-form");
  const f = form.elements;
  let type = "load";          // load | revenue

  function applyPeriod() {
    const period = f.period.value;
    if (period === "custom") return;
    const now = new Date();
    let from = new Date(now), to = new Date(now);
    if (period === "week") from.setDate(now.getDate() - 6);
    if (period === "month") {
      from = new Date(now.getFullYear(), now.getMonth(), 1);
      to = new Date(now.getFullYear(), now.getMonth() + 1, 0);
    }
    f.from.value = App.isoDate(from);
    f.to.value = App.isoDate(to);
  }

  const params = (extra) => ({ from: f.from.value, to: f.to.value, slice: f.slice.value, ...extra });

  function render(data) {
    const kpi = data.kpi || {};
    $("#kpi-load").textContent = kpi.avg_load_percent != null ? kpi.avg_load_percent + " %" : "—";
    $("#kpi-revenue").textContent = kpi.revenue != null ? App.fmtMoney(kpi.revenue) : "—";
    $("#kpi-debtors").textContent = kpi.debtors_count != null ? kpi.debtors_count : "—";

    const chart = data.chart || { title: "", items: [] };
    const items = chart.items || [];
    $("#chart-title").textContent = chart.title || "";
    const max = Math.max(0, ...items.map((i) => i.value));
    const peaks = new Set(items.length > 2 ? [...items].sort((a, b) => b.value - a.value).slice(0, 2) : []);
    $("#chart").innerHTML = items.length
      ? items.map((i) => `
          <div class="chart__col">
            <span>${App.esc(i.value)}</span>
            <div class="chart__bar${peaks.has(i) ? " chart__bar--peak" : ""}" style="height:${max ? Math.round((i.value / max) * 100) : 0}%"></div>
          </div>`).join("")
      : '<p class="empty" style="margin:auto">Нет данных за период</p>';
    $("#chart-labels").innerHTML = items.map((i) => `<span>${App.esc(i.label)}</span>`).join("");

    const rows = data.rows || [];
    $("#rows-body").innerHTML = rows.length
      ? rows.map((r) => `
          <tr>
            <td>${App.esc(r.name)}</td>
            <td>${App.esc(r.hours)}</td>
            <td><div class="progress"><div class="progress__fill" style="width:${Math.min(100, Number(r.load_percent) || 0)}%"></div></div></td>
            <td>${App.fmtMoney(r.revenue)}</td>
          </tr>`).join("")
      : App.emptyRow(4, "Нет данных за период");
  }

  async function load() {
    App.clearMessage();
    try {
      render(await App.api.get(`/reports/${type}`, params()));
    } catch (err) {
      App.showMessage(err.message);
    }
  }

  async function exportReport(format) {
    try {
      const blob = await App.api.download(`/reports/${type}/export`, params({ format }));
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `report-${type}.${format}`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      App.showMessage(err.message);
    }
  }

  App.$$("[data-type]").forEach((link) =>
    link.addEventListener("click", (e) => {
      e.preventDefault();
      type = link.dataset.type;
      App.$$("[data-type]").forEach((l) => l.classList.toggle("seg__item--active", l === link));
      load();
    })
  );
  App.$$("[data-export]").forEach((b) => b.addEventListener("click", () => exportReport(b.dataset.export)));
  f.period.addEventListener("change", applyPeriod);
  form.addEventListener("submit", (e) => { e.preventDefault(); load(); });

  f.period.value = "month";
  applyPeriod();
  load();
});