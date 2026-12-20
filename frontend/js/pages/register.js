App.ready(() => {
  const form = App.$("#register-form");
  if (!form) return;

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    App.clearMessage();
    const f = form.elements;
    const button = App.$("button[type=submit]", form);
    App.setBusy(button, true);
    try {
      await App.api.post("/auth/register", {
        full_name: f.fio.value.trim(),
        email: f.email.value.trim(),
        phone: f.phone.value.trim(),
        password: f.password.value,
        pd_consent: f.consent.checked,
      });
      location.href = "login.html?registered=1";
    } catch (err) {
      App.showMessage(err.message);
    } finally {
      App.setBusy(button, false);
    }
  });
});