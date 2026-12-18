/* Shows complaint pins on a Google map: one pin on the complaint page, many on the admin map. */
(function () {
  'use strict';
  if (!window.GPMaps || !GPMaps.hasKey) return;

  document.querySelectorAll('.map-view').forEach(function (el) {
    const pos = { lat: parseFloat(el.dataset.lat), lng: parseFloat(el.dataset.lng) };
    GPMaps.createMap(el, pos, 16).then(function (map) {
      el.hidden = false;
      return GPMaps.addMarker(map, pos, { title: GPT('Complaint location'), color: el.dataset.color });
    }).catch(function () { el.hidden = true; });
    document.addEventListener('gmaps-failed', function () { el.hidden = true; });
  });

  const holder = document.getElementById('pins-data');
  const mapEl = document.getElementById('admin-map');
  if (!holder || !mapEl) return;
  const pins = JSON.parse(holder.textContent);
  const colors = JSON.parse(document.getElementById('status-colors').textContent);
  GPMaps.createMap(mapEl, GPMaps.INDIA, 5).then(async function (map) {
    mapEl.hidden = false;
    const maps = await window.google.maps.importLibrary('maps');
    const core = await window.google.maps.importLibrary('core');
    const info = new maps.InfoWindow();
    const bounds = new core.LatLngBounds();
    for (const p of pins) {
      const pos = { lat: p.lat, lng: p.lng };
      const marker = await GPMaps.addMarker(map, pos, { title: p.ref, color: colors[p.status] });
      marker.addListener('click', function () {
        const box = document.createElement('div');
        const a = document.createElement('a');
        a.href = p.url;
        a.textContent = p.ref;
        a.style.fontWeight = '700';
        box.appendChild(a);
        box.appendChild(document.createElement('br'));
        box.appendChild(document.createTextNode(p.category + ' \u00b7 Ward ' + p.ward + ' \u00b7 ' + p.status));
        info.setContent(box);
        info.open({ map: map, anchor: marker });
      });
      bounds.extend(pos);
    }
    if (pins.length === 1) { map.setCenter(bounds.getCenter()); map.setZoom(15); }
    else if (pins.length > 1) map.fitBounds(bounds, 40);
  }).catch(function () { mapEl.hidden = true; });
  document.addEventListener('gmaps-failed', function () { mapEl.hidden = true; });
})();
