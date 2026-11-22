const form = document.querySelector("#trial-form");
const input = document.querySelector("#trial-id");
const submitButton = document.querySelector("#submit-button");
const statusRegion = document.querySelector("#status");
const resultsRegion = document.querySelector("#results");

function escapeMarkdown(value) {
  return String(value ?? "").replaceAll("|", "\\|").replaceAll("\r\n", "\n").replaceAll("\n", "<br>");
}

function markdownTable(table) {
  if (table.format === "bullets") {
    if (!table.rows.length) return `- ${escapeMarkdown(table.emptyMessage)}`;
    return table.rows.map((row) => [
      `- ${escapeMarkdown(row.cells[0])}`,
      ...(row.children || []).map((child) => `  - ${escapeMarkdown(child)}`),
    ].join("\n")).join("\n");
  }
  if (table.format === "nested-bullets") {
    const officialTitle = table.rows.find((row) => row.kind === "official-title");
    const summary = table.rows.find((row) => row.kind === "brief-summary");
    return [
      `- **Official Title:** ${escapeMarkdown(officialTitle?.cells[1])}`,
      "- **Brief Summary:**",
      `  - ${escapeMarkdown(summary?.cells[0])}`,
    ].join("\n");
  }
  const titleRowIndex = table.rows.findIndex(
    (row) => row.kind === "metadata" && row.cells[0] === "Arm/Group Title",
  );
  const header = titleRowIndex >= 0
    ? table.rows[titleRowIndex].cells
    : table.columns.map((column, index) => column || (index === 0 ? "Field" : `Group ${index}`));
  const bodyRows = table.rows.filter((_, index) => index !== titleRowIndex);
  const rows = bodyRows.map((row) => {
    const cells = row.cells.map((cell) => escapeMarkdown(cell));
    return `| ${cells.join(" | ")} |`;
  });
  return [
    `| ${header.map(escapeMarkdown).join(" | ")} |`,
    `| ${header.map(() => "---").join(" | ")} |`,
    ...rows,
  ].join("\n");
}

function tsvTable(table) {
  if (table.format === "bullets") {
    if (!table.rows.length) return `• ${table.emptyMessage}`;
    return table.rows.map((row) => [
      `• ${String(row.cells[0] ?? "").replaceAll("\t", " ").replaceAll("\r\n", "\n")}`,
      ...(row.children || []).map((child) => `  ○ ${String(child).replaceAll("\t", " ").replaceAll("\r\n", "\n")}`),
    ].join("\n")).join("\n");
  }
  if (table.format === "nested-bullets") {
    const officialTitle = table.rows.find((row) => row.kind === "official-title");
    const summary = table.rows.find((row) => row.kind === "brief-summary");
    return [
      `• Official Title: ${String(officialTitle?.cells[1] ?? "").replaceAll("\t", " ")}`,
      "• Brief Summary:",
      `  ○ ${String(summary?.cells[0] ?? "").replaceAll("\t", " ")}`,
    ].join("\n");
  }
  const titleRowIndex = table.rows.findIndex(
    (row) => row.kind === "metadata" && row.cells[0] === "Arm/Group Title",
  );
  const bodyRows = table.rows.filter((_, index) => index !== titleRowIndex);
  return [table.rows[titleRowIndex]?.cells ?? table.columns, ...bodyRows.map((row) => row.cells)]
    .map((row) => row.map((cell) => String(cell ?? "").replaceAll("\t", " ").replaceAll("\r\n", "\n").replaceAll("\n", " ")).join("\t"))
    .join("\n");
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;")
    .replaceAll("\r\n", "\n")
    .replaceAll("\n", "<br>");
}

function formattedTableHtml(table) {
  if (table.format === "bullets") {
    const listStyle = "margin:0;padding-left:22px;font-family:Arial,sans-serif;font-size:10pt;color:#111";
    const items = table.rows.length
      ? table.rows.map((row) => {
        const children = row.children || [];
        const nestedItems = children.length
          ? `<ul style="${listStyle};list-style-type:circle">${children.map((child) => `<li>${escapeHtml(child)}</li>`).join("")}</ul>`
          : "";
        return `<li>${escapeHtml(row.cells[0])}${nestedItems}</li>`;
      })
      : [table.emptyMessage];
    return `<ul style="${listStyle}">${items.join("")}</ul>`;
  }
  if (table.format === "nested-bullets") {
    const officialTitle = table.rows.find((row) => row.kind === "official-title");
    const summary = table.rows.find((row) => row.kind === "brief-summary");
    const listStyle = "margin:0;padding-left:22px;font-family:Arial,sans-serif;font-size:10pt;color:#111";
    const nestedStyle = `${listStyle};list-style-type:circle`;
    return `<ul style="${listStyle}"><li><strong>Official Title:</strong> ${escapeHtml(officialTitle?.cells[1])}</li><li><strong>Brief Summary:</strong><ul style="${nestedStyle}"><li>${escapeHtml(summary?.cells[0])}</li></ul></li></ul>`;
  }
  const outerStyle = "border-collapse:collapse;border:1px solid #999;width:100%;table-layout:fixed;font-family:Arial,sans-serif;font-size:10pt;color:#111";
  const cellStyle = "border:1px solid #999;padding:5px 7px;text-align:left;vertical-align:middle;white-space:pre-wrap;overflow-wrap:anywhere";
  const rows = table.rows.map((row) => {
    const cells = row.cells.map((cell, index) => {
      const span = row.colspans[index] || 1;
      if (row.colspans[index] === 0) return "";
      const bold = row.kind === "section"
        || (row.kind === "metadata" && (
          index === 0 || row.cells[0] === "Arm/Group Title"
        ));
      const style = `${cellStyle}${index === 0 ? ";width:22%" : ""}${bold ? ";font-weight:bold" : ""}`;
      const colspan = span > 1 ? ` colspan="${span}"` : "";
      return `<td${colspan} style="${style}">${escapeHtml(cell)}</td>`;
    }).join("");
    return `<tr>${cells}</tr>`;
  });
  return `<table style="${outerStyle}"><tbody>${rows.join("")}</tbody></table>`;
}

async function copyFormattedTable(table, button) {
  const html = formattedTableHtml(table);
  const plainText = tsvTable(table);
  if (navigator.clipboard?.write && window.ClipboardItem) {
    await navigator.clipboard.write([
      new ClipboardItem({
        "text/html": new Blob([html], { type: "text/html" }),
        "text/plain": new Blob([plainText], { type: "text/plain" }),
      }),
    ]);
  } else {
    await navigator.clipboard.writeText(plainText);
  }
  const original = button.textContent;
  button.textContent = "Copied";
  window.setTimeout(() => { button.textContent = original; }, 1200);
}

function allMarkdown(data) {
  const blocks = [
    `# ${escapeMarkdown(data.title)}`,
    `Trial ID: ${escapeMarkdown(data.inputIdentifier)} · Source: ${escapeMarkdown(data.source)} · [Registry record](${data.sourceUrl})`,
  ];
  for (const table of data.tables) {
    blocks.push(`## ${escapeMarkdown(table.title)}\n\n${markdownTable(table)}`);
    if (table.emptyMessage && table.format !== "bullets") {
      blocks.push(`_${escapeMarkdown(table.emptyMessage)}_`);
    }
  }
  return blocks.filter(Boolean).join("\n\n");
}

function allTsv(data) {
  const blocks = [`Trial ID\t${data.inputIdentifier}`, `Source\t${data.source}`];
  for (const table of data.tables) {
    blocks.push(`# ${table.title}\n${tsvTable(table)}`);
    if (table.emptyMessage && table.format !== "bullets") blocks.push(table.emptyMessage);
  }
  return blocks.join("\n\n");
}

async function copyText(text, button) {
  const original = button.textContent;
  await navigator.clipboard.writeText(text);
  button.textContent = "Copied";
  window.setTimeout(() => { button.textContent = original; }, 1200);
}

function addButton(container, label, action) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.addEventListener("click", async () => {
    try {
      await action(button);
    } catch (error) {
      showError(`Could not copy to clipboard: ${error.message}`);
    }
  });
  container.append(button);
}

function renderTable(table) {
  const card = document.createElement("article");
  card.className = "table-card";
  const heading = document.createElement("div");
  heading.className = "table-heading";
  const title = document.createElement("h3");
  title.textContent = table.title;
  const actions = document.createElement("div");
  actions.className = "table-actions";
  const isBulletField = table.format === "bullets" || table.format === "nested-bullets";
  addButton(
    actions,
    isBulletField ? "Copy formatted bullets" : "Copy formatted table",
    (button) => copyFormattedTable(table, button),
  );
  addButton(actions, "Copy Markdown", (button) => copyText(
    [`## ${table.title}`, markdownTable(table), table.emptyMessage && table.format !== "bullets" ? `_${table.emptyMessage}_` : ""].filter(Boolean).join("\n\n"),
    button,
  ));
  addButton(
    actions,
    isBulletField ? "Copy plain text" : "Copy TSV",
    (button) => copyText(tsvTable(table), button),
  );
  heading.append(title, actions);
  card.append(heading);

  if (table.rows.length) {
    const wrapper = document.createElement("div");
    if (table.format === "bullets") {
      wrapper.className = "bullet-list-wrap";
      const list = document.createElement("ul");
      for (const row of table.rows) {
        const item = document.createElement("li");
        item.textContent = row.cells[0];
        if (row.children?.length) {
          const nestedList = document.createElement("ul");
          nestedList.style.listStyleType = "circle";
          for (const child of row.children) {
            const nestedItem = document.createElement("li");
            nestedItem.textContent = child;
            nestedList.append(nestedItem);
          }
          item.append(nestedList);
        }
        list.append(item);
      }
      wrapper.append(list);
    } else if (table.format === "nested-bullets") {
      wrapper.className = "bullet-list-wrap";
      const list = document.createElement("ul");
      const officialTitle = table.rows.find((row) => row.kind === "official-title");
      const summaryHeading = document.createElement("li");
      const officialLabel = document.createElement("strong");
      officialLabel.textContent = "Official Title:";
      summaryHeading.append(officialLabel, document.createTextNode(` ${officialTitle?.cells[1] ?? ""}`));
      list.append(summaryHeading);

      const summary = table.rows.find((row) => row.kind === "brief-summary");
      const summaryItem = document.createElement("li");
      const summaryLabel = document.createElement("strong");
      summaryLabel.textContent = "Brief Summary:";
      const nestedList = document.createElement("ul");
      nestedList.style.listStyleType = "circle";
      const summaryText = document.createElement("li");
      summaryText.textContent = summary?.cells[0] ?? "";
      nestedList.append(summaryText);
      summaryItem.append(summaryLabel, nestedList);
      list.append(summaryItem);
      wrapper.append(list);
    } else {
      wrapper.className = "table-wrap";
      const htmlTable = document.createElement("table");
      const tbody = document.createElement("tbody");
      for (const row of table.rows) {
        const tr = document.createElement("tr");
        tr.className = `table-row-${row.kind}`;
        if (row.cells[0] === "Arm/Group Title") tr.classList.add("table-row-arm-title");
        for (let index = 0; index < row.cells.length; index += 1) {
          const cell = row.cells[index];
          if (row.colspans[index] === 0) continue;
          const td = document.createElement("td");
          if (row.colspans[index] > 1) td.colSpan = row.colspans[index];
          td.textContent = cell;
          tr.append(td);
        }
        tbody.append(tr);
      }
      htmlTable.append(tbody);
      wrapper.append(htmlTable);
    }
    card.append(wrapper);
  }
  if (table.emptyMessage) {
    const message = document.createElement("p");
    message.className = "empty-message";
    message.textContent = table.emptyMessage;
    card.append(message);
  }
  return card;
}

function showStatus(message, kind, links = {}) {
  statusRegion.replaceChildren();
  statusRegion.hidden = false;
  const panel = document.createElement("div");
  panel.className = `status-message ${kind}`;
  const text = document.createElement("p");
  text.textContent = message;
  panel.append(text);
  const registryLinks = [
    ["ClinicalTrials.gov search", links.clinicalTrialsGov],
    ["WHO ICTRP search", links.whoIctrp],
  ].filter(([, url]) => url);
  if (registryLinks.length) {
    const linkList = document.createElement("div");
    linkList.className = "links";
    for (const [label, url] of registryLinks) {
      const link = document.createElement("a");
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = label;
      linkList.append(link);
    }
    panel.append(linkList);
  }
  statusRegion.append(panel);
}

function showError(message, links = {}) {
  showStatus(message, "error", links);
}

function renderResults(data) {
  resultsRegion.replaceChildren();
  resultsRegion.hidden = false;
  const header = document.createElement("section");
  header.className = "trial-card";
  const title = document.createElement("h2");
  title.textContent = data.title;
  const meta = document.createElement("div");
  meta.className = "trial-meta";
  meta.append(document.createTextNode(`${data.inputIdentifier} · ${data.source}`));
  const sourceLink = document.createElement("a");
  sourceLink.href = data.sourceUrl;
  sourceLink.target = "_blank";
  sourceLink.rel = "noopener noreferrer";
  sourceLink.textContent = "Open source record";
  meta.append(sourceLink);
  for (const item of data.additionalLinks || []) {
    if (typeof item.url !== "string" || !/^https?:\/\//i.test(item.url)) continue;
    const link = document.createElement("a");
    link.href = item.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = item.label;
    meta.append(link);
  }
  const toolbar = document.createElement("div");
  toolbar.className = "toolbar";
  const isFieldOutput = data.presentation === "fields";
  addButton(toolbar, isFieldOutput ? "Copy all formatted fields" : "Copy all formatted tables", async (button) => {
    const html = data.tables.map((table) => `<h3>${escapeHtml(table.title)}</h3>${formattedTableHtml(table)}`).join("<br>");
    const plainText = allTsv(data);
    if (navigator.clipboard?.write && window.ClipboardItem) {
      await navigator.clipboard.write([
        new ClipboardItem({
          "text/html": new Blob([html], { type: "text/html" }),
          "text/plain": new Blob([plainText], { type: "text/plain" }),
        }),
      ]);
    } else {
      await navigator.clipboard.writeText(plainText);
    }
    const original = button.textContent;
    button.textContent = "Copied";
    window.setTimeout(() => { button.textContent = original; }, 1200);
  });
  addButton(toolbar, "Copy all as Markdown", (button) => copyText(allMarkdown(data), button));
  addButton(
    toolbar,
    isFieldOutput ? "Copy all as plain text" : "Copy all as TSV",
    (button) => copyText(allTsv(data), button),
  );
  header.append(title, meta, toolbar);
  resultsRegion.append(header);

  if (data.notice) {
    showStatus(data.notice, "warning");
  } else if (data.inputWasLinkedIdentifier) {
    showStatus(
      `This ID was matched to a linked ClinicalTrials.gov record (${data.nctId}). The displayed data comes only from ClinicalTrials.gov.`,
      "warning",
    );
  } else {
    statusRegion.hidden = true;
    statusRegion.replaceChildren();
  }
  for (const table of data.tables) resultsRegion.append(renderTable(table));
  const note = document.createElement("p");
  note.className = "footnote";
  note.textContent = "Registry text and values are kept as reported. Time Frame fields are omitted. Review the source record before transferring data into your database.";
  resultsRegion.append(note);
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  resultsRegion.hidden = true;
  resultsRegion.replaceChildren();
  statusRegion.hidden = true;
  submitButton.disabled = true;
  submitButton.textContent = "Retrieving…";
  try {
    const response = await fetch(`/api/trial?id=${encodeURIComponent(input.value.trim())}`);
    const data = await response.json();
    if (!response.ok) {
      showError(data.error || "Could not retrieve this trial.", data.registryLinks);
      return;
    }
    renderResults(data);
  } catch (error) {
    showError(`Could not retrieve the trial: ${error.message}`);
  } finally {
    submitButton.disabled = false;
    submitButton.textContent = "Extract tables";
  }
});
