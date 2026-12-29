/**
 * Food Giver Dashboard logic:
 * - Pre-fills sensible cooking and pickup deadline timestamps
 * - Handles image preview, pricing toggle, safety validation, and posting
 * - Displays giver listings, claim status, receiver contact info, and pickup confirmation
 */

let allGiverListings = [];
let currentStatusFilter = "all";

function toLocalDatetimeInputValue(date) {
  const offsetMs = date.getTimezoneOffset() * 60000;
  return new Date(date.getTime() - offsetMs).toISOString().slice(0, 16);
}

function setDefaultDateInputs() {
  const now = new Date();
  const fourHoursLater = new Date(now.getTime() + 4 * 60 * 60 * 1000);
  const cookedEl = document.getElementById("cookedAt");
  const deadlineEl = document.getElementById("pickupDeadline");
  if (cookedEl) cookedEl.value = toLocalDatetimeInputValue(now);
  if (deadlineEl) deadlineEl.value = toLocalDatetimeInputValue(fourHoursLater);
}

async function loadGiverDashboard() {
  try {
    const [listingsRes, analyticsRes] = await Promise.all([
      apiRequest("/api/listings/mine"),
      apiRequest("/api/analytics"),
    ]);

    allGiverListings = listingsRes.listings || [];
    const myStats = analyticsRes.my_stats || {};
    document.getElementById("statPosted").textContent = myStats.listings_posted ?? allGiverListings.length;
    document.getElementById("statActive").textContent = myStats.active_listings ?? 0;
    document.getElementById("statMeals").textContent = myStats.meals_offered ?? 0;
    document.getElementById("statCompleted").textContent = myStats.pickups_completed ?? 0;

    renderGiverListings();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderGiverListings() {
  const grid = document.getElementById("giverListingsGrid");
  const filtered =
    currentStatusFilter === "all"
      ? allGiverListings
      : allGiverListings.filter((item) => item.status === currentStatusFilter);

  if (filtered.length === 0) {
    grid.innerHTML = `<div class="empty-state" style="grid-column: 1 / -1;">No listings found under "${escapeHtml(currentStatusFilter)}".</div>`;
    return;
  }

  grid.innerHTML = filtered
    .map((item) => {
      let claimHtml = "";
      if (item.claim && item.claim.receiver) {
        const rec = item.claim.receiver;
        claimHtml = `
          <div class="contact-reveal-box">
            <h4>🤝 Claimed by ${escapeHtml(rec.organization_name)} (${escapeHtml(rec.organization_type)})</h4>
            <div><strong>Contact:</strong> ${escapeHtml(rec.full_name)} · <a href="tel:${escapeHtml(rec.phone)}">${escapeHtml(rec.phone)}</a></div>
            <div><strong>Email:</strong> ${escapeHtml(rec.email)}</div>
            ${item.claim.notes ? `<div><strong>Receiver Note:</strong> ${escapeHtml(item.claim.notes)}</div>` : ""}
          </div>`;
      }

      let actionButtons = "";
      if (item.status === "claimed") {
        actionButtons = `
          <button type="button" class="btn btn-primary btn-sm btn-block" onclick="confirmPickup(${item.id})">
            ✓ Confirm Successful Pickup
          </button>`;
      } else if (item.status === "available" || item.status === "expired") {
        actionButtons = `
          <button type="button" class="btn btn-danger btn-sm btn-block" onclick="deleteListing(${item.id})">
            Delete Listing
          </button>`;
      }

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
            <p class="food-card-desc">${escapeHtml(item.description)}</p>
            <ul class="food-details-list">
              <li><strong>Meals:</strong> ${escapeHtml(item.meals_count)} (${escapeHtml(item.quantity)})</li>
              <li><strong>Deadline:</strong> ${escapeHtml(formatDateTime(item.pickup_deadline))} (${escapeHtml(getTimeRemainingText(item.pickup_deadline))})</li>
              <li><strong>Location:</strong> ${escapeHtml(item.pickup_location)}</li>
            </ul>
            ${claimHtml}
            <div class="food-card-footer" style="margin-top: 14px;">
              ${actionButtons}
            </div>
          </div>
        </article>`;
    })
    .join("");
}

async function confirmPickup(listingId) {
  try {
    const res = await apiRequest(`/api/listings/${listingId}/complete`, { method: "POST" });
    showToast(res.message);
    await loadGiverDashboard();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function deleteListing(listingId) {
  try {
    const res = await apiRequest(`/api/listings/${listingId}`, { method: "DELETE" });
    showToast(res.message);
    await loadGiverDashboard();
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", () => {
  setDefaultDateInputs();
  loadGiverDashboard();

  const pricingType = document.getElementById("pricingType");
  const priceGroup = document.getElementById("priceGroup");
  const priceInput = document.getElementById("priceInput");

  pricingType.addEventListener("change", () => {
    const isPaid = pricingType.value === "low-price";
    priceGroup.style.display = isPaid ? "flex" : "none";
    priceInput.required = isPaid;
    if (!isPaid) priceInput.value = "";
  });

  const foodImage = document.getElementById("foodImage");
  const previewBox = document.getElementById("imagePreviewBox");
  const previewImg = document.getElementById("imagePreview");
  foodImage.addEventListener("change", () => {
    const file = foodImage.files && foodImage.files[0];
    if (!file) {
      previewBox.style.display = "none";
      return;
    }
    const reader = new FileReader();
    reader.onload = (e) => {
      previewImg.src = e.target.result;
      previewBox.style.display = "block";
    };
    reader.readAsDataURL(file);
  });

  document.querySelectorAll("#giverStatusFilter .pill-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#giverStatusFilter .pill-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      currentStatusFilter = btn.dataset.status;
      renderGiverListings();
    });
  });

  const postForm = document.getElementById("postFoodForm");
  postForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!document.getElementById("safetyConfirmed").checked) {
      showToast("Please confirm the food safety checklist before posting.", "error");
      return;
    }

    const submitBtn = document.getElementById("postSubmitBtn");
    submitBtn.disabled = true;

    try {
      const formData = new FormData(postForm);
      // Convert local datetime inputs to UTC ISO strings so backend deadline checks are timezone-safe
      const cookedLocal = document.getElementById("cookedAt").value;
      const deadlineLocal = document.getElementById("pickupDeadline").value;
      formData.set("cooked_at", new Date(cookedLocal).toISOString());
      formData.set("pickup_deadline", new Date(deadlineLocal).toISOString());
      formData.set("safety_confirmed", "true");

      const res = await apiRequest("/api/listings", {
        method: "POST",
        body: formData,
      });

      showToast(res.message);
      postForm.reset();
      priceGroup.style.display = "none";
      previewBox.style.display = "none";
      setDefaultDateInputs();
      await loadGiverDashboard();
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      submitBtn.disabled = false;
    }
  });
});
