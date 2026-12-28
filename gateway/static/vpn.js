(function () {
  var statusText = document.getElementById("statusText");
  var meta = document.getElementById("meta");
  var toggleBtn = document.getElementById("toggleBtn");
  var refreshBtn = document.getElementById("refreshBtn");
  var serverList = document.getElementById("serverList");
  var serversHint = document.getElementById("serversHint");
  var subForm = document.getElementById("subForm");
  var subUrl = document.getElementById("subUrl");
  var subBtn = document.getElementById("subBtn");
  var subBadge = document.getElementById("subBadge");
  var subMeta = document.getElementById("subMeta");
  var selected = "";
  var subscribed = false;

  function setBusy(busy) {
    toggleBtn.disabled = busy || !subscribed;
    refreshBtn.disabled = busy || !subscribed;
    subBtn.disabled = busy;
    subUrl.disabled = busy;
    Array.prototype.forEach.call(serverList.querySelectorAll("button"), function (btn) {
      btn.disabled = busy || !subscribed;
    });
  }

  function delayText(server) {
    if (typeof server.delay === "number" && server.delay > 0) return server.delay + " мс";
    return "Нет ответа";
  }

  function delayClass(server) {
    if (typeof server.delay !== "number" || server.delay <= 0) return "bad";
    if (server.delay < 400) return "good";
    if (server.delay < 900) return "mid";
    return "bad";
  }

  function renderSubscription(data) {
    subscribed = !!data.subscribed;
    subBadge.textContent = subscribed ? "Подписка подтверждена" : "Не подключена";
    subBadge.className = "badge " + (subscribed ? "on" : "off");
    var bits = [];
    if (data.host) bits.push("Провайдер: " + data.host);
    if (subscribed && data.server_count) bits.push("Серверов: " + data.server_count);
    if (subscribed && data.reachable_count) bits.push("Ответили: " + data.reachable_count);
    if (!subscribed && data.subscription_error) bits.push(data.subscription_error);
    subMeta.textContent = bits.join(" · ");
    serversHint.textContent = subscribed
      ? "Задержка измеряется запросом через каждый сервер. Выберите сервер и нажмите «Подключить»."
      : "Сначала сайт должен получить ответ от подписки.";
    if (!subscribed) {
      serverList.innerHTML = "";
      statusText.textContent = "Недоступно";
      statusText.className = "status off";
      toggleBtn.textContent = "Подключить";
      meta.textContent = "Подключение к серверам доступно после ответа подписки";
    }
    setBusy(false);
  }

  function renderStatus(data) {
    renderSubscription(data);
    if (!data.subscribed) return;
    var on = !!data.connected;
    statusText.textContent = on ? "Подключено" : "Отключено";
    statusText.className = "status " + (on ? "on" : "off");
    toggleBtn.textContent = on ? "Отключить" : "Подключить";
    var bits = [];
    if (data.current) bits.push("Сервер: " + data.current);
    if (data.ip) bits.push("IP: " + data.ip);
    meta.textContent = bits.join(" · ");
    selected = data.current || selected;
  }

  function renderServers(data) {
    serverList.innerHTML = "";
    if (!subscribed && !(data.servers || []).length) return;
    var servers = data.servers || [];
    var current = data.current || selected;
    var currentServer = servers.filter(function (server) { return server.name === current; })[0];
    if (!currentServer || typeof currentServer.delay !== "number" || currentServer.delay <= 0) {
      var reachable = servers.filter(function (server) {
        return typeof server.delay === "number" && server.delay > 0;
      })[0];
      if (reachable) current = reachable.name;
    }
    selected = current || selected;
    servers.forEach(function (server) {
      var row = document.createElement("div");
      row.className = "server" + (server.name === current ? " active" : "");
      row.innerHTML = '<div><div class="name"></div><div class="sub"></div></div>';
      row.querySelector(".name").textContent = server.name;
      var sub = row.querySelector(".sub");
      sub.textContent = delayText(server);
      sub.className = "sub " + delayClass(server);
      var btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = server.name === current ? "Выбран" : "Выбрать";
      btn.addEventListener("click", function () {
        selected = server.name;
        connect(server.name);
      });
      row.appendChild(btn);
      serverList.appendChild(row);
    });
  }

  function loadStatus() {
    return fetch("/__vpn/status").then(function (r) { return r.json(); }).then(renderStatus);
  }

  function loadServers() {
    serversHint.textContent = "Измеряем задержку серверов…";
    return fetch("/__vpn/servers").then(function (r) { return r.json(); }).then(function (data) {
      renderServers(data);
      if (subscribed) {
        serversHint.textContent = "Задержка измеряется запросом через каждый сервер. Выберите сервер и нажмите «Подключить».";
      }
    });
  }

  function verifySubscription() {
    setBusy(true);
    subBadge.textContent = "Ждём ответ подписки…";
    serversHint.textContent = "Запрашиваем подписку и проверяем, что она ответила.";
    return fetch("/__vpn/verify", { method: "POST" })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (data.error) throw new Error(data.error);
        renderStatus(data);
        return loadServers();
      });
  }

  function connect(name) {
    if (!subscribed) {
      alert("Сначала дождитесь ответа от подписки");
      return Promise.resolve();
    }
    setBusy(true);
    return fetch("/__vpn/connect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: name || selected || "" })
    })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (data.error) throw new Error(data.error);
        renderStatus(data);
        return loadServers();
      })
      .catch(function (err) {
        alert(err.message || "Не удалось подключить VPN");
      })
      .finally(function () { setBusy(false); });
  }

  function disconnect() {
    setBusy(true);
    return fetch("/__vpn/disconnect", { method: "POST" })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (data.error) throw new Error(data.error);
        renderStatus(data);
      })
      .catch(function (err) {
        alert(err.message || "Не удалось отключить VPN");
      })
      .finally(function () { setBusy(false); });
  }

  function subscribe(url) {
    setBusy(true);
    subBadge.textContent = "Ждём ответ подписки…";
    return fetch("/__vpn/subscribe", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: url })
    })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (data.error) throw new Error(data.error);
        subUrl.value = "";
        renderStatus(data);
        return loadServers();
      })
      .catch(function (err) {
        alert(err.message || "Не удалось добавить подписку");
        return loadStatus();
      })
      .finally(function () { setBusy(false); });
  }

  toggleBtn.addEventListener("click", function () {
    if (toggleBtn.textContent === "Отключить") disconnect();
    else connect(selected);
  });
  refreshBtn.addEventListener("click", function () {
    setBusy(true);
    loadStatus().then(loadServers).finally(function () { setBusy(false); });
  });
  subForm.addEventListener("submit", function (event) {
    event.preventDefault();
    var url = subUrl.value.trim();
    if (!url) {
      alert("Вставьте ссылку подписки");
      return;
    }
    subscribe(url);
  });

  verifySubscription()
    .catch(function (err) {
      statusText.textContent = "Подписка не подтверждена";
      subBadge.textContent = "Нет ответа";
      subBadge.className = "badge off";
      serversHint.textContent = err.message || "Подписка не ответила";
    })
    .finally(function () { setBusy(false); });
})();
