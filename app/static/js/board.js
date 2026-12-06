(function () {
  "use strict";

  var board = document.querySelector("[data-board]");
  if (!board) return;

  var dragged = null;
  var undoEl = null;
  var undoTimer = null;
  var statusLabels = { todo: "Надо", doing: "В работе", done: "Готово" };

  function dropzones() {
    return board.querySelectorAll("[data-dropzone]");
  }

  function columns() {
    return board.querySelectorAll(".board-column");
  }

  function zoneForColumn(column) {
    return column ? column.querySelector("[data-dropzone]") : null;
  }

  function statusColumn(status) {
    return board.querySelector('.board-column[data-status="' + status + '"]');
  }

  function refreshZone(zone) {
    var cards = zone.querySelectorAll(".task-card");
    zone.classList.toggle("is-empty", cards.length === 0);
    var column = zone.closest(".board-column");
    if (!column) return;
    var counter = column.querySelector("[data-count]");
    if (counter) counter.textContent = String(cards.length);
  }

  function setBusy(zone, busy) {
    zone.style.opacity = busy ? "0.6" : "";
    zone.style.pointerEvents = busy ? "none" : "";
  }

  function moveCard(card, zone) {
    var placeholder = zone.querySelector(".board-placeholder");
    if (placeholder) {
      zone.insertBefore(card, placeholder);
    } else {
      zone.appendChild(card);
    }
  }

  function setCardStatus(card, status) {
    card.setAttribute("data-status", status);
    card.setAttribute("draggable", "true");
    card.classList.toggle("is-done", status === "done");
  }

  function moveCardToStatus(card, status) {
    var column = statusColumn(status);
    var zone = zoneForColumn(column);
    if (!zone) return false;
    var previousZone = card.parentElement;
    moveCard(card, zone);
    setCardStatus(card, status);
    refreshZone(zone);
    if (previousZone && previousZone !== zone) refreshZone(previousZone);
    return true;
  }

  function updateCounts(counts) {
    if (!counts) return;
    Object.keys(counts).forEach(function (key) {
      var counter = board.querySelector('[data-count="' + key + '"]');
      if (counter) counter.textContent = String(counts[key]);
    });
  }

  function saveStatus(card, status) {
    var taskId = card.getAttribute("data-task-id");
    if (!taskId) return Promise.reject(new Error("Не удалось определить задачу."));
    return window
      .focusApi("/api/tasks/" + taskId + "/status", { status: status })
      .then(function (data) {
        if (!data || !data.ok) {
          throw new Error((data && data.error) || "Не удалось сохранить статус.");
        }
        updateCounts(data.counts);
        return data;
      });
  }

  function hideUndo() {
    if (undoTimer) {
      clearTimeout(undoTimer);
      undoTimer = null;
    }
    if (undoEl && undoEl.parentNode) {
      undoEl.parentNode.removeChild(undoEl);
    }
    undoEl = null;
  }

  function showUndo(card, previousStatus, nextStatus) {
    hideUndo();

    var el = document.createElement("div");
    el.className = "board-undo";
    el.setAttribute("role", "status");

    var text = document.createElement("span");
    text.textContent = "Задача перенесена в «" + statusLabels[nextStatus] + "»";

    var button = document.createElement("button");
    button.type = "button";
    button.textContent = "Отменить";

    el.appendChild(text);
    el.appendChild(button);
    document.body.appendChild(el);
    undoEl = el;

    button.addEventListener("click", function () {
      var currentStatus = card.getAttribute("data-status");
      if (currentStatus === previousStatus) {
        hideUndo();
        return;
      }
      button.disabled = true;
      if (!moveCardToStatus(card, previousStatus)) {
        button.disabled = false;
        return;
      }
      saveStatus(card, previousStatus)
        .then(function () {
          hideUndo();
        })
        .catch(function (error) {
          moveCardToStatus(card, currentStatus);
          button.disabled = false;
          window.alert(error.message || "Не удалось вернуть задачу. Проверьте соединение.");
        });
    });

    undoTimer = setTimeout(hideUndo, 9000);
  }

  board.querySelectorAll(".task-card").forEach(function (card) {
    card.addEventListener("dragstart", function (event) {
      dragged = card;
      hideUndo();
      card.classList.add("is-dragging");
      if (event.dataTransfer) {
        event.dataTransfer.effectAllowed = "move";
        try {
          event.dataTransfer.setData("text/plain", card.getAttribute("data-task-id"));
        } catch (error) {
          /* некоторые браузеры не дают записать данные */
        }
      }
    });

    card.addEventListener("dragend", function () {
      card.classList.remove("is-dragging");
      dragged = null;
      clearDragover();
    });
  });

  function clearDragover() {
    dropzones().forEach(function (zone) {
      zone.classList.remove("is-dragover");
    });
  }

  function handleDrop(column) {
    var zone = zoneForColumn(column);
    if (!zone || !dragged) return;

    clearDragover();
    var card = dragged;
    var previousStatus = card.getAttribute("data-status");
    var nextStatus = column ? column.getAttribute("data-status") : null;
    if (!nextStatus) return;
    if (nextStatus === previousStatus) return;

    if (!moveCardToStatus(card, nextStatus)) return;
    setBusy(zone, true);

    saveStatus(card, nextStatus)
      .then(function () {
        showUndo(card, previousStatus, nextStatus);
      })
      .catch(function (error) {
        // Откат: возвращаем карточку в исходную колонку.
        moveCardToStatus(card, previousStatus);
        window.alert(error.message || "Не удалось сохранить статус. Проверьте соединение.");
      })
      .finally(function () {
        setBusy(zone, false);
      });
  }

  dropzones().forEach(function (zone) {
    refreshZone(zone);
  });

  // Слушаем события на всей колонке и на внутренней зоне.
  // Так карточку можно бросить в любое место колонки, даже под последней карточкой.
  columns().forEach(function (column) {
    var zone = zoneForColumn(column);
    if (!zone) return;

    function onDragOver(event) {
      event.preventDefault();
      if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
      clearDragover();
      zone.classList.add("is-dragover");
    }

    function onDragLeave(event) {
      var target = event.currentTarget;
      if (!target.contains(event.relatedTarget)) {
        zone.classList.remove("is-dragover");
      }
    }

    function onDrop(event) {
      event.preventDefault();
      event.stopPropagation();
      handleDrop(column);
    }

    column.addEventListener("dragover", onDragOver);
    column.addEventListener("dragleave", onDragLeave);
    column.addEventListener("drop", onDrop);
    zone.addEventListener("dragover", onDragOver);
    zone.addEventListener("drop", onDrop);
  });
})();
