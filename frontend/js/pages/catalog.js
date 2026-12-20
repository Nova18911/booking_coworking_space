App.ready(() => {
  if (!App.requireRole(App.ROLES.CLIENT)) return;

  const form = App.$("#filters");
  const list = App.$("#space-list");
  form.elements.date.min = App.todayIso();

  function card(s) {
    const free = s.is_free !== false;       // is_free = null/true: свободно или интервал не задан
    const q = new URLSearchParams({
      id: s.id,
      date: form.elements.date.value,
      from: form.elements.from.value,
      to: form.elements.to.value,
    });
    const action = free
      ? `<a class="btn" href="booking.html?${q}">Свободно</a>`
      : `<span class="badge badge--busy">Занято</span>`;
    const photo = s.photo ? `<img src="${App.esc(s.photo)}" alt="">` : "Фото";
    return `
      <article class="card space-card${free ? "" : " space-card--busy"}">
        <div class="space-card__photo">${photo}</div>
        <div>
          <h2 class="space-card__name">${App.esc(s.name)}</h2>
          <p class="space-card__meta">${App.esc(s.type)} · Вместимость: ${s.capacity} чел.${s.equipment ? " · " + App.esc(s.equipment) : ""}</p>
          <p class="space-card__price">${App.fmtMoney(s.price_per_hour)} / час</p>
        </div>
        ${action}
      </article>`;
  }

  async function load() {
    App.clearMessage();
    list.innerHTML = '<p class="empty">Загрузка…</p>';
    const f = form.elements;
    try {
      const spaces = await App.api.get("/spaces", {
        type: f.type.value, date: f.date.value, from: f.from.value, to: f.to.value,
      });
      list.innerHTML = spaces.length ? spaces.map(card).join("") : '<p class="empty">Пространства не найдены</p>';
    } catch (err) {
      list.innerHTML = "";
      App.showMessage(err.message);
    }
  }

  form.addEventListener("submit", (e) => { e.preventDefault(); load(); });
  load();
});