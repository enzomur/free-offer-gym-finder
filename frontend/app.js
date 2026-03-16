/**
 * Manhattan Free Gym Finder - Frontend Application
 */

// Configuration
const API_BASE_URL = 'http://localhost:8000';
const MANHATTAN_CENTER = [40.7831, -73.9712];
const DEFAULT_ZOOM = 12;

// State
let gyms = [];
let map = null;
let markers = [];
let currentJobId = null;
let statusPollInterval = null;

// DOM Elements
const gymCardsContainer = document.getElementById('gym-cards');
const loadingSkeleton = document.getElementById('loading-skeleton');
const noResults = document.getElementById('no-results');
const totalGymsEl = document.getElementById('total-gyms');
const freeOffersEl = document.getElementById('free-offers');
const lastRefreshEl = document.getElementById('last-refresh');
const refreshBtn = document.getElementById('refresh-btn');
const statusContainer = document.getElementById('status-container');
const statusText = document.getElementById('status-text');
const progressFill = document.getElementById('progress-fill');

// Filter elements
const filterFreeOnly = document.getElementById('filter-free-only');
const filterGymType = document.getElementById('filter-gym-type');
const filterMinRating = document.getElementById('filter-min-rating');
const sortBy = document.getElementById('sort-by');

// Initialize app
document.addEventListener('DOMContentLoaded', init);

async function init() {
    initMap();
    attachEventListeners();
    await loadGyms();
}

// Map initialization
function initMap() {
    map = L.map('map').setView(MANHATTAN_CENTER, DEFAULT_ZOOM);

    // Add dark-themed tile layer
    L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>',
        subdomains: 'abcd',
        maxZoom: 19
    }).addTo(map);
}

// Event listeners
function attachEventListeners() {
    filterFreeOnly.addEventListener('change', applyFiltersAndSort);
    filterGymType.addEventListener('change', applyFiltersAndSort);
    filterMinRating.addEventListener('change', applyFiltersAndSort);
    sortBy.addEventListener('change', applyFiltersAndSort);
    refreshBtn.addEventListener('click', triggerRefresh);
}

// API calls
async function fetchGyms(params = {}) {
    const queryParams = new URLSearchParams();
    if (params.freeOnly) queryParams.set('free_only', 'true');
    if (params.gymType) queryParams.set('gym_type', params.gymType);
    if (params.minRating) queryParams.set('min_rating', params.minRating);

    const url = `${API_BASE_URL}/api/gyms?${queryParams}`;

    const response = await fetch(url);
    if (!response.ok) {
        throw new Error(`API error: ${response.status}`);
    }
    return response.json();
}

async function startRefresh() {
    const response = await fetch(`${API_BASE_URL}/api/refresh`, {
        method: 'POST'
    });
    if (!response.ok) {
        throw new Error(`API error: ${response.status}`);
    }
    return response.json();
}

async function getStatus(jobId) {
    const url = jobId
        ? `${API_BASE_URL}/api/status/${jobId}`
        : `${API_BASE_URL}/api/status`;

    const response = await fetch(url);
    if (!response.ok) {
        throw new Error(`API error: ${response.status}`);
    }
    return response.json();
}

// Load and display gyms
async function loadGyms() {
    showLoading(true);

    try {
        const data = await fetchGyms();
        gyms = data.gyms || [];

        updateStats(data);
        applyFiltersAndSort();

    } catch (error) {
        console.error('Error loading gyms:', error);
        showError('Failed to load gyms. Make sure the backend is running.');
    } finally {
        showLoading(false);
    }
}

function updateStats(data) {
    totalGymsEl.textContent = data.total || 0;
    freeOffersEl.textContent = data.with_offers || 0;

    if (data.last_refresh) {
        const date = new Date(data.last_refresh);
        lastRefreshEl.textContent = date.toLocaleString();
    } else {
        lastRefreshEl.textContent = 'Never';
    }
}

function applyFiltersAndSort() {
    let filtered = [...gyms];

    // Apply filters
    if (filterFreeOnly.checked) {
        filtered = filtered.filter(g => g.has_free_offer);
    }

    if (filterGymType.value) {
        filtered = filtered.filter(g => g.gym_type === filterGymType.value);
    }

    if (filterMinRating.value) {
        const minRating = parseFloat(filterMinRating.value);
        filtered = filtered.filter(g => g.rating && g.rating >= minRating);
    }

    // Apply sorting
    switch (sortBy.value) {
        case 'rating':
            filtered.sort((a, b) => (b.rating || 0) - (a.rating || 0));
            break;
        case 'free-first':
            filtered.sort((a, b) => {
                if (a.has_free_offer && !b.has_free_offer) return -1;
                if (!a.has_free_offer && b.has_free_offer) return 1;
                // Secondary sort by confidence
                const confOrder = { high: 3, medium: 2, low: 1, none: 0 };
                return (confOrder[b.confidence] || 0) - (confOrder[a.confidence] || 0);
            });
            break;
        case 'name':
        default:
            filtered.sort((a, b) => a.name.localeCompare(b.name));
    }

    renderGyms(filtered);
    updateMapMarkers(filtered);
}

// Rendering
function renderGyms(gymsToRender) {
    gymCardsContainer.innerHTML = '';

    if (gymsToRender.length === 0) {
        noResults.classList.remove('hidden');
        return;
    }

    noResults.classList.add('hidden');

    gymsToRender.forEach(gym => {
        const card = createGymCard(gym);
        gymCardsContainer.appendChild(card);
    });
}

function createGymCard(gym) {
    const card = document.createElement('div');
    card.className = `gym-card${gym.has_free_offer ? ' has-offer' : ''}`;
    card.dataset.placeId = gym.place_id;

    // Badge
    let badgeHtml = '';
    if (gym.has_free_offer) {
        if (gym.confidence === 'high') {
            badgeHtml = '<span class="gym-badge badge-free">Free Class</span>';
        } else {
            badgeHtml = '<span class="gym-badge badge-maybe">Maybe Free</span>';
        }
    }

    // Stars
    const rating = gym.rating || 0;
    const fullStars = Math.floor(rating);
    const hasHalfStar = rating % 1 >= 0.5;
    let starsHtml = '';
    for (let i = 0; i < 5; i++) {
        if (i < fullStars) {
            starsHtml += '★';
        } else if (i === fullStars && hasHalfStar) {
            starsHtml += '½';
        } else {
            starsHtml += '☆';
        }
    }

    // Rating section
    let ratingHtml = '';
    if (gym.rating) {
        ratingHtml = `
            <div class="gym-rating">
                <span class="rating-stars">${starsHtml}</span>
                <span>${gym.rating.toFixed(1)}</span>
                ${gym.rating_count ? `<span class="rating-count">(${gym.rating_count})</span>` : ''}
            </div>
        `;
    }

    // Snippet
    let snippetHtml = '';
    if (gym.matched_snippet) {
        const snippet = gym.matched_snippet.length > 150
            ? gym.matched_snippet.substring(0, 150) + '...'
            : gym.matched_snippet;
        snippetHtml = `<div class="gym-snippet">"${escapeHtml(snippet)}"</div>`;
    }

    // Actions
    let actionsHtml = '';
    if (gym.website) {
        actionsHtml = `
            <div class="card-actions">
                <a href="${escapeHtml(gym.website)}" target="_blank" rel="noopener noreferrer" class="card-link">
                    Visit Website
                </a>
                <a href="https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(gym.name + ' ' + gym.address)}" target="_blank" rel="noopener noreferrer" class="card-link">
                    Directions
                </a>
            </div>
        `;
    } else {
        actionsHtml = `
            <div class="card-actions">
                <a href="https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(gym.name + ' ' + gym.address)}" target="_blank" rel="noopener noreferrer" class="card-link">
                    Get Directions
                </a>
            </div>
        `;
    }

    card.innerHTML = `
        <div class="card-header">
            <h3 class="gym-name">${escapeHtml(gym.name)}</h3>
            ${badgeHtml}
        </div>
        <div class="gym-type">${escapeHtml(formatGymType(gym.gym_type))}</div>
        <div class="gym-address">${escapeHtml(gym.address)}</div>
        ${ratingHtml}
        ${snippetHtml}
        ${actionsHtml}
    `;

    // Click to pan map
    card.addEventListener('click', (e) => {
        if (e.target.tagName !== 'A') {
            map.setView([gym.lat, gym.lng], 16);
            // Find and open the marker popup
            const marker = markers.find(m => m.options.placeId === gym.place_id);
            if (marker) {
                marker.openPopup();
            }
        }
    });

    return card;
}

function updateMapMarkers(gymsToShow) {
    // Clear existing markers
    markers.forEach(m => m.remove());
    markers = [];

    gymsToShow.forEach(gym => {
        const color = gym.has_free_offer
            ? (gym.confidence === 'high' ? '#39ff14' : '#ffd700')
            : '#4a4a4a';

        // Create custom icon
        const icon = L.divIcon({
            className: 'custom-marker',
            html: `<div style="
                width: 24px;
                height: 24px;
                background-color: ${color};
                border: 3px solid white;
                border-radius: 50%;
                box-shadow: 0 2px 6px rgba(0,0,0,0.4);
            "></div>`,
            iconSize: [24, 24],
            iconAnchor: [12, 12],
            popupAnchor: [0, -12]
        });

        // Create marker
        const marker = L.marker([gym.lat, gym.lng], {
            icon: icon,
            placeId: gym.place_id
        });

        // Popup content
        let popupContent = `
            <div class="popup-name">${escapeHtml(gym.name)}</div>
            <div class="popup-address">${escapeHtml(gym.address)}</div>
        `;

        if (gym.has_free_offer && gym.matched_snippet) {
            const snippet = gym.matched_snippet.length > 80
                ? gym.matched_snippet.substring(0, 80) + '...'
                : gym.matched_snippet;
            popupContent += `<div class="popup-offer">${escapeHtml(snippet)}</div>`;
        }

        marker.bindPopup(popupContent);
        marker.addTo(map);
        markers.push(marker);
    });

    // Fit map to markers if we have any
    if (markers.length > 0) {
        const group = L.featureGroup(markers);
        map.fitBounds(group.getBounds().pad(0.1));
    }
}

// Refresh functionality
async function triggerRefresh() {
    refreshBtn.disabled = true;
    refreshBtn.classList.add('spinning');
    statusContainer.classList.remove('hidden');
    statusText.textContent = 'Starting refresh...';
    progressFill.style.width = '0%';

    try {
        const result = await startRefresh();
        currentJobId = result.job_id;

        // Start polling for status
        statusPollInterval = setInterval(pollStatus, 2000);

    } catch (error) {
        console.error('Error starting refresh:', error);
        showError('Failed to start refresh. Make sure the backend is running and API key is configured.');
        resetRefreshUI();
    }
}

async function pollStatus() {
    try {
        const status = await getStatus(currentJobId);

        if (status.status === 'running') {
            const progress = status.total_gyms > 0
                ? (status.processed / status.total_gyms) * 100
                : 0;
            progressFill.style.width = `${progress}%`;
            statusText.textContent = `Processing: ${status.processed}/${status.total_gyms} gyms (${status.with_offers} offers found)`;

        } else if (status.status === 'completed') {
            clearInterval(statusPollInterval);
            progressFill.style.width = '100%';
            statusText.textContent = `Complete! Found ${status.with_offers} gyms with free offers.`;

            // Reload gyms
            await loadGyms();

            // Hide status after a delay
            setTimeout(() => {
                statusContainer.classList.add('hidden');
            }, 3000);

            resetRefreshUI();

        } else if (status.status === 'failed') {
            clearInterval(statusPollInterval);
            statusText.textContent = `Error: ${status.error_message || 'Unknown error'}`;
            resetRefreshUI();
        }

    } catch (error) {
        console.error('Error polling status:', error);
    }
}

function resetRefreshUI() {
    refreshBtn.disabled = false;
    refreshBtn.classList.remove('spinning');
}

// Utility functions
function showLoading(show) {
    if (show) {
        loadingSkeleton.classList.remove('hidden');
        gymCardsContainer.classList.add('hidden');
    } else {
        loadingSkeleton.classList.add('hidden');
        gymCardsContainer.classList.remove('hidden');
    }
}

function showError(message) {
    noResults.innerHTML = `<p style="color: #ff6b6b;">${escapeHtml(message)}</p>`;
    noResults.classList.remove('hidden');
}

function escapeHtml(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function formatGymType(type) {
    if (!type) return 'Other';
    return type.replace(/_/g, ' ');
}
