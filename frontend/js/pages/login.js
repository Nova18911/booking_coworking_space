/* Вход. Тип входа задаётся атрибутами формы:
   data-audience="client" | "staff", data-redirect="адрес после входа" */
App.ready(() => {
  const form = App.$("#login-form");
  if (!form) return;
  const audience = form.dataset.audience;
  const allowed = audience === "staff" ? App.ROLES.STAFF : App.ROLES.CLIENT;
  const wrongRole = audience === "staff"
    ? "Это вход для сотрудников. Клиентам нужна страница входа на главной."
    : "Сотрудники входят через адрес /admin.";

  if (App.query().get("registered")) {
    App.showMessage("Регистрация прошла успешно. Войдите в систему.", "info");
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    App.clearMessage();
    const button = App.$("button[type=submit]", form);
    App.setBusy(button, true);
    try {
      const data = await App.api.post("/auth/login", {
        email: form.elements.email.value.trim(),
        password: form.elements.password.value,
      });
      if (!allowed.includes(data.user.role)) throw new Error(wrongRole);
      App.auth.save(data.access, data.user);
      location.href = form.dataset.redirect;
    } catch (err) {
      App.showMessage(err.message);
    } finally {
      App.setBusy(button, false);
    }
  });

  // «Забыли пароль?»: запрос на смену пароля отправляется на email
  const forgot = App.$("#forgot");
  if (forgot) {
    forgot.addEventListener("click", async (e) => {
      e.preventDefault();
      const email = form.elements.email.value.trim();
      if (!email) {
        App.showMessage("Введите email, на который отправить ссылку для смены пароля.");
        return;
      }
      try {
        await App.api.post("/auth/password-reset", { email });
        App.showMessage("Если такой адрес зарегистрирован, на него отправлена ссылка для смены пароля.", "info");
      } catch (err) {
        App.showMessage(err.message);
      }
    });
  }
});