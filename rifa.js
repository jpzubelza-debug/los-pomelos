const grid = document.getElementById("number-grid");
const loadStatus = document.getElementById("load-status");
const search = document.getElementById("number-search");
const selected = new Set();
let ticketState = [];
let sellerState = [];
let price = 4000;
let refreshTimer;

const formatNumber = number => String(number).padStart(3, "0");
const formatMoney = amount => new Intl.NumberFormat("es-AR", {
  style: "currency",
  currency: "ARS",
  maximumFractionDigits: 0
}).format(amount);

async function request(path, options) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "No se pudo completar la solicitud.");
  return data;
}

function renderNumbers() {
  const query = search.value.replace(/\D/g, "");
  const ticketsByNumber = new Map(ticketState.map(ticket => [ticket.number, ticket]));
  const fragment = document.createDocumentFragment();
  for (let number = 1; number <= 500; number += 1) {
    const ticket = ticketsByNumber.get(formatNumber(number));
    if (!ticket) continue;
    const button = document.createElement("button");
    const available = ticket.status === "Disponible";
    button.type = "button";
    button.className = `number status-${ticket.status}`;
    button.textContent = formatNumber(number);
    button.disabled = !available;
    button.setAttribute("aria-label", `Número ${formatNumber(number)}: ${ticket.status.toLowerCase()}`);
    button.setAttribute("aria-pressed", String(selected.has(number)));
    button.hidden = Boolean(query && !formatNumber(number).includes(query));
    button.addEventListener("click", () => {
      if (selected.has(number)) selected.delete(number);
      else selected.add(number);
      updateSelection();
      button.setAttribute("aria-pressed", String(selected.has(number)));
    });
    fragment.appendChild(button);
  }
  grid.replaceChildren(fragment);
  document.getElementById("available-count").textContent =
    ticketState.filter(ticket => ticket.status === "Disponible").length;
  document.getElementById("ticket-price").textContent = formatMoney(price);
}

function renderSellers() {
  const select = document.getElementById("seller-select");
  const selectedId = select.value;
  const placeholder = document.createElement("option");
  placeholder.value = "";
  placeholder.textContent = sellerState.length ? "Elegí quién te atiende" : "Todavía no hay vendedores";
  placeholder.disabled = sellerState.length > 0;
  const options = sellerState.map(seller => {
    const option = document.createElement("option");
    option.value = seller.id;
    option.textContent = seller.name;
    return option;
  });
  select.replaceChildren(placeholder, ...options);
  select.value = sellerState.some(seller => seller.id === selectedId) ? selectedId : "";
  select.disabled = sellerState.length === 0;
  document.getElementById("reserve-button").disabled = selected.size === 0 || !select.value;
}

function updateSelection() {
  const numbers = [...selected].sort((a, b) => a - b);
  document.getElementById("selected-count").textContent = numbers.length;
  document.getElementById("selected-list").textContent = numbers.length
    ? numbers.map(formatNumber).join(", ")
    : "Todavía no seleccionaste ningún número.";
  document.getElementById("selected-total").textContent = formatMoney(numbers.length * price);
  document.getElementById("reserve-button").disabled =
    numbers.length === 0 || !document.getElementById("seller-select").value;
}

async function refreshAvailability() {
  try {
    const state = await request("/api/public/state");
    ticketState = state.tickets;
    sellerState = state.sellers;
    price = state.price;
    const [year, month, day] = state.drawDate.split("-");
    const drawDate = new Date(`${state.drawDate}T12:00:00`);
    const weekday = new Intl.DateTimeFormat("es-AR", { weekday: "long" }).format(drawDate);
    document.getElementById("draw-date").textContent = `${weekday} ${day}/${month}/${year}`;
    const ticketByNumber = new Map(ticketState.map(ticket => [ticket.number, ticket]));
    const unavailableSelection = [...selected].filter(number => ticketByNumber.get(number)?.status !== "Disponible");
    unavailableSelection.forEach(number => selected.delete(number));
    renderNumbers();
    renderSellers();
    loadStatus.classList.remove("error");
    loadStatus.textContent = unavailableSelection.length
      ? `Los números ${unavailableSelection.map(formatNumber).join(", ")} ya no están disponibles. Actualizamos la grilla.`
      : "Disponibilidad actualizada.";
    updateSelection();
  } catch (error) {
    loadStatus.classList.add("error");
    loadStatus.textContent = `No pudimos cargar los números. ${error.message}`;
  }
}

search.addEventListener("input", renderNumbers);

document.getElementById("reservation-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = document.getElementById("reserve-button");
  const result = document.getElementById("result");
  const formData = new FormData(form);
  button.disabled = true;
  button.textContent = "Reservando…";
  result.hidden = true;
  try {
    const reservation = await request("/api/reservations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        numbers: [...selected].sort((a, b) => a - b).map(formatNumber),
        sellerId: formData.get("sellerId"),
        name: formData.get("name"),
        surname: formData.get("surname"),
        phone: formData.get("phone")
      })
    });
    selected.clear();
    form.reset();
    await refreshAvailability();
    updateSelection();
    result.replaceChildren();
    result.classList.remove("error");
    result.append(
      document.createTextNode(
        `¡Listo! Reservamos ${reservation.numbers.join(", ")}. Total: ${formatMoney(reservation.amount)}. Contactá a ${reservation.sellerName} para coordinar el pago. `
      )
    );
    const whatsapp = document.createElement("a");
    whatsapp.href = reservation.whatsappUrl;
    whatsapp.target = "_blank";
    whatsapp.rel = "noopener noreferrer";
    whatsapp.textContent = "Continuar por WhatsApp para coordinar el pago";
    result.append(whatsapp);
    result.hidden = false;
  } catch (error) {
    result.textContent = error.message;
    result.classList.add("error");
    result.hidden = false;
    await refreshAvailability();
  } finally {
    button.textContent = "Reservar por WhatsApp";
    button.disabled = selected.size === 0;
  }
});

document.getElementById("seller-select").addEventListener("change", updateSelection);
refreshAvailability();
refreshTimer = window.setInterval(refreshAvailability, 20000);
window.addEventListener("pagehide", () => window.clearInterval(refreshTimer), { once: true });
