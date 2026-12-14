/* Accessibility: text size (A- A A+) and high contrast. Remembered in this browser. */
(function () {
  'use strict';
  var root = document.documentElement;
  var SIZES = { '-1': '87.5%', '0': '100%', '1': '112.5%', '2': '125%','3': '150%' };

  function read(key) { try { return window.localStorage.getItem(key); } catch (e) { return null; } }
  function write(key, value) { try { window.localStorage.setItem(key, value); } catch (e) { /* private mode */ } }

  function applySize(level) {
    root.style.fontSize = SIZES[level] || '100%';
    write('gp-size', level);
  }
  function applyContrast(on) {
    root.classList.toggle('hc', on);
    write('gp-contrast', on ? '1' : '0');
    var btn = document.getElementById('btn-contrast');
    if (btn) btn.setAttribute('aria-pressed', on ? 'true' : 'false');
  }

  var size = read('gp-size');
  if (size && SIZES[size]) root.style.fontSize = SIZES[size];
  if (read('gp-contrast') === '1') root.classList.add('hc');

  document.addEventListener('DOMContentLoaded', function () {
    var level = SIZES[read('gp-size')] ? parseInt(read('gp-size'), 10) : 0;
    document.querySelectorAll('[data-size]').forEach(function (b) {
      b.addEventListener('click', function () {
        var step = b.getAttribute('data-size');
        level = step === '0' ? 0 : Math.max(-1, Math.min(2, level + parseInt(step, 10)));
        applySize(String(level));
      });
    });
    var contrast = document.getElementById('btn-contrast');
    if (contrast) {
      contrast.setAttribute('aria-pressed', root.classList.contains('hc') ? 'true' : 'false');
      contrast.addEventListener('click', function () { applyContrast(!root.classList.contains('hc')); });
    }
    // close the account menu when clicking elsewhere
    document.addEventListener('click', function (e) {
      document.querySelectorAll('details.usermenu[open]').forEach(function (d) { if (!d.contains(e.target)) d.removeAttribute('open'); });
    });
  });
})();
