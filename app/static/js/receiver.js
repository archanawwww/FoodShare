/**
 * Food Receiver Dashboard logic:
 * - Search & multi-criteria filtering for available unexpired listings
 * - Food detail modal with privacy protection (contact details hidden before claim)
 * - Atomic claiming and post-claim display of giver contact details
 */

let availableListings = [];

function buildFilterQuery() {
  const params = new URLSearchParams();
  const q = document.getElementById("searchInput").value.trim();
  const location = document.getElementById("locationFilter").value.trim();
  const category = document.getElementById("categoryFilter").value;
  const dietary = document.getElementById("dietaryFilter").value;
  const minMeals = document.getElementById("minMealsFilter").value.trim();
  const pricing = document.getElementById("pricingFilter").value;

  if (q) params.set("q", q);
  if (location) params.set("location", location);
  if (category && category !== "all") params.set("category", category);
  if (dietary) params.set("dietary_type", dietary);
  if (minMeals) params.set("min_meals", minMeals);
  if (pricing) params.set("pricing_type", pricing);

  const queryStr = params.toString();
  return queryStr ? `/api/listings?${queryStr}` : "/api/listings";
}

async function loadAvailableFood() {
  const grid = document.getElementById("availableListingsGrid");
  try {
    const data = await apiRequest(buildFilterQuery());
    availableListings = data.listings || [];

    if (availableListings.length === 0) {
      grid.innerHTML = `<div class="empty-state" style="grid-column: 1 / -1;">No matching surplus food listings are available right now.</div>`;
      return;
    }

    grid.innerHTML = availableListings
      .map(
        (item) => `
        <article class="food-card">
          <div class="food-card-media">
            <img src="${escapeHtml(item.image_url)}" alt="${escapeHtml(item.food_name)}" loading="lazy" />
            <div class="card-badges-top">
              ${renderDietaryBadge(item.dietary_type)}
              ${renderPricingBadge(item.pricing_type, item.price)}
            </div>
          </div>
          <div class="food-card-body">
            <div class="food-card-meta-row">
              <span>${escapeHtml(item.category)}</span>
              <span>⏳ ${escapeHtml(getTimeRemainingText(item.pickup_deadline))}</span>
            </div>
            <h3 class="food-card-title">${escapeHtml(item.food_name)}</h3>
            <p class="food-card-desc">${escapeHtml(item.description)}</p>
            <ul class="food-details-list">
              <li><strong>Meals:</strong> ${escapeHtml(item.meals_count)} (${escapeHtml(item.quantity)})</li>
              <li><strong>Pickup Area:</strong> ${escapeHtml(item.pickup_location)}</li>
              <li><strong>Provider:</strong> ${escapeHtml(item.giver?.organization_name || "Food Giver")} (${escapeHtml(item.giver?.organization_type || "")})</li>
            </ul>
            <div class="food-card-footer">
              <button type="button" class="btn btn-primary btn-sm btn-block" onclick="openListingModal(${item.id})">
                View Details &amp; Claim
              </button>
            </div>
          </div>
        </article>`
      )
      .join("");
  } catch (err) {
    grid.innerHTML = `<div class="empty-state" style="grid-column: 1 / -1;">Error loading food listings: ${escapeHtml(err.message)}</div>`;
  }
}

async function openListingModal(listingId) {
  const modal = document.getElementById("listingModal");
  const modalBody = document.getElementById("modalBody");
  const modalTitle = document.getElementById("modalTitle");

  modal.classList.add("open");
  modalBody.innerHTML = "<p>Loading details...</p>";

  try {
    const data = await apiRequest(`/api/listings/${listingId}`);
    const item = data.listing;
    modalTitle.textContent = item.food_name;

    modalBody.innerHTML = `
      <img src="${escapeHtml(item.image_url)}" alt="${escapeHtml(item.food_name)}"
           style="width: 100%; height: 220px; object-fit: cover; border-radius: 12px; margin-bottom: 14px;" />
      <div style="display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px;">
        ${renderDietaryBadge(item.dietary_type)}
        ${renderPricingBadge(item.pricing_type, item.price)}
        <span class="badge badge-available">${escapeHtml(item.category)}</span>
      </div>
      <p style="margin: 0 0 14px; color: var(--text-main);">${escapeHtml(item.description)}</p>
      <ul class="food-details-list">
        <li><strong>Quantity &amp; Meals:</strong> ${escapeHtml(item.quantity)} (${escapeHtml(item.meals_count)} meals)</li>
        <li><strong>Cooked At:</strong> ${escapeHtml(formatDateTime(item.cooked_at))}</li>
        <li><strong>Pickup Deadline:</strong> ${escapeHtml(formatDateTime(item.pickup_deadline))} (${escapeHtml(getTimeRemainingText(item.pickup_deadline))})</li>
        <li><strong>Pickup Area:</strong> ${escapeHtml(item.pickup_location)}</li>
        <li><strong>Safety Check:</strong> Confirmed hygienically stored &amp; suitable for donation</li>
      </ul>
      <div class="privacy-note">
        🔒 Giver phone number and exact pickup instructions remain private until you claim this food.
      </div>
      <div class="form-group" style="margin-bottom: 14px;">
        <label for="claimNotes">Pickup ETA / Note for Giver (optional)</label>
        <input type="text" id="claimNotes" class="form-control" placeholder="e.g. Volunteer arriving in 25 minutes" />
      </div>
      <button type="button" class="btn btn-primary btn-block" id="confirmClaimBtn" onclick="claimFood(${item.id})">
        Claim This Surplus Food
      </button>
    `;
  } catch (err) {
    modalBody.innerHTML = `<p style="color: var(--red-700);">${escapeHtml(err.message)}</p>`;
  }
}

function closeListingModal() {
  document.getElementById("listingModal").classList.remove("open");
}

async function claimFood(listingId) {
  const btn = document.getElementById("confirmClaimBtn");
  const notes = document.getElementById("claimNotes")?.value.trim() || "";
  if (btn) btn.disabled = true;

  try {
    const res = await apiRequest(`/api/listings/${listingId}/claim`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ notes }),
    });

    showToast(res.message);
    const contact = res.listing.giver_contact || {};
    document.getElementById("modalBody").innerHTML = `
      <div class="contact-reveal-box" style="margin-top: 0;">
        <h4>✅ Claim Confirmed! Contact Details Unlocked</h4>
        <p style="margin: 6px 0;">Please coordinate pickup before <strong>${escapeHtml(formatDateTime(res.listing.pickup_deadline))}</strong>:</p>
        <div><strong>Contact Person:</strong> ${escapeHtml(contact.contact_name)}</div>
        <div><strong>Phone:</strong> <a href="tel:${escapeHtml(contact.contact_phone)}">${escapeHtml(contact.contact_phone)}</a></div>
        <div><strong>Email:</strong> ${escapeHtml(contact.email)}</div>
        <div><strong>Exact Address:</strong> ${escapeHtml(contact.pickup_address)}</div>
        ${contact.contact_details ? `<div><strong>Instructions:</strong> ${escapeHtml(contact.contact_details)}</div>` : ""}
      </div>
      <button type="button" class="btn btn-primary btn-block" style="margin-top: 16px;" onclick="closeListingModal(); switchToMyClaims();">
        View in My Claimed Food
      </button>
    `;

    await loadAvailableFood();
  } catch (err) {
    showToast(err.message, "error");
    if (btn) btn.disabled = false;
    await loadAvailableFood();
  }
}

async function loadMyClaims() {
  const grid = document.getElementById("myClaimsGrid");
  try {
    const data = await apiRequest("/api/claims/mine");
    const claims = data.claims || [];

    if (claims.length === 0) {
      grid.innerHTML = `<div class="empty-state" style="grid-column: 1 / -1;">You have not claimed any food listings yet.</div>`;
      return;
    }

    grid.innerHTML = claims
      .map((item) => {
        const contact = item.giver_contact || {};
        return `
          <article class="food-card">
            <div class="food-card-media">
              <img src="${escapeHtml(item.image_url)}" alt="${escapeHtml(item.food_name)}" />
              <div class="card-badges-top">
                ${renderDietaryBadge(item.dietary_type)}
                ${renderPricingBadge(item.pricing_type, item.price)}
              </div>
            </div>
            <div class="food-card-body">
              <div class="food-card-meta-row">
                ${renderStatusBadge(item.status)}
                <span>${escapeHtml(item.category)}</span>
              </div>
              <h3 class="food-card-title">${escapeHtml(item.food_name)}</h3>
              <ul class="food-details-list">
                <li><strong>Meals:</strong> ${escapeHtml(item.meals_count)} (${escapeHtml(item.quantity)})</li>
                <li><strong>Deadline:</strong> ${escapeHtml(formatDateTime(item.pickup_deadline))}</li>
              </ul>
              <div class="contact-reveal-box">
                <h4>📞 Giver Contact Information</h4>
                <div><strong>Name:</strong> ${escapeHtml(contact.contact_name)}</div>
                <div><strong>Phone:</strong> <a href="tel:${escapeHtml(contact.contact_phone)}">${escapeHtml(contact.contact_phone)}</a></div>
                <div><strong>Address:</strong> ${escapeHtml(contact.pickup_address)}</div>
                ${contact.contact_details ? `<div><strong>Notes:</strong> ${escapeHtml(contact.contact_details)}</div>` : ""}
              </div>
            </div>
          </article>`;
      })
      .join("");
  } catch (err) {
    grid.innerHTML = `<div class="empty-state" style="grid-column: 1 / -1;">Error loading claims: ${escapeHtml(err.message)}</div>`;
  }
}

function switchToBrowse() {
  document.getElementById("tabBrowseBtn").classList.add("active");
  document.getElementById("tabMyClaimsBtn").classList.remove("active");
  document.getElementById("browseSection").style.display = "block";
  document.getElementById("myClaimsSection").style.display = "none";
  loadAvailableFood();
}

function switchToMyClaims() {
  document.getElementById("tabMyClaimsBtn").classList.add("active");
  document.getElementById("tabBrowseBtn").classList.remove("active");
  document.getElementById("myClaimsSection").style.display = "block";
  document.getElementById("browseSection").style.display = "none";
  loadMyClaims();
}

document.addEventListener("DOMContentLoaded", () => {
  loadAvailableFood();

  document.getElementById("tabBrowseBtn").addEventListener("click", switchToBrowse);
  document.getElementById("tabMyClaimsBtn").addEventListener("click", switchToMyClaims);

  document.getElementById("filterForm").addEventListener("submit", (e) => {
    e.preventDefault();
    loadAvailableFood();
  });

  document.getElementById("resetFiltersBtn").addEventListener("click", () => {
    document.getElementById("filterForm").reset();
    loadAvailableFood();
  });

  document.getElementById("closeModalBtn").addEventListener("click", closeListingModal);
  document.getElementById("listingModal").addEventListener("click", (e) => {
    if (e.target.id === "listingModal") closeListingModal();
  });
});
