/* ==========================================================================
   PC-HOT 2.0 — Shell interactions
   Scope: mobile navigation toggle + active navigation state only.
   No search, filtering, data loading, theme or language logic.
   ========================================================================== */

(function () {
  'use strict';

  var nav = document.querySelector('[data-mainnav]');
  if (!nav) {
    return;
  }

  var toggle = nav.querySelector('.mainnav__toggle');
  var links = Array.prototype.slice.call(nav.querySelectorAll('.mainnav__link'));
  var mobileQuery = window.matchMedia('(max-width: 767px)');

  function setOpen(open) {
    if (!toggle) {
      return;
    }
    nav.classList.toggle('is-open', open);
    toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
  }

  function syncCollapsible() {
    if (!toggle) {
      return;
    }
    if (mobileQuery.matches) {
      nav.setAttribute('data-collapsible', 'true');
    } else {
      nav.removeAttribute('data-collapsible');
      setOpen(false);
    }
  }

  function setActive(navId) {
    links.forEach(function (link) {
      var isActive = Boolean(navId) && link.getAttribute('data-nav') === navId;
      link.classList.toggle('is-active', isActive);
      if (isActive) {
        link.setAttribute('aria-current', 'location');
      } else {
        link.removeAttribute('aria-current');
      }
    });
  }

  function syncActiveFromHash() {
    var hash = window.location.hash.replace(/^#/, '');
    if (!hash) {
      setActive(null);
      return;
    }
    var matched = links.filter(function (link) {
      return link.getAttribute('href') === '#' + hash;
    });
    setActive(matched.length ? matched[0].getAttribute('data-nav') : null);
  }

  if (toggle) {
    toggle.addEventListener('click', function () {
      setOpen(!nav.classList.contains('is-open'));
    });

    nav.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && nav.classList.contains('is-open')) {
        setOpen(false);
        toggle.focus();
      }
    });

    document.addEventListener('click', function (event) {
      if (nav.classList.contains('is-open') && !nav.contains(event.target)) {
        setOpen(false);
      }
    });
  }

  links.forEach(function (link) {
    link.addEventListener('click', function () {
      setActive(link.getAttribute('data-nav'));
      setOpen(false);
    });
  });

  window.addEventListener('hashchange', syncActiveFromHash);

  if (typeof mobileQuery.addEventListener === 'function') {
    mobileQuery.addEventListener('change', syncCollapsible);
  } else if (typeof mobileQuery.addListener === 'function') {
    mobileQuery.addListener(syncCollapsible);
  }

  syncCollapsible();
  syncActiveFromHash();
})();
