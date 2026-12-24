// Shows only the fields that belong to the chosen kind of provider.
document.addEventListener("DOMContentLoaded", () => {
  const kind = document.getElementById("id_kind");
  if (!kind) return; // Read-only page.
  const update = () => {
    for (const fieldset of document.querySelectorAll("[class*='mail-kind-']")) {
      fieldset.hidden = !fieldset.classList.contains(`mail-kind-${kind.value}`);
    }
  };
  kind.addEventListener("change", update);
  update();
});
