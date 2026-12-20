App.ready(async () => {
  if (!App.requireRole(App.ROLES.STAFF)) return;

  const $ = App.$;
  const filters = $("#filters");
  const body = $("#bookings-body");
  const CAN_CONFIRM = ["ожидает подтверждения", "оплачена частично"];
  const CAN_REJECT = ["ожидает подтверждения"];
  let items = [];
  let selected = null;
  const clientIds = new Map();      // подпись из списка клиентов -> id

  // --- Список броней ----------------------------------------------------
  function row(b) {
    return `
      <tr data-id="${b.id}"${b.id === selected ? ' class="is-selected"' : ""}>
        <td>${App.esc(b.client_name)}<span class="table__sub">${App.esc(b.client_email)}</span></td>
        <td>${App.esc(b.space_name)}</td>
        <td>${App.fmtDate(b.start_at)}<span class="table__sub">${App.fmtRange(b.start_at, b.end_at)}</span></td>
        <td>${App.statusBadge(b.status)}</td>
        <td><button class="btn btn--sm" type="button">Открыть</button></td>
      </tr>`;
  }

  async function load() {
    body.innerHTML = App.emptyRow(5, "Загрузка…");
    const f = filters.elements;
    try {
      items = await App.api.get("/admin/bookings", {
        status: f.status.value, date: f.date.value, spaceId: f.space.value, q: f.client.value.trim(),
      });
      if (!items.some((b) => b.id === selected)) selected = null;
      body.innerHTML = items.length ? items.map(row).join("") : App.emptyRow(5, "Бронирований не найдено");
      showDetails();
    } catch (err) {
      body.innerHTML = "";
      App.showMessage(err.message);
    }
  }

  // --- Панель деталей ---------------------------------------------------
  function current() { return items.find((b) => b.id === selected); }

  function showDetails() {
    const b = current();
    $("#side-empty").hidden = !!b;
    $("#side-content").hidden = !b;
    if (!b) return;
    $("#d-id").textContent = "Бронирование #" + b.id;
    $("#d-client").innerHTML = `${App.esc(b.client_name)}<br><span class="text-muted">${App.esc(b.client_email)}</span>`;
    $("#d-space").textContent = b.space_name;
    $("#d-time").textContent = `${App.fmtDate(b.start_at)}, ${App.fmtRange(b.start_at, b.end_at)}`;
    $("#d-status").innerHTML = App.statusBadge(b.status);
    $("#d-cost").textContent = App.fmtMoney(b.cost);
    $("#d-paid").textContent = `${App.fmtMoney(b.paid)} из ${App.fmtMoney(b.cost)}`;
    $("#btn-confirm").hidden = !CAN_CONFIRM.includes(b.status);
    $("#btn-reject").hidden = !CAN_REJECT.includes(b.status);
  }

  body.addEventListener("click", (e) => {
    const tr = e.target.closest("tr[data-id]");
    if (!tr) return;
    selected = Number(tr.dataset.id);
    App.$$("tr[data-id]", body).forEach((r) => r.classList.toggle("is-selected", r === tr));
    showDetails();
  });

  filters.addEventListener("submit", (e) => { e.preventDefault(); load(); });

  // --- Подтверждение оплаты --------------------------------------------
  const payForm = $("#payment-form");

  $("#btn-confirm").addEventListener("click", () => {
    const b = current();
    if (!b) return;
    const rest = Math.max(0, Number(b.cost) - Number(b.paid));
    $("#pay-summary").innerHTML =
      `<p><strong>Бронирование #${b.id}</strong> · ${App.esc(b.space_name)}</p>` +
      `<p>${App.fmtDate(b.start_at)}, ${App.fmtRange(b.start_at, b.end_at)}</p>` +
      `<p>К оплате: <strong>${App.fmtMoney(rest)}</strong></p>`;
    payForm.elements.sum.value = rest;
    payForm.elements.pay_date.value = App.todayIso();
    App.clearMessage("#payment-message");
    App.openModal("payment");
  });

  payForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const b = current();
    const f = payForm.elements;
    const amount = Number(f.sum.value);
    const rest = Number(b.cost) - Number(b.paid);
    let partial = false;
    if (amount < rest) {
      partial = window.confirm("Сумма меньше стоимости. Отметить бронь как «оплачена частично»?");
      if (!partial) return;
    }
    const button = $("button[type=submit]", payForm);
    App.setBusy(button, true);
    try {
      await App.api.post(`/admin/bookings/${b.id}/confirm`, {
        amount, paid_at: f.pay_date.value, method: f.method.value, partial,
      });
      App.closeModal();
      await load();
    } catch (err) {
      App.showMessage(err.message, "error", "#payment-message");
    } finally {
      App.setBusy(button, false);
    }
  });

  // --- Отклонение --------------------------------------------------------
  $("#btn-reject").addEventListener("click", async () => {
    const b = current();
    if (!b) return;
    const reason = window.prompt("Причина отклонения (необязательно):");
    if (reason === null) return;
    try {
      await App.api.post(`/admin/bookings/${b.id}/reject`, { comment: reason.trim() });
      await load();
    } catch (err) {
      App.showMessage(err.message);
    }
  });

  // --- Новая бронь от имени клиента -------------------------------------
  const nbForm = $("#nb-form");
  const nb = nbForm.elements;

  const searchClients = App.debounce(async () => {
    const text = nb.client.value.trim();
    if (text.length < 2) return;
    try {
      const clients = await App.api.get("/admin/clients", { q: text });
      clientIds.clear();
      $("#nb-clients").innerHTML = clients.map((c) => {
        const label = `${c.full_name} · ${c.phone || c.email}`;
        clientIds.set(label, c.id);
        return `<option value="${App.esc(label)}"></option>`;
      }).join("");
    } catch (err) { /* подсказки не критичны */ }
  });
  nb.client.addEventListener("input", searchClients);

  function nbPayload(userId) {
    return {
      user_id: userId,
      space_id: Number(nb.space.value),
      start_at: App.dateTime(nb.date.value, nb.start.value),
      end_at: App.dateTime(nb.date.value, nb.end.value),
    };
  }

  // Расчёт стоимости для окна новой брони
  nbForm.addEventListener("change", async () => {
    const cost = $("#nb-cost");
    if (!nb.space.value || !nb.date.value || !nb.start.value || !nb.end.value || nb.end.value <= nb.start.value) {
      cost.textContent = "—";
      return;
    }
    try {
      const r = await App.api.post("/bookings/calculate", {
        ...nbPayload(clientIds.get(nb.client.value) || null), service_ids: [],
      });
      cost.textContent = App.fmtMoney(r.total);
    } catch (err) {
      cost.textContent = "—";
    }
  });

  nbForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    App.clearMessage("#nb-message");
    const button = $("button[type=submit]", nbForm);
    App.setBusy(button, true);
    try {
      let userId = clientIds.get(nb.client.value);
      const newName = nb.new_fio.value.trim(), newPhone = nb.new_phone.value.trim(), newEmail = nb.new_email.value.trim();
      if (!userId && newName && newPhone && newEmail) {
        const created = await App.api.post("/admin/clients", { full_name: newName, phone: newPhone, email: newEmail });
        userId = created.id;
      }
      if (!userId) throw new Error("Выберите клиента из списка или заполните данные нового клиента.");
      if (nb.end.value <= nb.start.value) throw new Error("Время окончания должно быть позже времени начала.");
      await App.api.post("/admin/bookings", nbPayload(userId));
      nbForm.reset();
      $("#nb-cost").textContent = "—";
      App.closeModal();
      await load();
    } catch (err) {
      App.showMessage(err.message, "error", "#nb-message");
    } finally {
      App.setBusy(button, false);
    }
  });

  // --- Запуск: список пространств для фильтра и окна ---------------------
  try {
    const spaces = await App.api.get("/spaces");
    const options = spaces.map((s) => `<option value="${s.id}">${App.esc(s.name)}</option>`).join("");
    filters.elements.space.insertAdjacentHTML("beforeend", options);
    nb.space.insertAdjacentHTML("beforeend", options);
  } catch (err) {
    App.showMessage(err.message);
  }
  load();
});