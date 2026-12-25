const printSheet = document.getElementById("available-print-sheet");
const printPages = document.getElementById("print-pages");

function closePrintSheet() {
  document.body.classList.remove("printing");
  printSheet.hidden = true;
  printPages.replaceChildren();
}

function createPrintPage({
  subtitle,
  headers,
  rows,
  tickets,
  warning,
  label,
  pageNumber,
  pageCount,
  packet
}) {
  const page = document.createElement("section");
  page.className = `print-page${packet ? " print-packet-page" : ""}${tickets ? " print-public-grid" : ""}`;

  const watermark = document.createElement("img");
  watermark.className = "print-watermark";
  watermark.src = "img/hero-pomelo.png";
  watermark.alt = "";
  watermark.setAttribute("aria-hidden", "true");

  const content = document.createElement("div");
  content.className = "print-content";

  const confetti = document.createElement("div");
  confetti.className = "print-confetti";
  confetti.setAttribute("aria-hidden", "true");
  for (let index = 0; index < 5; index += 1) confetti.append(document.createElement("i"));

  const header = document.createElement("header");
  header.className = "print-header";
  const logo = document.createElement("img");
  logo.className = "print-logo";
  logo.src = "img/logo-script.png";
  logo.alt = "Comparsa Los Pomelos";
  const mascot = document.createElement("img");
  mascot.className = "print-mascot";
  mascot.src = "img/hero-pomelo.png";
  mascot.alt = "Mascota principal de la comparsa";
  const carnivalMark = document.createElement("img");
  carnivalMark.className = "print-carnival-mark";
  carnivalMark.src = "img/simbolo-jujuy-color.jpg";
  carnivalMark.alt = "Símbolo del carnaval jujeño";
  const title = document.createElement("div");
  title.className = "print-title";
  const eyebrow = document.createElement("p");
  eyebrow.className = "print-eyebrow";
  eyebrow.textContent = "Agrupación Los Pomelos · 10 años de carnaval";
  const heading = document.createElement("h1");
  heading.textContent = "Gran Rifa Verano 2027";
  const subtitleText = document.createElement("p");
  subtitleText.textContent = subtitle;
  title.append(eyebrow, heading, subtitleText);
  const price = document.createElement("div");
  price.className = "print-price";
  price.append(document.createTextNode("$4.000"));
  const priceLabel = document.createElement("span");
  priceLabel.textContent = "por número";
  price.append(priceLabel);
  header.append(logo, mascot, carnivalMark, title, price);

  const details = document.createElement("div");
  details.className = "print-details";
  const draw = document.createElement("span");
  draw.textContent = "Sorteo · 15/01/2027 por TikTok";
  const detail = document.createElement("span");
  detail.textContent = tickets
    ? label
    : packet
    ? `${label} · Planilla ${pageNumber} de ${pageCount}`
    : `${label} · ${new Intl.DateTimeFormat("es-AR", {
      dateStyle: "short",
      timeStyle: "short"
    }).format(new Date())}`;
  details.append(draw, detail);

  const note = document.createElement("p");
  note.className = "print-warning";
  note.textContent = warning;

  const statusLegend = document.createElement("ul");
  statusLegend.className = "print-status-legend";
  const numberGrid = document.createElement("div");
  numberGrid.className = "print-number-grid";
  if (tickets) {
    const statusLabels = {
      Disponible: "Disponible",
      Asignado: "Asignado a venta presencial",
      Reservado: "Reservado · pago a verificar",
      Vendido: "Vendido · efectivo",
      Pagado: "Pagado · transferencia verificada"
    };
    const counts = new Map();
    tickets.forEach(ticket => counts.set(ticket.status, (counts.get(ticket.status) || 0) + 1));
    Object.entries(statusLabels).forEach(([status, text]) => {
      const item = document.createElement("li");
      const swatch = document.createElement("i");
      swatch.className = `print-status-swatch status-${status}`;
      const labelText = document.createElement("span");
      labelText.textContent = `${text} (${counts.get(status) || 0})`;
      item.append(swatch, labelText);
      statusLegend.append(item);
    });
    tickets.forEach(ticket => {
      const number = document.createElement("span");
      number.className = `print-number status-${ticket.status}`;
      number.textContent = ticket.number;
      number.setAttribute("aria-label", `${ticket.number}: ${statusLabels[ticket.status] || ticket.status}`);
      numberGrid.append(number);
    });
  }

  const table = document.createElement("table");
  table.className = "print-table";
  if (headers.length === 5) table.classList.add("print-sales-table");
  table.style.width = "100%";
  table.style.tableLayout = "fixed";
  if (headers.length === 5) {
    const columnGroup = document.createElement("colgroup");
    ["9%", "31%", "14%", "18%", "28%"].forEach(width => {
      const column = document.createElement("col");
      column.style.width = width;
      columnGroup.append(column);
    });
    table.append(columnGroup);
  }
  const tableHead = document.createElement("thead");
  const headerRow = document.createElement("tr");
  headers.forEach(text => {
    const cell = document.createElement("th");
    cell.textContent = text;
    headerRow.append(cell);
  });
  tableHead.append(headerRow);
  const tableBody = document.createElement("tbody");
  rows.forEach(values => {
    const row = document.createElement("tr");
    values.forEach(text => {
      const cell = document.createElement("td");
      cell.textContent = text;
      row.append(cell);
    });
    tableBody.append(row);
  });
  table.append(tableHead, tableBody);

  content.append(confetti, header, details, note);
  if (tickets) {
    content.append(statusLegend, numberGrid);
  } else {
    content.append(table);
  }
  const artWatermarks = document.createElement("div");
  artWatermarks.className = "print-art-watermarks";
  artWatermarks.setAttribute("aria-hidden", "true");
  [
    ["simbolo-jujuy-acuarela.jpg", "watermark-watercolor"],
    ["simbolo-jujuy-diablo-hojas.jpg", "watermark-leaves"],
    ["simbolo-jujuy-diablo-rojo.jpg", "watermark-red"]
  ].forEach(([file, style]) => {
    const image = document.createElement("img");
    image.className = `print-art-watermark ${style}`;
    image.src = `img/${file}`;
    image.alt = "";
    artWatermarks.append(image);
  });
  page.append(watermark, artWatermarks, content);
  return page;
}

async function showPrintSheet({ subtitle, headers, rows, pages, tickets, warning, packet = false, label }) {
  const printData = pages || [rows];
  const pageCount = printData.length;
  const fragment = document.createDocumentFragment();
  printData.forEach((pageRows, index) => {
    fragment.append(createPrintPage({
      subtitle,
      headers,
      rows: pageRows,
      tickets,
      warning,
      label,
      pageNumber: index + 1,
      pageCount,
      packet
    }));
  });
  printPages.replaceChildren(fragment);
  printSheet.hidden = false;
  document.body.classList.add("printing");
  const images = [...printSheet.querySelectorAll("img")];
  try {
    await Promise.all(images.map(image => image.decode()));
    await document.fonts.ready;
  } catch (error) {
    closePrintSheet();
    throw error;
  }
  window.print();
}

const publicPrintButton = document.getElementById("print-available");
if (publicPrintButton) {
  publicPrintButton.addEventListener("click", async () => {
    const printStatus = document.getElementById("print-status");
    publicPrintButton.disabled = true;
    printStatus.textContent = "Actualizando disponibilidad y preparando la tabla…";
    printStatus.classList.remove("error");
    try {
      const response = await fetch("/api/public/state", { cache: "no-store" });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "No se pudo obtener la disponibilidad actual.");
      if (!Array.isArray(data.tickets)) throw new Error("La respuesta de disponibilidad no tiene el formato esperado.");
      const allTickets = data.tickets.sort((a, b) => Number(a.number) - Number(b.number));
      if (
        allTickets.length !== 500
        || allTickets.some((ticket, index) => ticket.number !== String(index + 1).padStart(3, "0"))
      ) {
        throw new Error("La disponibilidad no contiene los 500 números en el formato esperado.");
      }
      const available = allTickets.filter(ticket => ticket.status === "Disponible").length;
      await showPrintSheet({
        subtitle: "Grilla completa de números · información de disponibilidad",
        headers: [],
        rows: [],
        tickets: allTickets,
        warning: "Los colores indican el estado actual. Verificá la disponibilidad en la web antes de elegir o reservar.",
        label: `${available} disponibles · ${500 - available} no disponibles`
      });
      printStatus.textContent = "Preparada una hoja con los 500 números. Elegí «Guardar como PDF» en el diálogo de impresión.";
    } catch (error) {
      printStatus.textContent = error.message;
      printStatus.classList.add("error");
    } finally {
      publicPrintButton.disabled = false;
    }
  });
}

window.printAllocation = async allocationId => {
  const printStatus = document.getElementById("allocation-message");
  try {
    const response = await fetch(
      `/api/admin/allocations/${encodeURIComponent(allocationId)}/print`,
      { cache: "no-store" }
    );
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "No se pudo cargar el rango asignado.");
    if (!Array.isArray(data.numbers)) throw new Error("La respuesta del rango no tiene el formato esperado.");
    const allocation = data.allocation;
    if (allocation.type === "flyer-packet" && !Array.isArray(data.pages)) {
      throw new Error("La respuesta del paquete no tiene el formato esperado.");
    }
    await showPrintSheet({
      subtitle: allocation.type === "flyer-packet"
        ? `Planillas de venta presencial · ${allocation.sellerName}`
        : `Planilla de venta presencial · ${allocation.sellerName}`,
      headers: ["N.º", "Nombre y apellido", "DNI", "Teléfono", "Domicilio"],
      rows: data.numbers.map(number => [number, "", "", "", ""]),
      pages: data.pages?.map(page => page.map(number => [number, "", "", "", ""])),
      warning: allocation.type === "flyer-packet"
        ? "Anotá los datos del comprador al concretar la venta. Verificá y actualizá el estado del número con administración."
        : `Rango ${allocation.start}–${allocation.end}. Copia estática: al terminar, informá las ventas a administración.`,
      packet: allocation.type === "flyer-packet",
      label: `Vendedor/a: ${allocation.sellerName}`
    });
    printStatus.textContent = "En el diálogo de impresión, elegí «Guardar como PDF».";
  } catch (error) {
    printStatus.textContent = error.message;
    printStatus.classList.add("error");
  }
};

document.getElementById("close-print-sheet")?.addEventListener("click", closePrintSheet);
window.addEventListener("afterprint", closePrintSheet);
