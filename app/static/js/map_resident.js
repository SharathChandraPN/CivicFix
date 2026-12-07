// CivicFix Resident Map Selector & Geolocation (Leaflet.js)
document.addEventListener("DOMContentLoaded", function() {
    const defaultLat = 12.9716; // Default Center
    const defaultLng = 77.5946;

    const latInput = document.getElementById("latitude");
    const lngInput = document.getElementById("longitude");
    const gpsLatInput = document.getElementById("gps_latitude");
    const gpsLngInput = document.getElementById("gps_longitude");
    const addressInput = document.getElementById("address");
    const coordsBadge = document.getElementById("location-coords-badge");

    const initialLat = latInput && latInput.value ? parseFloat(latInput.value) : defaultLat;
    const initialLng = lngInput && lngInput.value ? parseFloat(lngInput.value) : defaultLng;

    // Initialize Map
    const map = L.map('resident-map').setView([initialLat, initialLng], 14);

    // Add OpenStreetMap Tile Layer
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; OpenStreetMap contributors'
    }).addTo(map);

    // Create Draggable Pin Marker
    const marker = L.marker([initialLat, initialLng], {
        draggable: true
    }).addTo(map);

    marker.bindPopup("<b>Selected Report Location</b><br>Drag pin or click map to move.").openPopup();

    let geocodeTimeout = null;

    function reverseGeocode(lat, lng) {
        if (geocodeTimeout) clearTimeout(geocodeTimeout);

        geocodeTimeout = setTimeout(() => {
            fetch(`https://nominatim.openstreetmap.org/reverse?format=json&lat=${lat}&lon=${lng}`)
                .then(res => res.json())
                .then(data => {
                    if (data && data.display_name && addressInput) {
                        addressInput.value = data.display_name;
                    }
                })
                .catch(err => console.log("Geocoding lookup skipped:", err));
        }, 500);
    }

    function updateCoordinates(lat, lng, triggerGeocode = true) {
        if (latInput) latInput.value = lat.toFixed(6);
        if (lngInput) lngInput.value = lng.toFixed(6);
        if (coordsBadge) {
            coordsBadge.innerHTML = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3"/></svg> ${lat.toFixed(4)}° N, ${lng.toFixed(4)}° E`;
        }

        if (triggerGeocode) {
            reverseGeocode(lat, lng);
        }
    }

    // Marker Drag Event
    marker.on('dragend', function(e) {
        const position = marker.getLatLng();
        updateCoordinates(position.lat, position.lng, true);
    });

    // Map Click Event
    map.on('click', function(e) {
        marker.setLatLng(e.latlng);
        updateCoordinates(e.latlng.lat, e.latlng.lng, true);
    });

    // Address Search Function
    window.searchLocationOnMap = function() {
        const searchInput = document.getElementById("map-search-input");
        if (!searchInput || !searchInput.value.trim()) return;

        const query = encodeURIComponent(searchInput.value.trim());
        fetch(`https://nominatim.openstreetmap.org/search?format=json&q=${query}`)
            .then(res => res.json())
            .then(results => {
                if (results && results.length > 0) {
                    const first = results[0];
                    const lat = parseFloat(first.lat);
                    const lng = parseFloat(first.lon);

                    map.setView([lat, lng], 16);
                    marker.setLatLng([lat, lng]);
                    updateCoordinates(lat, lng, false);

                    if (addressInput) {
                        addressInput.value = first.display_name;
                    }
                    marker.bindPopup(`<b>Search Location Found</b><br>${first.display_name.slice(0, 50)}...`).openPopup();
                } else {
                    alert("Location not found. Please try a different street or city name.");
                }
            })
            .catch(err => {
                alert("Location search error. Please check your internet connection.");
            });
    };

    function setCapturedGPS(lat, lng) {
        if (gpsLatInput) gpsLatInput.value = lat.toFixed(6);
        if (gpsLngInput) gpsLngInput.value = lng.toFixed(6);
    }

    function applyGPSPosition(userLat, userLng, popupLabel) {
        map.setView([userLat, userLng], 16);
        marker.setLatLng([userLat, userLng]);
        setCapturedGPS(userLat, userLng);
        updateCoordinates(userLat, userLng, true);
        marker.bindPopup(popupLabel).openPopup();
    }

    // Automatically center map on current location on page load when permitted
    if ("geolocation" in navigator) {
        navigator.geolocation.getCurrentPosition(
            function(position) {
                applyGPSPosition(
                    position.coords.latitude,
                    position.coords.longitude,
                    "<b>Your Current Location</b><br>Drag pin or click map to fine-tune."
                );
            },
            function() {
                // Silent fallback to default map center if denied/unavailable on load
            },
            { enableHighAccuracy: true, timeout: 6000, maximumAge: 60000 }
        );
    }

    // Global GPS Location Function ("Add Current Location" button)
    window.locateUserGPS = function() {
        const gpsBtn = document.getElementById("btn-gps");
        const defaultBtnHtml = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M12 2a10 10 0 0 1 10 10"/><line x1="12" y1="2" x2="12" y2="6"/><line x1="12" y1="18" x2="12" y2="22"/><line x1="2" y1="12" x2="6" y2="12"/><line x1="18" y1="12" x2="22" y2="12"/></svg> Add Current Location`;

        if ("geolocation" in navigator) {
            if (gpsBtn) gpsBtn.innerHTML = "Locating...";

            navigator.geolocation.getCurrentPosition(
                function(position) {
                    applyGPSPosition(
                        position.coords.latitude,
                        position.coords.longitude,
                        "<b>Current Location Added</b>"
                    );

                    if (gpsBtn) {
                        gpsBtn.innerHTML = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="20 6 9 17 4 12"/></svg> Current Location Added`;
                    }
                },
                function(error) {
                    let errMsg = "GPS location access was denied or unavailable.";
                    if (error.code === 1) {
                        errMsg = "Location permission was denied in your browser settings. Please allow location access or click/drag the map pin manually.";
                    } else if (error.code === 2) {
                        errMsg = "GPS position unavailable. Please click or drag the map pin to select your location.";
                    } else if (error.code === 3) {
                        errMsg = "GPS location request timed out. Please drag the pin on the map.";
                    }
                    alert(errMsg);

                    if (gpsBtn) gpsBtn.innerHTML = defaultBtnHtml;
                },
                { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 }
            );
        } else {
            alert("Geolocation is not supported by your browser. You can click anywhere on the map to set your position.");
        }
    };
});
