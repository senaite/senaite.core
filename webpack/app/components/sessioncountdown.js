/* Countdown of the automatic log-off
 *
 * `plone.session` validates the session cookie on every request, but never
 * renews it on its own: the "Automatic log-off" would be a lifetime counted
 * from login, and log off users while they are working. The plugin renews
 * the cookie when its `refresh` URL is called, and this is where it is
 * called from.
 *
 * - User input (a click or a key) renews the session, at most once a minute
 *   (or a quarter of the timeout, if shorter).
 *   Loading a page counts as input as well.
 * - A dialog with a "Stay logged in" button takes over the screen a few
 *   minutes before the session expires.
 * - When the time is up, the user is sent to the login page, so that nothing
 *   of the page stays on the screen, and back to the page once signed in.
 *
 * The cookie is shared by all tabs, and so is the time of the last renewal:
 * it is kept in the `localStorage`, so a tab left open does not warn nor log
 * off while the user works in another one.
 *
 * The toolbar renders the element with the settings only for users signed in
 * with the session cookie of the site, see `get_session_timeout`.
 */

import {_t} from "../i18n-wrapper.js";

// Renew the session at most once in this interval (milliseconds), and at
// least four times within the timeout, or short timeouts would expire
// between two renewals
const RENEW_INTERVAL = 60 * 1000;

// Show the dialog this long before the session expires at most
// (milliseconds), and never earlier than a third of the timeout
const MAX_WARNING = 5 * 60 * 1000;

// User input that keeps the session alive
const ACTIVITY_EVENTS = ["click", "keydown"];


class SessionCountdown {

  constructor(el) {
    this.el = el;
    this.timeout = parseInt(el.dataset.timeout, 10) * 1000;
    this.refresh_url = el.dataset.refreshUrl;
    this.login_url = el.dataset.loginUrl;
    this.dialog = document.getElementById("senaite-session-warning");
    this.shown = false;
    this.warn_before = Math.min(MAX_WARNING, this.timeout / 3);
    this.renew_interval = Math.min(RENEW_INTERVAL, this.timeout / 4);
    // one key per site, several sites can share the origin
    this.storage_key = `senaite.session.renewed:${this.refresh_url}`;
    // fallback when the localStorage is not available
    this.renewed = 0;
    this.renewing = false;
    this.logged_off = false;

    this.on_activity = this.on_activity.bind(this);
    this.on_storage = this.on_storage.bind(this);
    this.tick = this.tick.bind(this);
  }

  init() {
    ACTIVITY_EVENTS.forEach((name) => {
      document.addEventListener(name, this.on_activity, true);
    });
    // another tab renewed the session
    window.addEventListener("storage", this.on_storage);

    this.init_toggle();
    if (this.dialog) {
      this.init_dialog();
    }

    // loading the page is user input
    this.on_activity();
    this.tick();
    this.timer = window.setInterval(this.tick, 1000);
  }

  /**
   * Sets up the ring in the toolbar, with the minutes left in its tooltip
   */
  init_toggle() {
    this.toggle = this.el.querySelector(".session-countdown-toggle");
    this.nav_ring = this.el.querySelector(".session-ring-progress");
    if (this.nav_ring) {
      this.nav_ring_length = 2 * Math.PI * this.nav_ring.r.baseVal.value;
      this.nav_ring.style.strokeDasharray = this.nav_ring_length;
    }
    if (this.toggle) {
      // the text is computed each time the tooltip is shown
      window.jQuery(this.toggle).tooltip({
        title: () => this.get_minutes_left_text(),
      });
    }
  }

  /**
   * Updates the text of the tooltip while it is open
   */
  update_tooltip(text) {
    let tooltip = window.jQuery(this.toggle).data("bs.tooltip");
    let tip = tooltip && tooltip.tip;
    if (!tip) {
      return;
    }
    let inner = tip.querySelector(".tooltip-inner");
    if (inner) {
      inner.textContent = text;
    }
  }

  /**
   * Returns the text with the minutes left, rounded up
   */
  get_minutes_left_text() {
    let minutes = Math.max(1, Math.ceil(this.get_time_left() / 60000));
    if (minutes === 1) {
      return _t("Your session expires in 1 minute if you stay inactive");
    }
    return _t("Your session expires in ${minutes} minutes if you stay inactive",
              {minutes: minutes});
  }

  /**
   * Sets up the Bootstrap modal of the dialog
   *
   * The dialog is moved to the body, out of the stacking context of the
   * toolbar, and can only be closed by renewing the session.
   */
  init_dialog() {
    document.body.appendChild(this.dialog);
    this.ring = this.dialog.querySelector(".session-ring-progress");
    if (this.ring) {
      this.ring_length = 2 * Math.PI * this.ring.r.baseVal.value;
      this.ring.style.strokeDasharray = this.ring_length;
    }
    this.dialog.querySelectorAll(".session-countdown-stay").forEach((el) => {
      el.addEventListener("click", (event) => {
        event.preventDefault();
        this.renew();
      });
    });
    let $dialog = window.jQuery(this.dialog);
    $dialog.modal({backdrop: "static", keyboard: false, show: false});
    // Bootstrap ignores a show or a hide while the dialog fades in or out:
    // once the fade is over, catch up with what the countdown wants
    $dialog.on("shown.bs.modal", () => {
      if (!this.shown) {
        $dialog.modal("hide");
        return;
      }
      let button = this.dialog.querySelector(".btn.session-countdown-stay");
      if (button) {
        button.focus();
      }
    });
    $dialog.on("hidden.bs.modal", () => {
      if (this.shown) {
        $dialog.modal("show");
      }
    });
  }

  /**
   * Returns the time of the last renewal of the session, in any tab
   */
  get_renewed() {
    try {
      let value = parseInt(window.localStorage.getItem(this.storage_key), 10);
      if (!isNaN(value)) {
        return Math.max(value, this.renewed);
      }
    } catch (error) {
      // localStorage is not available
    }
    return this.renewed;
  }

  set_renewed(time) {
    this.renewed = time;
    try {
      window.localStorage.setItem(this.storage_key, String(time));
    } catch (error) {
      // localStorage is not available, this tab counts on its own
    }
  }

  get_time_left() {
    return this.get_renewed() + this.timeout - Date.now();
  }

  on_activity() {
    if (Date.now() - this.get_renewed() < this.renew_interval) {
      return;
    }
    this.renew();
  }

  on_storage(event) {
    if (event.key === this.storage_key) {
      this.tick();
    }
  }

  /**
   * Renews the session cookie
   *
   * The answer of `refresh` is cached by the browser for `refresh_interval`
   * when it renewed the cookie, so a cached answer would renew nothing: the
   * request is never served from the cache. `plone.session` answers with a
   * private cache when it renewed the cookie, and with a public one when the
   * cookie was not valid any more, which means the session is gone.
   */
  renew() {
    if (this.renewing || this.logged_off) {
      return;
    }
    this.renewing = true;
    let url = `${this.refresh_url}?type=js&_=${Date.now()}`;
    return fetch(url, {cache: "no-store", credentials: "same-origin"})
      .then((response) => {
        let cache_control = response.headers.get("Cache-Control") || "";
        if (response.ok && cache_control.indexOf("private") > -1) {
          this.set_renewed(Date.now());
        } else if (response.ok) {
          // the session expired already
          this.log_off();
        }
      })
      .catch((error) => {
        // a network error says nothing about the session, try again later
        console.warn("SessionCountdown: the session was not renewed", error);
      })
      .finally(() => {
        this.renewing = false;
        this.tick();
      });
  }

  tick() {
    if (this.logged_off) {
      return;
    }
    let left = this.get_time_left();
    if (left <= 0) {
      // the renewal on load may still be on its way
      if (this.renewing) {
        return;
      }
      this.log_off();
      return;
    }
    this.render(left);
  }

  render(left) {
    let text = this.format(left);
    let elements = document.querySelectorAll(".session-countdown-time");
    elements.forEach((el) => {
      el.textContent = text;
    });
    if (this.nav_ring) {
      // the ring in the toolbar empties over the whole timeout
      let ratio = Math.max(0, Math.min(1, left / this.timeout));
      this.nav_ring.style.strokeDashoffset = this.nav_ring_length * (1 - ratio);
      this.el.classList.toggle("session-ending", left <= this.warn_before);
    }
    if (this.toggle) {
      let text = this.get_minutes_left_text();
      if (this.toggle.getAttribute("aria-label") !== text) {
        this.toggle.setAttribute("aria-label", text);
        this.update_tooltip(text);
      }
    }
    if (this.ring) {
      // the ring empties while the dialog is shown
      let ratio = Math.max(0, Math.min(1, left / this.warn_before));
      this.ring.style.strokeDashoffset = this.ring_length * (1 - ratio);
    }
    this.show_dialog(left <= this.warn_before);
  }

  /**
   * Shows or hides the dialog
   */
  show_dialog(show) {
    if (show === this.shown || !this.dialog) {
      return;
    }
    this.shown = show;
    window.jQuery(this.dialog).modal(show ? "show" : "hide");
  }

  format(milliseconds) {
    let seconds = Math.ceil(milliseconds / 1000);
    let hours = Math.floor(seconds / 3600);
    let minutes = Math.floor((seconds % 3600) / 60);
    let rest = String(seconds % 60).padStart(2, "0");
    if (hours > 0) {
      return `${hours}:${String(minutes).padStart(2, "0")}:${rest}`;
    }
    return `${minutes}:${rest}`;
  }

  /**
   * Sends the user to the login page, back to this page once signed in
   *
   * Nothing of the page may stay on the screen once the session is gone.
   */
  log_off() {
    if (this.logged_off) {
      return;
    }
    this.logged_off = true;
    window.clearInterval(this.timer);
    let came_from = encodeURIComponent(window.location.href);
    window.location.href = `${this.login_url}?came_from=${came_from}`;
  }
}


/**
 * Starts the countdown when the toolbar renders it
 */
export function initSessionCountdown() {
  let el = document.getElementById("senaite-session-countdown");
  if (!el) {
    return null;
  }
  let countdown = new SessionCountdown(el);
  countdown.init();
  return countdown;
}

export default SessionCountdown;
