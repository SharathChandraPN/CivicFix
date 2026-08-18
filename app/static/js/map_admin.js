// CivicFix Admin Operations Map (Leaflet.js)
document.addEventListener("DOMContentLoaded", function() {
    const adminMapEl = document.getElementById("admin-map");
    if (!adminMapEl) return;

    const defaultLat = 12.9716;
    const defaultLng = 77.5946;

    const map = L.map('admin-map').setView([defaultLat, defaultLng], 12);

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; OpenStreetMap contributors'
    }).addTo(map);

    let markersLayer = L.layerGroup().addTo(map);

    // Pin Color Helper
    function getMarkerColor(priority, status) {
        if (priority === 'Critical') return '#ef4444'; // Red
        if (status === 'Resolved') return '#10b981'; // Green
        if (status === 'In Progress' || status === 'Acknowledged') return '#f59e0b'; // Amber
        return '#38bdf8'; // Sky Blue (New)
    }

    function createCustomIcon(priority, status) {
        const color = getMarkerColor(priority, status);
        const isCritical = priority === 'Critical';

        const html = `
            <div style="
                width: ${isCritical ? '24px' : '18px'};
                height: ${isCritical ? '24px' : '18px'};
                background-color: ${color};
                border: 3px solid #ffffff;
                border-radius: 50%;
                box-shadow: 0 0 ${isCritical ? '14px #ef4444' : '6px rgba(0,0,0,0.4)'};
            "></div>
        `;

        return L.divIcon({
            html: html,
            className: 'custom-map-pin',
            iconSize: [24, 24],
            iconAnchor: [12, 12]
        });
    }

    function loadAdminMapData() {
        // Fetch current filter parameters from URL
        const urlParams = new URLSearchParams(window.location.search);
        const status = urlParams.get('status') || 'all';
        const category = urlParams.get('category') || 'all';
        const priority = urlParams.get('priority') || 'all';

        const apiUrl = `/api/issues?status=${status}&category=${category}&priority=${priority}`;

        fetch(apiUrl)
            .then(res => res.json())
            .then(data => {
                markersLayer.clearLayers();
                if (!data || data.length === 0) return;

                const bounds = L.latLngBounds();

                data.forEach(issue => {
                    if (issue.latitude && issue.longitude) {
                        const marker = L.marker([issue.latitude, issue.longitude], {
                            icon: createCustomIcon(issue.priority, issue.status)
                        });

                        const imgHtml = issue.image_url ? 
                            `<img src="${issue.image_url}" style="width: 100%; height: 90px; object-fit: cover; border-radius: 6px; margin: 8px 0;">` : '';

                        const popupContent = `
                            <div style="font-family: sans-serif; max-width: 220px; color: #0f172a;">
                                <div style="display: flex; justify-content: space-between; align-items: center;">
                                    <b style="color: #3b82f6;">#${issue.id} ${issue.category}</b>
                                    <span style="font-size: 0.7rem; font-weight: 700; background: #e2e8f0; padding: 2px 6px; border-radius: 4px;">${issue.priority}</span>
                                </div>
                                ${imgHtml}
                                <p style="font-size: 0.85rem; margin: 6px 0; font-weight: 600;">${issue.summary}</p>
                                <p style="font-size: 0.78rem; color: #64748b; margin-bottom: 8px;">Status: <strong>${issue.status}</strong></p>
                                <a href="/admin/issue/${issue.id}" style="display: block; text-align: center; background: #3b82f6; color: white; padding: 4px 8px; border-radius: 4px; font-size: 0.8rem; font-weight: 600; text-decoration: none;">View Detail & Actions →</a>
                            </div>
                        `;

                        marker.bindPopup(popupContent);
                        markersLayer.addLayer(marker);
                        bounds.extend([issue.latitude, issue.longitude]);
                    }
                });

                if (data.length > 0) {
                    map.fitBounds(bounds, { padding: [40, 40], maxZoom: 14 });
                }
            })
            .catch(err => console.error("Failed to load map issue markers:", err));
    }

    loadAdminMapData();
});
