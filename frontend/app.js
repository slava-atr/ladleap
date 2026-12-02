const state = {
  products: [],
  portionPrices: {},
  plans: [],
  selectedPlanId: null,
  plan: null,
  serverUnavailable: false,
};

const $ = (selector) => document.querySelector(selector);

const themeButtons = document.querySelectorAll("[data-set-theme]");

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  themeButtons.forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.setTheme === theme));
  });
}

try {
  applyTheme(localStorage.getItem("ladleap-theme") === "light" ? "light" : "dark");
} catch {
  applyTheme("dark");
}

themeButtons.forEach((button) => {
  button.addEventListener("click", () => {
    const theme = button.dataset.setTheme;
    applyTheme(theme);
    try {
      localStorage.setItem("ladleap-theme", theme);
    } catch {
      // The current page can still switch themes when storage is unavailable.
    }
  });
});

async function apiRequest(url, options = {}) {
  let response;
  try {
    response = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
  } catch (_error) {
    throw new Error("Не удалось связаться с сервером.");
  }

  let body = null;
  const text = await response.text();
  if (text) {
    try {
      body = JSON.parse(text);
    } catch (_error) {
      body = text;
    }
  }

  if (!response.ok) {
    const error = new Error(detailMessage(body) || `Ошибка сервера (${response.status})`);
    error.status = response.status;
    error.body = body;
    throw error;
  }
  return body;
}

function detailMessage(body) {
  if (!body) return "";
  if (typeof body === "string") return body;
  if (typeof body.detail === "string") return body.detail;
  if (Array.isArray(body.detail)) {
    return body.detail.map((item) => item.msg || JSON.stringify(item)).join("; ");
  }
  if (body.detail && typeof body.detail === "object") {
    return body.detail.message || body.detail.msg || "";
  }
  return body.message || "";
}

function detailCode(body) {
  return body && body.detail && typeof body.detail === "object" ? body.detail.code : "";
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function productName(productId) {
  return state.products.find((product) => product.product_id === productId)?.name || productId;
}

function productUnit(productId) {
  return state.products.find((product) => product.product_id === productId)?.unit || "";
}

function renderProductOptions() {
  const html = state.products.map((product) => `
    <label>
      <input type="checkbox" name="product" value="${escapeHtml(product.product_id)}">
      ${escapeHtml(product.name)}
    </label>
  `).join("");
  $("#pantry-options").innerHTML = html;
  $("#exclude-options").innerHTML = html;
  $("#pantry-status").textContent = state.products.length ? "" : "Продукты не загружены";
  $("#exclude-status").textContent = state.products.length ? "" : "Продукты не загружены";
}

async function loadInitial() {
  $("#global-status").textContent = "Загружаем сохранённые планы";
  $("#create-submit").disabled = true;
  $("#pantry-status").textContent = "Загружаем продукты";
  $("#exclude-status").textContent = "Загружаем продукты";

  const [productsResult, planResult, pricesResult] = await Promise.allSettled([
    apiRequest("/api/products"),
    apiRequest("/api/plans"),
    apiRequest("/api/recipes"),
  ]);

  state.portionPrices = pricesResult.status === "fulfilled" ? pricesResult.value : {};

  if (productsResult.status === "fulfilled") {
    state.products = productsResult.value;
    renderProductOptions();
  } else {
    showServerUnavailable();
  }

  if (planResult.status === "fulfilled") {
    state.plans = planResult.value;
    selectSavedPlan(state.plans[0]?.id);
  } else {
    showServerUnavailable();
  }

  if (productsResult.status === "fulfilled" && planResult.status === "fulfilled") {
    $("#global-status").textContent = state.plans.length ? "" : "Сохранённых планов пока нет";
  }
  $("#create-submit").disabled = false;
  $("#catalog-toggle").disabled = false;
  $("#combinations-toggle").disabled = false;
  $("#sides-toggle").disabled = false;
}

function showServerUnavailable() {
  state.serverUnavailable = true;
  $("#global-status").innerHTML = `
    Сервер недоступен. Попробуйте обновить страницу
    <button id="retry-load" class="button" type="button">Повторить загрузку</button>
  `;
  $("#retry-load").addEventListener("click", () => window.location.reload());
  $("#create-submit").disabled = false;
}

const weekdays = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"];
const planDays = Array.from(document.querySelectorAll(".plan-day"));

planDays.forEach((field, index) => {
  const select = field.querySelector("select");
  weekdays.forEach((weekday) => {
    select.add(new Option(weekday, weekday.toLowerCase()));
  });
  select.selectedIndex = index;
});

function setMode(mode) {
  planDays.forEach((field, index) => {
    const visible = index < Number(mode);
    field.hidden = !visible;
    field.querySelector("select").disabled = !visible;
    const minutes = field.querySelector("input");
    minutes.disabled = !visible;
    minutes.required = visible;
  });
  clearCreateErrors();
}

document.querySelectorAll('input[name="mode"]').forEach((radio) => {
  radio.addEventListener("change", (event) => setMode(event.target.value));
});
setMode($('input[name="mode"]:checked').value);

function selectedIds(containerSelector) {
  return Array.from(document.querySelectorAll(`${containerSelector} input:checked`)).map((input) => input.value);
}

function positiveInteger(value) {
  return /^\d+$/.test(value) && Number(value) > 0;
}

$("#create-form").addEventListener("submit", async (event) => {
  event.preventDefault();

  const budget = $("#budget").value.trim();
  if (Number(budget) === 67) {
    window.location.assign("./homyak.webp");
    return;
  }

  clearCreateErrors();
  let valid = true;

  if (!/^\d+$/.test(budget) || !Number.isSafeInteger(Number(budget))) {
    $("#budget-error").textContent = "Введите целое число от 0";
    valid = false;
  }
  const selectedDays = new Set();
  const days = planDays.filter((field) => !field.hidden).map((field) => {
    const weekday = field.querySelector("select");
    const minutes = field.querySelector("input");
    const day = weekday.value;
    const value = minutes.value.trim();
    if (selectedDays.has(day)) {
      $(`#${weekday.id}-error`).textContent = "Выберите другой день недели";
      valid = false;
    }
    selectedDays.add(day);
    if (!positiveInteger(value)) {
      $(`#${minutes.id}-error`).textContent = "Введите целое положительное число";
      valid = false;
    }
    return { day, max_minutes: Number(value) };
  });

  if (!valid) {
    $("#create-error").textContent = "Исправьте ошибки в форме";
    return;
  }

  const submit = $("#create-submit");
  submit.disabled = true;
  submit.textContent = "Собираем план";
  $("#create-error").textContent = "";

  const request = {
    budget_rub: Number(budget),
    days,
    exclude: selectedIds("#exclude-options"),
    pantry: selectedIds("#pantry-options"),
  };

  try {
    const saved = await apiRequest("/api/plans", {
      method: "POST",
      body: JSON.stringify(request),
    });
    state.plans.unshift(saved);
    state.serverUnavailable = false;
    $("#global-status").textContent = "";
    selectSavedPlan(saved.id);
    $("#saved-title").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    showCreateError(error);
  } finally {
    submit.disabled = false;
    submit.textContent = "Собрать план";
  }
});

function clearCreateErrors() {
  document.querySelectorAll(".field-error").forEach((element) => { element.textContent = ""; });
  $("#create-error").textContent = "";
}

function showCreateError(error) {
  if (error.status === 422) {
    if (detailCode(error.body) === "no_feasible_plan") {
      $("#create-error").textContent = detailMessage(error.body);
    } else {
      $("#create-error").textContent = detailMessage(error.body) || "Проверьте данные формы";
    }
  } else {
    $("#create-error").textContent = "Не удалось связаться с сервером. Последний сохранённый план доступен";
  }
}

function shoppingHtml(shopping, total) {
  const items = shopping.map((item) => `
    <li>
      <strong>${escapeHtml(productName(item.product_id))}</strong>
      <span>Нужно: ${escapeHtml(item.needed)} ${escapeHtml(productUnit(item.product_id))}</span>
      <span>Упаковок: ${escapeHtml(item.packs)}</span>
      <span>За упаковку: ${escapeHtml(item.subtotal_rub / item.packs)} ₽</span>
      <span>За все упаковки: ${escapeHtml(item.subtotal_rub)} ₽</span>
    </li>
  `).join("");
  return `
    <h3>Корзина</h3>
    <p class="price-note">Учебные цены и упаковки</p>
    <ul class="shopping-list">${items}</ul>
    <p class="shopping-total">Итого: ${escapeHtml(total)} ₽</p>
  `;
}

const mealPhotoOrder = [
  "beans-rice", "egg-vegetables", "vegetable-rice", "vegetable-couscous",
  null, "buckwheat-egg", "tomato-pasta", "tuna-toast",
  "chickpea-salad", "lentil-soup", "mushroom-buckwheat", null,
  "chicken-bulgur", "spinach-pasta", "carrot-egg-rice", "cabbage-beans",
  "navy-pasta", "cream-chicken", "stewed-beef-liver", "tomato-meatballs",
  "stuffed-peppers", "beef-patties", null, null,
  "side:rice", "side:buckwheat", "side:pasta", "side:mash", "side:fried-potatoes", "side:stewed-vegetables",
  "side:couscous", "side:barley", "side:lentils", "side:bulgur",
];

function mealPhotoHtml(meal) {
  const photoId = meal.side_id ? `side:${meal.side_id}` : meal.recipe_id?.split("--")[0];
  const columns = 6;
  const rows = 6;
  const index = mealPhotoOrder.indexOf(photoId);
  if (index < 0) return "";
  const x = (index % columns) * 100 / (columns - 1);
  const y = Math.floor(index / columns) * 100 / (rows - 1);
  return `<div class="meal-photo" role="img" aria-label="${escapeHtml(meal.title)}"
    style="background-position: ${x}% ${y}%"></div>`;
}

function portionPriceHtml(meal) {
  const price = state.portionPrices[meal.recipe_id];
  return Number.isFinite(price)
    ? `<span>≈ ${escapeHtml(price)} ₽ за порцию</span>`
    : "";
}

function renderPlanOptions() {
  const options = state.plans.map(({ id: planId, number = planId, plan }) => {
    const days = plan.meals.map((meal) => meal.day).join(", ");
    return new Option(`План №${number} · ${days} · ${plan.total_rub} ₽`, planId);
  });
  $("#saved-plan-select").replaceChildren(...options);
  $("#saved-plan-select").value = String(state.selectedPlanId);
}

function selectSavedPlan(id) {
  const selected = state.plans.find((entry) => entry.id === id);
  state.selectedPlanId = selected?.id ?? null;
  state.plan = selected?.plan ?? null;
  renderPlanOptions();
  $("#saved-plan").hidden = !selected;
  if (selected) {
    renderSavedPlan();
  } else {
    $("#day-cards").replaceChildren();
    $("#shopping").replaceChildren();
  }
}

$("#saved-plan-select").addEventListener("change", (event) => {
  selectSavedPlan(Number(event.currentTarget.value));
});

$("#delete-plan").addEventListener("click", async (event) => {
  const selected = state.plans.find((entry) => entry.id === state.selectedPlanId);
  if (!selected || !window.confirm(`Удалить план №${selected.number ?? selected.id}?`)) return;
  const id = selected.id;
  const button = event.currentTarget;
  button.disabled = true;
  try {
    await apiRequest(`/api/plans/${id}`, { method: "DELETE" });
    state.plans = state.plans.filter((entry) => entry.id !== id);
    selectSavedPlan(state.selectedPlanId === id ? state.plans[0]?.id : state.selectedPlanId);
    const status = state.plan ? $("#plan-status") : $("#global-status");
    status.textContent = "План удалён";
  } catch (error) {
    $("#plan-status").textContent = `Не удалось удалить план. ${error.message}`;
  } finally {
    button.disabled = false;
  }
});

function bindCatalogToggle(buttonId, panelId, containerId, statusId, url, openLabel) {
  $(buttonId).addEventListener("click", async (event) => {
    const button = event.currentTarget;
    const panel = $(panelId);
    panel.hidden = !panel.hidden;
    button.setAttribute("aria-expanded", String(!panel.hidden));
    button.textContent = panel.hidden ? openLabel : "Скрыть каталог";
    const container = $(containerId);
    if (panel.hidden || container.hasChildNodes()) return;

    const status = $(statusId);
    button.disabled = true;
    status.textContent = "Загружаем рецепты";
    try {
      const recipes = await apiRequest(url);
      container.innerHTML = recipes.map((recipe) => `
        <article class="day-card">
          ${recipe.main_id
            ? `<h3>${escapeHtml(recipe.title)}</h3>${mealDishesHtml(recipe)}`
            : `${mealPhotoHtml(recipe)}<h3>${escapeHtml(recipe.title)}</h3>`}
          <div class="meal-meta meal-summary"><span>${escapeHtml(recipe.minutes)} мин</span><span>≈ ${escapeHtml(recipe.portion_price_rub)} ₽ за порцию</span></div>
          ${recipe.side_options?.length
            ? `<p class="side-note">Гарниры в подборе: ${escapeHtml(recipe.side_options.join(", "))}</p>`
            : sideSuggestionHtml(recipe)}
          <details>
            <summary>Ингредиенты и рецепт</summary>
            <ul>${Object.entries(recipe.ingredients).map(([id, amount]) => `
              <li>${escapeHtml(productName(id))} — ${escapeHtml(amount)} ${escapeHtml(productUnit(id))}</li>
            `).join("")}</ul>
            <ol>${recipe.steps.map((step) => `<li>${escapeHtml(step)}</li>`).join("")}</ol>
          </details>
        </article>
      `).join("");
      status.textContent = "";
    } catch (error) {
      status.textContent = `Не удалось загрузить рецепты. ${error.message}`;
    } finally {
      button.disabled = false;
    }
  });
}

bindCatalogToggle("#catalog-toggle", "#recipe-catalog", "#catalog-recipes", "#catalog-status", "/api/recipe-catalog", "Показать все рецепты");
bindCatalogToggle("#combinations-toggle", "#combination-catalog", "#combination-recipes", "#combinations-status", "/api/combination-catalog", "Показать мясо с гарниром");
bindCatalogToggle("#sides-toggle", "#side-catalog", "#side-recipes", "#sides-status", "/api/side-catalog", "Показать гарниры");

function sideSuggestionHtml(meal) {
  return meal.side_suggestion
    ? `<p class="side-note">${escapeHtml(meal.side_suggestion)}. Гарнир считается отдельно.</p>`
    : "";
}

function mealDishesHtml(meal) {
  // Saved plans identify a pairing as main--side and store both names in the title.
  const [recipeId, sideId] = meal.recipe_id.split("--");
  const [mainTitle, sideTitle] = meal.title.split(" + ");
  if (!sideId || !sideTitle) {
    return `<div class="meal-overview">
      ${mealPhotoHtml(meal)}
      <h4>${escapeHtml(meal.title)}</h4>
    </div>`;
  }

  const dishes = [
    { side_id: sideId, title: sideTitle, label: "Гарнир" },
    { recipe_id: recipeId, title: mainTitle, label: "Мясное блюдо" },
  ];
  return `<div class="meal-dishes">
    ${dishes.map((dish) => `
      <div class="meal-dish meal-overview">
        ${mealPhotoHtml(dish)}
        <div>
          <p class="meal-day">${dish.label}</p>
          <h4>${escapeHtml(dish.title)}</h4>
        </div>
      </div>
    `).join("")}
  </div>`;
}

function renderSavedPlan() {
  if (!state.plan) return;
  $("#saved-plan").hidden = false;
  $("#plan-status").textContent = "";

  $("#day-cards").innerHTML = state.plan.meals.map((meal) => `
    <article class="day-card" data-day="${escapeHtml(meal.day)}">
      <h3 class="meal-day">${escapeHtml(meal.day)}</h3>
      ${mealDishesHtml(meal)}
      <div class="meal-meta meal-summary"><span>${escapeHtml(meal.minutes)} мин</span>${portionPriceHtml(meal)}</div>
      ${sideSuggestionHtml(meal)}
      <div class="day-card-actions">
        <button class="button recipe-toggle" type="button" aria-expanded="false" aria-controls="recipe-${escapeHtml(meal.recipe_id)}-${escapeHtml(meal.day)}">Показать рецепт</button>
        <button class="button replace-toggle" type="button" aria-expanded="false">Изменить</button>
      </div>
      <ol id="recipe-${escapeHtml(meal.recipe_id)}-${escapeHtml(meal.day)}" class="recipe-steps" hidden>
        ${meal.steps.map((step) => `<li>${escapeHtml(step)}</li>`).join("")}
      </ol>
      <div class="replace-form" hidden></div>
    </article>
  `).join("");

  $("#shopping").innerHTML = shoppingHtml(state.plan.shopping, state.plan.total_rub);
  bindSavedPlanActions();
}

function bindSavedPlanActions() {
  document.querySelectorAll(".recipe-toggle").forEach((button) => {
    button.addEventListener("click", () => {
      const recipe = document.getElementById(button.getAttribute("aria-controls"));
      const isOpen = button.getAttribute("aria-expanded") === "true";
      button.setAttribute("aria-expanded", String(!isOpen));
      button.textContent = isOpen ? "Показать рецепт" : "Скрыть рецепт";
      recipe.hidden = isOpen;
    });
  });

  document.querySelectorAll(".replace-toggle").forEach((button) => {
    button.addEventListener("click", () => {
      const card = button.closest(".day-card");
      const form = card.querySelector(".replace-form");
      const isOpen = button.getAttribute("aria-expanded") === "true";
      button.setAttribute("aria-expanded", String(!isOpen));
      form.hidden = isOpen;
      if (!isOpen) openReplaceForm(card, form);
    });
  });
}

function openReplaceForm(card, container) {
  const day = card.dataset.day;
  const minutesId = `minutes-${day}-${Math.random().toString(36).slice(2, 8)}`;
  container.innerHTML = `
    <form class="replace-inner" novalidate>
      <div class="field">
        <label for="${minutesId}-day">День</label>
        <input id="${minutesId}-day" type="text" value="${escapeHtml(day)}" readonly>
      </div>
      <div class="field">
        <label for="${minutesId}">Новый лимит времени, мин</label>
        <input id="${minutesId}" name="max_minutes" type="number" inputmode="numeric" min="1" step="1" required>
        <p class="field-error" id="${minutesId}-error"></p>
      </div>
      <p class="replace-error preview-error" role="alert"></p>
      <div class="replace-actions">
        <button class="button preview-submit" type="submit">Предпросмотр</button>
        <button class="button replace-cancel" type="button">Отмена</button>
      </div>
    </form>
  `;

  const replaceForm = container.querySelector(".replace-inner");
  replaceForm.addEventListener("submit", (event) => previewReplacement(event, container, day));
  container.querySelector(".replace-cancel").addEventListener("click", () => closeReplace(card));
  container.hidden = false;
  container.querySelector("input[name='max_minutes']").focus();
}

function closeReplace(card) {
  const form = card.querySelector(".replace-form");
  form.hidden = true;
  form.innerHTML = "";
  const toggle = card.querySelector(".replace-toggle");
  toggle.setAttribute("aria-expanded", "false");
  toggle.focus();
}

async function previewReplacement(event, container, day) {
  event.preventDefault();
  const input = container.querySelector("input[name='max_minutes']");
  const error = container.querySelector(".replace-error");
  const fieldError = container.querySelector(".field-error");
  const submit = container.querySelector(".preview-submit");
  const value = input.value.trim();
  error.textContent = "";
  fieldError.textContent = "";

  if (!positiveInteger(value)) {
    fieldError.textContent = "Введите целое положительное число";
    return;
  }

  submit.disabled = true;
  submit.textContent = "Готовим предпросмотр";
  input.disabled = true;
  container.querySelector(".replace-cancel").disabled = true;

  try {
    const preview = await apiRequest(`/api/plan/preview?plan_id=${state.selectedPlanId}`, {
      method: "POST",
      body: JSON.stringify({ day, max_minutes: Number(value) }),
    });
    if (container.isConnected) renderPreview(container, preview);
  } catch (caught) {
    showPreviewError(container, caught);
  } finally {
    submit.disabled = false;
    submit.textContent = "Предпросмотр";
    input.disabled = false;
    container.querySelector(".replace-cancel").disabled = false;
  }
}

function showPreviewError(container, error) {
  const output = container.querySelector(".replace-error");
  if (error.status === 422) {
    const code = detailCode(error.body);
    if (code === "no_feasible_plan") {
      output.textContent = `Нет подходящего плана. ${detailMessage(error.body)}`;
    } else if (code === "clarification_needed") {
      output.textContent = "Уточните изменение. Укажите день и время отдельно.";
    } else {
      output.textContent = detailMessage(error.body) || "Проверьте данные замены";
    }
  } else if (error.status === 503) {
    output.textContent = "Ассистент сейчас недоступен. Воспользуйтесь ручной формой.";
  } else {
    output.textContent = "Не удалось связаться с сервером. Ручная замена не выполнена. Последний сохранённый план доступен";
  }
}

function renderPreview(container, preview) {
  container.querySelector(".replace-error").textContent = "";
  const card = container.closest(".day-card");
  const day = card.dataset.day;
  const oldMeal = state.plan.meals.find((meal) => meal.day === day);
  const newMeal = preview.meals.find((meal) => meal.day === day);
  const difference = preview.total_rub - state.plan.total_rub;
  const differenceText = difference > 0
    ? `Разница: +${difference} ₽`
    : difference < 0
      ? `Разница: ${difference} ₽`
      : "Разница: 0 ₽";

  let previewBlock = container.querySelector(".preview");
  if (!previewBlock) {
    previewBlock = document.createElement("div");
    previewBlock.className = "preview";
    container.appendChild(previewBlock);
  }

  previewBlock.innerHTML = `
    <h3>Предпросмотр замены</h3>
    <div class="preview-comparison">
      <p><strong>Было:</strong> ${escapeHtml(oldMeal.title)}, стоимость корзины ${escapeHtml(state.plan.total_rub)} ₽</p>
      <p><strong>Станет:</strong> ${escapeHtml(newMeal.title)}, время приготовления ${escapeHtml(newMeal.minutes)} мин</p>
      <p><strong>${differenceText}</strong></p>
    </div>
    <h4>Новый рецепт</h4>
    ${mealDishesHtml(newMeal)}
    <div class="meal-meta meal-summary">${portionPriceHtml(newMeal)}</div>
    ${sideSuggestionHtml(newMeal)}
    <ol>${newMeal.steps.map((step) => `<li>${escapeHtml(step)}</li>`).join("")}</ol>
    <div class="preview-shopping">
      <h4>Новая корзина</h4>
      ${shoppingHtml(preview.shopping, preview.total_rub)}
    </div>
    <p class="preview-confirm-error" role="alert"></p>
    <div class="confirm-actions">
      <button class="button confirm-submit" type="button">Подтвердить замену</button>
      <button class="button preview-cancel" type="button">Отмена</button>
    </div>
  `;

  previewBlock.querySelector(".confirm-submit").addEventListener("click", () => confirmReplacement(previewBlock, preview.proposal_id));
  previewBlock.querySelector(".preview-cancel").addEventListener("click", () => closeReplace(card));
  previewBlock.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

async function confirmReplacement(previewBlock, proposalId) {
  const id = state.selectedPlanId;
  const confirmButton = previewBlock.querySelector(".confirm-submit");
  const cancelButton = previewBlock.querySelector(".preview-cancel");
  const error = previewBlock.querySelector(".preview-confirm-error");
  confirmButton.disabled = true;
  cancelButton.disabled = true;
  confirmButton.textContent = "Сохраняем план";
  error.textContent = "";

  try {
    const plan = await apiRequest("/api/plan/confirm", {
      method: "POST",
      body: JSON.stringify({ proposal_id: proposalId }),
    });
    const saved = state.plans.find((entry) => entry.id === id);
    if (!saved) return;
    saved.plan = plan;
    if (state.selectedPlanId !== id) {
      renderPlanOptions();
      return;
    }
    selectSavedPlan(id);
    $("#plan-status").textContent = "План и корзина сохранены";
    $("#saved-title").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (caught) {
    if (caught.status === 409) {
      const card = previewBlock.closest(".day-card");
      previewBlock.innerHTML = `
        <p role="alert"><strong>Предложение устарело</strong>. План изменился после предпросмотра.</p>
      `;
      const retry = document.createElement("button");
      retry.type = "button";
      retry.className = "button";
      retry.textContent = "Повторить замену";
      retry.addEventListener("click", () => openReplaceForm(card, card.querySelector(".replace-form")));
      previewBlock.appendChild(retry);
    } else if (caught.status === 422) {
      error.textContent = `Изменения не сохранены. ${detailMessage(caught.body)}`;
    } else {
      error.textContent = "Изменения не сохранены. Не удалось связаться с сервером.";
    }
  } finally {
    confirmButton.disabled = false;
    cancelButton.disabled = false;
    confirmButton.textContent = "Подтвердить замену";
  }
}

loadInitial();
