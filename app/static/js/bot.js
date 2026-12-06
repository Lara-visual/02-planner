(function () {
  "use strict";

  var form = document.querySelector("[data-chat-form]");
  var log = document.querySelector("[data-chat-log]");
  var input = document.getElementById("command");
  if (!form || !log || !input) return;

  function scrollToEnd() {
    log.scrollTop = log.scrollHeight;
  }

  function addMessage(role, text) {
    var wrap = document.createElement("div");
    wrap.className = "chat-message " + role;
    var bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.textContent = text;
    wrap.appendChild(bubble);
    log.appendChild(wrap);
    scrollToEnd();
    return wrap;
  }

  function addTyping() {
    var wrap = addMessage("bot", "печатаю…");
    wrap.querySelector(".bubble").classList.add("typing");
    return wrap;
  }

  function updateOpenBadge(count) {
    if (typeof count !== "number") return;
    var badges = document.querySelectorAll(".nav-badge");
    badges.forEach(function (badge) {
      badge.textContent = String(count);
    });
  }

  function send(text) {
    var command = (text || input.value || "").trim();
    if (!command) return;

    addMessage("user", command);
    input.value = "";
    var typing = addTyping();

    window
      .focusApi("/api/bot", { text: command })
      .then(function (data) {
        typing.remove();
        if (!data || !data.ok) {
          addMessage("bot", (data && data.error) || "Не получилось выполнить команду.");
          return;
        }
        addMessage("bot", data.reply);
        if (data.counts) {
          updateOpenBadge((data.counts.todo || 0) + (data.counts.doing || 0));
        }
        if (data.refresh) {
          var note = document.createElement("button");
          note.type = "button";
          note.className = "chip chat-refresh";
          note.textContent = "Данные изменились — обновить страницу";
          note.addEventListener("click", function () {
            window.location.reload();
          });
          log.appendChild(note);
          scrollToEnd();
        }
      })
      .catch(function () {
        typing.remove();
        addMessage("bot", "Сервер недоступен. Проверьте соединение и попробуйте снова.");
      });
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    send();
  });

  document.querySelectorAll("[data-command]").forEach(function (button) {
    button.addEventListener("click", function () {
      var command = button.getAttribute("data-command");
      input.value = command;
      send(command);
    });
  });

  scrollToEnd();
})();
