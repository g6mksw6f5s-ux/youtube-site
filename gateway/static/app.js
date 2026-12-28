(function () {
  function logoMarkup() {
    return '<span class="yt-logo"><span class="yt-logo-icon"></span><span class="yt-logo-text">YouTube</span></span>';
  }

  function currentPath() {
    return location.pathname + location.search;
  }

  function isActive(href) {
    if (href === "/feed/trending") {
      return location.pathname === "/" || location.pathname.indexOf("/feed/trending") === 0;
    }
    if (href === "/") return location.pathname === "/";
    return currentPath().indexOf(href) === 0;
  }

  function keepSpatialClass() {
    if (!document.body.classList.contains("yt-spatial")) {
      document.body.classList.add("yt-spatial");
    }
  }

  function sideItem(href, icon, label) {
    var a = document.createElement("a");
    a.href = href;
    a.className = "yt-side-item" + (isActive(href) ? " active" : "");
    a.innerHTML = '<span class="yt-side-icon">' + icon + "</span><span>" + label + "</span>";
    return a;
  }

  function buildSidebar() {
    if (document.querySelector(".yt-sidebar")) return;
    var side = document.createElement("aside");
    side.className = "yt-sidebar";
    [
      ["/feed/trending", "⌂", "Главная"],
      ["/feed/popular", "▶", "Shorts"],
      ["/feed/subscriptions", "▣", "Подписки"],
    ].forEach(function (item) { side.appendChild(sideItem(item[0], item[1], item[2])); });
    var sep = document.createElement("div");
    sep.className = "yt-side-sep";
    side.appendChild(sep);
    [
      ["/feed/playlists", "▤", "Библиотека"],
      ["/feed/history", "↺", "История"],
      ["/feed/playlists", "▷", "Ваши видео"],
      ["/feed/playlists", "◷", "Смотреть позже"],
      ["/feed/playlists", "✂", "Ваши клипы"],
    ].forEach(function (item) { side.appendChild(sideItem(item[0], item[1], item[2])); });
    var more = document.createElement("div");
    more.className = "yt-side-title";
    more.textContent = "Ещё";
    side.appendChild(more);
    side.appendChild(sideItem("/preferences", "⚙", "Настройки"));
    side.appendChild(sideItem("/vpn", "◉", "VPN"));
    document.body.appendChild(side);
  }

  function buildGuide(nav) {
    if (!nav || nav.querySelector(".yt-guide")) return;
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "yt-guide";
    btn.setAttribute("aria-label", "Меню");
    btn.innerHTML = "<span></span>";
    btn.addEventListener("click", function () {
      if (window.matchMedia("(max-width: 767px)").matches) {
        document.body.classList.toggle("yt-drawer");
      } else {
        document.body.classList.toggle("yt-mini");
      }
    });
    nav.insertBefore(btn, nav.firstChild);
  }

  function chipList() {
    return [
      ["Все", "/feed/trending"],
      ["Музыка", "/search?q=music"],
      ["Игры", "/feed/trending?type=Gaming"],
      ["Прямые эфиры", "/feed/trending?type=Livestreams"],
      ["Популярное", "/feed/popular"],
      ["Новости", "/search?q=news"],
      ["Миксы", "/search?q=mix"],
      ["Спорт", "/search?q=sports"],
    ];
  }

  function fillChips(menu) {
    menu.innerHTML = "";
    menu.classList.add("yt-chips", "yt-chips-ready");
    chipList().forEach(function (chip) {
      var a = document.createElement("a");
      a.href = chip[1];
      a.className = "yt-chip";
      a.textContent = chip[0];
      if (
        (chip[1] === "/feed/trending" && (location.pathname === "/feed/trending" || location.pathname === "/") && !location.search) ||
        currentPath() === chip[1]
      ) {
        a.classList.add("active");
      }
      menu.appendChild(a);
    });
  }

  function buildChips() {
    var menu = document.querySelector(".feed-menu");
    if (menu) {
      if (!menu.classList.contains("yt-chips-ready")) fillChips(menu);
      return;
    }
    if (document.querySelector(".yt-chips")) return;
    if (location.pathname.indexOf("/watch") === 0) return;
    var nav = document.querySelector(".navbar");
    if (!nav || !nav.parentNode) return;
    menu = document.createElement("div");
    menu.className = "feed-menu";
    fillChips(menu);
    nav.parentNode.insertBefore(menu, nav.nextSibling);
  }

  function hideTrendingTools() {
    Array.prototype.forEach.call(document.querySelectorAll(".pure-g.h-box"), function (row) {
      if (row.querySelector('a[href*="/feed/trending?type="]')) {
        row.classList.add("yt-hide-trending-tools");
      }
    });
  }

  function formatViews(count) {
    var n = Number(count) || 0;
    if (n >= 1000000) return (n / 1000000).toFixed(n >= 10000000 ? 0 : 1).replace(".0", "") + " млн просмотров";
    if (n >= 1000) return (n / 1000).toFixed(n >= 10000 ? 0 : 1).replace(".0", "") + " тыс. просмотров";
    return n + " просмотров";
  }

  function formatLength(seconds) {
    var s = Number(seconds) || 0;
    if (s <= 0) return "";
    var h = Math.floor(s / 3600);
    var m = Math.floor((s % 3600) / 60);
    var sec = s % 60;
    if (h) return h + ":" + String(m).padStart(2, "0") + ":" + String(sec).padStart(2, "0");
    return m + ":" + String(sec).padStart(2, "0");
  }

  function ggpht(url) {
    try {
      var parsed = new URL(url, location.origin);
      return "/ggpht" + parsed.pathname + parsed.search;
    } catch (e) {
      return "";
    }
  }

  function videoIdFrom(box) {
    var link = box.querySelector('a[href*="/watch?v="]');
    if (!link) return "";
    try {
      return new URL(link.getAttribute("href"), location.origin).searchParams.get("v") || "";
    } catch (e) {
      return "";
    }
  }

  function setBadge(box, text, live) {
    var overlay = box.querySelector(".bottom-right-overlay");
    if (!overlay || !text) return;
    var badge = overlay.querySelector(".length");
    if (!badge) {
      badge = document.createElement("p");
      badge.className = "length";
      overlay.appendChild(badge);
    }
    badge.textContent = text;
    badge.classList.toggle("yt-live", !!live);
  }

  function enhanceCards() {
    Array.prototype.forEach.call(document.querySelectorAll(".pure-u-md-1-4 > .h-box"), function (box) {
      if (box.querySelector(".yt-card-meta") || !box.querySelector(".thumbnail")) return;
      var titleLink = box.querySelector(".video-card-row a[href*='/watch'], .video-card-row a[href*='/playlist'], .video-card-row a[href*='/mix']");
      var titleText = titleLink ? titleLink.textContent.trim() : "";
      var channel = box.querySelector(".channel-name");
      var channelLink = channel && channel.closest("a");
      var channelName = channel ? channel.textContent.replace(/\s+/g, " ").trim() : "";
      var letter = (channelName || "?").charAt(0).toUpperCase() || "?";
      var stats = box.querySelector(".video-data");
      var meta = document.createElement("div");
      meta.className = "yt-card-meta";
      var avatar = document.createElement(channelLink ? "a" : "div");
      avatar.className = "yt-card-avatar";
      avatar.textContent = letter;
      if (channelLink) avatar.href = channelLink.getAttribute("href");
      var text = document.createElement("div");
      text.className = "yt-card-text";
      if (titleLink) {
        var title = document.createElement("a");
        title.className = "yt-card-title";
        title.href = titleLink.getAttribute("href");
        title.textContent = titleText;
        text.appendChild(title);
      }
      if (channelName) {
        var channelEl = document.createElement(channelLink ? "a" : "div");
        channelEl.className = "yt-card-channel";
        if (channelLink) channelEl.href = channelLink.getAttribute("href");
        channelEl.textContent = channelName;
        text.appendChild(channelEl);
      }
      var statsEl = document.createElement("div");
      statsEl.className = "yt-card-stats";
      statsEl.textContent = stats ? stats.textContent.trim() : "";
      text.appendChild(statsEl);
      meta.appendChild(avatar);
      meta.appendChild(text);
      Array.prototype.forEach.call(box.querySelectorAll(":scope > .video-card-row"), function (row) {
        row.style.display = "none";
      });
      box.appendChild(meta);
      box.dataset.videoId = videoIdFrom(box);
    });
  }

  function applyVideoDetails(box, data) {
    if (!data) return;
    var stats = box.querySelector(".yt-card-stats");
    var parts = [];
    if (data.liveNow) parts.push("В эфире");
    else if (data.viewCount) parts.push(formatViews(data.viewCount));
    if (data.publishedText && data.publishedText.indexOf("0 ") !== 0) parts.push(data.publishedText);
    if (stats && parts.length) stats.textContent = parts.join(" • ");
    if (data.liveNow) setBadge(box, "LIVE", true);
    else if (data.lengthSeconds) setBadge(box, formatLength(data.lengthSeconds), false);
    var avatar = box.querySelector(".yt-card-avatar");
    var thumb = data.authorThumbnails && data.authorThumbnails.length
      ? data.authorThumbnails[data.authorThumbnails.length - 1].url
      : "";
    var src = thumb ? ggpht(thumb) : "";
    if (avatar && src) {
      var img = document.createElement("img");
      img.alt = "";
      img.src = src;
      avatar.textContent = "";
      avatar.appendChild(img);
    }
    var channel = box.querySelector(".yt-card-channel");
    if (channel && data.author) channel.textContent = data.author;
  }

  function enrichCards() {
    var boxes = Array.prototype.slice.call(document.querySelectorAll(".pure-u-md-1-4 > .h-box[data-video-id]"));
    var queue = boxes.filter(function (box) { return box.dataset.videoId && !box.dataset.enriched; });
    var active = 0;

    function next() {
      if (!queue.length || active >= 4) return;
      var box = queue.shift();
      active += 1;
      box.dataset.enriched = "pending";
      fetch("/api/v1/videos/" + encodeURIComponent(box.dataset.videoId) + "?hl=ru")
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (data) {
          applyVideoDetails(box, data);
          box.dataset.enriched = "1";
        })
        .catch(function () { box.dataset.enriched = ""; })
        .then(function () {
          active -= 1;
          next();
        });
      next();
    }

    next();
  }

  function polishChrome() {
    document.title = document.title.replace(/Invidious/g, "YouTube");
    var search = document.querySelector("#searchbox");
    if (search) {
      search.placeholder = "Поиск";
      search.title = "Поиск";
    }
    var indexLink = document.querySelector(".index-link");
    if (indexLink && !indexLink.querySelector(".yt-logo")) {
      indexLink.innerHTML = logoMarkup();
      indexLink.setAttribute("title", "YouTube");
    }
    var login = document.querySelector('.user-field a[href^="/login"]');
    if (login && !login.classList.contains("yt-avatar-btn")) {
      login.classList.add("yt-avatar-btn");
      login.textContent = "A";
      login.setAttribute("title", "Войти");
    }
  }

  function addVpnButton(nav) {
    if (!nav || document.querySelector(".vpn-entry")) return;
    var btn = document.createElement("a");
    btn.href = "/vpn";
    btn.className = "vpn-entry";
    btn.innerHTML = '<span class="dot"></span><span>VPN</span>';
    var userField = nav.querySelector(".user-field");
    if (userField) userField.insertBefore(btn, userField.firstChild);
    else nav.appendChild(btn);
    fetch("/__vpn/status")
      .then(function (r) { return r.json(); })
      .then(function (data) {
        btn.classList.add(data.connected ? "on" : "off");
        btn.title = data.connected ? "VPN подключён" : "VPN отключён";
      })
      .catch(function () {});
  }

  function boot() {
    keepSpatialClass();
    polishChrome();
    var nav = document.querySelector(".navbar");
    buildGuide(nav);
    buildSidebar();
    buildChips();
    hideTrendingTools();
    enhanceCards();
    enrichCards();
    addVpnButton(nav);
  }

  boot();
  document.addEventListener("DOMContentLoaded", boot);
  window.addEventListener("load", keepSpatialClass);

  var observer = new MutationObserver(keepSpatialClass);
  observer.observe(document.body, { attributes: true, attributeFilter: ["class"] });
})();
