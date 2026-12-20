App.ready(() => {
  if (!App.requireRole(App.ROLES.STAFF)) return;

  const $ = App.$;
  const spacesBody = $("#spaces-body");
  const tariffsBody = $("#tariffs-body");
  const servicesBody = $("#services-body");
  const form = $("#space-edit");
  let spaces = [];

  // --- Пространства -----------------------------------------------------
  function spaceRow(s) {
    const status = s.is_active
      ? '<span class="badge badge--confirmed">Активно</span>'
      : '<span class="badge badge--busy">Неактивно</span>';
    return `
      <tr>
        <td>${App.esc(s.name)}</td>
        <td>${App.esc(s.type)}</td>
        <td>${s.capacity}</td>
        <td>${status}</td>
        <td class="table__actions">
          <button class="btn btn--sm" type="button" data-edit="${s.id}">Изменить</button>
          <button class="btn btn--sm" type="button" data-toggle="${s.id}">${s.is_active ? "Деактивировать" : "Активировать"}</button>
        </td>
      </tr>`;
  }

  async function loadSpaces() {
    spacesBody.innerHTML = App.emptyRow(5, "Загрузка…");
    try {
      spaces = await App.api.get("/admin/spaces");
      spacesBody.innerHTML = spaces.length ? spaces.map(spaceRow).join("") : App.emptyRow(5, "Пространств пока нет");
    } catch (err) {
      spacesBody.innerHTML = "";
      App.showMessage(err.message);
    }
  }

  function openForm(space) {
    const f = form.elements;
    form.reset();
    f.id.value = space ? space.id : "";
    $("#space-modal-title").textContent = space ? "Изменить пространство" : "Новое пространство";
    if (space) {
      f.name.value = space.name;
      f.type.value = space.type;
      f.capacity.value = space.capacity;
      f.equipment.value = space.equipment || "";
    }
    App.clearMessage("#space-message");
    App.openModal("space-form");
  }

  $("#btn-add-space").addEventListener("click", (e) => { e.preventDefault(); openForm(null); });

  spacesBody.addEventListener("click", async (e) => {
    const edit = e.target.closest("[data-edit]");
    const toggle = e.target.closest("[data-toggle]");
    if (edit) {
      openForm(spaces.find((s) => s.id === Number(edit.dataset.edit)));
    } else if (toggle) {
      const space = spaces.find((s) => s.id === Number(toggle.dataset.toggle));
      App.clearMessage();
      try {
        await App.api.put(`/admin/spaces/${space.id}`, { is_active: !space.is_active });
        await loadSpaces();
      } catch (err) {
        // 409: у пространства есть будущие подтверждённые брони
        App.showMessage(err.message);
      }
    }
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const data = new FormData(form);
    const id = data.get("id");
    data.delete("id");
    const photo = data.get("photo");
    if (photo && photo.size === 0) data.delete("photo");

    const button = $("button[type=submit]", form);
    App.setBusy(button, true);
    try {
      if (id) await App.api.put(`/admin/spaces/${id}`, data);
      else await App.api.post("/admin/spaces", data);
      App.closeModal();
      await loadSpaces();
    } catch (err) {
      App.showMessage(err.message, "error", "#space-message");
    } finally {
      App.setBusy(button, false);
    }
  });

  // --- Тарифы и услуги --------------------------------------------------
  const priceInput = (attr, id, value) =>
    `<input class="input input--sm" type="number" min="0" step="1" ${attr}="${id}" value="${App.esc(value)}">`;

  async function loadPrices() {
    try {
      const [tariffs, services] = await Promise.all([App.api.get("/admin/tariffs"), App.api.get("/admin/services")]);
      tariffsBody.innerHTML = tariffs.length
        ? tariffs.map((t) => `<tr><td>${App.esc(t.name)}</td><td>${App.esc(t.tariff_type)}</td><td>${priceInput("data-tariff", t.id, t.price_per_hour)}</td><td>час</td></tr>`).join("")
        : App.emptyRow(4, "Тарифов пока нет");
      servicesBody.innerHTML = services.length
        ? services.map((s) => `<tr><td>${App.esc(s.name)}</td><td>${priceInput("data-service", s.id, s.price)}</td><td>бронь</td></tr>`).join("")
        : App.emptyRow(3, "Услуг пока нет");
    } catch (err) {
      App.showMessage(err.message);
    }
  }

  $("#prices-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    App.clearMessage();
    const requests = [
      ...App.$$("[data-tariff]").map((i) => App.api.put(`/admin/tariffs/${i.dataset.tariff}`, { price_per_hour: Number(i.value) })),
      ...App.$$("[data-service]").map((i) => App.api.put(`/admin/services/${i.dataset.service}`, { price: Number(i.value) })),
    ];
    try {
      await Promise.all(requests);
      App.showMessage("Цены сохранены.", "info");
    } catch (err) {
      App.showMessage(err.message);
    }
  });

  loadSpaces();
  loadPrices();
});