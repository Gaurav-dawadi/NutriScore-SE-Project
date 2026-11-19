import {$, api, post, state, needDiner, notice, selectedPlanDate} from './core.js?v=20261119-10';
import {mealSummaryCard} from './meal-card.js?v=20261119-10';
import {loadPlan} from './plan.js?v=20261119-10';

export async function loadMenu(search = '') {
  const data = await api('/api/menu-items?search=' + encodeURIComponent(search));
  const emptyMessage = state.me && state.me.role === 'partner'
    ? 'No menu items have been submitted by this restaurant yet.'
    : 'No menu items found.';
  const rendered = data.menu_items.length
    ? data.menu_items.map(item => mealSummaryCard(item)).join('')
    : '<p class="muted">' + emptyMessage + '</p>';
  $('#menu-results').innerHTML = rendered;
  $('#guest-restaurant-results').innerHTML = data.menu_items.length
    ? rendered
    : '<p class="muted">No restaurant meals are available yet.</p>';
}

export function initMenu() {
  $('#menu-search').addEventListener('submit', async event => {
    event.preventDefault();
    try {
      await loadMenu(new FormData(event.currentTarget).get('search'));
    } catch (error) { notice(error.message); }
  });

  $('#menu-results').addEventListener('click', async event => {
    const mealCard = event.target.closest('.meal-card[data-meal-id]');
    if (mealCard && !event.target.closest('button, a')) {
      window.location.href = '/meals/' + mealCard.dataset.mealId;
      return;
    }
    const button = event.target.closest('.log-restaurant');
    if (!button || !needDiner()) return;
    try {
      await api('/api/logged-meals', post({
        source_type: 'restaurant', meal_type: $('#meal-type').value,
        title: button.dataset.name, menu_item_id: Number(button.dataset.id),
        planned_for: selectedPlanDate(), consumed_servings: Number($('#planned-servings').value || 1),
        repeat_daily: $('#repeat-daily').checked
      }));
      notice('Meal added to the daily plan.');
      await loadPlan();
    } catch (error) { notice(error.message); }
  });

  $('#guest-restaurant-results').addEventListener('click', event => {
    const mealCard = event.target.closest('.meal-card[data-meal-id]');
    if (mealCard && !event.target.closest('button, a')) {
      window.location.href = '/meals/' + mealCard.dataset.mealId;
    }
  });

  ['#menu-results', '#guest-restaurant-results'].forEach(selector => {
    $(selector).addEventListener('keydown', event => {
      const mealCard = event.target.closest('.meal-card[data-meal-id]');
      if (!mealCard || event.target !== mealCard || !['Enter', ' '].includes(event.key)) return;
      event.preventDefault();
      window.location.href = '/meals/' + mealCard.dataset.mealId;
    });
  });
}
