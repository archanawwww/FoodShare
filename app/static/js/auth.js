/**
 * Authentication page logic: handles Login, Registration, and Role switching.
 */

document.addEventListener("DOMContentLoaded", () => {
  const loginTabBtn = document.getElementById("loginTabBtn");
  const registerTabBtn = document.getElementById("registerTabBtn");
  const loginForm = document.getElementById("loginForm");
  const registerForm = document.getElementById("registerForm");
  const regRoleInput = document.getElementById("regRole");
  const regOrgTypeSelect = document.getElementById("regOrgType");
  const roleOptions = document.querySelectorAll(".role-option");

  function switchMode(mode) {
    const isRegister = mode === "register";
    loginTabBtn.classList.toggle("active", !isRegister);
    registerTabBtn.classList.toggle("active", isRegister);
    loginForm.style.display = isRegister ? "none" : "block";
    registerForm.style.display = isRegister ? "block" : "none";
  }

  function setRole(role) {
    regRoleInput.value = role;
    roleOptions.forEach((btn) => {
      btn.classList.toggle("selected", btn.dataset.role === role);
    });

    const orgList = (window.FOODSHARE_ORG_TYPES && window.FOODSHARE_ORG_TYPES[role]) || [];
    regOrgTypeSelect.innerHTML = orgList
      .map((item) => `<option value="${escapeHtml(item)}">${escapeHtml(item)}</option>`)
      .join("");
  }

  loginTabBtn.addEventListener("click", () => switchMode("login"));
  registerTabBtn.addEventListener("click", () => switchMode("register"));

  roleOptions.forEach((btn) => {
    btn.addEventListener("click", () => setRole(btn.dataset.role));
  });

  // Read optional query parameters (?mode=register&role=receiver)
  const params = new URLSearchParams(window.location.search);
  const initialMode = params.get("mode") === "register" ? "register" : "login";
  const initialRole = params.get("role") === "receiver" ? "receiver" : "giver";
  switchMode(initialMode);
  setRole(initialRole);

  loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("loginSubmitBtn");
    btn.disabled = true;

    try {
      const data = await apiRequest("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: document.getElementById("loginEmail").value.trim(),
          password: document.getElementById("loginPassword").value,
        }),
      });
      showToast("Welcome back!");
      window.location.href =
        data.user.role === "giver" ? "/dashboard/giver" : "/dashboard/receiver";
    } catch (err) {
      showToast(err.message, "error");
      btn.disabled = false;
    }
  });

  registerForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("regSubmitBtn");
    btn.disabled = true;

    try {
      const data = await apiRequest("/api/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          role: regRoleInput.value,
          organization_type: regOrgTypeSelect.value,
          organization_name: document.getElementById("regOrgName").value.trim(),
          full_name: document.getElementById("regFullName").value.trim(),
          phone: document.getElementById("regPhone").value.trim(),
          email: document.getElementById("regEmail").value.trim(),
          address: document.getElementById("regAddress").value.trim(),
          password: document.getElementById("regPassword").value,
        }),
      });
      showToast("Account created! Redirecting to your dashboard...");
      window.location.href =
        data.user.role === "giver" ? "/dashboard/giver" : "/dashboard/receiver";
    } catch (err) {
      showToast(err.message, "error");
      btn.disabled = false;
    }
  });
});
