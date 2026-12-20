App.ready(async () => {
  if (!App.requireRole(App.ROLES.CLIENT)) return;

  const q = App.query();
  const spaceId = q.get("id");
  if (!spaceId) { location.href = "catalog.html"; return; }

  const form = App.$("#booking-form");
  const f = form.elements;
  f.date.min = App.todayIso();
  f.date.value = q.get("date") || App.todayIso();
  f.start.value = q.get("from") || "";
  f.end.value = q.get("to") || "";

  // Данные страницы: пространство, услуги, абонемент
  try {
    const [space, services, balance] = await Promise.all([
      App.api.get(`/spaces/${spaceId}`),
      App.api.get("/services"),
      App.api.get("/subscriptions/balance").catch(() => null),
    ]);
    App.$("#space-title").textContent = "Бронирование: " + space.name;
    App.$("#space-meta").textContent =
      `Вместимость ${space.capacity} чел.${space.equipment ? ", " + space.equipment : ""}`;
    App.$("#services").innerHTML = services.length
      ? services.map((s) => `
          <label class="check">
            <input type="checkbox" name="service" value="${s.id}">
            <span>${App.esc(s.name)}</span>
            <span class="check__price">+ ${App.fmtMoney(s.price)}</span>
          </label>`).join("")
      : '<p class="text-muted">Дополнительных услуг нет</p>';
    form.dataset.balance = balance ? balance.balance_minutes : "";
  } catch (err) {
    App.showMessage(err.message);
    return;
  }

  // Занятые интервалы на выбранную дату
  async function loadSlots() {
    const box = App.$("#slots-wrap");
    try {
      const slots = await App.api.get(`/spaces/${spaceId}/calendar`, { date: f.date.value });
      box.innerHTML = slots.length
        ? `<ul class="slots">${slots.map((s) => `<li>${App.fmtRange(s.start_at, s.end_at)}</li>`).join("")}</ul>`
        : '<p class="text-muted mb-0">На эту дату занятых интервалов нет</p>';
    } catch (err) {
      box.innerHTML = "";
      App.showMessage(err.message);
    }
  }

  function payload() {
    return {
      space_id: Number(spaceId),
      start_at: App.dateTime(f.date.value, f.start.value),
      end_at: App.dateTime(f.date.value, f.end.value),
      service_ids: App.$$("input[name=service]:checked", form).map((i) => Number(i.value)),
    };
  }

  // Автоматический расчёт стоимости
  async function recalc() {
    const total = App.$("#total");
    const note = App.$("#balance-note");
    if (!f.start.value || !f.end.value || f.end.value <= f.start.value) {
      total.textContent = "—";
      note.textContent = "";
      return;
    }
    try {
      const r = await App.api.post("/bookings/calculate", payload());
      total.textContent = App.fmtMoney(r.total);
      note.textContent = r.balance_after_min != null
        ? `Остаток абонемента: ${App.fmtMinutes(r.balance_before_min)} → ${App.fmtMinutes(r.balance_after_min)}`
        : "";
      App.clearMessage();
    } catch (err) {
      total.textContent = "—";
      App.showMessage(err.message);
    }
  }

  f.date.addEventListener("change", loadSlots);
  form.addEventListener("change", recalc);

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    App.clearMessage();
    if (f.end.value <= f.start.value) {
      App.showMessage("Время окончания должно быть позже времени начала.");
      return;
    }
    const button = App.$("button[type=submit]", form);
    App.setBusy(button, true);
    try {
      await App.api.post("/bookings", payload());
      location.href = "my-bookings.html";
    } catch (err) {
      App.showMessage(err.message);
    } finally {
      App.setBusy(button, false);
    }
  });

  loadSlots();
  recalc();
});