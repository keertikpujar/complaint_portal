/* Google Maps helper. Needs an API key (see README). Without a key every page still works:
   the portal then shows coordinates and "Open in Google Maps" links, which need no key. */
window.GPMaps = (function () {
  'use strict';
  const key = document.documentElement.dataset.mapsKey || '';
  const INDIA = { lat: 22.9734, lng: 78.6569 };
  let loader = null;

  function load() {
    if (!key) return Promise.reject(new Error('no key'));
    if (loader) return loader;
    loader = new Promise(function (resolve, reject) {
      window.gm_authFailure = function () {                 // Google calls this when the key or billing is wrong
        document.dispatchEvent(new Event('gmaps-failed'));
        reject(new Error('auth'));
      };
      window.__gmReady = function () { resolve(window.google.maps); };
      const s = document.createElement('script');
      s.src = 'https://maps.googleapis.com/maps/api/js?key=' + encodeURIComponent(key) +
              '&v=weekly&loading=async&libraries=maps,marker&callback=__gmReady';
      s.async = true;
      s.onerror = function () { reject(new Error('network')); };
      document.head.appendChild(s);
    });
    return loader;
  }

  async function createMap(el, center, zoom) {
    const maps = await load();
    const lib = await maps.importLibrary('maps');
    return new lib.Map(el, {
      center: center || INDIA, zoom: zoom || 5, mapId: 'DEMO_MAP_ID',
      streetViewControl: false, fullscreenControl: true
    });
  }

  async function addMarker(map, position, options) {
    const marker = await window.google.maps.importLibrary('marker');
    const pin = new marker.PinElement({
      background: (options && options.color) || '#c9503c', borderColor: '#ffffff', glyphColor: '#ffffff'
    });
    return new marker.AdvancedMarkerElement({
      map: map, position: position, title: (options && options.title) || '',
      content: pin.element || pin, gmpDraggable: !!(options && options.draggable)
    });
  }

  function latOf(p) { return typeof p.lat === 'function' ? p.lat() : p.lat; }
  function lngOf(p) { return typeof p.lng === 'function' ? p.lng() : p.lng; }

  return {
    hasKey: !!key, INDIA: INDIA, load: load, createMap: createMap, addMarker: addMarker,
    latOf: latOf, lngOf: lngOf,
    viewLink: function (lat, lng) { return 'https://www.google.com/maps/search/?api=1&query=' + lat + ',' + lng; },
    directionsLink: function (lat, lng) { return 'https://www.google.com/maps/dir/?api=1&destination=' + lat + ',' + lng; }
  };
})();
