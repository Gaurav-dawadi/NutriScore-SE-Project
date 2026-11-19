import {$, api, esc, notice, post} from './core.js?v=20261119-10';
import {loadIngredients} from './builder.js?v=20261119-10';

export function initAdmin() {
  const selectPanel = selected => {
    document.querySelectorAll('.admin-tab').forEach(tab => {
      const active = tab === selected;
      tab.classList.toggle('active', active);
      tab.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    $('#admin-results-panel').classList.toggle('hidden', selected.dataset.adminPanel !== 'results');
    $('#admin-import-panel').classList.toggle('hidden', selected.dataset.adminPanel !== 'import');
  };
  document.querySelectorAll('.admin-tab').forEach(tab => tab.addEventListener('click', () => selectPanel(tab)));

  $('#pending-load').addEventListener('click', async () => {
    try {
      const data = await api('/api/admin/menu-items/pending');
      $('#admin-results').innerHTML = data.menu_items.map(item =>
        '<div class="card">' + (item.image_url
          ? '<img class="menu-photo" src="' + esc(item.image_url) + '" alt="Photo of ' + esc(item.name) + '">' : '') +
        '<h3>' + esc(item.name) + '</h3>' + esc(item.restaurant_name) +
        '<p class="ingredients"><b>Ingredients:</b> ' + esc(item.ingredients_text || 'Not provided') + '</p>' +
        '<p><button data-id="' + item.id + '" data-decision="approved">Approve</button> ' +
        '<button class="secondary" data-id="' + item.id + '" data-decision="rejected">Reject</button></p></div>'
      ).join('') || '<p>No pending items.</p>';
    } catch (error) { notice(error.message); }
  });

  $('#admin-results').addEventListener('click', async event => {
    const button = event.target.closest('[data-decision]');
    if (!button) return;
    try {
      await api('/api/admin/menu-items/' + button.dataset.id + '/review', post({decision: button.dataset.decision}));
      $('#pending-load').click();
      notice('Review saved.');
    } catch (error) { notice(error.message); }
  });

  $('#users-load').addEventListener('click', async () => {
    try {
      const data = await api('/api/admin/users');
      $('#admin-results').innerHTML = data.users.map(user =>
        '<div class="card">' + esc(user.display_name) + ' · ' + esc(user.email) + ' · ' +
        esc(user.role) + ' · ' + esc(user.status) + '</div>'
      ).join('');
    } catch (error) { notice(error.message); }
  });

  $('#reports-load').addEventListener('click', async () => {
    try {
      const data = await api('/api/admin/reports');
      $('#admin-results').innerHTML = data.reports.map(report =>
        '<div class="card">' + esc(report.status) + ' · ' + esc(report.description) + '</div>'
      ).join('') || '<p>No reports.</p>';
    } catch (error) { notice(error.message); }
  });

  $('#ingredient-import').addEventListener('submit', async event => {
    event.preventDefault();
    try {
      const data = await api('/api/admin/ingredients/import', {method: 'POST', body: new FormData(event.currentTarget)});
      notice(data.message);
      await loadIngredients();
    } catch (error) { notice(error.message); }
  });
}
