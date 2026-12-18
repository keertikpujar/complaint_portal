/* Language helper for the other scripts: GPT('English text', {name: value}) gives the text in the page language.
   The texts come from the server (window.GP_I18N, see i18n.py); an unknown text is shown in English. */
window.GPT = function (text, values) {
  var table = window.GP_I18N || {};
  var out = Object.prototype.hasOwnProperty.call(table, text) ? table[text] : text;
  if (values) out = out.replace(/\{(\w+)\}/g, function (m, k) { return values[k] !== undefined ? values[k] : m; });
  return out;
};

/* Accessibility: text size (A- A A+) and high contrast. Remembered in this browser. */
(function () {
  'use strict';
  var root = document.documentElement;
  var SIZES = { '-1': '87.5%', '0': '100%', '1': '112.5%', '2': '125%' };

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

/* Mobile number fields: allow digits only (no letters, spaces, symbols).
   Works for typing, paste and autofill. A pasted "+91 98765 43210" or "098765 43210" becomes 9876543210. */
(function () {
  'use strict';

  function clean(raw) {
    var digits = String(raw || '').replace(/\D/g, '');
    if (digits.length > 10 && digits.indexOf('91') === 0) digits = digits.slice(2);   // +91 prefix
    if (digits.length > 10 && digits.charAt(0) === '0') digits = digits.slice(1);     // leading 0
    return digits.slice(0, 10);
  }

  function setup(input) {
    input.setAttribute('inputmode', 'numeric');
    input.setAttribute('pattern', '[0-9]{10}');
    input.setAttribute('autocomplete', input.getAttribute('autocomplete') || 'tel-national');

    // block non-digit keys before they appear (keeps Backspace, arrows, Ctrl+V, etc.)
    input.addEventListener('keypress', function (e) {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.key && e.key.length === 1 && !/[0-9]/.test(e.key)) e.preventDefault();
    });

    // paste: clean the text ourselves, because maxlength would cut it before we could
    input.addEventListener('paste', function (e) {
      var text = (e.clipboardData || window.clipboardData).getData('text');
      e.preventDefault();
      var start = input.selectionStart, end = input.selectionEnd;
      var merged = clean(input.value.slice(0, start) + text + input.value.slice(end));
      input.value = merged;
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });

    // mobile keyboards, autofill, drag-and-drop: strip whatever got through
    input.addEventListener('input', function () {
      var cleaned = input.value.replace(/\D/g, '');
      if (cleaned !== input.value) input.value = cleaned.slice(0, 10);
    });

    input.value = clean(input.value);
  }

  document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('input[name="phone"]').forEach(setup);
  });
})();
