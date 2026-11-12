/* 个人专业展示页 · 渐进增强脚本
 * 原则：
 *   1. 所有请求都以 document.baseURI 为基准解析（相对路径），
 *      部署在反向代理子路径（如 /site/）下同样可达，不写死任何根路径。
 *   2. 脚本失败不影响阅读：四段正文全部是服务端直出的静态 HTML。
 */
(function () {
  "use strict";

  /* ---------- 1. 页脚时间戳：同源相对路径调用后端接口 ---------- */
  function renderStamp() {
    var stamp = document.querySelector('[data-live="stamp"]');
    if (!stamp || typeof fetch !== "function") return;

    // 相对 baseURI 解析：/ -> /api/profile；/site/ -> /site/api/profile
    var endpoint;
    try {
      endpoint = new URL("api/profile", document.baseURI).toString();
    } catch (err) {
      return;
    }

    fetch(endpoint, { headers: { Accept: "application/json" } })
      .then(function (res) {
        if (!res.ok) throw new Error("HTTP " + res.status);
        return res.json();
      })
      .then(function (data) {
        if (!data || !data.updated) return;
        stamp.textContent = "内容更新于 " + data.updated + " · 数据接口 " + data.endpoint;
        stamp.hidden = false;
      })
      .catch(function () {
        /* 接口不可用时静默降级，页脚不显示时间戳即可 */
        stamp.hidden = true;
      });
  }

  /* ---------- 2. 复制邮箱 ---------- */
  function legacyCopy(text) {
    var area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.top = "-1000px";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    var ok = false;
    try {
      ok = document.execCommand("copy");
    } catch (err) {
      ok = false;
    }
    document.body.removeChild(area);
    return ok;
  }

  function bindCopyButtons() {
    var buttons = document.querySelectorAll("[data-copy-button]");
    Array.prototype.forEach.call(buttons, function (button) {
      var feedback = button.parentElement.querySelector("[data-copy-feedback]");
      if (feedback && !feedback.id) feedback.id = "copy-feedback";

      button.addEventListener("click", function () {
        var text = button.getAttribute("data-copy-button") || "";
        if (!text) return;

        function done(ok) {
          if (!feedback) return;
          feedback.textContent = ok ? "邮箱已复制" : "复制失败，请手动选择邮箱地址";
          window.clearTimeout(button.__copyTimer);
          button.__copyTimer = window.setTimeout(function () {
            feedback.textContent = "";
          }, 2600);
        }

        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(text).then(
            function () {
              done(true);
            },
            function () {
              done(legacyCopy(text));
            }
          );
        } else {
          done(legacyCopy(text));
        }
      });
    });
  }

  function init() {
    renderStamp();
    bindCopyButtons();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
