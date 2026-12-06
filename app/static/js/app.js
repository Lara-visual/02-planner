(function () {
  "use strict";

  var csrfMeta = document.querySelector('meta[name="csrf-token"]');
  var csrfToken = csrfMeta ? csrfMeta.getAttribute("content") : "";

  window.focusCsrf = function () {
    return csrfToken;
  };

  function apiPost(url, payload) {
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrfToken,
      },
      body: JSON.stringify(payload || {}),
    }).then(function (response) {
      return response.json().catch(function () {
        return { ok: false, error: "Сервер вернул некорректный ответ." };
      });
    });
  }

  window.focusApi = apiPost;

  // ---------- mobile sidebar ----------
  var sidebar = document.querySelector("[data-sidebar]");
  var overlay = document.querySelector("[data-overlay]");
  var menuToggle = document.querySelector("[data-menu-toggle]");

  function closeMenu() {
    if (sidebar) sidebar.classList.remove("is-open");
    if (overlay) overlay.classList.remove("is-open");
  }

  if (menuToggle && sidebar) {
    menuToggle.addEventListener("click", function () {
      sidebar.classList.toggle("is-open");
      if (overlay) overlay.classList.toggle("is-open");
    });
  }

  if (overlay) overlay.addEventListener("click", closeMenu);
  if (sidebar) {
    sidebar.querySelectorAll("a").forEach(function (link) {
      link.addEventListener("click", closeMenu);
    });
  }

  // ---------- flash messages ----------
  document.querySelectorAll("[data-flash-close]").forEach(function (button) {
    button.addEventListener("click", function () {
      var flash = button.closest(".flash");
      if (flash) flash.remove();
    });
  });

  document.querySelectorAll(".flash").forEach(function (flash) {
    window.setTimeout(function () {
      flash.style.transition = "opacity 0.3s ease";
      flash.style.opacity = "0";
      window.setTimeout(function () {
        flash.remove();
      }, 320);
    }, 6000);
  });

  // ---------- destructive actions ----------
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm(form.getAttribute("data-confirm"))) {
        event.preventDefault();
      }
    });
  });

  // ---------- theme ----------
  var root = document.documentElement;

  function applyTheme(theme) {
    root.setAttribute("data-theme", theme);
    try {
      localStorage.setItem("focus-theme", theme);
    } catch (error) {
      /* приватный режим */
    }
  }

  try {
    var stored = localStorage.getItem("focus-theme");
    if (stored === "light" || stored === "dark") {
      root.setAttribute("data-theme", stored);
    }
  } catch (error) {
    /* приватный режим */
  }

  document.querySelectorAll("[data-theme-toggle]").forEach(function (button) {
    button.addEventListener("click", function () {
      var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      applyTheme(next);
      apiPost("/api/theme", { theme: next }).catch(function () {
        /* тема уже применена локально */
      });
    });
  });

  // ---------- quick due date chips ----------
  document.querySelectorAll("[data-set-due]").forEach(function (button) {
    button.addEventListener("click", function () {
      var input = document.getElementById("due_date");
      if (!input) return;
      input.value = button.getAttribute("data-set-due");
      input.dispatchEvent(new Event("change", { bubbles: true }));
    });
  });

  // ---------- speech synthesis ----------
  var speechAvailable = "speechSynthesis" in window;

  function speak(text) {
    if (!speechAvailable || !text) return;
    window.speechSynthesis.cancel();
    var utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "ru-RU";
    utterance.rate = 0.95;
    window.speechSynthesis.speak(utterance);
  }

  window.focusSpeak = speak;

  document.querySelectorAll("[data-speak-text]").forEach(function (button) {
    if (!speechAvailable) {
      button.hidden = true;
      return;
    }
    button.addEventListener("click", function () {
      speak(button.getAttribute("data-speak-text"));
    });
  });

  document.querySelectorAll("[data-speak-list]").forEach(function (button) {
    if (!speechAvailable) {
      button.hidden = true;
      return;
    }
    button.addEventListener("click", function () {
      var nodes = document.querySelectorAll(button.getAttribute("data-speak-list"));
      var titles = Array.prototype.map.call(nodes, function (node) {
        return node.textContent.trim();
      }).filter(Boolean);
      if (!titles.length) {
        speak("На сегодня задач нет.");
        return;
      }
      speak("План на сегодня. " + titles.join(". "));
    });
  });

  // ---------- PWA ----------
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js").catch(function () {
        /* без service worker приложение всё равно работает */
      });
    });
  }

  var deferredPrompt = null;
  var installButtons = document.querySelectorAll("[data-install-pwa]");

  window.addEventListener("beforeinstallprompt", function (event) {
    event.preventDefault();
    deferredPrompt = event;
    installButtons.forEach(function (button) {
      button.hidden = false;
    });
  });

  installButtons.forEach(function (button) {
    button.addEventListener("click", function () {
      if (!deferredPrompt) {
        window.alert(
          "Установка недоступна в этом браузере. Откройте меню браузера и выберите «Установить приложение»."
        );
        return;
      }
      deferredPrompt.prompt();
      deferredPrompt.userChoice.finally(function () {
        deferredPrompt = null;
      });
    });
  });
})();
