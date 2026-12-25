const loginPanel = document.getElementById("login-panel");
const dashboard = document.getElementById("dashboard");
const rowsContainer = document.getElementById("ticket-rows");
const message = document.getElementById("message");
let tickets = [];
let sellers = [];
let currentRole = "";
let allocationPreview = null;
let flyerPacketPreview = null;

const formatNumber = number => String(number).padStart(3, "0");
const money = amount => new Intl.NumberFormat("es-AR", {
  style: "currency",
  currency: "ARS",
  maximumFractionDigits: 0
}).format(amount);

async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...options.headers
    }
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "No se pudo completar la solicitud.");
  return data;
}

function showMessage(element, text, isError = false) {
  element.textContent = text;
  element.classList.toggle("error", isError);
}

async function loadLoginSellers() {
  const data = await request("/api/public/state");
  const select = document.getElementById("login-seller");
  const options = data.sellers.map(seller => {
    const option = document.createElement("option");
    option.value = seller.id;
    option.textContent = seller.name;
    return option;
  });
  select.replaceChildren(...options);
}

async function checkSession() {
  try {
    const state = await request("/api/session");
    loginPanel.hidden = state.authenticated;
    dashboard.hidden = !state.authenticated;
    if (!state.authenticated) return;
    currentRole = state.role;
    const isAdmin = currentRole === "admin";
    document.getElementById("dashboard-title").textContent = isAdmin ? "Ventas de la rifa" : "Mis ventas";
    document.getElementById("dashboard-description").textContent = isAdmin
      ? "Reservado: pago a verificar · Pagado: transferencia verificada · Vendido: pago en efectivo."
      : "Consultá el estado de los números asignados a tu cuenta. Solo administración puede acceder a otras ventas.";
    document.getElementById("seller-management").hidden = !isAdmin;
    document.getElementById("allocations-panel").hidden = !isAdmin;
    document.getElementById("conflicts-panel").hidden = !isAdmin;
    document.getElementById("admin-controls").hidden = !isAdmin;
    document.getElementById("seller-column").hidden = !isAdmin;
    await loadTickets();
  } catch (error) {
    loginPanel.hidden = false;
    dashboard.hidden = true;
    showMessage(document.querySelector("#login-panel > p:not(.eyebrow)"), error.message, true);
  }
}

async function loadTickets() {
  try {
    const endpoint = currentRole === "admin" ? "/api/admin/tickets" : "/api/seller/tickets";
    const data = await request(endpoint);
    tickets = data.tickets;
    if (currentRole === "admin") {
      const [conflictData, sellerData, allocationData] = await Promise.all([
        request("/api/admin/conflicts"),
        request("/api/admin/sellers"),
        request("/api/admin/allocations")
      ]);
      sellers = sellerData.sellers;
      renderSellers();
      renderConflicts(conflictData.conflicts);
      renderAllocations(allocationData.allocations);
    }
    renderMetrics();
    renderRows();
    showMessage(message, "Cambios sincronizados.");
  } catch (error) {
    if (error.message.includes("sesión")) {
      loginPanel.hidden = false;
      dashboard.hidden = true;
    }
    showMessage(message, error.message, true);
  }
}

function renderMetrics() {
  const count = status => tickets.filter(ticket => ticket.status === status).length;
  const paid = count("Pagado");
  const cash = count("Vendido");
  const pending = count("Reservado");
  const available = count("Disponible");
  const active = paid + cash;
  const soldPercentage = tickets.length
    ? (active / tickets.length * 100).toLocaleString("es-AR", { maximumFractionDigits: 1 })
    : "0";
  const cards = currentRole === "admin"
    ? [
      ["Disponibles", available, "var(--green)"],
      ["Asignados a vendedores", count("Asignado"), "var(--magenta)"],
      ["Reservados · a verificar", pending, "var(--yellow)"],
      ["Pagados · transferencia", paid, "#8fb0ff"],
      ["Vendidos · efectivo", cash, "var(--green)"],
      ["Recaudación cobrada", money((paid + cash) * 4000), "var(--yellow)"],
      ["Pendiente de cobro", money(pending * 4000), "var(--magenta)"],
      ["Porcentaje vendido", `${soldPercentage}%`, "var(--ink)"],
      ["Recaudación potencial", money(500 * 4000), "var(--yellow)"]
    ]
    : [
      ["Mis números", tickets.length, "var(--ink)"],
      ["Reservados · a verificar", pending, "var(--yellow)"],
      ["Pagados · transferencia", paid, "#8fb0ff"],
      ["Vendidos · efectivo", cash, "var(--green)"],
      ["Recaudación cobrada", money((paid + cash) * 4000), "var(--yellow)"],
      ["Pendiente de cobro", money(pending * 4000), "var(--magenta)"]
    ];
  const metrics = document.getElementById("metrics");
  metrics.replaceChildren(...cards.map(([label, value, color]) => {
    const card = document.createElement("div");
    card.className = "metric";
    const title = document.createElement("span");
    title.textContent = label;
    const strong = document.createElement("strong");
    strong.style.color = color;
    strong.textContent = value;
    card.append(title, strong);
    return card;
  }));
}

function renderConflicts(conflicts) {
  const panel = document.getElementById("conflicts-panel");
  const list = document.getElementById("conflict-list");
  const pending = conflicts.filter(conflict => !conflict.acknowledgedAt);
  panel.hidden = pending.length === 0;
  list.replaceChildren(...pending.map(conflict => {
    const item = document.createElement("li");
    const detail = document.createElement("span");
    detail.className = "conflict-detail";
    const time = new Date(conflict.createdAt).toLocaleString("es-AR");
    detail.textContent =
      `${time} · ${conflict.name} ${conflict.surname} (${conflict.phone}) pidió ${conflict.requestedNumbers.join(", ")}; ya no disponibles: ${conflict.unavailableNumbers.join(", ")}.`;
    const acknowledge = document.createElement("button");
    acknowledge.type = "button";
    acknowledge.className = "button secondary";
    acknowledge.textContent = "Marcar revisado";
    acknowledge.addEventListener("click", async () => {
      acknowledge.disabled = true;
      try {
        await request(`/api/admin/conflicts/${conflict.id}`, {
          method: "PATCH",
          body: JSON.stringify({ acknowledged: true })
        });
        await loadTickets();
      } catch (error) {
        acknowledge.disabled = false;
        showMessage(message, error.message, true);
      }
    });
    item.append(detail, acknowledge);
    return item;
  }));
}

function sellerOption(seller, selectedId) {
  const option = document.createElement("option");
  option.value = seller.id;
  option.textContent = `${seller.name}${seller.active ? "" : " (inactivo)"}`;
  option.selected = seller.id === selectedId;
  return option;
}

function renderSellers() {
  const list = document.getElementById("seller-list");
  const fragment = document.createDocumentFragment();
  for (const seller of sellers) {
    const form = document.createElement("form");
    form.className = "seller-row";
    form.dataset.sellerId = seller.id;
    for (const [key, label, value, type] of [
      ["name", "Nombre", seller.name, "text"],
      ["phone", "WhatsApp", seller.phone, "tel"]
    ]) {
      const field = document.createElement("label");
      field.textContent = label;
      const input = document.createElement("input");
      input.name = key;
      input.type = type;
      input.value = value;
      input.required = true;
      if (key === "name") input.maxLength = 100;
      field.append(input);
      form.append(field);
    }
    const passwordField = document.createElement("label");
    passwordField.textContent = "Nueva contraseña (opcional)";
    const passwordInput = document.createElement("input");
    passwordInput.name = "password";
    passwordInput.type = "password";
    passwordInput.minLength = 12;
    passwordInput.autocomplete = "new-password";
    passwordField.append(passwordInput);
    form.append(passwordField);
    const activeLabel = document.createElement("label");
    activeLabel.className = "active-label";
    const activeInput = document.createElement("input");
    activeInput.name = "active";
    activeInput.type = "checkbox";
    activeInput.checked = seller.active;
    activeLabel.append(activeInput, document.createTextNode(seller.active ? "Activa" : "Inactiva"));
    form.append(activeLabel);
    const save = document.createElement("button");
    save.type = "submit";
    save.className = "button secondary";
    save.textContent = "Guardar";
    form.append(save);
    form.addEventListener("submit", saveSeller);
    fragment.append(form);
  }
  list.replaceChildren(fragment);
  renderAllocationSellerOptions();
}

function renderAllocationSellerOptions() {
  const activeSellers = sellers.filter(seller => seller.active);
  for (const id of ["allocation-seller", "flyer-packet-seller"]) {
    const select = document.getElementById(id);
    if (!select) continue;
    const selectedId = select.value;
    const placeholder = document.createElement("option");
    placeholder.value = "";
    placeholder.textContent = activeSellers.length ? "Elegí vendedor/a" : "No hay vendedores activos";
    placeholder.disabled = activeSellers.length > 0;
    select.replaceChildren(placeholder, ...activeSellers.map(seller => {
      const option = document.createElement("option");
      option.value = seller.id;
      option.textContent = seller.name;
      return option;
    }));
    select.value = activeSellers.some(seller => seller.id === selectedId) ? selectedId : "";
  }
}

function renderAllocations(allocations) {
  const list = document.getElementById("allocation-list");
  const fragment = document.createDocumentFragment();
  for (const allocation of allocations) {
    const row = document.createElement("article");
    row.className = "allocation-row";
    const details = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = allocation.isFlyerPacket
      ? `${allocation.sellerName} · Paquete de 25 planillas`
      : `${allocation.sellerName} · ${allocation.start}–${allocation.end}`;
    const summary = document.createElement("p");
    summary.textContent =
      `${allocation.availableNumbers.length} asignados sin vender · ${allocation.soldCount} vendidos · ${allocation.pendingCount} reservados` +
      (allocation.isFlyerPacket ? ` · ${allocation.printPageCount} planillas para reimprimir` : "");
    details.append(title, summary);

    const print = document.createElement("button");
    print.type = "button";
    print.className = "button secondary";
    print.textContent = allocation.isFlyerPacket
      ? `Imprimir paquete (${allocation.printPageCount} planillas)`
      : "Imprimir planilla";
    print.disabled = allocation.availableNumbers.length === 0;
    print.addEventListener("click", () => window.printAllocation(allocation.id));

    const release = document.createElement("button");
    release.type = "button";
    release.className = "button secondary";
    release.textContent = "Devolver disponibles";
    release.disabled = allocation.availableNumbers.length === 0;
    release.addEventListener("click", async () => {
      if (!window.confirm(`¿Devolver ${allocation.availableNumbers.length} números sin vender al stock disponible?`)) return;
      release.disabled = true;
      try {
        const result = await request(`/api/admin/allocations/${encodeURIComponent(allocation.id)}/release`, {
          method: "POST",
          body: "{}"
        });
        await loadTickets();
        showMessage(
          document.getElementById("allocation-message"),
          `${result.releasedNumbers.length} números devueltos a disponibles.`
        );
      } catch (error) {
        release.disabled = false;
        showMessage(document.getElementById("allocation-message"), error.message, true);
      }
    });

    row.append(details, print, release);
    fragment.append(row);
  }
  list.replaceChildren(fragment);
}

async function saveSeller(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const formData = new FormData(form);
  const payload = {
    name: formData.get("name"),
    phone: formData.get("phone"),
    active: formData.has("active")
  };
  if (formData.get("password")) payload.password = formData.get("password");
  const button = form.querySelector("button");
  button.disabled = true;
  try {
    await request(`/api/admin/sellers/${form.dataset.sellerId}`, {
      method: "PATCH",
      body: JSON.stringify(payload)
    });
    await loadTickets();
    showMessage(document.getElementById("seller-message"), "Vendedor actualizado.");
  } catch (error) {
    showMessage(document.getElementById("seller-message"), error.message, true);
  } finally {
    button.disabled = false;
  }
}

function addInput(row, key, value, label, type = "text") {
  const cell = document.createElement("td");
  const input = document.createElement("input");
  input.name = key;
  input.type = type;
  input.value = value || "";
  input.setAttribute("aria-label", `${label}, número ${formatNumber(row.dataset.number)}`);
  if (key === "soldAt") input.max = new Date().toISOString().slice(0, 10);
  cell.appendChild(input);
  row.appendChild(cell);
}

function addSellerSelect(row, ticket) {
  const cell = document.createElement("td");
  const select = document.createElement("select");
  select.name = "sellerId";
  select.setAttribute("aria-label", `Vendedor, número ${formatNumber(ticket.number)}`);
  const unassigned = document.createElement("option");
  unassigned.value = "";
  unassigned.textContent = "Seleccionar vendedor";
  unassigned.selected = !ticket.sellerId;
  select.append(unassigned);
  for (const seller of sellers) select.append(sellerOption(seller, ticket.sellerId));
  cell.append(select);
  row.append(cell);
}

function renderRows() {
  const query = currentRole === "admin"
    ? document.getElementById("search").value.trim().toLocaleLowerCase("es")
    : "";
  const statusFilter = currentRole === "admin" ? document.getElementById("status-filter").value : "";
  const fragment = document.createDocumentFragment();
  let visibleCount = 0;
  for (const ticket of tickets) {
    const searchable = [
      formatNumber(ticket.number), ticket.name, ticket.surname, ticket.phone, ticket.sellerName, ticket.seller, ticket.proof, ticket.notes
    ].join(" ").toLocaleLowerCase("es");
    if ((query && !searchable.includes(query)) || (statusFilter && ticket.status !== statusFilter)) continue;
    visibleCount += 1;
    const row = document.createElement("tr");
    row.dataset.number = ticket.number;
    row.dataset.status = ticket.status;
    const numberCell = document.createElement("td");
    numberCell.textContent = formatNumber(ticket.number);
    row.appendChild(numberCell);

    const statusCell = document.createElement("td");
    const status = document.createElement("select");
    status.name = "status";
    status.setAttribute("aria-label", `Estado, número ${formatNumber(ticket.number)}`);
    const statusOptions = ticket.status === "Asignado"
      ? ["Asignado", "Reservado", "Vendido", "Pagado"]
      : ["Disponible", "Reservado", "Vendido", "Pagado"];
    for (const optionText of statusOptions) {
      const option = document.createElement("option");
      option.value = optionText;
      option.textContent = optionText;
      option.selected = ticket.status === optionText;
      status.appendChild(option);
    }
    statusCell.appendChild(status);
    row.appendChild(statusCell);

    addInput(row, "name", ticket.name, "Nombre");
    addInput(row, "surname", ticket.surname, "Apellido");
    addInput(row, "phone", ticket.phone, "Teléfono", "tel");
    addInput(row, "soldAt", ticket.soldAt, "Fecha de venta", "date");
    addInput(row, "proof", ticket.proof, "Comprobante");
    if (currentRole === "admin") addSellerSelect(row, ticket);
    addInput(row, "notes", ticket.notes, "Observaciones");

    const actionCell = document.createElement("td");
    const save = document.createElement("button");
    save.type = "button";
    save.className = "button";
    save.textContent = "Guardar";
    save.addEventListener("click", () => saveTicket(row));
    actionCell.appendChild(save);
    row.appendChild(actionCell);
    fragment.appendChild(row);
  }
  rowsContainer.replaceChildren(fragment);
  document.getElementById("row-count").textContent = currentRole === "admin"
    ? `Mostrando ${visibleCount} de ${tickets.length} números.`
    : `Mostrando ${visibleCount} números asignados a tu cuenta.`;
}

async function saveTicket(row) {
  const number = row.dataset.number;
  const save = row.querySelector("button");
  const payload = Object.fromEntries([...row.querySelectorAll("input, select")].map(input => [input.name, input.value]));
  const endpoint = currentRole === "admin" ? `/api/admin/tickets/${number}` : `/api/seller/tickets/${number}`;
  save.disabled = true;
  save.textContent = "Guardando…";
  try {
    await request(endpoint, { method: "PATCH", body: JSON.stringify(payload) });
    await loadTickets();
    showMessage(message, `Número ${formatNumber(number)} actualizado.`);
  } catch (error) {
    showMessage(message, error.message, true);
  } finally {
    save.disabled = false;
    save.textContent = "Guardar";
  }
}

document.getElementById("login-role").addEventListener("change", event => {
  const isSeller = event.currentTarget.value === "seller";
  document.getElementById("login-seller-field").hidden = !isSeller;
  document.getElementById("login-seller").required = isSeller;
});

document.getElementById("login-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector("button");
  const formData = new FormData(form);
  const payload = {
    role: formData.get("role"),
    password: formData.get("password")
  };
  if (payload.role === "seller") payload.sellerId = formData.get("sellerId");
  button.disabled = true;
  try {
    await request("/api/login", { method: "POST", body: JSON.stringify(payload) });
    form.reset();
    document.getElementById("login-seller-field").hidden = true;
    await checkSession();
  } catch (error) {
    showMessage(document.querySelector("#login-panel > p:not(.eyebrow)"), error.message, true);
  } finally {
    button.disabled = false;
  }
});

document.getElementById("seller-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const formData = new FormData(form);
  const button = form.querySelector("button");
  button.disabled = true;
  try {
    await request("/api/admin/sellers", {
      method: "POST",
      body: JSON.stringify({
        name: formData.get("name"),
        phone: formData.get("phone"),
        password: formData.get("password")
      })
    });
    form.reset();
    await loadLoginSellers();
    await loadTickets();
    showMessage(document.getElementById("seller-message"), "Vendedor creado. Compartí su contraseña inicial por un canal privado.");
  } catch (error) {
    showMessage(document.getElementById("seller-message"), error.message, true);
  } finally {
    button.disabled = false;
  }
});

function clearAllocationPreview() {
  allocationPreview = null;
  document.getElementById("allocation-preview").hidden = true;
}

document.getElementById("allocation-form").addEventListener("input", clearAllocationPreview);
document.getElementById("allocation-form").addEventListener("change", clearAllocationPreview);
document.getElementById("allocation-form").addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector("button");
  const start = Number(document.getElementById("allocation-start").value);
  const end = Number(document.getElementById("allocation-end").value);
  button.disabled = true;
  clearAllocationPreview();
  try {
    const preview = await request("/api/admin/allocations/preview", {
      method: "POST",
      body: JSON.stringify({
        sellerId: document.getElementById("allocation-seller").value,
        start,
        end
      })
    });
    allocationPreview = preview;
    const skipped = preview.unavailable.length;
    document.getElementById("allocation-preview-summary").textContent =
      `${preview.seller.name} · rango ${preview.start}–${preview.end}: ${preview.numbers.length} disponibles para asignar` +
      (skipped ? `; ${skipped} ya están ocupados y no se modificarán.` : ".");
    document.getElementById("allocation-confirm").disabled = preview.numbers.length === 0;
    document.getElementById("allocation-preview").hidden = false;
    showMessage(
      document.getElementById("allocation-message"),
      preview.numbers.length ? "Revisá el resumen y confirmá la asignación." : "No hay números disponibles en ese rango.",
      preview.numbers.length === 0
    );
  } catch (error) {
    showMessage(document.getElementById("allocation-message"), error.message, true);
  } finally {
    button.disabled = false;
  }
});

document.getElementById("allocation-confirm").addEventListener("click", async event => {
  if (!allocationPreview || !allocationPreview.numbers.length) return;
  const button = event.currentTarget;
  button.disabled = true;
  try {
    const result = await request("/api/admin/allocations", {
      method: "POST",
      body: JSON.stringify({
        sellerId: allocationPreview.seller.id,
        start: Number(allocationPreview.start),
        end: Number(allocationPreview.end),
        numbers: allocationPreview.numbers
      })
    });
    allocationPreview = null;
    document.getElementById("allocation-preview").hidden = true;
    await loadTickets();
    showMessage(
      document.getElementById("allocation-message"),
      `Asignados ${result.allocation.numbers.length} números a ${result.allocation.sellerName}.`
    );
  } catch (error) {
    clearAllocationPreview();
    showMessage(document.getElementById("allocation-message"), error.message, true);
    await loadTickets();
  } finally {
    button.disabled = false;
  }
});

function clearFlyerPacketPreview() {
  flyerPacketPreview = null;
  document.getElementById("flyer-packet-preview").hidden = true;
}

document.getElementById("flyer-packet-form").addEventListener("input", clearFlyerPacketPreview);
document.getElementById("flyer-packet-form").addEventListener("change", clearFlyerPacketPreview);
document.getElementById("flyer-packet-form").addEventListener("submit", async event => {
  event.preventDefault();
  const button = event.currentTarget.querySelector("button");
  button.disabled = true;
  clearFlyerPacketPreview();
  try {
    const preview = await request("/api/admin/allocations/random-packet/preview", {
      method: "POST",
      body: JSON.stringify({
        sellerId: document.getElementById("flyer-packet-seller").value
      })
    });
    flyerPacketPreview = preview;
    const summary = document.getElementById("flyer-packet-preview-summary");
    summary.textContent = preview.ready
      ? `${preview.seller.name}: están disponibles los 500 números. Se dividirán al azar en 25 planillas de 20.`
      : `Hay ${preview.availableCount} números disponibles y ${preview.unavailableCount} ocupados. Para generar el paquete completo, primero deben estar libres los 500.`;
    document.getElementById("flyer-packet-confirm").disabled = !preview.ready;
    document.getElementById("flyer-packet-preview").hidden = false;
    showMessage(
      document.getElementById("flyer-packet-message"),
      preview.ready
        ? "Confirmá para asignar el paquete y bloquearlo para reservas online."
        : "No se asignó ningún número.",
      !preview.ready
    );
  } catch (error) {
    showMessage(document.getElementById("flyer-packet-message"), error.message, true);
  } finally {
    button.disabled = false;
  }
});

document.getElementById("flyer-packet-confirm").addEventListener("click", async event => {
  if (!flyerPacketPreview || !flyerPacketPreview.ready) return;
  if (!window.confirm(
    `¿Asignar los 500 números a ${flyerPacketPreview.seller.name}? ` +
    "Quedarán bloqueados para reservas online hasta que se vendan o administración los libere."
  )) return;
  const button = event.currentTarget;
  button.disabled = true;
  try {
    const result = await request("/api/admin/allocations/random-packet", {
      method: "POST",
      body: JSON.stringify({ sellerId: flyerPacketPreview.seller.id })
    });
    flyerPacketPreview = null;
    document.getElementById("flyer-packet-preview").hidden = true;
    await loadTickets();
    showMessage(
      document.getElementById("flyer-packet-message"),
      `Paquete creado: ${result.allocation.numbers.length} números asignados en 25 planillas para ${result.allocation.sellerName}.`
    );
  } catch (error) {
    clearFlyerPacketPreview();
    showMessage(document.getElementById("flyer-packet-message"), error.message, true);
    await loadTickets();
  } finally {
    button.disabled = false;
  }
});

document.getElementById("logout-button").addEventListener("click", async () => {
  try {
    await request("/api/logout", { method: "POST", body: "{}" });
    currentRole = "";
    tickets = [];
    dashboard.hidden = true;
    loginPanel.hidden = false;
    showMessage(message, "");
  } catch (error) {
    showMessage(message, error.message, true);
  }
});

document.getElementById("search").addEventListener("input", renderRows);
document.getElementById("status-filter").addEventListener("change", renderRows);
document.getElementById("export-button").addEventListener("click", () => {
  const columns = ["number", "status", "name", "surname", "phone", "soldAt", "proof", "sellerName", "notes"];
  const quote = value => {
    let text = String(value ?? "");
    if (/^[\s]*[=+\-@]/.test(text)) text = `'${text}`;
    return `"${text.replaceAll('"', '""')}"`;
  };
  const csv = [
    columns.join(";"),
    ...tickets.map(ticket => columns.map(column => quote(ticket[column])).join(";"))
  ].join("\r\n");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8" }));
  link.download = `rifa-los-pomelos-${currentRole === "admin" ? "ventas" : "mis-ventas"}.csv`;
  link.click();
  URL.revokeObjectURL(link.href);
});

document.getElementById("login-role").value = "admin";
document.getElementById("login-role").dispatchEvent(new Event("change"));
loadLoginSellers().catch(error => {
  showMessage(document.querySelector("#login-panel > p:not(.eyebrow)"), error.message, true);
});
checkSession();
