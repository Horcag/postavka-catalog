const instances = new Map();

export function mountPickers(root = document) {
  if (!window.TomSelect) return;
  for (const select of root.querySelectorAll(".picker select")) {
    if (instances.has(select.id)) continue;
    const label = document.querySelector('label[for="' + select.id + '"]');
    const settings = {
      allowEmptyOption: true, create: false, maxItems: 1, maxOptions: null,
      closeAfterSelect: true, highlight: true, refreshThrottle: 0,
      placeholder: select.id === "sort" ? "" : "Поиск в списке",
      render: { no_results() {
        const node = document.createElement("div");
        node.className = "no-results";
        node.textContent = "Совпадений нет";
        return node;
      } }
    };
    if (select.id === "sort") settings.controlInput = null;
    const instance = new window.TomSelect(select, settings);
    instance.wrapper.dataset.picker = select.id;
    select.setAttribute("aria-hidden", "true");
    if (label) {
      instance.focus_node.setAttribute("aria-label", label.textContent.trim());
      instance.dropdown_content.setAttribute("aria-label", label.textContent.trim());
    }
    instances.set(select.id, instance);
  }
}

export function setPickValue(id, value) {
  const select = document.getElementById(id);
  if (instances.has(id)) instances.get(id).setValue(value, true);
  else select.value = value;
}

export function replaceOptions(id, allText, values, disabled = false) {
  const select = document.getElementById(id);
  const instance = instances.get(id);
  const previous = select.value;
  const chosen = values.includes(previous) ? previous : "";
  const options = [["", allText], ...values.map((entry) => [entry, entry])];
  if (instance) {
    instance.clear(true);
    instance.clearOptions();
    instance.addOptions(options.map(([value, text]) => ({ value, text })));
    instance.setValue(chosen, true);
    instance.refreshOptions(false);
    if (disabled) instance.disable(); else instance.enable();
  } else {
    select.replaceChildren(...options.map(([value, text]) => new Option(text, value)));
    select.value = chosen;
    select.disabled = disabled;
  }
  return chosen;
}

export function focusPicker(id) {
  if (instances.has(id)) instances.get(id).focus();
  else document.getElementById(id).focus();
}
