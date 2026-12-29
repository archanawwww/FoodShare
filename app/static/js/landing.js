/**
 * Landing page script: loads live impact counters and preview food cards.
 */

document.addEventListener("DOMContentLoaded", async () => {
  try {
    const stats = await apiRequest("/api/analytics");
    document.getElementById("heroMealsDonated").textContent = stats.total_meals_donated;
    document.getElementById("heroMealsClaimed").textContent = stats.total_meals_claimed;
    document.getElementById("heroActiveDonations").textContent = stats.active_donations;
    document.getElementById("heroPickupsCompleted").textContent = stats.completed_donations;
  } catch (_err) {
    // Keep defaults of 0 if unavailable
  }

  const grid = document.getElementById("landingListingsGrid");
  if (!grid) return;

  try {
    const data = await apiRequest("/api/listings");
    const listings = (data.listings || []).slice(0, 6);

    if (listings.length === 0) {
      grid.innerHTML = `
        <div class="empty-state" style="grid-column: 1 / -1;">
          No active surplus food listings right now. Sign up as a Food Giver to share surplus meals!
        </div>`;
      return;
    }

    grid.innerHTML = listings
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
              <li><strong>Location:</strong> ${escapeHtml(item.pickup_location)}</li>
              <li><strong>Provider:</strong> ${escapeHtml(item.giver?.organization_name || "Verified Giver")} (${escapeHtml(item.giver?.organization_type || "")})</li>
            </ul>
            <div class="food-card-footer">
              <a href="/dashboard/receiver" class="btn btn-primary btn-sm btn-block">Claim in Receiver Portal</a>
            </div>
          </div>
        </article>`
      )
      .join("");
  } catch (err) {
    grid.innerHTML = `<div class="empty-state" style="grid-column: 1 / -1;">Could not load listings: ${escapeHtml(err.message)}</div>`;
  }
});
