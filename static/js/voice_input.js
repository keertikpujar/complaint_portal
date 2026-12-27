/* Voice input for the complaint description using the browser's Web Speech API.
   No audio is recorded, uploaded or stored by the portal. */
(function () {
  'use strict';

  const textarea = document.getElementById('description');
  const box = document.getElementById('voice-box');
  if (!textarea || !box) return;

  const controls = document.getElementById('voice-controls');
  const btn = document.getElementById('btn-voice');
  const btnLabel = document.getElementById('btn-voice-label');
  const langSelect = document.getElementById('voice-lang');
  const statusEl = document.getElementById('voice-status');
  const statusText = document.getElementById('voice-status-text');
  const interimEl = document.getElementById('voice-interim');
  const charCount = document.getElementById('desc-count');
  const form = textarea.closest('form');
  const MAX_LEN = Number(textarea.getAttribute('maxlength')) || 1000;

  const LANG_MAP = { kn: 'kn-IN', hi: 'hi-IN', en: 'en-IN' };
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;

  let recognition = null;
  let listening = false;
  let nextFinalIndex = 0;
  let keepStatusOnEnd = false;

  function updateCount() {
    if (!charCount) return;
    const len = textarea.value.length;
    charCount.textContent = GPT('{n} / {max} characters', { n: len, max: MAX_LEN });
    charCount.classList.toggle('is-limit', len >= MAX_LEN);
  }

  function setStatus(text, state) {
    // state: '' | 'listening' | 'error'
    statusText.textContent = text || '';
    statusEl.classList.toggle('is-listening', state === 'listening');
    statusEl.classList.toggle('voice-error', state === 'error');
    statusEl.hidden = !text;
  }

  function setInterim(text) {
    interimEl.textContent = text || '';
    interimEl.hidden = !text;
  }

  function setListeningUI(active) {
    listening = active;
    btn.classList.toggle('is-listening', active);
    btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    btnLabel.textContent = active ? GPT('Stop') : GPT('Speak');
    box.classList.toggle('is-listening', active);
  }

  function stopListening(message, state) {
    if (message !== undefined) {
      keepStatusOnEnd = true;
      setStatus(message, state || '');
    }
    setInterim('');
    const active = recognition;
    setListeningUI(false);
    if (active) {
      try {
        active.stop();
      } catch (e) {
        // Ignore errors when recognition is already stopped.
      }
    }
  }

  function appendFinalText(rawChunk) {
    const chunk = (rawChunk || '').trim();
    if (!chunk) return;
    const current = textarea.value;
    const remaining = MAX_LEN - current.length;
    if (remaining <= 0) {
      updateCount();
      stopListening(GPT('Maximum {max} characters reached. Voice input stopped.', { max: MAX_LEN }), 'error');
      return;
    }
    const needsSpace = current.length > 0 && !/\s$/.test(current);
    const addition = (needsSpace ? ' ' : '') + chunk;
    if (addition.length > remaining) {
      textarea.value = current + addition.slice(0, remaining);
      updateCount();
      textarea.dispatchEvent(new Event('input'));
      stopListening(GPT('Maximum {max} characters reached. Voice input stopped.', { max: MAX_LEN }), 'error');
      return;
    }
    textarea.value = current + addition;
    updateCount();
    textarea.dispatchEvent(new Event('input'));
    if (textarea.value.length >= MAX_LEN) {
      stopListening(GPT('Maximum {max} characters reached. Voice input stopped.', { max: MAX_LEN }), 'error');
    }
  }

  function errorMessage(code) {
    switch (code) {
      case 'not-allowed':
      case 'service-not-allowed':
        return GPT('Microphone permission was blocked. Allow microphone access in your browser settings and try again.');
      case 'no-speech':
        return GPT('No speech was heard. Please speak clearly near the microphone and try again.');
      case 'network':
        return GPT('No internet connection or speech service is unreachable. Please check your connection or type your complaint.');
      case 'language-not-supported':
        return GPT('This speaking language is not available in your browser. Try another language or type your complaint.');
      case 'audio-capture':
        return GPT('No microphone was found on your device. Please connect a microphone or type your complaint.');
      default:
        return GPT('Voice input stopped due to an error. Please try again or type your complaint.');
    }
  }

  function startListening() {
    if (textarea.value.length >= MAX_LEN) {
      setStatus(GPT('Maximum {max} characters reached. Voice input stopped.', { max: MAX_LEN }), 'error');
      return;
    }
    keepStatusOnEnd = false;
    nextFinalIndex = 0;
    setInterim('');

    const rec = new SpeechRecognition();
    rec.lang = langSelect.value || 'en-IN';
    rec.continuous = true;
    rec.interimResults = true;
    recognition = rec;

    rec.onstart = function () {
      if (recognition !== rec) return;
      setListeningUI(true);
      setStatus(GPT('Listening...'), 'listening');
    };

    rec.onresult = function (event) {
      if (recognition !== rec) return;
      let interim = '';
      for (let i = event.resultIndex || 0; i < event.results.length; i++) {
        const result = event.results[i];
        const transcript = result && result[0] ? result[0].transcript : '';
        if (result && result.isFinal) {
          if (i >= nextFinalIndex) {
            nextFinalIndex = i + 1;
            appendFinalText(transcript);
            if (!listening) return;    // stopped automatically at character limit
          }
        } else if (transcript) {
          interim += (interim ? ' ' : '') + transcript.trim();
        }
      }
      setInterim(interim);
    };

    rec.onerror = function (event) {
      if (recognition !== rec) return;
      const code = event && event.error;
      if (code === 'aborted') return;
      keepStatusOnEnd = true;
      setInterim('');
      setListeningUI(false);
      setStatus(errorMessage(code), 'error');
    };

    rec.onend = function () {
      if (recognition !== rec) return;
      recognition = null;
      setInterim('');
      setListeningUI(false);
      if (!keepStatusOnEnd) {
        setStatus(GPT('Stopped.'), '');
      }
    };

    try {
      rec.start();
    } catch (e) {
      recognition = null;
      setListeningUI(false);
      setStatus(GPT('Could not start voice input. Please try again or type your complaint.'), 'error');
    }
  }

  // Always keep character counter in sync even when voice input is unsupported.
  textarea.addEventListener('input', function () {
    updateCount();
    if (listening && textarea.value.length >= MAX_LEN) {
      stopListening(GPT('Maximum {max} characters reached. Voice input stopped.', { max: MAX_LEN }), 'error');
    }
  });
  updateCount();

  // Default speaking language to the portal's current language.
  const portalLang = LANG_MAP[window.GP_LANG] || 'en-IN';
  if (langSelect) {
    langSelect.value = portalLang;
  }

  if (!SpeechRecognition) {
    if (controls) controls.hidden = true;
    setStatus(GPT('Voice input is not supported in this browser. You can still type your complaint.'), '');
    return;
  }

  btn.addEventListener('click', function () {
    if (listening) {
      stopListening(GPT('Stopped.'), '');
    } else {
      startListening();
    }
  });

  langSelect.addEventListener('change', function () {
    if (listening) {
      stopListening(GPT('Stopped.'), '');
    }
  });

  if (form) {
    form.addEventListener('submit', function () {
      if (listening) {
        stopListening();
      }
    });
  }

  window.addEventListener('pagehide', function () {
    if (listening) {
      stopListening();
    }
  });
})();
