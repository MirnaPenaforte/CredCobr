document.querySelectorAll('[data-association-toggle]').forEach((button) => {
  button.addEventListener('click', () => {
    const row = document.getElementById(button.getAttribute('aria-controls'));
    if (!row) return;
    row.hidden = !row.hidden;
    button.setAttribute('aria-expanded', String(!row.hidden));
    button.textContent = row.hidden ? 'Ver associação' : 'Ocultar associação';
  });
});
