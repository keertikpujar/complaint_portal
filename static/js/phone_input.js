/* Mobile number fields accept only the digits 0-9 (at most 10).
   Letters and symbols are blocked while typing and removed when text is pasted. */
(function () {
  'use strict';
  document.querySelectorAll('input[name=phone]').forEach(function (input) {
    input.setAttribute('maxlength', '10');
    input.setAttribute('inputmode', 'numeric');
    if (!input.getAttribute('autocomplete')) input.setAttribute('autocomplete', 'tel-national');

    const hint = document.createElement('small');
    hint.className = 'phone-hint';
    hint.hidden = true;
    hint.textContent = 'Only the digits 0 to 9 are allowed in a mobile number.';
    input.insertAdjacentElement('afterend', hint);
    let timer = null;
    function warn() {
      hint.hidden = false;
      clearTimeout(timer);
      timer = setTimeout(function () { hint.hidden = true; }, 2500);
    }

    input.addEventListener('beforeinput', function (e) {      // typing one letter or symbol is stopped
      if (e.inputType === 'insertText' && e.data && /\D/.test(e.data)) { e.preventDefault(); warn(); }
    });
    input.addEventListener('paste', function (e) {            // keep the digits of a pasted number
      const text = (e.clipboardData || window.clipboardData).getData('text') || '';
      e.preventDefault();
      let digits = text.replace(/\D/g, '');
      const replacingAll = input.selectionStart === 0 && input.selectionEnd === input.value.length;
      if (replacingAll && digits.length > 10) {
        if (digits.indexOf('91') === 0) digits = digits.slice(2);        // +91 or 91 in front
        else if (digits.indexOf('0') === 0) digits = digits.slice(1);    // 0 in front
      }
      if (digits !== text) warn();
      input.setRangeText(digits, input.selectionStart, input.selectionEnd, 'end');
      input.value = input.value.replace(/\D/g, '').slice(0, 10);
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });
    input.addEventListener('input', function () {             // pasting, drag and drop, autofill, phone keyboards: keep only the digits
      const clean = input.value.replace(/\D/g, '').slice(0, 10);
      if (clean !== input.value) { input.value = clean; warn(); }
    });
  });
})();
