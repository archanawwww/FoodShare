/**
 * Analytics page logic: renders platform KPIs, category distribution chart, and history table.
 */

async function loadAnalytics() {
  try {
    const [stats, historyData] = await Promise.all([
      apiRequest("/api/analytics"),
      apiRequest("/api/history"),
    ]);

    document.getElementById("metricMealsDonated").textContent = stats.total_meals_donated;
    document.getElementById("metricMealsClaimed").textContent = stats.total_meals_claimed;
    document.getElementById("metricTotalListings").textContent = stats.total_food_listings;
    document.getElementById("metricActiveDonations").textContent = stats.active_donations;
    document.getElementById("metricExpiredListings").textContent = stats.expired_listings;
    document.getElementById("metricMealsCompleted").textContent = stats.total_meals_completed;

    const categories = stats.donations_by_category || [];
    const maxMeals = Math.max(1, ...categories.map((c) => c.meals_count));

    const chartEl = document.getElementById("categoryChart");
    chartEl.innerHTML = categories
      .map((cat) => {
        const widthPct = Math.round((cat.meals_count / maxMeals) * 100);
        return `
          <div class="chart-row">
            <div style="font-weight: 600;">${escapeHtml(cat.category)}</div>
            <div class="chart-track">
              <div class="chart-fill" style="width: ${widthPct}%;"></div>
            </div>
            <div style="text-align: right; font-size: 0.88rem; color: var(--text-muted);">
              <strong>${escapeHtml(cat.meals_count)}</strong> meals (${escapeHtml(cat.listings_count)})
            </div>
          </div>`;
      })
      .join("");

    const historyItems = historyData.history || [];
    const tbody = document.getElementById("historyTableBody");
    if (historyItems.length === 0) {
      tbody.innerHTML = `<tr><td colspan="6" style="color: var(--text-muted);">No completed pickups recorded yet.</td></tr>`;
      return;
    }

    tbody.innerHTML = historyItems
      .map(
        (entry) => `
        <tr>
          <td><strong>${escapeHtml(entry.food_name)}</strong></td>
          <td>${escapeHtml(entry.category)}</td>
          <td>${escapeHtml(entry.meals_count)}</td>
          <td>${escapeHtml(entry.giver_name)}</td>
          <td>${escapeHtml(entry.receiver_name)}</td>
          <td>${escapeHtml(formatDateTime(entry.completed_at))}</td>
        </tr>`
      )
      .join("");
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", () => {
  loadAnalytics();
  document.getElementById("refreshAnalyticsBtn").addEventListener("click", loadAnalytics);
});
