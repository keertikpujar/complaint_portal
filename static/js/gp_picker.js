/* State > District > Taluk/Block > Gram Panchayat picker.
   Lists come from /api/directory/... (built from the Government of India's Local Government Directory).
   data-mode="select": pick one Gram Panchayat (the last list is sent as "panchayat_id").
   data-mode="filter": every level is optional (used to look at statistics).          */
(function () {
  'use strict';
  const cache = {};

  async function getJSON(url) {
    if (cache[url]) return cache[url];
    const res = await fetch(url);
    if (!res.ok) throw new Error('HTTP ' + res.status);
    return (cache[url] = await res.json());
  }

  function option(value, text) {
    const o = document.createElement('option');
    o.value = value;
    o.textContent = text;
    return o;
  }

  function fill(select, items, placeholder, selected) {
    select.textContent = '';
    select.appendChild(option('', placeholder));
    items.forEach(function (i) { select.appendChild(option(i.code, i.name)); });
    if (selected !== undefined && selected !== null && selected !== '') select.value = String(selected);
    select.disabled = false;
  }

  function reset(select, placeholder) {
    select.textContent = '';
    select.appendChild(option('', placeholder));
    select.disabled = true;
  }

  function start(root) {
    const optional = root.dataset.mode === 'filter';
    const init = JSON.parse(root.dataset.init || '{}');
    const state = root.querySelector('.gp-state');
    const district = root.querySelector('.gp-district');
    const block = root.querySelector('.gp-block');
    const gp = root.querySelector('.gp-gp');
    const blockWrap = root.querySelector('.gp-block-wrap');
    const message = root.querySelector('.gp-message');
    const ph = {
      state: optional ? GPT('All states / UTs') : GPT('Select state / UT'),
      district: optional ? GPT('All districts') : GPT('Select district'),
      block: optional ? GPT('All taluks / blocks') : GPT('Select taluk / block'),
      gp: optional ? GPT('All gram panchayats') : GPT('Select gram panchayat')
    };
    const DIRECT = GPT('Directly under the district panchayat');
    const say = function (text) { if (message) message.textContent = text || ''; };
    const given = function (v) { return v !== undefined && v !== null && v !== ''; };

    async function loadGps(districtCode, blockCode, selectedGp) {
      reset(gp, ph.gp);
      say(GPT('Loading gram panchayats...'));
      const url = '/api/directory/gps?district=' + districtCode + '&block=' + (blockCode || 0);
      fill(gp, await getJSON(url), ph.gp, selectedGp);
      say('');
    }

    async function loadBlocks(districtCode, selectedBlock, selectedGp) {
      reset(block, ph.block);
      reset(gp, ph.gp);
      blockWrap.hidden = false;
      if (!districtCode) return;
      say(GPT('Loading taluks...'));
      const data = await getJSON('/api/directory/blocks?district=' + districtCode);
      if (data.blocks.length === 0 && data.direct > 0) {
        // some states have no taluk level: the Gram Panchayats sit directly under the district
        blockWrap.hidden = true;
        fill(block, [{ code: 0, name: DIRECT }], ph.block, 0);
        await loadGps(districtCode, 0, selectedGp);
        return;
      }
      const items = data.blocks.slice();
      if (data.direct > 0) items.push({ code: 0, name: DIRECT });
      fill(block, items, ph.block, selectedBlock);
      say('');
      if (given(selectedBlock) && block.value !== '') await loadGps(districtCode, selectedBlock, selectedGp);
    }

    async function loadDistricts(stateCode, selectedDistrict) {
      reset(district, ph.district);
      reset(block, ph.block);
      reset(gp, ph.gp);
      blockWrap.hidden = false;
      if (!stateCode) return;
      say(GPT('Loading districts...'));
      fill(district, await getJSON('/api/directory/districts?state=' + stateCode), ph.district, selectedDistrict);
      say('');
    }

    function guard(promise) {
      promise.catch(function () { say(GPT('Could not load the list. Please check your connection and try again.')); });
    }

    state.addEventListener('change', function () { guard(loadDistricts(state.value)); });
    district.addEventListener('change', function () { guard(loadBlocks(district.value)); });
    block.addEventListener('change', function () {
      reset(gp, ph.gp);
      if (block.value !== '') guard(loadGps(district.value, block.value));
    });

    /* Used by complaint_location.js: fill the lists from a detected place, one level at a time.
       sel = {state, district, block, gp} (codes). step(level) is awaited after each level is filled,
       so the page can animate it. Returns the levels that could be selected. */
    root.gpApply = async function (sel, step) {
      const done = [];
      const flash = function (select) {
        const label = select.closest('label');
        if (!label) return;
        label.classList.remove('auto-filled');
        void label.offsetWidth;                       // restart the animation
        label.classList.add('auto-filled');
      };
      const tell = async function (level, select) {
        done.push(level);
        flash(select);
        if (step) await step(level);
      };
      if (!given(sel.state)) return done;
      state.value = String(sel.state);
      if (state.value !== String(sel.state)) return done;
      await loadDistricts(sel.state);
      await tell('state', state);
      if (!given(sel.district)) return done;
      district.value = String(sel.district);
      if (district.value !== String(sel.district)) return done;
      await loadBlocks(sel.district);
      await tell('district', district);
      if (blockWrap.hidden) {
        if (step) await step('block-skipped');       // this state has no taluk level
      } else if (given(sel.block)) {
        block.value = String(sel.block);
        if (block.value === String(sel.block)) {
          await loadGps(sel.district, sel.block);
          await tell('block', block);
        }
      }
      if (given(sel.gp) && gp.options.length > 1) {
        gp.value = String(sel.gp);
        if (gp.value === String(sel.gp)) {
          await tell('gp', gp);
          gp.dispatchEvent(new Event('change'));     // lets the "already reported?" box update
        }
      }
      return done;
    };

    guard((async function () {
      reset(district, ph.district);
      reset(block, ph.block);
      reset(gp, ph.gp);
      say(GPT('Loading states...'));
      fill(state, await getJSON('/api/directory/states'), ph.state, init.state);
      say('');
      if (given(init.state)) {
        await loadDistricts(init.state, init.district);
        if (given(init.district)) await loadBlocks(init.district, init.block, init.gp);
      }
    })());
  }

  document.querySelectorAll('.gp-picker').forEach(start);
})();
