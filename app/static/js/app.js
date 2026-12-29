/**
 * Shared frontend helpers for FoodShare:
 * - Toast notifications
 * - Safe HTML escaping (prevents XSS)
 * - API fetch wrapper
 * - Mobile navbar toggle & logout button handler
 */

function showToast(message, type = "success") {
  const container = document.getElementById("toastContainer");
  if (!container) return;

  const toast = document.createElement("div");
  toast.className = `toast ${type === "error" ? "error" : ""}`;
  toast.textContent = message;
  container.appendChild(toast);

  setTimeout(() => {
    toast.remove();
  }, 4500);
}

function escapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

async function apiRequest(url, options = {}) {
  const response = await fetch(url, options);
  let data = {};
  try {
    data = await response.json();
  } catch (_err) {
    data = {};
  }

  if (!response.ok) {
    throw new Error(data.error || `Request failed (${response.status})`);
  }
  return data;
}

function formatDateTime(isoString) {
  if (!isoString) return "";
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return isoString;
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function getTimeRemainingText(isoString) {
  const deadline = new Date(isoString);
  const diffMs = deadline.getTime() - Date.now();
  if (diffMs <= 0) return "Expired";
  const totalMinutes = Math.floor(diffMs / 60000);
  const hours = Math.floor(totalMinutes / 60);
  const mins = totalMinutes % 60;
  if (hours >= 24) {
    const days = Math.floor(hours / 24);
    return `${days}d ${hours % 24}h left`;
  }
  if (hours > 0) return `${hours}h ${mins}m left`;
  return `${mins}m left`;
}

function renderStatusBadge(status) {
  const labels = {
    available: "Available",
    claimed: "Claimed",
    completed: "Picked Up",
    expired: "Expired",
  };
  const label = labels[status] || status;
  return `<span class="badge badge-${escapeHtml(status)}">${escapeHtml(label)}</span>`;
}

function renderDietaryBadge(dietaryType) {
  const isVeg = dietaryType === "veg";
  const label = isVeg ? "Veg" : "Non-Veg";
  return `<span class="badge badge-${isVeg ? "veg" : "non-veg"}">${isVeg ? "🟢" : "🔴"} ${label}</span>`;
}

function renderPricingBadge(pricingType, price) {
  if (pricingType === "low-price") {
    return `<span class="badge badge-low-price">Low Price · $${Number(price).toFixed(2)}</span>`;
  }
  return `<span class="badge badge-free">Free Donation</span>`;
}

document.addEventListener("DOMContentLoaded", () => {
  const navToggle = document.getElementById("navToggle");
  const navLinks = document.getElementById("navLinks");
  if (navToggle && navLinks) {
    navToggle.addEventListener("click", () => {
      const open = navLinks.classList.toggle("open");
      navToggle.setAttribute("aria-expanded", String(open));
    });
  }

  const logoutBtn = document.getElementById("logoutBtn");
  if (logoutBtn) {
    logoutBtn.addEventListener("click", async () => {
      try {
        await apiRequest("/api/auth/logout", { method: "POST" });
        window.location.href = "/";
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  }
});
