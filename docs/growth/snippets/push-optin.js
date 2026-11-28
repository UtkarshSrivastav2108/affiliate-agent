/* STAGED SNIPPET: soft opt-in for web push (OneSignal Web SDK v16). Not wired into the site yet.
 * - Never prompts on page load. A small "Get price-drop alerts" button appears only after engagement
 *   (2nd page view in this browser, or 30 s on the page), and never again once dismissed or subscribed.
 * - The OneSignal SDK loads only after the visitor clicks the button (no third-party script before consent).
 * - Topic choices become OneSignal tags used by scripts/push_notify.py: alerts_price_drops, cat_<slug>.
 * Requirements: ONESIGNAL_APP_ID below; deals-site/OneSignalSDKWorker.js at the site root (see snippet);
 * site served over HTTPS (Netlify is).
 */
(function () {
  var APP_ID = "ONESIGNAL_APP_ID";               // public app id (not the REST key)
  var KEY = "gsd_push_optin";                    // localStorage: dismissed | subscribed
  function get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  if (!("Notification" in window) || !("serviceWorker" in navigator)) return;
  if (get(KEY) || Notification.permission === "denied") return;

  var views = (parseInt(get("gsd_views") || "0", 10) || 0) + 1;
  set("gsd_views", String(views));

  function track(name, data) { try { window.gsTrack && window.gsTrack(name, data || {}); } catch (e) {} }

  function loadSdk(cb) {
    window.OneSignalDeferred = window.OneSignalDeferred || [];
    var s = document.createElement("script");
    s.src = "https://cdn.onesignal.com/sdks/web/v16/OneSignalSDK.page.js";
    s.defer = true;
    document.head.appendChild(s);
    window.OneSignalDeferred.push(function (OneSignal) {
      return OneSignal.init({ appId: APP_ID }).then(function () { cb(OneSignal); });
    });
  }

  function show() {
    if (document.getElementById("gsd-push")) return;
    var box = document.createElement("div");
    box.id = "gsd-push";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-label", "Price-drop alerts");
    box.innerHTML =
      '<p><strong>Get price-drop alerts?</strong> Only verified price drops and new picks, at most once a day.</p>' +
      '<label><input type="checkbox" value="alerts_price_drops" checked> Price drops</label> ' +
      '<label><input type="checkbox" value="cat_home_kitchen"> Home &amp; kitchen</label> ' +
      '<label><input type="checkbox" value="cat_home_decor"> Home decor</label> ' +
      '<label><input type="checkbox" value="cat_shiva_paintings"> Devotional</label> ' +
      '<label><input type="checkbox" value="cat_electronics"> Gadgets</label>' +
      '<div><button type="button" class="btn btn-primary" data-act="yes">Turn on alerts</button> ' +
      '<button type="button" class="btn" data-act="no">No thanks</button></div>';
    document.body.appendChild(box);
    track("push_optin_shown");
    box.addEventListener("click", function (ev) {
      var act = ev.target && ev.target.getAttribute("data-act");
      if (act === "no") { set(KEY, "dismissed"); box.remove(); track("push_optin_dismissed"); }
      if (act === "yes") {
        var tags = {};
        box.querySelectorAll("input:checked").forEach(function (i) { tags[i.value] = "1"; });
        loadSdk(function (OneSignal) {
          OneSignal.Notifications.requestPermission().then(function () {
            if (OneSignal.Notifications.permission) {
              OneSignal.User.addTags(tags);
              set(KEY, "subscribed");
              track("push_optin_subscribed", { topics: Object.keys(tags).length });
            }
            box.remove();
          });
        });
      }
    });
  }

  if (views >= 2) setTimeout(show, 4000); else setTimeout(show, 30000);
})();
