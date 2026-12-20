/* Обращение к REST API сервера. Токен хранится в localStorage. */
(function (App) {
  "use strict";

  const TOKEN_KEY = "coworking.token";
  const USER_KEY = "coworking.user";
  const API_BASE = "/api";

  App.auth = {
    get token() { try { return localStorage.getItem(TOKEN_KEY); } catch (e) { return null; } },
    get user() { try { return JSON.parse(localStorage.getItem(USER_KEY)); } catch (e) { return null; } },
    save(token, user) {
      try {
        localStorage.setItem(TOKEN_KEY, token);
        localStorage.setItem(USER_KEY, JSON.stringify(user));
      } catch (e) { /* хранилище недоступно */ }
    },
    clear() {
      try {
        localStorage.removeItem(TOKEN_KEY);
        localStorage.removeItem(USER_KEY);
      } catch (e) { /* ничего */ }
    },
  };

  class ApiError extends Error {
    constructor(status, message) {
      super(message);
      this.status = status;
    }
  }
  App.ApiError = ApiError;

  function toQuery(params) {
    const q = new URLSearchParams();
    Object.entries(params || {}).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== "") q.append(key, value);
    });
    const s = q.toString();
    return s ? "?" + s : "";
  }

  async function request(method, path, { params, body, blob } = {}) {
    const headers = { Accept: "application/json" };
    const token = App.auth.token;
    if (token) headers.Authorization = "Bearer " + token;

    const options = { method, headers };
    if (body instanceof FormData) {
      options.body = body;                       // multipart (загрузка фото)
    } else if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }

    let response;
    try {
      response = await fetch(API_BASE + path + toQuery(params), options);
    } catch (e) {
      throw new ApiError(0, "Нет связи с сервером. Проверьте подключение.");
    }

    if (response.status === 401 && token) {
      App.auth.clear();
      App.goToLogin();
      throw new ApiError(401, "Сессия истекла. Войдите снова.");
    }
    if (!response.ok) {
      let message = "Ошибка сервера (" + response.status + ")";
      try {
        const data = await response.json();
        message = data.detail || data.message || message;
      } catch (e) { /* тело не JSON */ }
      throw new ApiError(response.status, message);
    }
    if (blob) return response.blob();
    if (response.status === 204) return null;
    return response.json();
  }

  App.api = {
    get: (path, params) => request("GET", path, { params }),
    post: (path, body) => request("POST", path, { body }),
    put: (path, body) => request("PUT", path, { body }),
    del: (path) => request("DELETE", path),
    download: (path, params) => request("GET", path, { params, blob: true }),
  };
})(window.App = window.App || {});