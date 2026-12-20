App.ready(() => {
  if (!App.requireRole(App.ROLES.CLIENT)) return;

  const body = App.$("#bookings-body");
  let cancelId = null;

  function renderBalance(balance) {
    App.$("#balance-value").textContent = balance ? App.fmtMinutes(balance.balance_minutes) : "—";
    App.$("#balance-until").textContent = balance && balance.end_date ? App.fmtDate(balance.end_date) : "—";
  }

  function row(b) {
    const cancel = b.can_cancel
      ? `<button class="btn btn--sm" type="button" data-cancel="${b.id}">Отменить</button>` : "";
    return `
      <tr>
        <td>${App.esc(b.space_name)}</td>
        <td>${App.fmtDate(b.start_at)}</td>
        <td>${App.fmtRange(b.start_at, b.end_at)}</td>
        <td>${App.statusBadge(b.status)}</td>
        <td>${cancel}</td>
      </tr>`;
  }

  async function load() {
    body.innerHTML = App.emptyRow(5, "Загрузка…");
    try {
      const [items, balance] = await Promise.all([
        App.api.get("/bookings/my"),
        App.api.get("/subscriptions/balance").catch(() => null),
      ]);
      renderBalance(balance);
      body.innerHTML = items.length ? items.map(row).join("") : App.emptyRow(5, "У вас пока нет бронирований");
    } catch (err) {
      body.innerHTML = "";
      App.showMessage(err.message);
    }
  }

  // Нажатие «Отменить»: показываем условия отмены из API
  body.addEventListener("click", async (e) => {
    const button = e.target.closest("[data-cancel]");
    if (!button) return;
    cancelId = Number(button.dataset.cancel);
    App.clearMessage("#cancel-message");
    try {
      const terms = await App.api.get(`/bookings/${cancelId}/cancel-terms`);
      App.$("#cancel-info").innerHTML =
        `<div class="alert alert--${terms.refund ? "info" : "error"}">${App.esc(terms.message)}</div>`;
      App.openModal("cancel");
    } catch (err) {
      App.showMessage(err.message);
    }
  });

  App.$("#cancel-confirm").addEventListener("click", async (e) => {
    App.setBusy(e.currentTarget, true);
    try {
      await App.api.del(`/bookings/${cancelId}`);
      App.closeModal();
      await load();
    } catch (err) {
      App.showMessage(err.message, "error", "#cancel-message");
    } finally {
      App.setBusy(e.currentTarget, false);
    }
  });

  load();
});