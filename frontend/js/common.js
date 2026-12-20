/* Общие функции для всех страниц. Подключается после api.js. */
(function (App) {
  "use strict";

  App.ROLES = {
    CLIENT: ["клиент", "представитель организации"],
    STAFF: ["администратор", "управляющий"],
    MANAGER: ["управляющий"],
  };

  // --- DOM ---------------------------------------------------------------
  App.ready = (fn) =>
    document.readyState === "loading" ? document.addEventListener("DOMContentLoaded", fn) : fn();
  App.$ = (selector, root = document) => root.querySelector(selector);
  App.$$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  App.query = () => new URLSearchParams(location.search);

  const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  // Экранирование данных пользователя перед вставкой в HTML
  App.esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ESCAPES[c]);

  App.debounce = (fn, ms = 300) => {
    let timer;
    return (...args) => {
      clearTimeout(timer);
      timer = setTimeout(() => fn(...args), ms);
    };
  };

  // --- Формат дат, денег, минут -----------------------------------------
  const pad = (n) => String(n).padStart(2, "0");
  App.isoDate = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  App.todayIso = () => App.isoDate(new Date());
  App.dateTime = (date, time) => `${date}T${time}`;   // "2026-12-22T10:00", часовой пояс — системный

  App.fmtDate = (iso) => {
    const d = new Date(iso);
    return isNaN(d) ? "—" : `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()}`;
  };
  const fmtTime = (iso) => {
    const d = new Date(iso);
    return isNaN(d) ? "—" : `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  };
  App.fmtRange = (start, end) => `${fmtTime(start)} – ${fmtTime(end)}`;
  App.fmtMoney = (n) =>
    new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 }).format(Number(n) || 0) + " ₽";
  App.fmtMinutes = (m) => {
    m = Math.max(0, Math.round(Number(m) || 0));
    const h = Math.floor(m / 60), r = m % 60;
    return r ? `${h} ч ${r} мин` : `${h} ч`;
  };

  // --- Статусы брони -> стиль бейджа ------------------------------------
  const BADGES = {
    "ожидает подтверждения": "pending",
    "подтверждено": "confirmed",
    "оплачена частично": "pending",
    "отклонено": "rejected",
    "отменено": "cancelled",
    "завершено": "done",
  };
  App.statusBadge = (name) =>
    `<span class="badge badge--${BADGES[name] || "done"}">${App.esc(name)}</span>`;

  App.emptyRow = (cols, text) => `<tr><td colspan="${cols}" class="empty">${App.esc(text)}</td></tr>`;

  // --- Сообщения и окна -------------------------------------------------
  // type: "error" | "info" (info — успешное действие)
  App.showMessage = (text, type = "error", target = "#message") => {
    const box = App.$(target);
    if (!box) return;
    box.innerHTML = `<div class="alert alert--${type}" role="alert">${App.esc(text)}</div>`;
  };
  App.clearMessage = (target = "#message") => {
    const box = App.$(target);
    if (box) box.innerHTML = "";
  };
  App.openModal = (id) => { location.hash = id; };
  App.closeModal = () => { location.hash = ""; };

  App.setBusy = (button, busy) => {
    if (button) button.disabled = busy;
  };

  // --- Вход и роли ------------------------------------------------------
  App.goToLogin = () => {
    const staff = /^\/(admin|manager)\//.test(location.pathname);
    location.href = staff ? "/admin/login.html" : "/client/login.html";
  };

  // Проверка роли на странице. Если нет входа или роль не подходит — на страницу входа.
  App.requireRole = (roles) => {
    const user = App.auth.user;
    if (!App.auth.token || !user || !roles.includes(user.role)) {
      App.goToLogin();
      return false;
    }
    return true;
  };

  // Шапка: имя пользователя, скрытые по роли пункты меню, выход
  App.ready(() => {
    const user = App.auth.user;
    App.$$("[data-user-name]").forEach((el) => { el.textContent = user ? user.full_name : ""; });
    App.$$("[data-role]").forEach((el) => {
      el.hidden = !(user && el.dataset.role.split(",").includes(user.role));
    });
    App.$$("[data-logout]").forEach((el) =>
      el.addEventListener("click", (e) => {
        e.preventDefault();
        App.auth.clear();
        App.goToLogin();
      })
    );
  });
})(window.App = window.App || {});